from odoo import models, fields, api
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

class DocumentRecord(models.Model):
    _name = 'document.record'
    _description = 'Document Record'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    # Core
    name = fields.Char('Title', required=True, tracking=True)
    file = fields.Binary('File', attachment=True, tracking=True)
    filename = fields.Char('Filename')
    file_mimetype = fields.Char('MIME Type')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('pending', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected')
    ], default='draft', tracking=True)
    version = fields.Integer('Version', default=1, tracking=True)

    # Workflow controls
    approval_mode = fields.Selection([
        ('sequential', 'Sequential'),
        ('parallel', 'Parallel / Quorum')
    ], default='sequential', tracking=True)

    approver_line_ids = fields.One2many('document.approval.line', 'document_id', string='Approval Workflow', tracking=True)

    # Linked records
    hr_contract_id = fields.Many2one('hr.contract', string='HR Contract')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order')
    invoice_id = fields.Many2one('account.move', string='Invoice', domain="[('move_type','in',['in_invoice','out_invoice'])]")

    # Helper fields
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id.id)
    amount_total = fields.Monetary(string='Amount Total', currency_field='currency_id', compute='_compute_amount_total', store=False)
    doc_type = fields.Selection([
        ('generic', 'Generic'),
        ('contract', 'HR Contract'),
        ('purchase', 'Purchase Order'),
        ('invoice', 'Invoice'),
    ], string='Document Type', compute='_compute_doc_type', store=False)

    current_sequence = fields.Integer('Current Sequence', compute='_compute_current_sequence', store=False)

    @api.depends('purchase_order_id', 'invoice_id', 'hr_contract_id')
    def _compute_amount_total(self):
        for rec in self:
            amt = 0.0
            if rec.purchase_order_id:
                amt = rec.purchase_order_id.amount_total
                rec.currency_id = rec.purchase_order_id.currency_id.id
            elif rec.invoice_id:
                amt = rec.invoice_id.amount_total
                rec.currency_id = rec.invoice_id.currency_id.id
            rec.amount_total = amt

    @api.depends('purchase_order_id', 'invoice_id', 'hr_contract_id')
    def _compute_doc_type(self):
        for rec in self:
            if rec.purchase_order_id:
                rec.doc_type = 'purchase'
            elif rec.invoice_id:
                rec.doc_type = 'invoice'
            elif rec.hr_contract_id:
                rec.doc_type = 'contract'
            else:
                rec.doc_type = 'generic'

    def _compute_current_sequence(self):
        for rec in self:
            pending_lines = rec.approver_line_ids.filtered(lambda l: l.status in ('pending', 'waiting'))
            rec.current_sequence = pending_lines and min(pending_lines.mapped('sequence')) or 0

    # --- Condition evaluation ---
    def _condition_eval(self, condition):
        if not condition:
            return True
        try:
            return bool(safe_eval(condition, {'doc': self, 'env': self.env}))
        except Exception:
            self.message_post(body='[Warning] Condition could not be evaluated; treated as True.')
            return True

    def _activate_sequence(self, seq):
        lines = self.approver_line_ids.filtered(lambda l: l.sequence == seq)
        if not lines:
            return False
        for l in lines:
            if self._condition_eval(l.condition):
                if l.status == 'waiting':
                    l.status = 'pending'
            else:
                l.status = 'skipped'
        return True

    def _sequence_quorum_reached(self, seq):
        seq_lines = self.approver_line_ids.filtered(lambda l: l.sequence == seq and l.status != 'skipped')
        if not seq_lines:
            return True
        approved = len(seq_lines.filtered(lambda l: l.status == 'approved'))
        quorum = max([l.quorum or 0 for l in seq_lines]) or len(seq_lines)
        return approved >= quorum

    # --- Actions ---
    def action_submit_for_approval(self):
        for rec in self:
            if not rec.approver_line_ids:
                raise UserError('Please add approval lines before submitting.')
            for line in rec.approver_line_ids:
                line.status = 'waiting'
                line.decision_date = False
                line.note = False
            min_seq = min(rec.approver_line_ids.mapped('sequence'))
            rec._activate_sequence(min_seq)
            rec.state = 'pending'
            rec.message_post(body='Document submitted for approval.')

    def action_approve(self, note=False):
        for rec in self:
            user_lines = rec.approver_line_ids.filtered(lambda l: l.user_id == self.env.user and l.status == 'pending')
            if not user_lines:
                raise UserError('No pending approval assigned to you.')
            seq_set = set()
            for line in user_lines:
                line.status = 'approved'
                line.decision_date = fields.Datetime.now()
                if note:
                    line.note = note
                seq_set.add(line.sequence)
            for seq in seq_set:
                if rec._sequence_quorum_reached(seq):
                    next_seq = seq + 1
                    if rec.approver_line_ids.filtered(lambda l: l.sequence == next_seq):
                        rec._activate_sequence(next_seq)
                    else:
                        rec.state = 'approved'
                        rec.message_post(body='Document fully approved.')
                        rec._post_approval_hooks()

    def action_reject(self, note=False):
        for rec in self:
            user_lines = rec.approver_line_ids.filtered(lambda l: l.user_id == self.env.user and l.status == 'pending')
            if not user_lines:
                raise UserError('No pending approval assigned to you.')
            for line in user_lines:
                line.status = 'rejected'
                line.decision_date = fields.Datetime.now()
                if note:
                    line.note = note
            rec.state = 'rejected'
            rec.message_post(body='Document rejected by %s.' % (self.env.user.name))
            rec._post_reject_hooks()

    # --- Integration hooks ---
    def _post_approval_hooks(self):
        for rec in self:
            if rec.purchase_order_id:
                try:
                    if rec.purchase_order_id.state not in ('purchase','done','cancel'):
                        rec.purchase_order_id.button_approve()
                        rec.message_post(body='Linked Purchase Order approved.')
                except Exception:
                    rec.message_post(body='[Hook] Could not auto-approve linked Purchase Order.')
            if rec.invoice_id:
                try:
                    if rec.invoice_id.state in ('draft',):
                        rec.invoice_id.action_post()
                        rec.message_post(body='Linked Invoice posted.')
                except Exception:
                    rec.message_post(body='[Hook] Could not post linked Invoice.')
            if rec.hr_contract_id:
                rec.hr_contract_id.message_post(body='Contract approved by Document Workflow.')

    def _post_reject_hooks(self):
        for rec in self:
            if rec.purchase_order_id:
                rec.purchase_order_id.message_post(body='PO rejected by Document Workflow.')
            if rec.invoice_id:
                rec.invoice_id.message_post(body='Invoice rejected by Document Workflow.')
            if rec.hr_contract_id:
                rec.hr_contract_id.message_post(body='Contract rejected by Document Workflow.')

class DocumentApprovalLine(models.Model):
    _name = 'document.approval.line'
    _description = 'Document Approval Line'
    _order = 'sequence, id'

    document_id = fields.Many2one('document.record', required=True, ondelete='cascade')
    sequence = fields.Integer('Sequence', default=1)
    user_id = fields.Many2one('res.users', 'Approver', required=True)
    quorum = fields.Integer('Quorum (Parallel)', help='Minimum approvals required at this sequence. 0 = all lines.')
    status = fields.Selection([
        ('waiting', 'Waiting'),
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('skipped', 'Skipped'),
    ], default='waiting')
    decision_date = fields.Datetime('Decision Date')
    note = fields.Text('Note')
    condition = fields.Char('Condition (Python Expression)', help="Example: doc.doc_type == 'invoice' and doc.amount_total > 10000")
