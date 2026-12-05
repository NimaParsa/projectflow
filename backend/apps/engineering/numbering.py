"""Document numbering: pattern validation/rendering and a transaction-safe sequence allocator."""
import re

import uuid

from django.db import connection
from django.utils import timezone

from apps.core.exceptions import DomainError

from .models import NumberingRule, NumberingSequence

TOKENS = {"PROJECT", "PACKAGE", "DISCIPLINE", "DOCUMENT_TYPE", "COMPANY", "YEAR", "SEQUENCE"}
TOKEN_RE = re.compile(r"\{([A-Z_]+)\}")
SCOPE_TOKENS = TOKENS - {"SEQUENCE"}


def validate_rule(pattern, sequence_scope, padding):
    found = TOKEN_RE.findall(pattern or "")
    unknown = sorted(set(found) - TOKENS)
    if unknown:
        raise DomainError("Unknown tokens in pattern.", details={"pattern": [f"Unknown tokens: {unknown}. Allowed: {sorted(TOKENS)}"]})
    if found.count("SEQUENCE") != 1:
        raise DomainError("Pattern must contain {SEQUENCE} exactly once.", details={"pattern": ["Pattern must contain {SEQUENCE} exactly once."]})
    if re.sub(TOKEN_RE, "", pattern).strip() == "" and len(found) == 1:
        pass  # a bare {SEQUENCE} is legal
    bad = [t for t in (sequence_scope or []) if t not in SCOPE_TOKENS]
    if bad:
        raise DomainError("Invalid sequence scope.", details={"sequence_scope": [f"Invalid tokens: {bad}"]})
    if not (1 <= int(padding) <= 10):
        raise DomainError("Invalid padding.", details={"sequence_padding": ["Must be between 1 and 10."]})


def token_values(project, discipline, document_type, package=None, company=None, year=None):
    return {
        "PROJECT": project.project_code,
        "PACKAGE": package.code if package else "",
        "DISCIPLINE": discipline.code if discipline else "",
        "DOCUMENT_TYPE": document_type.code if document_type else "",
        "COMPANY": company.company_code if company else "",
        "YEAR": str(year or timezone.now().year),
    }


def missing_values(rule, discipline, document_type, company):
    """Names of the document fields the rule needs for auto-numbering but that are empty."""
    tokens = set(TOKEN_RE.findall(rule.pattern)) | set(rule.sequence_scope or [])
    need = {"DISCIPLINE": ("discipline", discipline), "DOCUMENT_TYPE": ("document_type", document_type), "COMPANY": ("originator_company", company)}
    return [name for token, (name, value) in need.items() if token in tokens and value is None]


def scope_key(rule, values):
    tokens = list(rule.sequence_scope or [])
    if rule.reset_rule == "yearly" and "YEAR" not in tokens:
        tokens.append("YEAR")
    return "|".join(f"{t}={values.get(t, '')}" for t in sorted(tokens))


def render(rule, values, seq):
    out = rule.pattern
    for token, value in values.items():
        out = out.replace("{" + token + "}", value)
    return out.replace("{SEQUENCE}", str(seq).zfill(rule.sequence_padding))


def active_rule(project, entity_type="document"):
    return NumberingRule.objects.filter(project=project, entity_type=entity_type, is_active=True).first()


def preview(project, rule, values):
    """What the next number would look like, without consuming the sequence."""
    current = NumberingSequence.objects.filter(project=project, entity_type=rule.entity_type, scope_key=scope_key(rule, values)).first()
    return render(rule, values, (current.value if current else 0) + 1)


def _next_value(project, entity_type, key):
    """Atomically increment and return the counter. Must run inside a transaction (row lock held until commit).

    A single INSERT ... ON DUPLICATE KEY UPDATE takes the exclusive row lock immediately. The naive
    "select shared -> upgrade to exclusive" pattern deadlocks on InnoDB when many requests create the
    first number of a scope at the same time (found by the concurrency test).
    """
    table = NumberingSequence._meta.db_table
    f = NumberingSequence._meta
    conn = connection
    new_id = f.get_field("id").get_db_prep_value(uuid.uuid4(), conn)
    project_id = f.get_field("project").get_db_prep_value(project.pk, conn)
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {table} (id, project_id, entity_type, scope_key, value) VALUES (%s, %s, %s, %s, 1) "
            f"ON DUPLICATE KEY UPDATE value = value + 1",
            [new_id, project_id, entity_type, key],
        )
        cur.execute(f"SELECT value FROM {table} WHERE project_id = %s AND entity_type = %s AND scope_key = %s", [project_id, entity_type, key])
        return cur.fetchone()[0]


def allocate(project, rule, values, exists, max_skips=200):
    """Return the next free number. `exists(number)` lets us skip numbers already taken by manual/imported documents."""
    key = scope_key(rule, values)
    for _ in range(max_skips):
        number = render(rule, values, _next_value(project, rule.entity_type, key))
        if not exists(number):
            return number
    raise DomainError("Could not allocate a free document number.", code="NUMBERING_EXHAUSTED", status_code=409)
