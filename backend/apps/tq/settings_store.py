"""Per-project TQ settings in project.settings["tq"]: default response time (days) per priority."""
import copy

from apps.core.exceptions import DomainError

SETTINGS = {"response_days": {"low": 14, "normal": 7, "high": 3, "critical": 1}}


def get_settings(project):
    stored = (project.settings or {}).get("tq", {})
    out = copy.deepcopy(SETTINGS)
    out["response_days"].update(stored.get("response_days", {}))
    return out


def validate_patch(patch):
    if not isinstance(patch, dict) or set(patch) - set(SETTINGS):
        raise DomainError("Invalid TQ settings.", details={"settings": [f"Allowed keys: {sorted(SETTINGS)}"]})
    rd = patch.get("response_days")
    if rd is not None:
        if not isinstance(rd, dict) or set(rd) - set(SETTINGS["response_days"]):
            raise DomainError("Invalid response_days.", details={"response_days": ["Keys: low, normal, high, critical."]})
        for k, v in rd.items():
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 365:
                raise DomainError("Invalid response_days.", details={"response_days": [f"{k}: an integer 0-365."]})
    return patch
