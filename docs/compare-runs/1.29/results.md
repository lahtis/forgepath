# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.29`
- **Ajettu**: 2026-12-01T01:49:01+02:00
- **Metadata**: date=2026-12-01T01:39:38+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     27 apply_check
      7 provider_escalation
      6 orchestrate
      3 orchestrate_fallback
      3 edit_anchor_repair

=== edit ===
      5 orchestrate
      5 edit_json_parse
      1 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 27 | 8 | 7 | 5 | 7 |
| edit | edit_check | 0 | 0 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     12 apply_context_mismatch
      8 empty_patch
      7 patch_check_failed
      6 required_checks_failed

=== edit ===
      5 edit_json_parse_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     22 app.py
      9 test_app.py
      5 src/new_module.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | check_fail(err=6,fix=1,2,3,1,2,3) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | check_fail(err=2,fix=1,2) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | check_fail(err=6,fix=1,1,2,3,4,5) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | check_fail(err=2,fix=1,2) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | check_fail(err=5,fix=1,2,3,4,5) | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | check_fail(err=6,fix=1,2,3,4,5,6) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | dry_run | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | true | apply_context_mismatch | false | 1 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | false | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | empty_patch | false | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 72 | 341421 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 5 | 40 | 118219 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 16 | 59341 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 17476 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 9 | 33769 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 13093 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 12 | 61743 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 18597 | openai/gpt-oss-120b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 9 | 36650 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 23607 | openai/gpt-oss-120b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 12 | 57711 | openai/gpt-oss-120b,qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 14 | 92207 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 45446 | openai/gpt-oss-120b,qwen2.5-coder:14b |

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
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 4 | 2 | 14 | 0 | 2 | 0 | 13 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 11 | 0 | 2 | 0 | 8 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 20 | 0 | 2 | 0 | 4 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 18 | 0 | 2 | 0 | 4 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 28 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 1 | 2 | 19 | 0 | 2 | 0 | 10 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| gemini | gemini-3.8-flash | failover (HTTP 503) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 8 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 4 |
| ollama-2 | gemma4:e4b | failover (LOCAL_CONNECTION_FAILED) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### diff · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 12 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | Onnistui | 8 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 11 |
| groq | openai/gpt-oss-120b | Onnistui | 7 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 8 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 9 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 7 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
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
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 70 | 53,8 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 24 | 60,4 % | 100 % |
| diff | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 47 | 63,9 % | 100 % |
| edit | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 20 | 48,7 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 73 | 79,1 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 25 | 54,3 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 50 | 65,0 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 29 | 60,7 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 71 | 71,7 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 100 | 76,3 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 51 | 79,4 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
