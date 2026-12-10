"""Validation of workflow definition JSON (v1) and evaluation of conditions.

{
  "initial_step": "<step id>",
  "steps": [
    {"id", "name", "type": "review" | "approval" | "action",
     "assignees": [{"user": username} | {"role": code[, "company": code | "project_company_role": r | "entity_company": f]} |
                   {"company": code} | {"project_company_role": owner|pmc|...} | {"entity_company": originator_company|responsible_company|vendor}],
     "mode": "any" | "all"            (parallel review: "all" waits for every task, the worst result by severity wins),
     "results": [codes]               (allowed decisions; default = all configured review results; action steps: ["done"]),
     "due_days", "reminder_days", "escalation_days", "escalate_to": {assignee spec}   (SLA timers),
     "skip_if": <condition>,          (step is skipped -> follows the transition for result "skipped" or the first "*")
     "transitions": [{"on": [codes] | "*", "to": step id | "@end", "when": <condition>, "outcome": code}]},
    {"id", "name", "type": "condition", "branches": [{"when": <condition>, "to": id | "@end"}], "default": id | "@end"}
  ],
  "status_on_result": {"<result code>": "<document status code>"}   (optional)
}
<condition> := {"field": f, "op": eq|ne|in|not_in|gt|gte|lt|lte|empty|not_empty, "value": v} | {"all": [..]} | {"any": [..]} | {"not": c}
"""
from apps.core.exceptions import DomainError

from .defaults import DONE

TASK_TYPES = {"review", "approval", "action"}
OPS = {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "empty", "not_empty"}
SPEC_KEYS = {"user", "role", "company", "project_company_role", "entity_company"}
ENTITY_COMPANIES = {"originator_company", "responsible_company", "vendor", "raised_by_company", "assigned_to_company"}
PROJECT_COMPANY_ROLES = {"owner", "pmc", "consultant", "epc_contractor", "subcontractor", "supplier", "vendor", "other"}
END = "@end"


def _num(v, minimum=0):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= minimum


def _check_condition(c, where, errs):
    if not isinstance(c, dict):
        errs.append(f"{where}: condition must be an object.")
        return
    if "all" in c or "any" in c:
        items = c.get("all", c.get("any"))
        if not isinstance(items, list) or not items:
            errs.append(f"{where}: 'all'/'any' needs a non-empty list.")
            return
        for i, x in enumerate(items):
            _check_condition(x, f"{where}[{i}]", errs)
        return
    if "not" in c:
        _check_condition(c["not"], f"{where}.not", errs)
        return
    if not isinstance(c.get("field"), str) or c.get("op") not in OPS:
        errs.append(f"{where}: condition needs 'field' and an 'op' from {sorted(OPS)}.")
    elif c["op"] in ("in", "not_in") and not isinstance(c.get("value"), list):
        errs.append(f"{where}: '{c['op']}' needs a list value.")


def _check_spec(spec, where, errs, roles, companies, users):
    if not isinstance(spec, dict) or not spec or set(spec) - SPEC_KEYS:
        errs.append(f"{where}: assignee must use keys from {sorted(SPEC_KEYS)}.")
        return
    if "user" in spec and len(spec) > 1:
        errs.append(f"{where}: 'user' cannot be combined with other keys.")
    if "user" in spec and users is not None and spec["user"] not in users:
        errs.append(f"{where}: user '{spec['user']}' is not an active member of this project.")
    if "role" in spec and roles is not None and spec["role"] not in roles:
        errs.append(f"{where}: role '{spec['role']}' does not exist.")
    if "company" in spec and companies is not None and str(spec["company"]).lower() not in companies:
        errs.append(f"{where}: company '{spec['company']}' is not a participant of this project.")
    if "project_company_role" in spec and spec["project_company_role"] not in PROJECT_COMPANY_ROLES:
        errs.append(f"{where}: project_company_role must be one of {sorted(PROJECT_COMPANY_ROLES)}.")
    if "entity_company" in spec and spec["entity_company"] not in ENTITY_COMPANIES:
        errs.append(f"{where}: entity_company must be one of {sorted(ENTITY_COMPANIES)}.")
    if sum(k in spec for k in ("company", "project_company_role", "entity_company")) > 1:
        errs.append(f"{where}: use only one of company / project_company_role / entity_company.")


def validate(definition, *, result_codes, status_codes=None, roles=None, companies=None, users=None):
    """Returns a list of error strings (empty = valid). Lookups (roles/companies/users/status codes) are optional sets."""
    errs = []
    if not isinstance(definition, dict):
        return ["Definition must be a JSON object."]
    steps = definition.get("steps")
    if not isinstance(steps, list) or not steps:
        return ["'steps' must be a non-empty list."]
    ids = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"] or s["id"].startswith("@") or len(s["id"]) > 64:
            errs.append(f"steps[{i}]: each step needs an 'id' (max 64 characters, not starting with @).")
            continue
        ids.append(s["id"])
    if len(ids) != len(set(ids)):
        errs.append("Step ids must be unique.")
    targets = set(ids) | {END}
    if definition.get("initial_step") not in ids:
        errs.append("'initial_step' must be the id of a step.")
    for s in steps:
        if not isinstance(s, dict) or "id" not in s:
            continue
        w = f"step '{s['id']}'"
        stype = s.get("type", "review")
        if stype == "condition":
            branches = s.get("branches")
            if not isinstance(branches, list) or not branches:
                errs.append(f"{w}: a condition step needs 'branches'.")
            else:
                for j, b in enumerate(branches):
                    if not isinstance(b, dict) or b.get("to") not in targets:
                        errs.append(f"{w}.branches[{j}]: 'to' must be a step id or @end.")
                    elif "when" not in b:
                        errs.append(f"{w}.branches[{j}]: 'when' is required.")
                    else:
                        _check_condition(b["when"], f"{w}.branches[{j}].when", errs)
            if s.get("default") not in targets:
                errs.append(f"{w}: 'default' must be a step id or @end.")
            continue
        if stype not in TASK_TYPES:
            errs.append(f"{w}: type must be one of {sorted(TASK_TYPES | {'condition'})}.")
            continue
        assignees = s.get("assignees")
        if not isinstance(assignees, list) or not assignees:
            errs.append(f"{w}: at least one assignee is required.")
        else:
            for j, a in enumerate(assignees):
                _check_spec(a, f"{w}.assignees[{j}]", errs, roles, companies, users)
        if s.get("mode", "any") not in ("any", "all"):
            errs.append(f"{w}: mode must be 'any' or 'all'.")
        allowed = {DONE} if stype == "action" else set(result_codes)
        res = s.get("results")
        if res is not None:
            if not isinstance(res, list) or not res or not set(res) <= allowed:
                errs.append(f"{w}: results must be a non-empty subset of {sorted(allowed)}.")
        for key in ("due_days", "reminder_days", "escalation_days"):
            if key in s and not _num(s[key]):
                errs.append(f"{w}: {key} must be a number >= 0.")
        if "escalate_to" in s:
            _check_spec(s["escalate_to"], f"{w}.escalate_to", errs, roles, companies, users)
        if "skip_if" in s:
            _check_condition(s["skip_if"], f"{w}.skip_if", errs)
        trs = s.get("transitions", [])
        if not isinstance(trs, list):
            errs.append(f"{w}: transitions must be a list.")
            continue
        for j, t in enumerate(trs):
            tw = f"{w}.transitions[{j}]"
            if not isinstance(t, dict) or t.get("to") not in targets:
                errs.append(f"{tw}: 'to' must be a step id or @end.")
                continue
            on = t.get("on", "*")
            if on != "*" and (not isinstance(on, list) or not set(on) <= (allowed | {"skipped"})):
                errs.append(f"{tw}: 'on' must be '*' or a list of result codes.")
            if "when" in t:
                _check_condition(t["when"], f"{tw}.when", errs)
            if "outcome" in t and t["outcome"] not in set(result_codes) | {DONE}:
                errs.append(f"{tw}: unknown outcome '{t['outcome']}'.")
    sor = definition.get("status_on_result", {})
    if not isinstance(sor, dict):
        errs.append("'status_on_result' must be an object.")
    else:
        for code, status in sor.items():
            if code not in set(result_codes) | {DONE}:
                errs.append(f"status_on_result: unknown result '{code}'.")
            if status_codes is not None and status not in status_codes:
                errs.append(f"status_on_result: status '{status}' does not exist in this project.")
    return errs


def ensure_valid(*args, **kwargs):
    errs = validate(*args, **kwargs)
    if errs:
        raise DomainError("The workflow definition is not valid.", details={"definition": errs}, code="INVALID_WORKFLOW")


# ------------------------------------------------------------------ conditions
def _cmp(a, b):
    try:
        return float(a), float(b)
    except (TypeError, ValueError):
        return str(a), str(b)


def evaluate(cond, ctx):
    if "all" in cond:
        return all(evaluate(c, ctx) for c in cond["all"])
    if "any" in cond:
        return any(evaluate(c, ctx) for c in cond["any"])
    if "not" in cond:
        return not evaluate(cond["not"], ctx)
    field, op, value = cond["field"], cond["op"], cond.get("value")
    actual = ctx
    for part in field.split("."):
        actual = actual.get(part) if isinstance(actual, dict) else None
    if op == "empty":
        return actual in (None, "", [], {})
    if op == "not_empty":
        return actual not in (None, "", [], {})
    if op == "eq":
        return str(actual) == str(value) if actual is not None else value is None
    if op == "ne":
        return not (str(actual) == str(value) if actual is not None else value is None)
    if op == "in":
        return str(actual) in [str(v) for v in value]
    if op == "not_in":
        return str(actual) not in [str(v) for v in value]
    if actual is None:
        return False
    a, b = _cmp(actual, value)
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
