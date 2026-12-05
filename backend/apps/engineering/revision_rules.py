from apps.core.exceptions import DomainError


def _alpha_next(code):
    letters = list(code.upper())
    i = len(letters) - 1
    while i >= 0:
        if letters[i] != "Z":
            letters[i] = chr(ord(letters[i]) + 1)
            return "".join(letters)
        letters[i] = "A"
        i -= 1
    return "A" + "".join(letters)


def next_code(rules, last_code):
    scheme = rules["code_scheme"]
    first = rules.get("first_code") or ("0" if scheme == "numeric" else "A")
    lst = rules.get("custom_list") or []
    if last_code is None:
        if scheme == "custom_list":
            if not lst:
                raise DomainError("custom_list is empty.", code="REVISION_RULES_INVALID")
            return lst[0]
        return first
    if scheme == "numeric" and last_code.isdigit():
        return str(int(last_code) + 1)
    if scheme == "alpha" and last_code.isalpha():
        return _alpha_next(last_code)
    if scheme == "custom_list" and last_code in lst:
        i = lst.index(last_code)
        if i + 1 < len(lst):
            return lst[i + 1]
        raise DomainError("No further revision codes in the configured list.", code="REVISION_CODES_EXHAUSTED", status_code=409)
    raise DomainError(f"Cannot derive the next revision code after '{last_code}' with scheme '{scheme}'; provide revision_code explicitly.",
                      details={"revision_code": ["Provide a revision code."]}, code="REVISION_CODE_REQUIRED")
