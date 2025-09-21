{
    'name': 'Advanced Document Approval',
    'version': '1.0',
    'category': 'Tools',
    'summary': 'Multi-level document approval workflow with attachments',
    'author': 'Xoogsade Tech',
    'depends': ['base', 'mail', 'hr', 'purchase', 'account'],
    'data': [
        'security/ir.model.access.csv',
        'views/document_record_views.xml',
        'views/document_approval_menu.xml',
        'report/document_approval_report.xml',
    ],
    'images': ['static/description/banner.png'],
    'license': 'LGPL-3',
    'installable': True,
    'application': True,
}
