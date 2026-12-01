# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.32`
- **Ajettu**: 2026-12-01T02:45:01+02:00
- **Metadata**: date=2026-12-01T02:33:47+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

> Huom: `apply_check`/`edit_check` kirjataan vain epäonnistumisista. `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei takaa sisällön oikeellisuutta). Editin `invalid_json` = malli ei tuottanut kelvollista edit-JSONia (voi näkyä ilman audit-tapahtumaa). `details.attempt` voi pysyä arvossa 1; varsinainen korjauskierros on `details.fix_attempt`.

## 1. Yleiskatsaus

| | Diff | Edit |
|---|---:|---:|
| Audit-tiedostoja | 7 | 6 |
| Loki-tiedostoja | 7 | 6 |
| Tehtäviä (yksilölliset slugit) | 7 | 7 |

### Audit-tapahtumatyypit
```
=== diff ===
      9 apply_check
      7 orchestrate
      3 orchestrate_fallback
      1 edit_anchor_repair

=== edit ===
      6 orchestrate
      6 edit_json_parse
      5 edit_check
      5 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 9 | 4 | 3 | 2 | 0 |
| edit | edit_check | 5 | 2 | 2 | 1 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      9 apply_context_mismatch
      1 required_checks_failed

=== edit ===
      6 edit_json_parse_failed
      5 coverage_missing
      2 required_checks_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
      9 app.py
      3 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | required_checks_failed | required_checks_failed |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,1,2) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | required_checks_failed |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,2,3) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | required_checks_failed | 2 | 3 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 2 | 1 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | required_checks_failed | 2 | 3 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 5 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | apply_context_mismatch | false | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 37 | 233916 | ollama | qwen2.5-coder:14b |
| edit | 6 | 48 | 315587 | ollama | qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 3 | 16134 | qwen2.5-coder:14b | 6 | 13310 | qwen2.5-coder:14b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 9 | 74715 | qwen2.5-coder:14b | 11 | 62738 | qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 9 | 45862 | qwen2.5-coder:14b | 9 | 52899 | qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 11475 | qwen2.5-coder:14b | 10 | 116826 | qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 11264 | qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 63010 | qwen2.5-coder:14b | 6 | 41607 | qwen2.5-coder:14b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 3 | 11456 | qwen2.5-coder:14b | 6 | 28207 | qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | skip | skip |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | skip |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | pytest_ok |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 9 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 9 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 8 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 24 | 55,5 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 21 | 57,4 % | 100 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 85 | 84,3 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 76 | 80,1 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 56 | 81,1 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 62 | 81,0 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 20 | 60,5 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 130 | 85,6 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 19 | 56,4 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 71 | 86,7 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 50 | 81,3 % | 100 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 19 | 55,4 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 36 | 74,4 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
