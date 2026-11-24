# Compare runs: diff vs edit

Tallennetut `agent-compare-tools`-vertailuajot (`compare-run.sh` + `analyze.sh`) `demo-compare`-repoon. Jokaisessa hakemistossa: `results.md`, `metadata.txt`, `logs/`, `diff/` (audit/trace), `edit/` (audit/trace).

## Yhteenveto

| Ajo | Diff pytest_ok (sem.) | Edit pytest_ok (sem.) | Fallback 2.4 | Huomiot |
|---|---:|---:|---|---|
| 1.10 | 4/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail; edit stabiili |
| 1.11 | 4/6 | 5/5 | ei laukaissut | 04 näytti diff-apply_check_fail semantic_checkissä, mutta syy oli `analyze.sh`: puuttuva `--recount --whitespace=nowarn` ja difflib `diff --git` -header-normalisointi; korjattu `agent-compare-tools`issa |
| 1.12 | 6/6 | 5/5 | 01 onnistui (empty_patch) | 04-anomalia korjattu; 03 ok tässä ajossa; edit stabiili |
| 1.13 | 5/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail (ei fallback-kelpoinen); edit stabiili 5/5 |
| 1.15 | 5/6 | 5/5 | 01,06 onnistui | 03 diff apply_context_mismatch (4 check-virhettä); fallback ei laukaissut, koska exhaustion tuli viimeisellä outer attemptilla. Korjattu koodissa: last-outer-attempt fallback sallittu guardraileilla, fallback_prevented_reason auditoidaan, terminal_status ei maskeeraudu reviewer_rejectediksi. Edit stabiili 5/5. |
| 1.16 | 5/6 | 5/5 | 01,06 onnistui | Sama 03-kuvio kuin 1.15: diff check_fail, fallback ei laukaissut; edit 5/5. |
| 1.17 | 6/6 | 5/5 | ei laukaissut | 03 diff pytest_ok (0 apply_check, reviewer APPROVED 1. yrityksellä). 01,02 toipuivat provider-escalationilla (groq→gemini); 06 toipui retryllä. Ei diff→edit-fallbackia. Lupaava, mutta yksittäinen ajo — toista. |

## Johtopäätökset

- **Edit-moodi** on ollut stabiili 5/5 pytest_ok kaikissa ajoissa 1.10–1.13 ja 1.15–1.17 tehtävissä 01-04,06 (05 on uusi tiedosto, edit ohitetaan).
- **Diff→edit fallback 2.4** on hyödyllinen ja rajattu: laukeaa localized existing-file diff-failureissa (`patch_check_failed/empty_patch/apply_context_mismatch`), ei `/dev/null`/uusi tiedosto/viimeinen outer attempt. Lauennut 01/06-tapauksissa ja onnistunut niissä.
- **Diff-varianssi 03** (rename name→who): 1.15/1.16 check_fail (`apply_context_mismatch`), fallback estyi viimeisellä outer attemptilla ja terminal_status maskautui. Korjaukset 141305a:ssa (guardrail-fallback + prevented-reason, terminal_status, vahvemmat retry-promptit). **1.17: 03 diff pytest_ok** (0 apply_check, reviewer APPROVED), diff 6/6 kokonaan; syytä ei voi vahvistaa yksittäisestä ajosta, toista comparea.
- **Provider-health** näkyy trace/quota-yhteenvedoissa ja orchestrator-varoituksissa; 429/cooldown/failoverit selittävät osan latenssi-/vaihteluista.

## F6-päätös

Ennen F6 security-roolia: 1.13 toisti edit-stabiiliuden, mutta diffissä jäi 03-varianssi. F6 kannattaa toteuttaa vasta 03-juurisyy-tutkimuksen ja/tai toisen puhtaan toiston jälkeen, raportointimuodossa (`enabled=false`, `strict_mode=false`, JSON-schema, audit), ei estävänä gateenä.
