"""Per-project transmittal settings stored in project.settings["transmittals"], merged over defaults."""
import copy

from apps.core.exceptions import DomainError

from .defaults import SETTINGS


def get_settings(project):
    return {**copy.deepcopy(SETTINGS), **(project.settings or {}).get("transmittals", {})}


def _bad(msg, key):
    return DomainError(msg, details={key: [msg]})


def validate_patch(patch):
    if not isinstance(patch, dict):
        raise DomainError("Settings must be a JSON object.")
    unknown = set(patch) - set(SETTINGS)
    if unknown:
        raise _bad(f"Unknown settings: {sorted(unknown)}", "settings")
    if "require_submitted_revision" in patch and not isinstance(patch["require_submitted_revision"], bool):
        raise _bad("require_submitted_revision must be true or false.", "require_submitted_revision")
    d = patch.get("default_response_days")
    if d is not None and not (isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 365):
        raise _bad("default_response_days must be an integer between 0 and 365.", "default_response_days")
    for key, limit in (("pdf_title", 80), ("footer_website", 120)):
        if key in patch and not (isinstance(patch[key], str) and len(patch[key]) <= limit):
            raise _bad(f"{key} must be text of at most {limit} characters.", key)
    return patch
