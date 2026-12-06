# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.37`
- **Ajettu**: 2026-12-07T00:23:36+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-07T00:15:54+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     19 apply_check
      7 orchestrate
      6 provider_escalation
      1 ruff_preprocess
      1 orchestrate_fallback

=== edit ===
      7 ruff_preprocess
      6 orchestrate
      4 edit_anchor_repair
      2 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 19 | 7 | 5 | 4 | 3 |
| edit | edit_check | 2 | 1 | 1 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     10 apply_context_mismatch
      9 empty_patch

=== edit ===
      2 edit_check_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     19 app.py
      3 test_app.py

=== edit ===
      2 app.py

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | simulated_ok(fallback=empty_patch,err=9,fix=1,2,1,1,2,3,4,5,6) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | dry_run | 2 | 1 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 1 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | true | empty_patch | true | 1 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 51 | 216150 | groq,ollama,ollama-2 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 30 | 89462.2 | groq,ollama,ollama-2 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 6 | 9008.4 | gemma4:e4b,openai/gpt-oss-120b | 4 | 8182.51 | gemma4:e4b,openai/gpt-oss-120b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 20 | 111312 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b | 10 | 57062.5 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 9 | 23485.4 | gemma4:e4b,openai/gpt-oss-120b | 4 | 3478.58 | openai/gpt-oss-120b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 6 | 41879.2 | gemma4:e4b,openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 4368.92 | openai/gpt-oss-120b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 4906.03 | gemma4:e4b,openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 4 | 18747.3 | gemma4:e4b,openai/gpt-oss-120b | 4 | 9485.63 | gemma4:e4b,openai/gpt-oss-120b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 3 | 6812.03 | gemma4:e4b,openai/gpt-oss-120b | 4 | 6884.05 | gemma4:e4b,openai/gpt-oss-120b |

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
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | pytest_ok | pytest_ok |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 3 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 3 | 0 | 29 | 0 | 1 | 0 | 11 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 2 | 7 | 0 | 0 | 0 | 2 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 11 | 0 | 0 | 0 | 1 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 3 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 7 | 0 | 0 | 0 | 3 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 3 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 15 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 8 |
| ollama-2 | gemma4:e4b | failover (HTTP 200) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 14 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| ollama-2 | gemma4:e4b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| ollama-2 | gemma4:e4b | Onnistui | 4 |
| ollama-2 | gemma4:e4b | failover (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 13 | 20.2 % | 31 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 15 | 20.5 % | 31 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 120 | 27.7 % | 100 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 61 | 39.8 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 27 | 5.4 % | 9 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 10 | 19.2 % | 42 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 45 | 18.9 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 8 | 5.2 % | 8 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 8 | 9.4 % | 18 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 21 | 3.0 % | 19 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 13 | 23.4 % | 35 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 12 | 21.7 % | 36 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 13 | 1.8 % | 4 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
