# © 2020 Danimar Ribeiro, Trustcode
# Part of Trustcode. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import UserError


class WizardNewPaymentInvoice(models.TransientModel):
    _name = 'wizard.new.payment.invoice'
    _description = 'Criar nova transação para pagamento'

    @api.model
    def default_get(self, fields_list):
        res = super(WizardNewPaymentInvoice, self).default_get(fields_list)
        res_id = self._context.get('active_id')
        res_model = self._context.get('active_model')
        if res_id and res_model == 'account.move':
            record = self.env[res_model].browse(res_id)
            today = fields.Date.context_today(self)
            open_lines = record.receivable_move_line_ids.filtered(
                lambda l: not l.reconciled and l.amount_residual > 0
            )
            default_due = (
                (open_lines[:1].date_maturity if open_lines else False)
                or record.invoice_date_due
                or today
            )
            if default_due < today:
                default_due = today
            has_active = bool(record._get_active_inter_transactions())
            res.update({
                'move_id': record.id,
                'description': record.invoice_payment_ref or record.name,
                'amount': record.amount_residual,
                'currency_id': record.currency_id.id,
                'partner_id': record.partner_id.id,
                'date_change': default_due,
                'has_active_inter_tx': has_active,
                'cancel_previous_transactions': has_active,
            })
        return res

    payment_due = fields.Boolean(string="Pagamento Atrasado?")
    description = fields.Char(string="Descrição", readonly=1)
    partner_id = fields.Many2one('res.partner', readonly=1)
    date_change = fields.Date(string='Novo Vencimento', required=True)
    move_id = fields.Many2one('account.move')
    amount = fields.Monetary(string="Saldo Remanescente", readonly=1)
    currency_id = fields.Many2one('res.currency')
    has_active_inter_tx = fields.Boolean(string="Possui cobrança ativa", readonly=1)
    cancel_previous_transactions = fields.Boolean(
        string="Cancelar cobranças anteriores no Banco Inter",
        default=True,
    )

    def action_change_invoice_iugu(self):
        self.ensure_one()
        move = self.move_id
        if move.state != 'posted':
            raise UserError('Só é possível gerar cobrança para faturas confirmadas.')
        if move.invoice_payment_state == 'paid' or move.amount_residual <= 0:
            raise UserError('A fatura já está paga ou não possui saldo remanescente!')
        if not move.payment_journal_id.receive_by_boletointer:
            raise UserError(
                'A forma de pagamento da fatura não está configurada para emitir Boleto Inter.'
            )

        open_lines = move.receivable_move_line_ids.filtered(
            lambda l: not l.reconciled and l.amount_residual > 0
        )
        if not open_lines:
            raise UserError('Não há parcelas em aberto com saldo remanescente para gerar cobrança.')

        move.validate_data_iugu()

        if self.cancel_previous_transactions:
            for tx in move._get_active_inter_transactions():
                tx.action_cancel_transaction()

        if self.date_change:
            open_lines.write({'date_maturity': self.date_change})

        move.generate_payment_transactions()
