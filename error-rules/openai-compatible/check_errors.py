#!/usr/bin/env python3
"""Tarkistaa virhesäännöt: ajaa testitapaukset ja etsii virheet datasta.

Käyttö:
    python3 -I check_errors.py RULES.toml errors.cases.toml

Tarkistin käyttää samaa sääntötulkintaa kuin `forgepath errors simulate`.
"""
import json
import sys
import tomllib
from pathlib import Path


def load(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def implies(b, a):
    """Tosi, jos jokainen tapaus, joka täyttää ehdon b, täyttää myös ehdon a."""
    for key, a_val in a.items():
        b_val = b.get(key)
        if key == "status":
            if b_val != a_val:
                return False
        elif key == "status_in":
            statuses = b.get("status_in") or ([b["status"]] if "status" in b else None)
            if statuses is None or not set(statuses) <= set(a_val):
                return False
        elif key in ("body_code_in", "provider_code_in", "attempts_status_any"):
            if b_val is None or not set(b_val) <= set(a_val):
                return False
        elif key == "text_contains":
            a_fragments = [a_val] if isinstance(a_val, str) else a_val
            b_fragments = [b_val] if isinstance(b_val, str) else b_val
            if not b_fragments or not all(
                any(a.lower() in b.lower() for a in a_fragments) for b in b_fragments
            ):
                return False
        elif key == "fields":
            if not isinstance(b_val, list) or not (
                {json.dumps(predicate, sort_keys=True) for predicate in a_val}
                <= {json.dumps(predicate, sort_keys=True) for predicate in b_val}
            ):
                return False
        elif key == "body_code":
            a_codes = [a_val] if isinstance(a_val, str) else a_val
            b_codes = [b_val] if isinstance(b_val, str) else b_val
            if not b_codes or not {code.lower() for code in b_codes} <= {code.lower() for code in a_codes}:
                return False
    return True


def lint(data):
    from forgepath.core.error_rules import CONDITION_TYPES

    problems = []
    rules = data.get("rule", [])
    policies = data.get("policy", {})
    seen_ids = set()
    for i, rule in enumerate(rules):
        rid = rule.get("id", f"#{i}")
        if rid in seen_ids:
            problems.append(f"sääntö {rid}: id esiintyy kahdesti")
        seen_ids.add(rid)
        when = rule.get("when")
        if not when:
            problems.append(f"sääntö {rid}: tyhjä ehto osuisi kaikkeen")
            continue
        unknown = set(when) - CONDITION_TYPES.keys()
        if unknown:
            problems.append(f"sääntö {rid}: tuntematon ehto {sorted(unknown)}")
        if rule.get("code") not in policies:
            problems.append(f"sääntö {rid}: koodilla {rule.get('code')} ei ole politiikkaa")
        earlier_rules = [
            earlier for earlier in rules[:i]
            if earlier.get("provider") in (None, rule.get("provider")) and earlier.get("when")
        ]
        for earlier in earlier_rules:
            if implies(when, earlier["when"]):
                problems.append(
                    f"sääntö {rid}: peitetty aiemmalla säännöllä {earlier.get('id')}"
                )
                break
        else:
            for key in ("body_code_in", "provider_code_in", "status_in"):
                codes = when.get(key)
                if not isinstance(codes, list) or len(codes) < 2:
                    continue
                for code in codes:
                    subset = {**when, key: [code]}
                    shadow = next((earlier for earlier in earlier_rules if implies(subset, earlier["when"])), None)
                    if shadow is not None:
                        problems.append(f"sääntö {rid}: {key} {code!r} peittyy säännöllä {shadow['id']}")
    fallback = data.get("fallback", {}).get("code")
    if fallback and fallback not in policies:
        problems.append(f"fallback-koodilla {fallback} ei ole politiikkaa")
    used = {r.get("code") for r in rules} | ({fallback} if fallback else set())
    for code in policies:
        if code not in used:
            problems.append(f"politiikka {code}: mikään sääntö ei tuota tätä koodia")
    return problems


def run_cases(data, cases):
    from forgepath.core.error_rules import evaluate_error_rules

    failures = []
    for case in cases["case"]:
        try:
            result = evaluate_error_rules(data, case)
        except ValueError as exc:
            failures.append(f"{case['name']}: {exc}")
            break
        for expected_key, result_key in (
            ("expect_code", "code"),
            ("expect_rule", "rule_id"),
            ("expect_cooldown", "cooldown"),
        ):
            if expected_key in case and result[result_key] != case[expected_key]:
                failures.append(
                    f"{case['name']}: {result_key}: odotettiin {case[expected_key]}, "
                    f"sain {result[result_key]} (sääntö {result['rule_id'] or 'fallback'})"
                )
    return failures


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    from forgepath.core.provider_error_policy import load_resolved_error_template

    try:
        data = load_resolved_error_template(argv[1], Path.cwd(), entry={}).data
        cases = load(argv[2])
    except (OSError, ValueError, OverflowError) as exc:
        print(f"FAIL  {exc}")
        return 2
    problems = lint(data)
    failures = run_cases(data, cases)
    print(f"säännöt: {len(data.get('rule', []))}, politiikat: {len(data.get('policy', {}))},"
          f" tapaukset: {len(cases['case'])}")
    for line in problems:
        print("LINT  ", line)
    for line in failures:
        print("FAIL  ", line)
    if not problems and not failures:
        print("OK: kaikki tapaukset läpi, ei lint-löydöksiä")
        return 0
    return 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    sys.exit(main(sys.argv))
