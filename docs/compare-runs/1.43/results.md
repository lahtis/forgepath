# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.43`
- **Ajettu**: 2026-12-07T18:40:29+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T18:31:40+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     23 apply_check
      7 provider_escalation
      7 orchestrate
      3 orchestrate_fallback
      1 edit_anchor_repair

=== edit ===
      6 orchestrate
      2 edit_anchor_repair
      1 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 23 | 7 | 7 | 4 | 5 |
| edit | edit_check | 1 | 1 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     17 empty_patch
      6 apply_context_mismatch

=== edit ===
      2 reviewer_rejected
      1 coverage_missing

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     23 app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | simulated_ok(fallback=empty_patch,err=6,fix=1,2,1,2,3,4) | reviewer_rejected+check_fail(err=1,coverage_missing,fix=1) |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(fallback=apply_context_mismatch,err=6,fix=1,2,3,4,1,2) | reviewer_rejected |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=empty_patch,err=6,fix=1,2,3,4,5,6) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | reviewer_rejected | 3 | 3 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | reviewer_rejected | 1 | 3 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | empty_patch | true | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | empty_patch | true | 1 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 80 | 261405 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 52 | 211852 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 8 | 7101 | openai/gpt-oss-120b | 9 | 18344 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 19 | 40102 | openai/gpt-oss-120b,qwen2.5-coder:14b | 14 | 45849 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 20 | 59809 | openai/gpt-oss-120b,qwen2.5-coder:14b | 12 | 83110 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 7 | 18511 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 33301 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 7 | 38848 | openai/gpt-oss-120b,qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 15 | 79979 | openai/gpt-oss-120b,qwen2.5-coder:14b | 5 | 16643 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 4 | 17055 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 14605 | openai/gpt-oss-120b,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | ruff_fail(new=1) | skip |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | skip |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | pytest_ok |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 3 | 2 | 1 | 0 | 5 | 0 | 8 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 7 | 0 | 36 | 0 | 5 | 0 | 30 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 8 | 0 | 41 | 0 | 4 | 0 | 23 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 1 | 0 | 6 | 0 | 2 | 0 | 13 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 2 | 0 | 15 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 5 | 0 | 28 | 0 | 1 | 0 | 6 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 1 | 0 | 8 | 0 | 2 | 0 | 13 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| gemini | gemini-3.8-flash | failover (HTTP 503) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 9 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 6 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 7 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 7 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 8 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 9 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 8 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 8 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 8 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 8 |
| ollama | qwen2.5-coder:14b | Onnistui | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 8 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 2 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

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

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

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

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | failover (HTTP 402) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 2 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | failover (HTTP 402) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | failover (HTTP 402) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 5 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 5 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 5 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 7 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 3 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 4 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 4 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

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

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| mistral-mistral-large-2512-97860125 | mistral-large-2512 | failover (HTTP 403) | 1 |
| mistral-mistral-medium-latest-4f9c67d3 | mistral-medium-latest | Ohitettu (cooldown) | 1 |
| mistral-mistral-small-2603-2391abd1 | mistral-small-2603 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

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
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 11 | 0,6 % | 4 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 23 | 44,1 % | 100 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 44 | 64,5 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 53 | 76,8 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 64 | 78,9 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 87 | 96,9 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 23 | 95,7 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 37 | 96,3 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 42 | 90,9 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 84 | 95,9 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 21 | 94,3 % | 100 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 21 | 97,0 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 18 | 76,6 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
