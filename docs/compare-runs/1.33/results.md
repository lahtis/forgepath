# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.33`
- **Ajettu**: 2026-12-02T23:17:16+02:00
- **Suite**: extended
- **Metadata**: date=2026-12-02T22:34:55+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task-extended.txt;suite=extended;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=f11ea2f96187a1e753823e473f4dc8f228cd03fb;

> Huom: `apply_check`/`edit_check` kirjataan vain epäonnistumisista. `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei takaa sisällön oikeellisuutta). Editin `invalid_json` = malli ei tuottanut kelvollista edit-JSONia (voi näkyä ilman audit-tapahtumaa). `details.attempt` voi pysyä arvossa 1; varsinainen korjauskierros on `details.fix_attempt`.

## 1. Yleiskatsaus

| | Diff | Edit |
|---|---:|---:|
| Audit-tiedostoja | 8 | 8 |
| Loki-tiedostoja | 8 | 8 |
| Tehtäviä (yksilölliset slugit) | 8 | 8 |

### Audit-tapahtumatyypit
```
=== diff ===
     39 apply_check
     11 provider_escalation
      9 edit_anchor_repair
      8 orchestrate
      5 orchestrate_fallback
      1 edit_check

=== edit ===
     12 edit_anchor_repair
      8 orchestrate
      8 edit_json_parse
      2 edit_check

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 39 | 9 | 6 | 6 | 18 |
| edit | edit_check | 2 | 1 | 1 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
     23 apply_context_mismatch
     12 empty_patch
      3 patch_check_failed
      1 required_checks_failed
      1 invalid_diff
      1 coverage_missing

=== edit ===
      8 edit_json_parse_failed
      2 required_checks_failed
      2 coverage_missing

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
     37 app.py
     27 test_app.py
     15 pricing.py

=== edit ===

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | simulated_ok(fallback=apply_context_mismatch,err=9,fix=1,2,3,4,5,6,7,8,9) | simulated_ok |
| 02-extract-greeting-formatting-in-app-py-into-format | simulated_ok(fallback=empty_patch,err=9,fix=1,2,3,4,5,6,7,8,9) | simulated_ok |
| 03-add-total-cents-price-cents-quantity-percent-0-to | simulated_ok(fallback=apply_context_mismatch,err=8,fix=1,2,3,4,5,1,2,3) | simulated_ok |
| 04-in-app-py-implement-main-argv-none-using-argparse | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 05-in-pricing-py-reject-negative-quantity-or-negative | simulated_ok(recovered,err=1,fix=1) | simulated_ok |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | simulated_ok(recovered,err=1,fix=1) | required_checks_failed |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | simulated_ok(fallback=empty_patch,err=6,fix=1,2,3,4,5,6) | simulated_ok |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | required_checks_failed | required_checks_failed |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | dry_run | 2 | 0 |
| 02-extract-greeting-formatting-in-app-py-into-format | dry_run | 3 | 1 |
| 03-add-total-cents-price-cents-quantity-percent-0-to | dry_run | 2 | 0 |
| 04-in-app-py-implement-main-argv-none-using-argparse | dry_run | 3 | 1 |
| 05-in-pricing-py-reject-negative-quantity-or-negative | dry_run | 1 | 0 |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | required_checks_failed | 1 | 3 |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | dry_run | 1 | 1 |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | required_checks_failed | 3 | 3 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 02-extract-greeting-formatting-in-app-py-into-format | true | empty_patch | true | 1 | false | - | false | 0 |
| 03-add-total-cents-price-cents-quantity-percent-0-to | true | apply_context_mismatch | true | 1 | false | - | false | 0 |
| 04-in-app-py-implement-main-argv-none-using-argparse | false | - | false | 0 | false | - | false | 0 |
| 05-in-pricing-py-reject-negative-quantity-or-negative | false | - | false | 0 | false | - | false | 0 |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | false | - | false | 0 | false | - | false | 0 |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | true | empty_patch | true | 1 | false | - | false | 0 |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | true | empty_patch | false | 1 | false | - | false | 0 |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 8 | 91 | 1162512 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |
| edit | 8 | 144 | 1130075 | groq,ollama,openrouter | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | 17 | 116718 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b | 10 | 75484 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 02-extract-greeting-formatting-in-app-py-into-format | 15 | 225861 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b | 18 | 217644 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 03-add-total-cents-price-cents-quantity-percent-0-to | 18 | 301119 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b,qwen2.5-coder:14b | 22 | 180695 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 04-in-app-py-implement-main-argv-none-using-argparse | 7 | 142986 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 24 | 247254 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b |
| 05-in-pricing-py-reject-negative-quantity-or-negative | 4 | 14741 | nvidia/nemotron-3-ultra-550b-a55b:free,openai/gpt-oss-120b | 20 | 76303 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | 4 | 23560 | openai/gpt-oss-120b,qwen2.5-coder:14b | 21 | 82273 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | 12 | 124819 | openai/gpt-oss-120b,qwen2.5-coder:14b | 18 | 81965 | openai/gpt-oss-120b,qwen2.5-coder:14b |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | 14 | 212708 | openai/gpt-oss-120b,qwen2.5-coder:14b | 11 | 168457 | qwen2.5-coder:14b |

## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)

Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8.

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | pytest_ok | pytest_ok |
| 02-extract-greeting-formatting-in-app-py-into-format | pytest_ok | pytest_ok |
| 03-add-total-cents-price-cents-quantity-percent-0-to | pytest_ok | pytest_ok |
| 04-in-app-py-implement-main-argv-none-using-argparse | pytest_ok | pytest_ok |
| 05-in-pricing-py-reject-negative-quantity-or-negative | pytest_ok | pytest_ok |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | pytest_ok | skip |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | pytest_ok | pytest_ok |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | skip | skip |

## 8. Ruffin lähtöversion löydökset

- test_app.py:1 — I001 Import block is un-sorted or un-formatted

## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)

| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | 0 | 4 | 2 | 14 | 0 | 3 | 0 | 7 |
| 02-extract-greeting-formatting-in-app-py-into-format | 0 | 1 | 2 | 18 | 0 | 6 | 2 | 6 |
| 03-add-total-cents-price-cents-quantity-percent-0-to | 0 | 4 | 4 | 28 | 0 | 9 | 4 | 6 |
| 04-in-app-py-implement-main-argv-none-using-argparse | 0 | 1 | 2 | 3 | 0 | 9 | 4 | 9 |
| 05-in-pricing-py-reject-negative-quantity-or-negative | 0 | 0 | 0 | 3 | 0 | 8 | 8 | 7 |
| 06-in-pricing-py-repair-apply-discount-so-half-cent-d | 0 | 0 | 0 | 6 | 0 | 6 | 6 | 22 |
| 07-in-app-py-add-subtotal-label-price-cents-quantity | 0 | 2 | 4 | 24 | 0 | 6 | 6 | 13 |
| 08-in-app-py-add-main-argv-none-that-takes-a-name-and | 0 | 3 | 6 | 31 | 0 | 1 | 0 | 30 |

### Mallikohtaiset tapahtumat

#### diff · 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| gemini | gemini-3.8-flash | failover (HTTP 503) | 1 |
| groq | openai/gpt-oss-120b | Onnistui | 6 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 3 |
| ollama-2 | gemma4:e4b | failover (LOCAL_CONNECTION_FAILED) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |
| sambanova | MiniMax-M3.1-Flash | failover (HTTP 402) | 1 |

#### diff · 02-extract-greeting-formatting-in-app-py-into-format

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 10 |
| groq | openai/gpt-oss-120b | Onnistui | 5 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 4 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### diff · 03-add-total-cents-price-cents-quantity-percent-0-to

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 13 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 413) | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 4 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 5 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

#### diff · 04-in-app-py-implement-main-argv-none-using-argparse

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |

#### diff · 05-in-pricing-py-reject-negative-quantity-or-negative

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |

#### diff · 06-in-pricing-py-repair-apply-discount-so-half-cent-d

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 2 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| ollama | qwen2.5-coder:14b | Onnistui | 2 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### diff · 07-in-app-py-add-subtotal-label-price-cents-quantity

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 413) | 1 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 8 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 8 |

#### diff · 08-in-app-py-add-main-argv-none-that-takes-a-name-and

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 11 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 8 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 10 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

#### edit · 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 1 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 02-extract-greeting-formatting-in-app-py-into-format

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 4 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 1 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 2 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 2 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 2 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 03-add-total-cents-price-cents-quantity-percent-0-to

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 4 |
| groq | openai/gpt-oss-120b | Onnistui | 2 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 2 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 1 |

#### edit · 04-in-app-py-implement-main-argv-none-using-argparse

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 200) | 1 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 2 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | Onnistui | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 3 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 3 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 3 |

#### edit · 05-in-pricing-py-reject-negative-quantity-or-negative

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 3 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 3 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 1 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 2 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 200) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | failover (HTTP 429) | 1 |
| openrouter | nvidia/nemotron-3-ultra-550b-a55b:free | retry (HTTP 200) | 2 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 2 |

#### edit · 06-in-pricing-py-repair-apply-discount-so-half-cent-d

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 8 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 3 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 6 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 7 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 7 |

#### edit · 07-in-app-py-add-subtotal-label-price-cents-quantity

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 5 |
| groq | openai/gpt-oss-120b | Onnistui | 3 |
| groq | openai/gpt-oss-120b | failover (HTTP 429) | 3 |
| groq | openai/gpt-oss-120b | retry (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | Onnistui | 3 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 3 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 3 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 4 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 4 |

#### edit · 08-in-app-py-add-main-argv-none-that-takes-a-name-and

| Tarjoaja | Malli | Tapahtuma | Määrä |
|---|---|---|---:|
| gemini | gemini-3.8-flash | Ohitettu (cooldown) | 10 |
| ollama | qwen2.5-coder:14b | Onnistui | 9 |
| ollama | qwen2.5-coder:14b | failover (HTTP 200) | 1 |
| ollama | qwen2.5-coder:14b | retry (HTTP 200) | 1 |
| ollama-2 | gemma4:e4b | Ohitettu (cooldown) | 10 |
| sambanova | MiniMax-M3.1-Flash | Ohitettu (cooldown) | 10 |

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | 0 | 124 | 42,4 % | 100 % |
| edit | 01-fix-the-empty-or-whitespace-only-name-bug-in-app-p | 0 | 82 | 17,7 % | 100 % |
| diff | 02-extract-greeting-formatting-in-app-py-into-format | 0 | 233 | 41,5 % | 100 % |
| edit | 02-extract-greeting-formatting-in-app-py-into-format | 0 | 225 | 17,2 % | 100 % |
| diff | 03-add-total-cents-price-cents-quantity-percent-0-to | 0 | 308 | 27,2 % | 100 % |
| edit | 03-add-total-cents-price-cents-quantity-percent-0-to | 0 | 217 | 21,5 % | 100 % |
| diff | 04-in-app-py-implement-main-argv-none-using-argparse | 0 | 150 | 0,6 % | 8 % |
| edit | 04-in-app-py-implement-main-argv-none-using-argparse | 0 | 282 | 22,0 % | 100 % |
| diff | 05-in-pricing-py-reject-negative-quantity-or-negative | 0 | 21 | 0,7 % | 3 % |
| edit | 05-in-pricing-py-reject-negative-quantity-or-negative | 0 | 87 | 43,6 % | 100 % |
| diff | 06-in-pricing-py-repair-apply-discount-so-half-cent-d | 0 | 30 | 68,0 % | 100 % |
| edit | 06-in-pricing-py-repair-apply-discount-so-half-cent-d | 0 | 118 | 56,7 % | 100 % |
| diff | 07-in-app-py-add-subtotal-label-price-cents-quantity | 0 | 132 | 85,1 % | 100 % |
| edit | 07-in-app-py-add-subtotal-label-price-cents-quantity | 0 | 106 | 66,5 % | 100 % |
| diff | 08-in-app-py-add-main-argv-none-that-takes-a-name-and | 0 | 248 | 77,9 % | 100 % |
| edit | 08-in-app-py-add-main-argv-none-that-takes-a-name-and | 0 | 175 | 92,4 % | 100 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
