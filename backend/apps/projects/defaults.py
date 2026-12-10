"""Seed data for permissions and system roles. Everything here stays editable/extendable in the database.

Behaviour of the seeder (see signals.py):
- Permissions are created/updated idempotently on every migrate.
- System (global) roles are immutable through the API, so they are re-synced to exactly this file on every migrate
  (new permissions reach them automatically; `project_admin` always has ALL permissions).
- Project-specific roles are never touched.
"""

PERMISSIONS = [
    ("project.view", "View project and its registers"),
    ("project.manage", "Manage project settings, companies, members and roles"),
    ("document.view", "View documents"),
    ("document.create", "Create documents"),
    ("document.edit", "Edit documents"),
    ("document.delete", "Delete documents"),
    ("document.submit", "Submit documents"),
    ("document.revise", "Create revisions"),
    ("document.close", "Close revisions"),
    ("transmittal.create", "Create transmittals"),
    ("transmittal.send", "Send transmittals"),
    ("transmittal.receive", "Receive transmittals"),
    ("transmittal.close", "Close transmittals"),
    ("comment.create", "Create comments"),
    ("comment.reply", "Reply to comments"),
    ("comment.resolve", "Resolve comments"),
    ("workflow.assign", "Assign workflow tasks"),
    ("workflow.execute", "Execute workflow tasks"),
    ("workflow.configure", "Configure workflows"),
    ("material.view", "View materials"),
    ("material.create", "Create materials"),
    ("material.edit", "Edit materials"),
    ("tq.create", "Create technical queries"),
    ("tq.respond", "Respond to technical queries"),
    ("tq.close", "Close technical queries"),
    ("report.view", "View reports"),
    ("report.export", "Export reports"),
    ("audit.view", "View the audit log"),
    ("document.import", "Import documents (MDR) from Excel/CSV"),
]

ALL = [code for code, _ in PERMISSIONS]
DOC = ["document.view", "document.create", "document.edit", "document.submit", "document.revise", "document.close"]
TRANSMITTAL = ["transmittal.create", "transmittal.send", "transmittal.receive", "transmittal.close"]
COMMENT = ["comment.create", "comment.reply", "comment.resolve"]
MATERIAL = ["material.view", "material.create", "material.edit"]
TQ = ["tq.create", "tq.respond", "tq.close"]

# code -> (name, permissions)
DEFAULT_ROLES = {
    "project_admin": ("Project Administrator", ALL),
    "project_manager": ("Project Manager", ["project.view", "document.import", *DOC, *TRANSMITTAL, *COMMENT, "workflow.assign", "workflow.execute", *MATERIAL, *TQ, "report.view", "report.export", "audit.view"]),
    "engineering_manager": ("Engineering Manager", ["project.view", *DOC, "transmittal.create", "transmittal.send", *COMMENT, "workflow.assign", "workflow.execute", "tq.create", "tq.respond", "report.view", "report.export"]),
    "document_controller": ("Document Controller", ["project.view", "document.import", *DOC, *TRANSMITTAL, "comment.create", "comment.reply", "workflow.assign", "tq.create", "report.view", "report.export"]),
    "discipline_lead": ("Discipline Lead", ["project.view", "document.view", "document.create", "document.edit", "document.submit", "document.revise", *COMMENT, "workflow.execute", "tq.create", "tq.respond", "report.view"]),
    "engineer": ("Engineer", ["project.view", "document.view", "document.create", "document.edit", "document.submit", "comment.create", "comment.reply", "tq.create", "report.view"]),
    "reviewer": ("Reviewer", ["project.view", "document.view", *COMMENT, "workflow.execute", "report.view"]),
    "approver": ("Approver", ["project.view", "document.view", "comment.create", "comment.resolve", "workflow.execute", "report.view"]),
    "procurement_manager": ("Procurement Manager", ["project.view", "document.view", *MATERIAL, "tq.create", "tq.respond", "workflow.execute", "report.view", "report.export"]),
    "procurement_engineer": ("Procurement Engineer", ["project.view", "document.view", *MATERIAL, "tq.create", "report.view"]),
    "tq_coordinator": ("TQ Coordinator", ["project.view", "document.view", *TQ, "report.view"]),
    "vendor_document_controller": ("Vendor Document Controller", ["project.view", "document.view", "document.create", "document.edit", "document.submit", "transmittal.create", "transmittal.send", "transmittal.receive", "comment.reply", "tq.respond", "report.view"]),
    "viewer": ("Viewer", ["project.view", "document.view", "material.view", "report.view"]),
}
