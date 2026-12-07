#!/usr/bin/env python3
"""Tarkistaa virhesäännöt: ajaa testitapaukset ja etsii virheet datasta.

Käyttö:
    python3 -I check_errors.py errors.default.toml errors.cases.toml

Tämä on prototyyppi tulevalle komennolle `forgepath errors check` / `test`.
Vain standardikirjasto.
"""
import sys
import tomllib

KNOWN_WHEN = {"status", "status_in", "body_code_in", "text_contains"}


def load(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def matches(rule, case):
    if rule.get("provider") not in (None, case.get("provider")):
        return False
    when = rule["when"]
    if "status" in when and when["status"] != case.get("status"):
        return False
    if "status_in" in when and case.get("status") not in when["status_in"]:
        return False
    if "body_code_in" in when and case.get("body_code") not in when["body_code_in"]:
        return False
    if "text_contains" in when:
        text = (case.get("text") or "").lower()
        if when["text_contains"].lower() not in text:
            return False
    return True


def classify(data, case):
    for rule in data["rule"]:
        if matches(rule, case):
            return rule
    return None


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
        elif key == "body_code_in":
            if b_val is None or not set(b_val) <= set(a_val):
                return False
        elif key == "text_contains":
            if b_val is None or a_val.lower() not in b_val.lower():
                return False
    return True


def lint(data):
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
        unknown = set(when) - KNOWN_WHEN
        if unknown:
            problems.append(f"sääntö {rid}: tuntematon ehto {sorted(unknown)}")
        if rule.get("code") not in policies:
            problems.append(f"sääntö {rid}: koodilla {rule.get('code')} ei ole politiikkaa")
        for earlier in rules[:i]:
            if earlier.get("provider") not in (None, rule.get("provider")):
                continue
            if earlier.get("when") and implies(when, earlier["when"]):
                problems.append(
                    f"sääntö {rid}: peitetty aiemmalla säännöllä {earlier.get('id')}"
                )
                break
    fallback = data.get("fallback", {}).get("code")
    if fallback and fallback not in policies:
        problems.append(f"fallback-koodilla {fallback} ei ole politiikkaa")
    used = {r.get("code") for r in rules} | ({fallback} if fallback else set())
    for code in policies:
        if code not in used:
            problems.append(f"politiikka {code}: mikään sääntö ei tuota tätä koodia")
    return problems


def run_cases(data, cases):
    failures = []
    fallback = data.get("fallback", {}).get("code")
    for case in cases["case"]:
        rule = classify(data, case)
        code = rule["code"] if rule else fallback
        if code != case["expect_code"]:
            failures.append(
                f"{case['name']}: odotettiin {case['expect_code']}, sain {code}"
                f" (sääntö {rule.get('id') if rule else 'fallback'})"
            )
            continue
        expected = case.get("expect_cooldown")
        if expected is not None:
            actual = data["policy"].get(code, {}).get("cooldown")
            if actual != expected:
                failures.append(
                    f"{case['name']}: koodin {code} jäähy on {actual}, odotettiin {expected}"
                )
    return failures


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    data = load(argv[1])
    cases = load(argv[2])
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
    sys.exit(main(sys.argv))
