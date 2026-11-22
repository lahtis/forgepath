# Compare runs: diff vs edit

Tallennetut `agent-compare-tools`-vertailuajot (`compare-run.sh` + `analyze.sh`) `demo-compare`-repoon. Jokaisessa hakemistossa: `results.md`, `metadata.txt`, `logs/`, `diff/` (audit/trace), `edit/` (audit/trace).

## Yhteenveto

| Ajo | Diff pytest_ok (sem.) | Edit pytest_ok (sem.) | Fallback 2.4 | Huomiot |
|---|---:|---:|---|---|
| 1.10 | 4/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail; edit stabiili |
| 1.11 | 4/6 | 5/5 | ei laukaissut | 04 näytti diff-apply_check_fail semantic_checkissä, mutta syy oli `analyze.sh`: puuttuva `--recount --whitespace=nowarn` ja difflib `diff --git` -header-normalisointi; korjattu `agent-compare-tools`issa |
| 1.12 | 6/6 | 5/5 | 01 onnistui (empty_patch) | 04-anomalia korjattu; 03 ok tässä ajossa; edit stabiili |
| 1.13 | 5/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail (ei fallback-kelpoinen); edit stabiili 5/5 |

## Johtopäätökset

- **Edit-moodi** on ollut stabiili 5/5 pytest_ok kaikissa ajoissa 1.10–1.13 tehtävissä 01-04,06 (05 on uusi tiedosto, edit ohitetaan).
- **Diff→edit fallback 2.4** on hyödyllinen ja rajattu: laukeaa localized existing-file diff-failureissa (`patch_check_failed/empty_patch/apply_context_mismatch`), ei `/dev/null`/uusi tiedosto/viimeinen outer attempt. Lauennut 01/06-tapauksissa ja onnistunut niissä.
- **Diff-varianssi 03** (rename name→who) jää: reviewer_rejected/check_fail joissain ajoissa, ei fallback-kelpoinen. Vaatii erillisen loki/audit-tutkimuksen ennen promptti/reviewer-muutoksia.
- **Provider-health** näkyy trace/quota-yhteenvedoissa ja orchestrator-varoituksissa; 429/cooldown/failoverit selittävät osan latenssi-/vaihteluista.

## F6-päätös

Ennen F6 security-roolia: 1.13 toisti edit-stabiiliuden, mutta diffissä jäi 03-varianssi. F6 kannattaa toteuttaa vasta 03-juurisyy-tutkimuksen ja/tai toisen puhtaan toiston jälkeen, raportointimuodossa (`enabled=false`, `strict_mode=false`, JSON-schema, audit), ei estävänä gateenä.
