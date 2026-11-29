# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.21`
- **Ajettu**: 2026-11-29T21:50:27+02:00
- **Metadata**: date=2026-11-29T21:44:41+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;config=/home/lahtis/.config/forgepath/config.toml;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     16 apply_check
      6 orchestrate
      4 provider_escalation

=== edit ===
      6 edit_json_parse
      5 orchestrate
      3 edit_check
      1 provider_escalation
      1 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 16 | 5 | 5 | 3 | 3 |
| edit | edit_check | 3 | 1 | 2 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     13 empty_patch
      3 apply_context_mismatch
      1 error

=== edit ===
      6 edit_json_parse_failed
      3 edit_check_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     16 app.py

=== edit ===
      3 app.py

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | check_fail(err=6,fix=1,2,3,4,5,6) | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | dry_run | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 2 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 1 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 33 | 77380 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 5 | 53 | 237777 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 7 | 13149 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 11 | 59995 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 5 | 3018 | openai/gpt-oss-120b | 10 | 55563 | openai/gpt-oss-120b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 6 | 7667 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 9 | 25698 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 5 | 11725 | openai/gpt-oss-120b,qwen2.5-coder:14b | 8 | 33547 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 2053 | openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 7 | 39768 | openai/gpt-oss-120b,qwen2.5-coder:14b | 15 | 62974 | openai/gpt-oss-120b,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | pytest_ok | pytest_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | skip | pytest_ok |

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0 | 1 | 0 | 4 | 0 | 3 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 2 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 2 | 0 | 3 | 2 | 4 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 2 | 0 | 2 | 0 | 4 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 7 | 0 | 3 | 0 | 10 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| gemini | gemini-3.8-flash | failover (HTTP 503) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### diff · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| groq | openai/gpt-oss-120b | Onnistui | 5 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| groq | openai/gpt-oss-120b | Onnistui | 3 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### edit · 02-at-the-top-of-app-py-add-the-line-from-typing-impo

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 7 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 2 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 16 | 11,6 % | 50 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 63 | 14,0 % | 100 % |
| diff | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 6 | 26,8 % | 29 % |
| edit | 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 58 | 22,4 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 10 | 4,0 % | 4 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 28 | 78,3 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 15 | 61,2 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 36 | 82,4 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 5 | 4,0 % | 4 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 42 | 79,9 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 66 | 71,8 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
