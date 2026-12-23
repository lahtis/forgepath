"""Evaluate declarative error rules for the checker and Blueprint simulator."""

from __future__ import annotations

from typing import Any

from .error_profile import matches_field, validate_field_predicate

CONDITION_TYPES = {
    "status": (int,),
    "status_in": (list,),
    "fields": (list,),
    "body_code_in": (list,),
    "provider_code_in": (list,),
    "body_code": (str, list),  # Legacy Blueprint export.
    "text_contains": (str, list),
    "attempts_status_any": (list,),
}


def _validate_conditions(rule: dict[str, Any]) -> None:
    conditions = rule.get("when")
    if not isinstance(conditions, dict) or not conditions:
        raise ValueError(f"Rule {rule['id']} needs at least one match condition")
    for key, value in conditions.items():
        allowed_types = CONDITION_TYPES.get(key)
        if allowed_types is None:
            raise ValueError(f"Rule {rule['id']} has an unknown condition: {key}")
        if key == "fields":
            if not isinstance(value, list) or not value:
                raise ValueError(f"Rule {rule['id']} needs a non-empty list of field predicates")
            for predicate in value:
                validate_field_predicate(predicate)
            continue
        item_type = int if key in ("status_in", "attempts_status_any") else str
        if type(value) not in allowed_types or (
            isinstance(value, list) and (not value or any(type(item) is not item_type for item in value))
        ):
            raise ValueError(f"Rule {rule['id']} has an invalid condition: {key}")


def _matches(rule: dict[str, Any], case: dict[str, Any], *, check_text: bool = True) -> bool:
    if rule.get("provider") not in (None, case.get("provider")):
        return False
    when = rule["when"]
    status = case.get("status")
    body_code = case.get("body_code")
    if "status" in when and status != when["status"]:
        return False
    if "status_in" in when and status not in when["status_in"]:
        return False
    if "body_code_in" in when and body_code not in when["body_code_in"]:
        return False
    if "provider_code_in" in when and case.get("provider_code") not in when["provider_code_in"]:
        return False
    if "attempts_status_any" in when:
        statuses = case.get("attempts_statuses")
        if not isinstance(statuses, list) or not any(s in when["attempts_status_any"] for s in statuses if type(s) is int):
            return False
    if "body_code" in when:
        codes = when["body_code"]
        if isinstance(codes, str):
            codes = [codes]
        if (body_code or "").strip().lower() not in {code.lower() for code in codes}:
            return False
    if check_text and "text_contains" in when:
        fragments = when["text_contains"]
        if isinstance(fragments, str):
            fragments = [fragments]
        text = (case.get("text") or "").lower()
        if not any(fragment.lower() in text for fragment in fragments):
            return False
    return all(matches_field(predicate, case) for predicate in when.get("fields", ()))


def validate_error_rules(data: dict[str, Any]) -> None:
    """Validate the conditions and policies referenced by a rule document."""
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("Expected an error-rule document with schema_version = 1")
    rules = data.get("rule")
    policies = data.get("policy")
    fallback = data.get("fallback", {})
    if not isinstance(rules, list) or not isinstance(policies, dict) or not isinstance(fallback, dict):
        raise ValueError("Expected a rule array, a policy table, and an optional fallback table")
    codes = [fallback["code"]] if "code" in fallback else []
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("id"), str) or not isinstance(rule.get("code"), str):
            raise ValueError("Each rule needs a string id and code")
        if "provider" in rule and not isinstance(rule["provider"], str):
            raise ValueError(f"Rule {rule['id']} needs a string provider")
        _validate_conditions(rule)
        codes.append(rule["code"])
    for code in codes:
        if not isinstance(code, str) or not isinstance(policies.get(code), dict):
            raise ValueError(f"No policy for error code {code}")
        cooldown = policies[code].get("cooldown")
        if cooldown is not None and not isinstance(cooldown, str):
            raise ValueError(f"Expected a string cooldown for error code {code}")


def evaluate_error_rules(
    data: dict[str, Any], case: dict[str, Any], *, text_misses: list[str] | None = None,
) -> dict[str, str | None]:
    """Return the rule ID, error code and cooldown for the first match or fallback."""
    validate_error_rules(data)
    if not isinstance(case, dict) or any(
        case.get(key) is not None and type(case[key]) is not field_type
        for key, field_type in {
            "status": int, "body_code": str, "provider_code": str, "text": str, "provider": str,
        }.items()
    ):
        raise ValueError("Expected a simulation input with integer status and string body_code, text and provider")
    matched = None
    missed = []
    for rule in data["rule"]:
        if _matches(rule, case):
            matched = rule
            break
        when = rule["when"]
        if (
            text_misses is not None and len(missed) < 5
            and "text_contains" in when and ("status" in when or "status_in" in when)
            and _matches(rule, case, check_text=False)
        ):
            missed.append(rule["id"])
    if text_misses is not None and (matched is None or "text_contains" not in matched["when"]):
        text_misses.extend(missed)
    code = matched["code"] if matched is not None else data.get("fallback", {}).get("code")
    cooldown = data["policy"][code].get("cooldown") if code is not None else None
    return {"rule_id": matched["id"] if matched is not None else None, "code": code, "cooldown": cooldown}
