"""Workflow defaults: configurable review results and the standard engineering review template (Blueprint 12.1)."""

# code, English name, Persian name, severity (higher = worse; used to combine parallel reviews), positive
REVIEW_RESULTS = [
    {"code": "approved", "name": "Approved", "name_fa": "تأیید", "severity": 0, "positive": True},
    {"code": "accepted", "name": "Accepted", "name_fa": "پذیرفته شد", "severity": 0, "positive": True},
    {"code": "no_objection", "name": "No Objection", "name_fa": "بدون اعتراض", "severity": 1, "positive": True},
    {"code": "reviewed", "name": "Reviewed", "name_fa": "بررسی شد", "severity": 1, "positive": True},
    {"code": "approved_with_comments", "name": "Approved with Comments", "name_fa": "تأیید با کامنت", "severity": 2, "positive": True},
    {"code": "revise_resubmit", "name": "Revise and Resubmit", "name_fa": "اصلاح و ارسال مجدد", "severity": 4, "positive": False},
    {"code": "not_accepted", "name": "Not Accepted", "name_fa": "پذیرفته نشد", "severity": 5, "positive": False},
    {"code": "rejected", "name": "Rejected", "name_fa": "رد", "severity": 5, "positive": False},
]
DONE = "done"   # the only decision of an "action" step

SETTINGS = {
    "review_results": REVIEW_RESULTS,
    "block_manual_workflow_status": True,   # statuses flagged "requires workflow" can only be set by a workflow result
}

DOCUMENT_REVIEW = {
    "initial_step": "internal_review",
    "steps": [
        {"id": "internal_review", "name": "Internal review", "type": "review",
         "assignees": [{"role": "discipline_lead"}], "mode": "any",
         "due_days": 3, "reminder_days": 1, "escalation_days": 2, "escalate_to": {"role": "project_manager"},
         "results": ["approved", "approved_with_comments", "revise_resubmit", "rejected"],
         "transitions": [{"on": ["approved", "approved_with_comments"], "to": "client_review"}, {"on": "*", "to": "@end"}]},
        {"id": "client_review", "name": "Client review", "type": "review",
         "assignees": [{"project_company_role": "owner"}, {"project_company_role": "pmc"}], "mode": "all",
         "due_days": 10, "reminder_days": 2, "escalation_days": 3, "escalate_to": {"role": "project_manager"},
         "transitions": [{"on": "*", "to": "@end"}]},
    ],
    "status_on_result": {},
}

MR_REVIEW = {
    "initial_step": "approval",
    "steps": [
        {"id": "approval", "name": "MR approval", "type": "approval", "assignees": [{"role": "procurement_manager"}], "mode": "any",
         "due_days": 5, "reminder_days": 1, "results": ["approved", "revise_resubmit", "rejected"], "transitions": [{"on": "*", "to": "@end"}]},
    ],
}

TQ_APPROVAL = {
    "initial_step": "approval",
    "steps": [
        {"id": "approval", "name": "TQ check before issue", "type": "approval", "assignees": [{"role": "engineering_manager"}], "mode": "any",
         "due_days": 2, "reminder_days": 1, "results": ["approved", "revise_resubmit"], "transitions": [{"on": "*", "to": "@end"}]},
    ],
}

TEMPLATES = [
    ("document_review", "Engineering Document Review", "document_revision", DOCUMENT_REVIEW),
    ("mr_approval", "Material Requisition Approval", "material_requisition", MR_REVIEW),
    ("tq_approval", "Technical Query Approval", "technical_query", TQ_APPROVAL),
]
