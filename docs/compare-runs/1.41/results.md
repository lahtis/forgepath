# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.41`
- **Ajettu**: 2026-12-07T04:53:19+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T04:45:02+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
      2 edit_anchor_repair
      1 ruff_preprocess
      1 provider_escalation
      1 orchestrate_fallback

=== edit ===
      6 orchestrate
      5 ruff_preprocess
      4 edit_anchor_repair
      1 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 9 | 4 | 3 | 2 | 0 |
| edit | edit_check | 1 | 1 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      6 apply_context_mismatch
      3 empty_patch

=== edit ===
      1 error
      1 edit_check_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
      6 app.py
      3 test_app.py

=== edit ===
      1 test_app.py

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | simulated_ok(fallback=required_checks_failed,err=3,fix=1,2,3) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok(recovered,err=3,fix=1,2,3) | check_fail(err=1,old_string_not_found,fix=1) |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | dry_run | 1 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | error | 0 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | required_checks_failed | true | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 40 | 324132 | groq,ollama,ollama-2,openrouter | gemma4:e4b,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 25 | 124185 | ollama-2,openrouter | gemma4:e4b,nvidia/nemotron-3-ultra-550b-a55b:free |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 6 | 12591 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 4 | 18697 | nvidia/nemotron-3-ultra-550b-a55b:free |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 14 | 208588 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 4 | 20951 | nvidia/nemotron-3-ultra-550b-a55b:free |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 4 | 20113 | nvidia/nemotron-3-ultra-550b-a55b:free | 5 | 30483 | nvidia/nemotron-3-ultra-550b-a55b:free |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 11370 | nvidia/nemotron-3-ultra-550b-a55b:free | 4 | 16694 | nvidia/nemotron-3-ultra-550b-a55b:free |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 10560 | nvidia/nemotron-3-ultra-550b-a55b:free | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 3 | 12311 | nvidia/nemotron-3-ultra-550b-a55b:free | 4 | 23898 | nvidia/nemotron-3-ultra-550b-a55b:free |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 7 | 48599 | gemma4:e4b,nvidia/nemotron-3-ultra-550b-a55b:free,qwen2.5-coder:14b | 4 | 13462 | gemma4:e4b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | pytest_ok | pytest_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | skip |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 2 | 3 | 0 | 0 | 0 | 2 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 1 | 2 | 21 | 0 | 0 | 0 | 8 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 4 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 4 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 3 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 3 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 1 | 2 | 11 | 0 | 0 | 0 | 8 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 12 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 12 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 9 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 3 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 3 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 17 | 1,0 % | 4 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 22 | 1,7 % | 8 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 213 | 4,4 % | 18 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 24 | 2,6 % | 9 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 23 | 1,9 % | 7 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 34 | 1,1 % | 5 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 18 | 1,2 % | 5 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 20 | 0,1 % | 1 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 13 | 0,0 % | 0 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 15 | 0,0 % | 0 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 28 | 0,0 % | 0 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 52 | 11,0 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 16 | 0,8 % | 4 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
