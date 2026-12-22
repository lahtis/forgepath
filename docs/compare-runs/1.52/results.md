# Vertailuraportti: diff vs edit

- **Data**: `docs/compare-runs/1.52`
- **Ajettu**: 2026-12-19T13:44:13+02:00
- **Suite**: smoke
- **Metadata**: date=2026-12-19T13:43:58+02:00;repo=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/demo-compare;tasks_file=/home/lahtis/Asiakirjat/Oletusprojekti/forgepath/benchmarks/agent-compare-tools/task.txt;suite=smoke;config=/home/lahtis/.config/forgepath/config.toml;ruff_policy=baseline-delta-v1;forgepath_version=unknown;git_commit=0eb5502d407dfb52cf0bd6bc5fb099d5d30baac5;

> Huom: `apply_check`/`edit_check` kirjataan vain epäonnistumisista. `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei takaa sisällön oikeellisuutta). Editin `invalid_json` = malli ei tuottanut kelvollista edit-JSONia (voi näkyä ilman audit-tapahtumaa). `details.attempt` voi pysyä arvossa 1; varsinainen korjauskierros on `details.fix_attempt`.

## 1. Yleiskatsaus

| | Diff | Edit |
|---|---:|---:|
| Audit-tiedostoja | 0 | 0 |
| Loki-tiedostoja | 7 | 6 |
| Tehtäviä (yksilölliset slugit) | 7 | 7 |

### Audit-tapahtumatyypit
```
=== diff ===
(ei audit-dataa)

=== edit ===
(ei audit-dataa)

```

## 2. Check-virheet ja fix_attempt-jakauma

| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |
|---|---|---:|---:|---:|---:|---:|
| diff | apply_check | 0 | 0 | 0 | 0 | 0 |
| edit | edit_check | 0 | 0 | 0 | 0 | 0 |

## 3. Virhesyiden jakauma (audit)
```
=== diff ===
(ei audit-dataa)

=== edit ===
(ei audit-dataa)

```

## 4. Kohteet (top 10, check-virheistä)
```
=== diff ===
(ei audit-dataa)

=== edit ===
(ei audit-dataa)

```

## 5. Tehtäväkohtainen vertailu

| Tehtävä | Diff | Edit |
|---|---|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | ran(see-log) | ran(see-log) |
| 02-in-app-py-import-optional-from-typing-and-use-opti | ran(see-log) | ran(see-log) |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | ran(see-log) | ran(see-log) |
| 04-in-app-py-update-the-shout-function-if-name-is-not | ran(see-log) | ran(see-log) |
| 05-create-a-new-file-src-new-module-py-with-a-functio | ran(see-log) | no_run |
| 06-refactor-app-py-add-a-helper-function-format-messa | ran(see-log) | ran(see-log) |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | ran(see-log) | ran(see-log) |

## 5b. Edit-metriikat (orchestrate-audit)

| Tehtävä | terminal_status | coverage | reviewer_fb |
|---|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | - | - | 0
0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | - | - | 0
0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | - | - | 0
0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | - | - | 0
0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | 0 |
| 06-refactor-app-py-add-a-helper-function-format-messa | - | - | 0
0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | - | - | 0
0 |

## 5c. Fallback-metriikat (2.4, orchestrate-audit)

| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |
|---|---:|---|---:|---:|---:|---|---:|---:|
| 01-in-app-py-add-this-docstring-to-the-greet-function | - | - | - | - | - | - | - | - |
| 02-in-app-py-import-optional-from-typing-and-use-opti | - | - | - | - | - | - | - | - |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | - | - | - | - | - | - | - | - |
| 04-in-app-py-update-the-shout-function-if-name-is-not | - | - | - | - | - | - | - | - |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | - | - | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | - | - | - | - | - | - | - | - |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | - | - | - | - | - | - | - | - |

## 6. Mallit, providerit ja aika (trace)

| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |
|---|---:|---:|---:|---|---|
| diff | 7 | 0 | 0 | - | - |
| edit | 6 | 0 | 0 | - | - |

### Tehtäväkohtainen aika ja malli

| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |
|---|---:|---:|---|---:|---:|---|
| 01-in-app-py-add-this-docstring-to-the-greet-function | - | - | - | - | - | - |
| 02-in-app-py-import-optional-from-typing-and-use-opti | - | - | - | - | - | - |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | - | - | - | - | - | - |
| 04-in-app-py-update-the-shout-function-if-name-is-not | - | - | - | - | - | - |
| 05-create-a-new-file-src-new-module-py-with-a-functio | - | - | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | - | - | - | - | - | - |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | - | - | - | - | - | - |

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
| 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 0 | 0 | 0 | - | - | - | - |
| 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### Mallikohtaiset tapahtumat

## 10. GPU-käyttöaste

Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana.
Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta.

| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |
|---|---|---:|---:|---:|---:|
| diff | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 5,0 % | 5 % |
| edit | 01-in-app-py-add-this-docstring-to-the-greet-function | 0 | 1 | 0,0 % | 0 % |
| diff | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 1 | 0,0 % | 0 % |
| edit | 02-in-app-py-import-optional-from-typing-and-use-opti | 0 | 1 | 0,0 % | 0 % |
| diff | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 0,0 % | 0 % |
| edit | 03-in-app-py-rename-the-parameter-name-to-who-in-the | 0 | 1 | 0,0 % | 0 % |
| diff | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 1 | 0,0 % | 0 % |
| edit | 04-in-app-py-update-the-shout-function-if-name-is-not | 0 | 1 | 0,0 % | 0 % |
| diff | 05-create-a-new-file-src-new-module-py-with-a-functio | 0 | 1 | 0,0 % | 0 % |
| diff | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 1 | 0,0 % | 0 % |
| edit | 06-refactor-app-py-add-a-helper-function-format-messa | 0 | 1 | 0,0 % | 0 % |
| diff | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 1 | 0,0 % | 0 % |
| edit | 07-fix-ruff-i001-in-test-app-py-by-sorting-the-import | 0 | 1 | 0,0 % | 0 % |

## 11. Johtopäätökset (täytä manuaalisesti)

- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?
- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista `logs/*.out`)?
- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?
- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (`fallback_reason`), onnistuiko (`fallback_succeeded`), ja paransiko se tulosta vs. pelkkä diff?
- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?
- [ ] Toistuivatko samat syyt: `patch_check_failed`, `invalid_json`, `old_string_not_found`, `old_string_not_unique`?
- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?
