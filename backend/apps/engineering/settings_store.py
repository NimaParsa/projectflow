"""Per-project engineering settings stored in project.settings["engineering"], merged over defaults."""
import copy

from apps.core.exceptions import DomainError

from .defaults import BLOCKED_EXTENSIONS, SETTINGS


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def get_settings(project):
    return _merge(SETTINGS, (project.settings or {}).get("engineering", {}))


def _bad(msg, key):
    return DomainError(msg, details={key: [msg]})


def validate_patch(patch):
    """Validate a partial settings document; unknown keys are rejected so typos never silently do nothing."""
    if not isinstance(patch, dict):
        raise DomainError("Settings must be a JSON object.")
    unknown = set(patch) - set(SETTINGS)
    if unknown:
        raise _bad(f"Unknown settings: {sorted(unknown)}", "settings")
    if "numbering_scope" in patch and patch["numbering_scope"] not in ("project", "package"):
        raise _bad("numbering_scope must be 'project' or 'package'.", "numbering_scope")
    for key in ("allow_manual_numbers", "require_attachment_on_submit"):
        if key in patch and not isinstance(patch[key], bool):
            raise _bad(f"{key} must be true or false.", key)
    if "initial_status_code" in patch and not (isinstance(patch["initial_status_code"], str) and patch["initial_status_code"]):
        raise _bad("initial_status_code must be a status code.", "initial_status_code")
    rr = patch.get("revision_rules")
    if rr is not None:
        if not isinstance(rr, dict) or set(rr) - set(SETTINGS["revision_rules"]):
            raise _bad("Invalid revision_rules.", "revision_rules")
        if "code_scheme" in rr and rr["code_scheme"] not in ("numeric", "alpha", "custom_list"):
            raise _bad("code_scheme must be numeric, alpha or custom_list.", "revision_rules")
        if "custom_list" in rr and (not isinstance(rr["custom_list"], list) or len(set(rr["custom_list"])) != len(rr["custom_list"])
                                    or not all(isinstance(x, str) and x for x in rr["custom_list"])):
            raise _bad("custom_list must be a list of unique non-empty codes.", "revision_rules")
        if "require_previous_closed" in rr and not isinstance(rr["require_previous_closed"], bool):
            raise _bad("require_previous_closed must be true or false.", "revision_rules")
    att = patch.get("attachments")
    if att is not None:
        if not isinstance(att, dict) or set(att) - set(SETTINGS["attachments"]):
            raise _bad("Invalid attachments settings.", "attachments")
        if "max_file_size_mb" in att and not (isinstance(att["max_file_size_mb"], int) and 1 <= att["max_file_size_mb"] <= 2048):
            raise _bad("max_file_size_mb must be an integer between 1 and 2048.", "attachments")
        if "allowed_extensions" in att:
            exts = att["allowed_extensions"]
            if not isinstance(exts, list) or not all(isinstance(e, str) and e.isalnum() for e in exts):
                raise _bad("allowed_extensions must be a list of extensions without dots.", "attachments")
            if {e.lower() for e in exts} & BLOCKED_EXTENSIONS:
                raise _bad(f"These extensions are never allowed: {sorted({e.lower() for e in exts} & BLOCKED_EXTENSIONS)}", "attachments")
    return patch


def merged_for_storage(project, patch):
    stored = copy.deepcopy((project.settings or {}).get("engineering", {}))
    return _merge(stored, patch)
