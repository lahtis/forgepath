# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.46`
- **Ajettu**: 2026-12-07T19:43:35+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T19:37:01+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     11 apply_check
      7 orchestrate
      3 provider_escalation
      3 orchestrate_fallback
      2 edit_anchor_repair

=== edit ===
      6 orchestrate
      3 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 11 | 5 | 4 | 2 | 0 |
| edit | edit_check | 0 | 0 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      9 apply_context_mismatch
      2 empty_patch
      1 reviewer_rejected

=== edit ===
      1 reviewer_rejected

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     11 app.py
      3 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | check_fail(err=3,fix=1,2,3) | reviewer_rejected |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,1,2) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,2,3) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | reviewer_rejected | 2 | 3 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 2 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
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
| diff | 7 | 41 | 207484 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 28 | 133554 | ollama | qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 7 | 17803 | openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 12121 | qwen2.5-coder:14b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 9 | 63153 | qwen2.5-coder:14b | 8 | 62405 | qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 9 | 38873 | qwen2.5-coder:14b | 4 | 10523 | qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 9351 | qwen2.5-coder:14b | 4 | 16449 | qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 8855 | qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 59544 | qwen2.5-coder:14b | 4 | 16617 | qwen2.5-coder:14b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 3 | 9905 | qwen2.5-coder:14b | 4 | 15439 | qwen2.5-coder:14b |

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
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 2 | 2 | 8 | 0 | 0 | 0 | 16 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 0 | 0 | 48 | 0 | 0 | 0 | 32 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 48 | 0 | 0 | 0 | 16 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 16 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 10 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 40 | 0 | 0 | 0 | 16 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 16 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 10 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 7 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 7 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 7 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 7 |
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 10 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 7 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 7 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 7 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 7 |
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 6 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 6 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 6 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 8 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 4 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 4 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 4 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 4 |
| ollama | qwen2.5-coder:14b | Onnistui | 8 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 8 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | Ohitettu (cooldown) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 23 | 51,3 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 15 | 74,0 % | 100 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 67 | 89,9 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 68 | 87,5 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 44 | 81,6 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 14 | 67,4 % | 99 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 13 | 76,1 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 20 | 73,2 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 12 | 67,3 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 63 | 91,0 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 21 | 67,5 % | 99 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 14 | 70,6 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 19 | 72,8 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
