# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.34`
- **Ajettu**: 2026-12-06T20:04:28+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-06T19:54:05+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     14 apply_check
      7 orchestrate
      3 provider_escalation

=== edit ===
      6 ruff_preprocess
      6 orchestrate
      6 edit_json_parse
      1 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 14 | 6 | 5 | 3 | 0 |
| edit | edit_check | 1 | 0 | 1 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     13 empty_patch
      7 error
      1 apply_context_mismatch

=== edit ===
      6 error
      6 edit_json_parse_failed
      1 coverage_missing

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
| 01-in-app-py-add-this-docstring-to-the-greet-function | check_fail(err=3,fix=1,2,3) | ran(see-log) |
| 02-in-app-py-import-optional-from-typing-and-use-opti | check_fail(err=3,fix=1,2,3) | ran(see-log) |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | check_fail(err=2,fix=1,2) | ran(see-log) |
| 04-in-app-py-update-the-shout-function-if-name-is-not | check_fail(err=2,fix=1,2) | check_fail(err=1,coverage_missing,fix=2) |
| 05-create-a-new-file-src-new-module-py-with-a-functio | ran(see-log) | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | check_fail(err=1,fix=1) | ran(see-log) |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | check_fail(err=3,fix=1,2,3) | ran(see-log) |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | error | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | error | 2 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | error | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | error | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | error | 3 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | error | 0 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 29 | 74004 | groq,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| edit | 6 | 57 | 467150 | groq | openai/gpt-oss-120b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 6 | 10635 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 11 | 72504 | openai/gpt-oss-120b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 5 | 8302 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 9 | 52297 | openai/gpt-oss-120b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 4 | 3068 | openai/gpt-oss-120b | 9 | 101226 | openai/gpt-oss-120b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 4 | 8098 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 10 | 69581 | openai/gpt-oss-120b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 2 | 1712 | openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 3 | 33002 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 9 | 97387 | openai/gpt-oss-120b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 5 | 9187 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 9 | 74155 | openai/gpt-oss-120b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | skip | skip |
| 02-in-app-py-import-optional-from-typing-and-use-opti | skip | skip |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | skip | skip |
| 04-in-app-py-update-the-shout-function-if-name-is-not | skip | skip |
| 05-create-a-new-file-src-new-module-py-with-a-functio | skip | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | skip | skip |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | skip | skip |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0 | 1 | 0 | 5 | 0 | 2 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 0 | 0 | 2 | 0 | 3 | 0 | 4 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 1 | 0 | 3 | 0 | 5 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 3 | 0 | 3 | 0 | 4 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 1 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 3 | 0 | 3 | 0 | 4 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 2 | 0 | 3 | 0 | 4 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| gemini | gemini-3.8-flash | failover (HTTP 503) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | failover (LOCAL_CONNECTION_FAILED) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 17 | 5,3 % | 7 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 79 | 13,4 % | 100 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 15 | 1,6 % | 4 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 59 | 14,5 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 10 | 1,6 % | 7 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 107 | 9,6 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 16 | 0,3 % | 5 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 76 | 19,5 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 10 | 1,4 % | 6 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 39 | 1,2 % | 12 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 102 | 21,7 % | 100 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 14 | 2,2 % | 3 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 78 | 20,7 % | 100 % |

## 11. Johtopäätökset

- Reviewer keskeytti kaikki seitsemän diff- ja kuusi edit-ajoa puuttuvan `code-review`-skillin takia. Testerin pytest läpäisi 13/13 ja Ruff 11/13. Erillistä semanttista hyväksyntätarkistusta ei ajettu yhdellekään ehdotukselle.
- Auditissa oli 13 tyhjää diff-ehdotusta, yksi diffin kontekstivirhe ja yksi editin kattavuusvirhe. Trace kirjasi 36 edit-JSONin skeemavirhettä. Diff→edit-fallback ei käynnistynyt.
- Geminin, Sambanovan ja `ollama-2`:n kahden tunnin jäähyt vähensivät käytettävissä olevia vaihtoehtoja. Reviewer-skill on tarkistettava ennen seuraavaa semanttista vertailua. [Tarkempi ajokohtainen analyysi](README.md)
