# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.51`
- **Ajettu**: 2026-12-11T03:06:39+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-11T03:02:33+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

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
     10 apply_check
      7 orchestrate
      3 provider_escalation
      1 orchestrate_fallback
      1 edit_anchor_repair

=== edit ===
      6 orchestrate
      2 edit_check
      2 edit_anchor_repair

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 10 | 3 | 2 | 2 | 3 |
| edit | edit_check | 2 | 1 | 1 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      7 empty_patch
      3 apply_context_mismatch

=== edit ===
      2 edit_check_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     10 app.py

=== edit ===
      2 app.py

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(fallback=empty_patch,err=6,fix=1,2,3,4,5,6) | simulated_ok |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | simulated_ok | simulated_ok |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | dry_run | 1 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | dry_run | 2 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | dry_run | 1 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | dry_run | 1 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | dry_run | 3 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | dry_run | 3 | 0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | true | empty_patch | true | 1 | false | - | false | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 33 | 97374 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 6 | 28 | 104842 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 6 | 14877 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 4 | 2731 | openai/gpt-oss-120b |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 4 | 8047 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 8 | 64566 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 4 | 7577 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 7003 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 10859 | openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 11066 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 2296 | openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 10 | 42922 | openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 8290 | openai/gpt-oss-120b |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 3 | 10796 | openai/gpt-oss-120b,qwen2.5-coder:14b | 4 | 11186 | openai/gpt-oss-120b,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-in-app-py-import-optional-from-typing-and-use-opti | ruff_fail(new=1) | ruff_fail(new=1) |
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
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 3 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 0 | 0 | 7 | 0 | 1 | 0 | 7 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 2 | 6 | 0 | 0 | 0 | 6 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 3 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 3 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 3 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 9 |

### Mallikohtaiset tapahtumat

#### diff · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 05-create-a-new-file-src-new-module-py-with-a-functio

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### diff · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 6 |
| ollama | qwen2.5-coder:14b | Onnistui | 5 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 7 |

#### diff · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 01-in-app-py-add-this-docstring-to-the-greet-function

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 02-in-app-py-import-optional-from-typing-and-use-opti

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 03-in-app-py-rename-the-parameter-name-to-who-in-the

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 04-in-app-py-update-the-shout-function-if-name-is-not

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 06-refactor-app-py-add-a-helper-function-format-messa

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| mistral-codestral-2508-7a4dc0cb | codestral-2508 | Ohitettu (cooldown) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 19 | 0,7 % | 7 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 6 | 2,7 % | 6 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 11 | 1,1 % | 5 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 68 | 15,2 % | 100 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 11 | 26,9 % | 100 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 10 | 40,9 % | 100 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 14 | 74,4 % | 100 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 14 | 83,7 % | 100 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 5 | 93,4 % | 100 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 46 | 85,1 % | 100 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 12 | 18,4 % | 29 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 14 | 68,5 % | 100 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 14 | 64,6 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
