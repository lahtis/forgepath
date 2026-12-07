# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.40`
- **Ajettu**: 2026-12-07T04:24:07+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T04:13:02+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     25 apply_check
     10 provider_escalation
     10 edit_check
      7 orchestrate
      3 edit_anchor_repair
      2 orchestrate_fallback
      1 ruff_preprocess

=== edit ===
     12 edit_check
      6 ruff_preprocess
      6 orchestrate
      4 edit_anchor_repair
      3 provider_escalation

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 25 | 8 | 7 | 5 | 5 |
| edit | edit_check | 12 | 3 | 2 | 1 | 6 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     18 apply_context_mismatch
      7 empty_patch
      7 coverage_missing
      3 edit_check_failed
      1 providers_unavailable

=== edit ===
      9 coverage_missing
      3 edit_check_failed
      1 unknown
      1 providers_unavailable

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     25 app.py
      3 test_app.py

=== edit ===
      2 app.py
      1 test_app.py

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | providers_unavailable | providers_unavailable |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(fallback=apply_context_mismatch,err=7,fix=1,2,1,2,3,4,5) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | providers_unavailable | 3 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 1 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 4 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | apply_context_mismatch | false | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 63 | 424019 | groq,ollama,ollama-2,openrouter | gemma4:e4b,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 37 | 197534 | groq,ollama,ollama-2,openrouter | gemma4:e4b,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 7 | 130873 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 5 | 11151 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 23 | 140015 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b | 11 | 63422 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 15 | 67875 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b | 5 | 21026 | gemma4:e4b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 5 | 28032 | gemma4:e4b | 6 | 35309 | gemma4:e4b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 5946 | gemma4:e4b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 4 | 23856 | gemma4:e4b | 6 | 50815 | gemma4:e4b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 6 | 27422 | gemma4:e4b,qwen2.5-coder:14b | 4 | 15811 | gemma4:e4b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | skip | skip |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | pytest_ok |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0 | 1 | 0 | 1 | 0 | 4 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 1 | 0 | 51 | 0 | 0 | 0 | 22 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 2 | 40 | 0 | 0 | 0 | 15 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 18 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 9 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 18 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 18 | 0 | 0 | 0 | 12 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| gemini | gemini-3.8-flash | failover (TIMEOUT) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 18 |
| groq | openai/gpt-oss-120b | Onnistui | 8 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| ollama-2 | gemma4:e4b | Onnistui | 8 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 17 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 16 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 14 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Onnistui | 7 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 13 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 13 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama-2 | gemma4:e4b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (NETWORK_ERROR) | 1 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 7 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama-2 | gemma4:e4b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| ollama-2 | gemma4:e4b | Onnistui | 6 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| ollama-2 | gemma4:e4b | Onnistui | 6 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 134 | 1,5 % | 12 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 17 | 1,9 % | 8 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 143 | 39,8 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 67 | 20,3 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 72 | 45,9 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 24 | 0,4 % | 8 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 31 | 1,8 % | 7 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 38 | 1,8 % | 12 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 9 | 1,6 % | 5 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 26 | 9,3 % | 19 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 54 | 1,5 % | 7 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 30 | 14,6 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 19 | 1,4 % | 4 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
