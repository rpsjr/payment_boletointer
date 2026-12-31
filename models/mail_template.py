# © 2026 RPSJR
# Part of OdooNext. See LICENSE file for full copyright and licensing details.

import html
import re

from odoo import models


class MailTemplate(models.Model):
    _inherit = 'mail.template'

    @staticmethod
    def _protect_existing_pix_in_html(body_html, pix_codes, formatter):
        """Substitui ocorrências do código PIX em texto ou dentro de <a> por texto plano não-clicável."""
        updated = body_html
        for pix_code in pix_codes:
            raw_pix = (pix_code or '').strip()
            if not raw_pix:
                continue
            escaped_pix = html.escape(raw_pix)
            safe_pix_html = formatter(raw_pix)

            # Remove links <a>...</a> que eventualmente envolvam o código PIX
            for candidate in (escaped_pix, raw_pix):
                anchor_pattern = re.compile(
                    r'<a\b[^>]*>\s*' + re.escape(candidate) + r'\s*</a>',
                    flags=re.IGNORECASE,
                )
                updated = anchor_pattern.sub(safe_pix_html, updated)

            # Substitui apenas em nós de texto fora de atributos de tags HTML
            parts = re.split(r'(<[^>]+>)', updated)
            for idx in range(0, len(parts), 2):
                if escaped_pix in parts[idx]:
                    parts[idx] = parts[idx].replace(escaped_pix, safe_pix_html)
                elif raw_pix in parts[idx]:
                    parts[idx] = parts[idx].replace(raw_pix, safe_pix_html)
            updated = ''.join(parts)
        return updated

    @staticmethod
    def _inject_pix_block(body_html, pix_block):
        if not pix_block:
            return body_html
        if not body_html:
            return pix_block
        body_close = re.search(r'</body>', body_html, flags=re.IGNORECASE)
        if body_close:
            pos = body_close.start()
            return body_html[:pos] + pix_block + body_html[pos:]
        stripped = body_html.rstrip()
        if stripped.lower().endswith('</div>'):
            pos = stripped.lower().rfind('</div>')
            return stripped[:pos] + pix_block + stripped[pos:]
        return body_html + pix_block

    def generate_email(self, res_ids, fields=None):
        res = super(MailTemplate, self).generate_email(res_ids, fields=fields)
        if self.model != 'account.move':
            return res
        if fields is not None and 'body_html' not in fields:
            return res

        multi_mode = isinstance(res_ids, list)
        items = res.items() if multi_mode else [(res_ids, res)]

        for move_id, email_vals in items:
            if not isinstance(email_vals, dict) or 'body_html' not in email_vals:
                continue
            move = self.env['account.move'].browse(move_id)
            if (
                not move.exists()
                or move.state != 'posted'
                or move.invoice_payment_state == 'paid'
                or move.amount_residual <= 0
            ):
                continue

            inter_txs = move._get_active_inter_transactions().filtered('boleto_pix_code')
            if not inter_txs:
                continue

            body_html = email_vals.get('body_html') or ''
            if 'boleto_inter_pix_block' in body_html or 'boleto-inter-pix-block' in body_html:
                continue

            pix_codes = [tx.boleto_pix_code.strip() for tx in inter_txs if tx.boleto_pix_code]
            plain_body = html.unescape(re.sub(r'<[^>]+>', '', body_html))
            already_contains_pix = any(code in plain_body for code in pix_codes)

            if already_contains_pix:
                email_vals['body_html'] = self._protect_existing_pix_in_html(
                    body_html, pix_codes, move._format_pix_code_plain_html
                )
            else:
                pix_block = move._get_pix_email_html_block()
                email_vals['body_html'] = self._inject_pix_block(body_html, pix_block)

        return res
