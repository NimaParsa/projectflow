"""Notification texts per type, in English and Persian (picked by the recipient's preferred language). Template-based: str.format."""
TEXTS = {
    "workflow.task.assigned": {
        "en": ("New task: {step}", "{entity} is waiting for your action ({step}). Due: {due}."),
        "fa": ("کار جدید: {step}", "{entity} منتظر اقدام شماست ({step}). مهلت: {due}."),
    },
    "workflow.task.reminder": {
        "en": ("Reminder: {step} due soon", "Your task on {entity} ({step}) is due {due}."),
        "fa": ("یادآوری: مهلت {step} نزدیک است", "مهلت کار شما روی {entity} ({step}) تا {due} است."),
    },
    "workflow.task.overdue": {
        "en": ("Overdue: {step}", "The task on {entity} ({step}) was due {due}."),
        "fa": ("تأخیر: {step}", "مهلت کار روی {entity} ({step}) در {due} گذشته است."),
    },
    "workflow.task.escalated": {
        "en": ("Escalation: {step}", "The task on {entity} ({step}) is overdue since {due} and was escalated to you."),
        "fa": ("ارجاع به مافوق: {step}", "کار روی {entity} ({step}) از {due} عقب افتاده و به شما ارجاع شد."),
    },
    "workflow.completed": {
        "en": ("Workflow finished: {entity}", "Result: {result}."),
        "fa": ("گردش کار تمام شد: {entity}", "نتیجه: {result}."),
    },
    "transmittal.sent": {
        "en": ("Transmittal {number} received", "{sender} sent {number}: {subject}"),
        "fa": ("ترنسمیتال {number} دریافت شد", "{sender} ترنسمیتال {number} را ارسال کرد: {subject}"),
    },
    "comment.created": {
        "en": ("New comment on {entity}", "{company} commented ({sheet})."),
        "fa": ("کامنت جدید روی {entity}", "{company} کامنت گذاشت ({sheet})."),
    },
    "comment.responded": {
        "en": ("Your comment was answered", "{entity}, comment {number}: {text}"),
        "fa": ("به کامنت شما پاسخ داده شد", "{entity}، کامنت {number}: {text}"),
    },
    "mr.created": {
        "en": ("New material requisition {number}", "{title}"),
        "fa": ("درخواست خرید جدید {number}", "{title}"),
    },
    "vendor_document.overdue": {
        "en": ("Vendor document overdue", "{entity} from {vendor} was planned for {due}."),
        "fa": ("تأخیر مدرک فروشنده", "{entity} از {vendor} برای {due} برنامه‌ریزی شده بود."),
    },
    "po.milestone.delayed": {
        "en": ("Milestone delayed: {po}", "{milestone} was planned for {due}."),
        "fa": ("تأخیر مایلستون: {po}", "{milestone} برای {due} برنامه‌ریزی شده بود."),
    },
    "tq.submitted": {
        "en": ("New TQ to assign: {number}", "{subject}"),
        "fa": ("پرسش فنی جدید برای ارجاع: {number}", "{subject}"),
    },
    "tq.assigned": {
        "en": ("TQ {number} assigned to you", "{subject}. Response due: {due}."),
        "fa": ("پرسش فنی {number} به شما ارجاع شد", "{subject}. مهلت پاسخ: {due}."),
    },
    "tq.answered": {
        "en": ("TQ {number} answered", "{subject}"),
        "fa": ("به پرسش فنی {number} پاسخ داده شد", "{subject}"),
    },
    "tq.clarification_requested": {
        "en": ("Clarification requested on TQ {number}", "{subject}. Response due: {due}."),
        "fa": ("درخواست توضیح بیشتر برای پرسش فنی {number}", "{subject}. مهلت پاسخ: {due}."),
    },
    "tq.reopened": {
        "en": ("TQ {number} reopened", "{subject}. Response due: {due}."),
        "fa": ("پرسش فنی {number} دوباره باز شد", "{subject}. مهلت پاسخ: {due}."),
    },
    "tq.closed": {
        "en": ("TQ {number} closed", "{subject}"),
        "fa": ("پرسش فنی {number} بسته شد", "{subject}"),
    },
    "tq.overdue": {
        "en": ("TQ overdue: {number}", "{subject} was due {due}."),
        "fa": ("تأخیر پاسخ پرسش فنی: {number}", "مهلت پاسخ {subject} در {due} گذشته است."),
    },
    "final_book.ready": {
        "en": ("Final Book ready", "The handover package {name} is ready to download."),
        "fa": ("بسته Final Book آماده است", "بسته تحویل {name} آماده دانلود است."),
    },
}

TYPES = sorted(TEXTS)


class _Safe(dict):
    def __missing__(self, key):
        return ""


def render(ntype, lang, params):
    t = TEXTS.get(ntype, {}).get("fa" if lang == "fa" else "en")
    if t is None:
        return ntype, ""
    p = _Safe({k: ("" if v is None else v) for k, v in (params or {}).items()})
    return t[0].format_map(p)[:255], t[1].format_map(p)
