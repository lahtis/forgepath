# Vertailuraportti: diff vs edit

- **Data**: `/home/lahtis/Asiakirjat/Oletusprojekti/coding-agent/docs/compare-runs/1.17`
- **Ajettu**: 2026-11-25T00:34:42+02:00
- **Metadata**: date=2026-11-25T00:17:50+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/agent-compare-tools/task.txt;config=/home/lahtis/.config/coding-agent/config.toml;coding_agent_version=unknown;git_commit=1914d2e624c89bcd4bc2c80500f5830d224b0e8b;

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
      8 apply_check
      6 orchestrate
      2 provider_escalation

=== edit ===
      5 orchestrate
      5 edit_json_parse

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 8 | 3 | 3 | 2 | 0 |
| edit | edit_check | 0 | 0 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
      5 empty_patch
      3 apply_context_mismatch

=== edit ===
      5 edit_json_parse_failed

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
      8 app.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | simulated_ok(recovered,err=3,fix=1,2,3) | simulated_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | simulated_ok | simulated_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | simulated_ok | simulated_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | simulated_ok | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | simulated_ok(recovered,err=2,fix=1,2) | simulated_ok |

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
| 01-in-app-py-add-this-docstring-to-the-greet-function | false | - | false | 0 | false | - | false | 0 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | false | - | false | 0 | false | - | false | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | false | - | false | 0 | false | - | false | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | false | - | false | 0 | false | - | false | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | false | - | false | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | false | - | false | 0 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | providerit | mallit |
|---|---:|---:|---:|---|---|
| diff | 6 | 28 | 75753 | gemini,groq,openrouter | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| edit | 5 | 45 | 424093 | groq,ollama,openrouter,sambanova | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff malli(t) | Edit kutsut | Edit ms | Edit malli(t) |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 7 | 13355 | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 11 | 89420 | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 6 | 9848 | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 10 | 108912 | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 3 | 13501 | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 8 | 69699 | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 3 | 17098 | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 8 | 92535 | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 3 | 2440 | gemini-3.8-flash,openai/gpt-oss-120b | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 6 | 19511 | gemini-3.8-flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 8 | 63527 | gemini-3.8-flash,MiniMax-M3.1-Flash,nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | pytest_ok | pytest_ok |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | pytest_ok | pytest_ok |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | pytest_ok | pytest_ok |
| 04-in-app-py-update-the-shout-function-if-name-is-not | pytest_ok | pytest_ok |
| 05-create-a-new-file-src-new-module-py-with-a-functio | pytest_ok | skip |
| 06-refactor-app-py-add-a-helper-function-format-messa | pytest_ok | pytest_ok |

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0 | 1 | 0 | 4 | 0 | 1 |
| 02-at-the-top-of-app-py-add-the-line-from-typing-impo | 0 | 0 | 0 | 0 | 0 | 3 | 2 | 1 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 1 | 2 | 1 | 0 | 2 | 0 | 0 |

## 10. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
