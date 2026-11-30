# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.26`
- **Ajettu**: 2026-11-30T02:15:44+02:00
- **Metadata**: date=2026-11-30T02:07:06+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
      7 apply_check
      6 orchestrate
      2 provider_escalation
      2 orchestrate_fallback
      2 edit_anchor_repair

=== edit ===
      5 orchestrate
      5 edit_json_parse
      2 edit_check
      1 provider_escalation
      1 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 7 | 3 | 2 | 2 | 0 |
| edit | edit_check | 2 | 0 | 1 | 1 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      7 apply_context_mismatch

=== edit ===
      5 edit_json_parse_failed
      2 coverage_missing
      1 providers_unavailable

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
      7 app.py
      3 test_app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | simulated_ok | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,2,3) | providers_unavailable |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=apply_context_mismatch,err=3,fix=1,2,3) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | dry_run | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | providers_unavailable | 2 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 5 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | apply_context_mismatch | true | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 30 | 144665 | ollama | qwen2.5-coder:14b |
| edit | 5 | 40 | 294950 | ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 4 | 15542 | qwen2.5-coder:14b | 6 | 10964 | qwen2.5-coder:14b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 3 | 7622 | qwen2.5-coder:14b | 6 | 9165 | qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 10 | 41921 | qwen2.5-coder:14b | 6 | 27831 | qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 10124 | qwen2.5-coder:14b | 6 | 33586 | qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 9553 | qwen2.5-coder:14b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 59903 | qwen2.5-coder:14b | 16 | 213404 | nvidia/nemotron-3-ultra-550b-a55b:free,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | pytest_ok | pytest_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | skip |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 9 | 0 | 1 | 0 | 8 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 3 | 0 | 1 | 0 | 7 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 2 | 12 | 0 | 1 | 0 | 10 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 3 | 0 | 1 | 0 | 8 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 4 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 19 | 0 | 6 | 2 | 10 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 10 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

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
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |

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
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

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
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 22 | 65,1 % | 100 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 17 | 66,6 % | 100 % |
| diff | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 13 | 48,8 % | 100 % |
| edit | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 15 | 59,1 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 54 | 75,5 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 34 | 81,3 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 16 | 59,1 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 39 | 80,9 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 15 | 51,6 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 65 | 88,4 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 225 | 25,0 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
