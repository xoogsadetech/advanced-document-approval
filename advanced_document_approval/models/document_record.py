from odoo import models, fields, api

class DocumentRecord(models.Model):
    _name = 'document.record'
    _description = 'Document Record'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string='Document Name', required=True, tracking=True)
    document_type = fields.Selection([
        ('contract', 'Contract'),
        ('policy', 'Policy'),
        ('invoice', 'Invoice'),
        ('po', 'Purchase Order'),
        ('other', 'Other'),
    ], string='Document Type', required=True, tracking=True)
    upload_date = fields.Date(string='Upload Date', default=fields.Date.today, tracking=True)
    uploaded_by = fields.Many2one('res.users', string='Uploaded By', default=lambda self: self.env.user)
    department_id = fields.Many2one('hr.department', string='Department')
    attachment_ids = fields.Many2many('ir.attachment', string='Attachments')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('under_review', 'Under Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected')
    ], string='Status', default='draft', tracking=True)
    comments = fields.Text(string='Comments')

    def action_submit_for_review(self):
        self.write({'state': 'under_review'})

    def action_approve(self):
        self.write({'state': 'approved'})

    def action_reject(self):
        self.write({'state': 'rejected'})