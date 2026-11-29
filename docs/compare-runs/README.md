# Compare runs: diff vs edit

Tässä hakemistossa ovat Forgepathin diff/edit-benchmarkin tallennetut ajoraportit. Lähdekoodipaketti sisältää kohderepon lähtötiedostot, tehtävälistan, käynnistysskriptin ja analyysin.

Aja uusi vertailu Forgepathin juuresta.

```bash
./benchmarks/run-compare.sh
```

Käynnistin varaa seuraavan `docs/compare-runs/1.x`-hakemiston ja luo sen sisään `results.md`-raportin. Paketoidun demon uusissa ajoissa tuloshakemisto sisältää myös `baseline.bundle`-tiedoston, lähtöversion metatiedot sekä lokit, audit-tapahtumat ja trace-tiedostot. [Benchmarkin käyttö ja tulosten tulkinta](../../benchmarks/demo-compare/README.md)

Käytä alla olevaa valitsinta, kun haluat nähdä benchmarkin testikohteen riippuvuusgraafin ajon aikana. Selain avautuu ajon alussa ja paikallinen katselupalvelin sulkeutuu ajon päättyessä.

```bash
bash benchmarks/run-compare.sh --view-graph
```

## Ajoraportit

- [1.10](1.10/README.md)
- [1.11](1.11/README.md)
- [1.12](1.12/README.md)
- [1.13](1.13/README.md)
- [1.14](1.14/README.md)
- [1.15](1.15/README.md)
- [1.16](1.16/README.md)
- [1.17](1.17/README.md)
- [1.19](1.19/README.md)
- [1.20](1.20/README.md)
- [ATL-v1: Forgepathin Python-graafi ja Atlas](atl-v1/README.md)
- [Atlas-vertailu, mallireititys ja GPU-mittaus](atlas-real-test.md)

## Yhteenveto

| Ajo | Diff pytest_ok (sem.) | Edit pytest_ok (sem.) | Fallback 2.4 | Huomiot |
|---|---:|---:|---|---|
| 1.10 | 4/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail; edit stabiili |
| 1.11 | 4/6 | 5/5 | ei laukaissut | 04 näytti diff-apply_check_fail semantic_checkissä, mutta syy oli `analyze.sh`: puuttuva `--recount --whitespace=nowarn` ja difflib `diff --git` -header-normalisointi; korjattu `agent-compare-tools`issa |
| 1.12 | 6/6 | 5/5 | 01 onnistui (empty_patch) | 04-anomalia korjattu; 03 ok tässä ajossa; edit stabiili |
| 1.13 | 5/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail (ei fallback-kelpoinen); edit stabiili 5/5 |
| 1.14 | 5/6 | 5/5 | | Diff-tehtävä 03 ohitettiin semanttisessa tarkistuksessa. |
| 1.15 | 5/6 | 5/5 | 01,06 onnistui | 03 diff apply_context_mismatch (4 check-virhettä); fallback ei laukaissut, koska exhaustion tuli viimeisellä outer attemptilla. Korjattu koodissa: last-outer-attempt fallback sallittu guardraileilla, fallback_prevented_reason auditoidaan, terminal_status ei maskeeraudu reviewer_rejectediksi. Edit stabiili 5/5. |
| 1.16 | 5/6 | 5/5 | 01,06 onnistui | Sama 03-kuvio kuin 1.15: diff check_fail, fallback ei laukaissut; edit 5/5. |
| [1.17](1.17/results.md) | 6/6 | 5/5 | ei laukaissut | 03 läpäisi testit ilman apply_check-virheitä ja reviewer hyväksyi muutoksen ensimmäisellä yrityksellä. 01 ja 02 toipuivat vaihtamalla tarjoajaa Groqista Geminiin. 06 toipui uudelleenyrityksellä. |
| [1.19](1.19/results.md) | 6/6 | 5/5 | ei laukaissut | 03 diff pytest_ok, mutta toipui 3 apply_check-virheen jälkeen (recovered, fix 1-3); edit 03 pytest_ok. Kaikki diff-tehtävät 6/6 ja edit 5/5 semanttisesti ok. |
| [1.20](1.20/results.md) | 6/6 | 4/5 | ei laukaissut | 03 diff pytest_ok puhtaasti (0 apply_check). Diff 6/6; edit 06 reviewer_rejected+check_fail (coverage_missing/old_string_not_found), muut edit 4/4 pytest_ok. |

## Johtopäätökset

- **Edit-moodi** oli stabiili 5/5 pytest_ok ajoissa 1.10–1.19 tehtävissä 01-04,06 (05 on uusi tiedosto, edit ohitetaan). 1.20:ssa edit 06 epäonnistui (`reviewer_rejected+check_fail`, coverage_missing/old_string_not_found), muut edit-tehtävät 4/4 pytest_ok — seuraa 06-varianssia erikseen.
- **Diff→edit-fallback 2.4** voi käynnistyä, kun diff-yritykset on käytetty loppuun virheeseen `patch_check_failed`, `empty_patch` tai `apply_context_mismatch`. Muutoksen pitää kohdistua 1–4 olemassa olevaan tiedostoon, diffin on oltava ilman `/dev/null`-polkua ja ketjussa pitää olla käytettävä coder-tarjoaja. Ehdot täyttävä fallback saa yhden edit-yrityksen myös viimeisen ulomman diff-yrityksen jälkeen. Aiemmissa ajoissa fallback onnistui tehtävissä 01 ja 06.
- **Diff 03** (rename name→who): 1.15/1.16 check_fail (`apply_context_mismatch`), fallback estyi viimeisellä outer attemptilla ja terminal_status maskautui. Korjaukset 141305a:ssa (guardrail-fallback + prevented-reason, terminal_status, vahvemmat retry-promptit). 1.17: pass (0 apply_check), 1.19: pass recovered (3 apply_check), 1.20: pass puhtaasti (0 apply_check). Kolme peräkkäistä semanttista läpäisyä — stabiilisuus parantunut; satunnaista apply_check-retryä voi yhä esiintyä.
- **Provider-health** näkyy trace/quota-yhteenvedoissa ja orchestrator-varoituksissa; 429/cooldown/failoverit selittävät osan latenssi-/vaihteluista.

## F6-päätös

Raportoiva F6 on käytettävissä valinnaisena [Security-roolina](../fi/konfiguraatio.md#security-rooli). Tässä hakemistossa olevat 1.10–1.17-ajot kuvaavat diff/edit-vertailuja. Security-roolin löydökset, väärät positiiviset ja lisäkustannus arvioidaan erillisissä vertailuajoissa.
