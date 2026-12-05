"""Transmittal defaults copied into every project (all editable per project afterwards)."""

# code, name, text printed in the revision block of the PDF
PURPOSES = [
    ("FR", "For Review", "Issued for review"),
    ("FA", "For Approval", "Issued for approval"),
    ("FI", "For Information", "Issued for information"),
    ("FC", "For Construction", "Issued for construction"),
    ("FP", "For Procurement", "Issued for procurement"),
    ("AB", "As-Built", "Issued as-built"),
    ("OT", "Other", ""),
]

# Like the sample form (TR-004): one counter per project, 3 digits.
NUMBERING = {"pattern": "TR-{SEQUENCE}", "sequence_scope": [], "sequence_padding": 3}

SETTINGS = {
    "require_submitted_revision": False,   # only submitted revisions may be added to a transmittal
    "default_response_days": 14,           # items without a due date get issue date + N days when sent (0 = none)
    "pdf_title": "DOCUMENT TRANSMITTAL",
    "footer_website": "",                  # printed in the footer after the sender's name, phone and e-mail
}

# Tokens that make sense for transmittal numbers.
NUMBERING_TOKENS = {"PROJECT", "DISCIPLINE", "COMPANY", "YEAR", "SEQUENCE"}

BRANDING_EXTENSIONS = {"png": b"\x89PNG", "jpg": b"\xff\xd8", "jpeg": b"\xff\xd8"}
BRANDING_MAX_BYTES = 2 * 1024 * 1024
