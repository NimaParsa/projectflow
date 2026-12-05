"""Per-project workflow settings in project.settings["workflow"]."""
import copy

from apps.core.exceptions import DomainError

from .defaults import SETTINGS


def get_settings(project):
    return {**copy.deepcopy(SETTINGS), **(project.settings or {}).get("workflow", {})}


def results(project):
    return {r["code"]: r for r in get_settings(project)["review_results"]}


def validate_patch(patch):
    def bad(msg, key):
        return DomainError(msg, details={key: [msg]})
    if not isinstance(patch, dict):
        raise DomainError("Settings must be a JSON object.")
    unknown = set(patch) - set(SETTINGS)
    if unknown:
        raise bad(f"Unknown settings: {sorted(unknown)}", "settings")
    if "block_manual_workflow_status" in patch and not isinstance(patch["block_manual_workflow_status"], bool):
        raise bad("block_manual_workflow_status must be true or false.", "block_manual_workflow_status")
    rr = patch.get("review_results")
    if rr is not None:
        if not isinstance(rr, list) or not rr:
            raise bad("review_results must be a non-empty list.", "review_results")
        seen = set()
        for r in rr:
            if not isinstance(r, dict) or not isinstance(r.get("code"), str) or not r["code"].replace("_", "").isalnum() or len(r["code"]) > 32:
                raise bad("Each result needs a code (letters, digits, underscore; max 32).", "review_results")
            if r["code"] in seen or r["code"] == "done":
                raise bad(f"Duplicate or reserved result code: {r['code']}", "review_results")
            seen.add(r["code"])
            if not isinstance(r.get("name"), str) or not r["name"].strip():
                raise bad(f"Result {r['code']} needs a name.", "review_results")
            if not isinstance(r.get("severity"), int) or isinstance(r.get("severity"), bool) or not 0 <= r["severity"] <= 9:
                raise bad(f"Result {r['code']}: severity must be 0-9.", "review_results")
            if not isinstance(r.get("positive"), bool):
                raise bad(f"Result {r['code']}: positive must be true or false.", "review_results")
            r.setdefault("name_fa", "")
    return patch
