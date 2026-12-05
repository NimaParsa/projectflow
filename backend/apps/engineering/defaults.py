"""Seed data copied into every new project. Everything here is editable per project afterwards."""

DISCIPLINES = [("PR", "Process"), ("ME", "Mechanical"), ("PI", "Piping"), ("EL", "Electrical"), ("IN", "Instrumentation"),
               ("CI", "Civil"), ("ST", "Structural"), ("AR", "Architectural"), ("HVAC", "HVAC"), ("PL", "Planning"),
               ("PM", "Project Management"), ("QA", "Quality Assurance"), ("HS", "HSE")]

# code, name, discipline code (None = any)
DOCUMENT_TYPES = [
    ("PID", "P&ID", "PR"), ("PFD", "Process Flow Diagram", "PR"), ("GA", "General Arrangement", None),
    ("EDS", "Equipment Datasheet", None), ("LL", "Line List", "PI"), ("ISO", "Piping Isometric", "PI"),
    ("SLD", "Electrical Single Line Diagram", "EL"), ("CS", "Cable Schedule", "EL"), ("II", "Instrument Index", "IN"),
    ("IDS", "Instrument Datasheet", "IN"), ("CIVD", "Civil Drawing", "CI"), ("STRD", "Structural Drawing", "ST"),
    ("CALC", "Calculation", None), ("SPEC", "Specification", None), ("PROC", "Procedure", None),
    ("PHIL", "Philosophy", None), ("RPT", "Report", None), ("VD", "Vendor Drawing", None),
]

# code, name, category, terminal, color, progress %  (editable per project in the engineering settings tab)
STATUSES = [
    ("IFC", "Issued for Comment", "submitted", False, "#1677ff", 10),
    ("IFA", "Issued for Approval", "under_review", False, "#fa8c16", 40),
    ("AFC", "Approved for Construction", "approved", False, "#52c41a", 95),
    ("AB", "As-Built", "closed", True, "#722ed1", 100),
    ("VOID", "Void", "closed", True, "#f5222d", 0),
]

TRANSITIONS = {
    "IFC": ["IFA", "VOID"],
    "IFA": ["AFC", "VOID"],
    "AFC": ["AB", "VOID"],
    "AB": [],
    "VOID": [],
}

NUMBERING = {"pattern": "{PROJECT}-{DISCIPLINE}-{DOCUMENT_TYPE}-{SEQUENCE}", "sequence_scope": ["DISCIPLINE", "DOCUMENT_TYPE"], "sequence_padding": 4}

SETTINGS = {
    "numbering_scope": "project",          # "project" or "package": where document numbers must be unique
    "allow_manual_numbers": True,
    "initial_status_code": "IFC",
    "require_attachment_on_submit": False,
    "revision_rules": {"code_scheme": "numeric", "first_code": "0", "custom_list": [], "require_previous_closed": True},
    "attachments": {
        "max_file_size_mb": 200,
        "allowed_extensions": ["pdf", "dwg", "dxf", "dgn", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt", "zip", "7z",
                               "rar", "png", "jpg", "jpeg", "tif", "tiff", "step", "stp", "igs", "iges"],
    },
}

# Never accepted, whatever the project allows.
BLOCKED_EXTENSIONS = {"exe", "bat", "cmd", "com", "msi", "scr", "js", "vbs", "ps1", "sh", "jar", "dll", "php", "html", "htm", "svg", "apk"}
