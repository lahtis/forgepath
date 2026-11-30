# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.24`
- **Ajettu**: 2026-11-30T01:42:56+02:00
- **Metadata**: date=2026-11-30T01:34:12+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     12 apply_check
      6 orchestrate
      2 provider_escalation
      2 edit_anchor_repair
      1 orchestrate_fallback

=== edit ===
      6 edit_json_parse
      6 edit_check
      5 orchestrate
      5 edit_anchor_repair
      3 provider_escalation

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 12 | 5 | 4 | 2 | 1 |
| edit | edit_check | 6 | 0 | 2 | 2 | 2 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      7 apply_context_mismatch
      5 empty_patch
      1 error

=== edit ===
      6 edit_json_parse_failed
      6 coverage_missing
      2 providers_unavailable

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     12 app.py
      3 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | simulated_ok(recovered,err=2,fix=1,2) | providers_unavailable |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | check_fail(err=5,fix=1,1,2,3,4) | providers_unavailable |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,2,3) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | providers_unavailable | 1 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | providers_unavailable | 2 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 5 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | apply_context_mismatch | true | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 33 | 126172 | groq,ollama | openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 5 | 47 | 322315 | gemini,groq,ollama | gemini-3.8-flash,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 5 | 5061 | openai/gpt-oss-120b | 12 | 190054 | gemini-3.8-flash,openai/gpt-oss-120b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 5 | 3875 | openai/gpt-oss-120b | 17 | 33152 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 10 | 30698 | openai/gpt-oss-120b,qwen2.5-coder:14b | 6 | 28344 | qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 13501 | qwen2.5-coder:14b | 6 | 33000 | qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 10487 | qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 62550 | qwen2.5-coder:14b | 6 | 37765 | qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | pytest_ok | skip |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | skip | skip |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 0 | 0 | 6 | 2 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 1 | 0 | 5 | 0 | 20 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 2 | 4 | 15 | 0 | 1 | 0 | 10 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 3 | 0 | 1 | 0 | 8 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 3 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 19 | 0 | 1 | 0 | 13 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| groq | openai/gpt-oss-120b | Onnistui | 5 |

#### diff · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 9 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| ollama | qwen2.5-coder:14b | Onnistui | 7 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 5 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Onnistui | 1 |
| gemini | gemini-3.8-flash | failover (TIMEOUT) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | failover (LOCAL_CONNECTION_FAILED) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### edit · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 4 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 4 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 6 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 6 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 13 | 14,5 % | 32 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 196 | 31,4 % | 100 % |
| diff | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 10 | 10,4 % | 11 % |
| edit | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 39 | 70,0 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 44 | 68,2 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 34 | 81,2 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 19 | 66,0 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 38 | 84,6 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 16 | 60,5 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 68 | 90,3 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 44 | 85,4 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
