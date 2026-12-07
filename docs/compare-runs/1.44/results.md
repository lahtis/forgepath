# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.44`
- **Ajettu**: 2026-12-07T18:42:28+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T18:34:03+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     24 apply_check
      8 provider_escalation
      7 orchestrate
      4 orchestrate_fallback
      2 edit_check
      1 edit_anchor_repair

=== edit ===
      6 orchestrate
      2 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 24 | 6 | 6 | 3 | 9 |
| edit | edit_check | 0 | 0 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     12 empty_patch
     12 apply_context_mismatch
      2 reviewer_rejected
      2 coverage_missing

=== edit ===

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     18 app.py
      6 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | check_fail(err=6,fix=1,2,3,4,5,6) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | check_fail(err=6,fix=1,2,1,2,1,2) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=empty_patch,err=6,fix=1,2,3,4,5,6) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok(fallback=empty_patch,err=6,fix=1,2,3,4,5,6) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | dry_run | 1 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 2 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 1 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 5 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | empty_patch | false | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | empty_patch | false | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | empty_patch | true | 1 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | true | empty_patch | true | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 96 | 363435 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 33 | 87505 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 4 | 21071 | openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 3805 | openai/gpt-oss-120b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 25 | 142465 | openai/gpt-oss-120b,qwen2.5-coder:14b | 5 | 13442 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 22 | 73433 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 30171 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 11 | 55261 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 13224 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 2284 | openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 16 | 51275 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 19734 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 15 | 17646 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 7129 | openai/gpt-oss-120b,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | skip | ruff_fail(new=2) |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | skip | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | pytest_ok |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0 | 8 | 0 | 0 | 0 | 1 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 11 | 0 | 58 | 0 | 1 | 0 | 8 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 8 | 0 | 45 | 0 | 2 | 0 | 13 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 4 | 2 | 22 | 0 | 2 | 0 | 11 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 1 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 6 | 0 | 30 | 0 | 2 | 0 | 13 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 5 | 0 | 28 | 0 | 2 | 0 | 13 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 13 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 11 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 11 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 11 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 11 |
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 12 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 11 |
| groq | openai/gpt-oss-120b | Onnistui | 8 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 8 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 8 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 8 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 8 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 3 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 3 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 3 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 6 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 6 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 6 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 5 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 5 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 5 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 24 | 97,2 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 9 | 92,4 % | 100 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 146 | 96,5 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 17 | 94,6 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 78 | 92,3 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 34 | 95,8 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 59 | 98,1 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 17 | 70,8 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 6 | 16,3 % | 98 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 55 | 70,1 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 24 | 73,7 % | 100 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 24 | 45,5 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 11 | 54,0 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
