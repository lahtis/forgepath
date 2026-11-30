"""
Regression test for prompt templates.

Tausta: prompts.py v3:ssa USER_CODER_EDIT / RETRY_EDIT_INVALID sisalsivat
literaaleja { } -merkkeja ilman escapea {{ }}. Kun engine kutsui
template.format(...), Python tulkitsi ne kentiksi ja kaatui:
    KeyError: ' and end with '

Tama testi formatoi jokaisen formatointiin tarkoitetun templaten
dummy-arvoilla. Jos joku lisaa jatkossa literaalin { } ilman escapea,
testi kaatuu heti CI:ssa eika vasta 13 min ajon jalkeen.
"""

from __future__ import annotations

import string

import pytest

from forgepath.core import prompts

# --- Apurit ---

def _field_names(template: str) -> set[str]:
    """Palauttaa kaikki {kentta}-nimet templatesta, huomioi {{ }} escapet."""
    fields: set[str] = set()
    for _, field_name, _, _ in string.Formatter().parse(template):
        if field_name is not None:
            # "foo.bar" -> "foo", "foo[0]" -> "foo"
            fields.add(field_name.split(".")[0].split("[")[0])
    return fields

def _format_with_dummy(template: str, allowed: set[str]) -> str:
    """
    Formatoi templaten dummy-arvoilla.
    Varmistaa etta kaikki kentat ovat sallittuja, ja etta formatointi onnistuu.
    """
    fields = _field_names(template)
    unexpected = fields - allowed
    assert not unexpected, f"Odottamaton format-kentta {unexpected} templatessa: {template[:120]!r}"

    dummy = {name: f"<{name}>" for name in fields}
    # Tama on se kohta joka kaatui v3:ssa KeyErroriin
    return template.format(**dummy)

# --- USER-promptit ---

def test_user_planner_formats():
    result = _format_with_dummy(
        prompts.USER_PLANNER, {"repo_map", "prompt"}
    )
    assert "<repo_map>" in result
    assert "<prompt>" in result

def test_user_coder_formats():
    result = _format_with_dummy(
        prompts.USER_CODER,
        {"repo_map", "repo_evidence", "file_context", "plan_desc", "prompt"},
    )
    assert "<repo_map>" in result
    assert "<file_context>" in result

def test_user_tool_loop_formats():
    _format_with_dummy(
        prompts.USER_TOOL_LOOP,
        {"prompt", "repo_map", "repo_evidence", "tool_specs"},
    )

def test_user_reviewer_formats():
    _format_with_dummy(
        prompts.USER_REVIEWER,
        {"prompt", "plan_desc", "repo_evidence", "diff_text"},
    )

def test_user_coder_edit_formats():
    """
    Tama on se template joka kaatui v3:ssa:
    'Start with { and end with }' tulkittiin kentaksi.
    """
    result = _format_with_dummy(
        prompts.USER_CODER_EDIT,
        {"repo_map", "repo_evidence", "file_context", "plan_desc", "prompt"},
    )
    # Literaalit {{ }} pitaa tulla ulos yhtenä { }:na, ei jaada {{ }}:na
    assert "{{" not in result
    assert "}}" not in result
    # Ja formatoinnin jalkeen pitaisi loytya se ohje literaalina
    assert "Start with {" in result
    assert "end with }" in result

# --- RETRY-promptit ---

def test_retry_review_feedback_formats():
    _format_with_dummy(prompts.RETRY_REVIEW_FEEDBACK, {"feedback", "task", "diff_text", "context_snippet"})

def test_retry_apply_failed_formats():
    _format_with_dummy(
        prompts.RETRY_APPLY_FAILED, {"error", "context_snippet"}
    )

def test_retry_edit_invalid_formats():
    """
    Tama kaatui myos v3:ssa: JSON-esimerkissa oli formatoimattomia { }.
    Tassa templatessa ei ole lainkaan kenttia, joten pelkka .format()
    ilman argumentteja pitaa onnistua.
    """
    result = _format_with_dummy(prompts.RETRY_EDIT_INVALID, set())
    assert "{{" not in result
    # Esimerkin pitaa nayttaa mallille yhtenä JSON-objektina
    assert '{"edits"' in result

def test_retry_edit_failed_formats():
    _format_with_dummy(
        prompts.RETRY_EDIT_FAILED, {"path", "reason", "old_string", "context_snippet"}
    )

def test_retry_invalid_diff_formats():
    # Ei kenttia, pelkka formatointi pitaa onnistua
    _format_with_dummy(prompts.RETRY_INVALID_DIFF, set())

# --- SYSTEM-promptit: ei saa sisaltaa vahingossa format-kenttia ---

def test_system_prompts_have_no_unintended_format_fields():
    """
    SYSTEM-promptit kaytetaan sellaisenaan (ei .format()).
    Jos joku jatkossa formatoi niita vahingossa, literaali JSON-esimerkki
    kuten '{"edits": ...}' kaataisi sen. Tama testi varmistaa etta
    SYSTEM_CODER_EDIT:n esimerkki on joko escapettu tai etta siina ei ole
    formatoitavaksi tarkoitettuja kenttia, joita ei ole dokumentoitu.
    Kaytannossa: jos SYSTEM-templatea formatoidaan tyhjilla arvoilla,
    sen ei pida kaatua KeyErroriin tuntemattomasta kentasta, TAI
    sen on oltava eksplisiittisesti merkittyna ei-formatoitavaksi.
    Taalla tarkistetaan vain etta PROMPT_VERSION on kasvanut v3:een
    ja etta edit-promptit loytyvat __all__:sta.
    """
    assert prompts.PROMPT_VERSION >= 3
    assert "SYSTEM_CODER_EDIT" in prompts.__all__
    assert "RETRY_EDIT_INVALID" in prompts.__all__
    assert "RETRY_EDIT_FAILED" in prompts.__all__
    assert "SYSTEM_CODER_COVERAGE_PLAN" in prompts.__all__
    assert "USER_CODER_COVERAGE_PLAN" in prompts.__all__
    assert "RETRY_EDIT_COVERAGE_MISSING" in prompts.__all__

# --- Kokoelma: kaikki formatointiin tarkoitetut templatet kerralla ---

@pytest.mark.parametrize(
    "template,allowed",
    [
        (prompts.USER_PLANNER, {"repo_map", "prompt"}),
        (
            prompts.USER_CODER,
            {"repo_map", "repo_evidence", "file_context", "plan_desc", "prompt"},
        ),
        (
            prompts.USER_TOOL_LOOP,
            {"prompt", "repo_map", "repo_evidence", "tool_specs"},
        ),
        (
            prompts.USER_REVIEWER,
            {"prompt", "plan_desc", "repo_evidence", "diff_text"},
        ),
        (
            prompts.USER_CODER_EDIT,
            {"repo_map", "repo_evidence", "file_context", "plan_desc", "prompt"},
        ),
        (prompts.RETRY_REVIEW_FEEDBACK, {"feedback", "task", "diff_text", "context_snippet"}),
        (prompts.RETRY_TESTER_FEEDBACK, {"task", "evidence", "response_format"}),
        (prompts.RETRY_APPLY_FAILED, {"error", "context_snippet"}),
        (prompts.RETRY_EDIT_INVALID, set()),
        (prompts.RETRY_EDIT_FAILED, {"path", "reason", "old_string", "context_snippet"}),
        (prompts.USER_CODER_COVERAGE_PLAN, {"prompt", "plan_desc", "file_context"}),
        (prompts.RETRY_EDIT_COVERAGE_MISSING, {"missing"}),
        (prompts.RETRY_INVALID_DIFF, set()),
    ],
)
def test_all_format_templates(template, allowed):
    # Tama on se yksi testi joka olisi napannut v3-bugin heti
    _format_with_dummy(template, allowed)
