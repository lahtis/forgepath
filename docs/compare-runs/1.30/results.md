# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.30`
- **Ajettu**: 2026-12-01T02:03:11+02:00
- **Metadata**: date=2026-12-01T01:53:59+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

> Huom: `apply_check`/`edit_check` kirjataan vain epäonnistumisista. `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei takaa sisällön oikeellisuutta). Editin `invalid_json` = malli ei tuottanut kelvollista edit-JSONia (voi näkyä ilman audit-tapahtumaa). `details.attempt` voi pysyä arvossa 1; varsinainen korjauskierros on `details.fix_attempt`.

## 1. Yleiskatsaus

| | Diff | Edit |
|---|---:|---:|
| Audit-tiedostoja | 6 | 5 |
| Loki-tiedostoja | 6 | 5 |
| Tehtäviä (yksilölliset slugit) | 6 | 6 |

### Audit-tapahtumatyypit
```
=== diff ===
      6 orchestrate
      6 apply_check
      2 orchestrate_fallback
      2 edit_anchor_repair

=== edit ===
      7 edit_anchor_repair
      5 orchestrate
      5 edit_json_parse
      3 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 6 | 3 | 2 | 1 | 0 |
| edit | edit_check | 3 | 1 | 1 | 1 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      6 required_checks_failed
      6 apply_context_mismatch

=== edit ===
      5 edit_json_parse_failed
      3 coverage_missing

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
      6 app.py
      3 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | ran(see-log) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | ran(see-log) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | check_fail(err=3,fix=1,1,2) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | ran(see-log) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | ran(see-log) | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | check_fail(err=3,fix=1,2,3) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | dry_run | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 2 | 1 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 5 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | false | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | apply_context_mismatch | false | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 44 | 307720 | ollama | qwen2.5-coder:14b |
| edit | 5 | 33 | 143317 | ollama | qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 7 | 50896 | qwen2.5-coder:14b | 6 | 13202 | qwen2.5-coder:14b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 7 | 48666 | qwen2.5-coder:14b | 6 | 11650 | qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 9 | 50140 | qwen2.5-coder:14b | 9 | 41635 | qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 7 | 36914 | qwen2.5-coder:14b | 6 | 35942 | qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 7 | 44377 | qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 76727 | qwen2.5-coder:14b | 6 | 40888 | qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | skip | pytest_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | skip | pytest_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | skip | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | skip | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | skip | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | skip | pytest_ok |

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### diff · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 9 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 7 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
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
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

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
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 64 | 73,0 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 19 | 61,8 % | 100 % |
| diff | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 62 | 76,3 % | 100 % |
| edit | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 18 | 61,8 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 61 | 80,2 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 47 | 86,0 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 50 | 75,3 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 41 | 83,3 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 59 | 75,0 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 82 | 90,7 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 47 | 85,2 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
