# Compare runs: diff vs edit

Tässä hakemistossa ovat Forgepathin diff/edit-benchmarkin tallennetut ajoraportit. Lähdekoodipaketti sisältää kohderepon lähtötiedostot, tehtävälistan, käynnistysskriptin ja analyysin.

Aja uusi vertailu Forgepathin juuresta.

```bash
./benchmarks/run-compare.sh
```

Käynnistin varaa seuraavan `docs/compare-runs/1.x`-hakemiston ja luo sen sisään `results.md`-raportin. Paketoidun demon uusissa ajoissa tuloshakemisto sisältää myös `baseline.bundle`-tiedoston, lähtöversion metatiedot sekä lokit, audit-tapahtumat ja trace-tiedostot. [Benchmarkin käyttö ja tulosten tulkinta](../../benchmarks/demo-compare/README.md)

Valitsin avaa benchmark-katselimen, joka seuraa tehtävää, diff- tai edit-tilaa ja ajon vaihetta. Kun muutosehdotus voidaan soveltaa testikopioon, katselin näyttää koodidiffin, korostaa muokatut tiedostot violetilla ja graafin lisäykset keltaisella. Vasemman reunan tehtävälistasta näkyy vuorossa oleva ajo. Piste kulkee aktiivisesta tehtävästä kohti tehtävänannossa mainittua Python-tiedostoa. Edellinen ehdotus jää näkyviin seuraavan ajon ajaksi. Tehtävähistoriasta voit palata aiempaan ehdotukseen ajon aikana. Paikallinen katselupalvelin sulkeutuu ajon päättyessä.

```bash
bash benchmarks/run-compare.sh --view-graph
```

## Watchdog (pitkät ajot)

`--monitor` vaatii interaktiivisen terminaalin, joten sitä ei voi käyttää `scripts/watchdog.py`-ajon alla (watchdog ohjaa tulosteen putkeen). Käytä watchdogia ilman `--monitor`-lippua; watchdog seuraa `--workdir`-hakemiston etenemistä ja katkaisee ajon, jos tuloksia ei synny.

```bash
cd /home/lahtis/Asiakirjat/Oletusprojekti/forgepath
python3 scripts/watchdog.py \
  --workdir docs/compare-runs \
  --stall 1800 \
  --log /tmp/opencode/forgepath-watchdog.log \
  -- bash "$PWD/benchmarks/run-compare.sh" --suite smoke
```

Huom: watchdog ajaa komennon `--workdir`-hakemistossa, joten anna `run-compare.sh` absoluuttisella polulla (tai `../../benchmarks/run-compare.sh`).

## Ajoraportit

- [1.10](1.10/README.md)
- [1.11](1.11/README.md)
- [1.12](1.12/README.md)
- [1.13](1.13/README.md)
- [1.14](1.14/README.md)
- [1.15](1.15/README.md)
- [1.16](1.16/README.md)
- [1.17](1.17/README.md)
- [1.19](1.19/README.md)
- [1.20](1.20/README.md)
- [1.21](1.21/results.md)
- [1.22](1.22/results.md)
- [1.23](1.23/results.md)
- [1.24](1.24/results.md)
- [1.25](1.25/results.md)
- [1.26](1.26/results.md)
- [1.27](1.27/results.md)
- [1.29](1.29/results.md)
- [1.30](1.30/results.md)
- [1.31](1.31/results.md)
- [1.32](1.32/results.md)
- [1.34](1.34/README.md)
- [1.35](1.35/README.md)
- [ATL-v1: Forgepathin Python-graafi ja Atlas](atl-v1/README.md)
- [Atlas-vertailu, mallireititys ja GPU-mittaus](atlas-real-test.md)

## Yhteenveto

| Ajo | Diff pytest_ok (sem.) | Edit pytest_ok (sem.) | Fallback 2.4 | Huomiot |
|---|---:|---:|---|---|
| 1.10 | 4/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail; edit stabiili |
| 1.11 | 4/6 | 5/5 | ei laukaissut | 04 näytti diff-apply_check_fail semantic_checkissä, mutta syy oli `analyze.sh`: puuttuva `--recount --whitespace=nowarn` ja difflib `diff --git` -header-normalisointi; korjattu `agent-compare-tools`issa |
| 1.12 | 6/6 | 5/5 | 01 onnistui (empty_patch) | 04-anomalia korjattu; 03 ok tässä ajossa; edit stabiili |
| 1.13 | 5/6 | 5/5 | 01,06 onnistui | 03 diff reviewer_rejected/check_fail (ei fallback-kelpoinen); edit stabiili 5/5 |
| 1.14 | 5/6 | 5/5 | | Diff-tehtävä 03 ohitettiin semanttisessa tarkistuksessa. |
| 1.15 | 5/6 | 5/5 | 01,06 onnistui | 03 diff apply_context_mismatch (4 check-virhettä); fallback ei laukaissut, koska exhaustion tuli viimeisellä outer attemptilla. Korjattu koodissa: last-outer-attempt fallback sallittu guardraileilla, fallback_prevented_reason auditoidaan, terminal_status ei maskeeraudu reviewer_rejectediksi. Edit stabiili 5/5. |
| 1.16 | 5/6 | 5/5 | 01,06 onnistui | Sama 03-kuvio kuin 1.15: diff check_fail, fallback ei laukaissut; edit 5/5. |
| [1.17](1.17/results.md) | 6/6 | 5/5 | ei laukaissut | 03 läpäisi testit ilman apply_check-virheitä ja reviewer hyväksyi muutoksen ensimmäisellä yrityksellä. 01 ja 02 toipuivat vaihtamalla tarjoajaa Groqista Geminiin. 06 toipui uudelleenyrityksellä. |
| [1.19](1.19/results.md) | 6/6 | 5/5 | ei laukaissut | 03 diff pytest_ok, mutta toipui 3 apply_check-virheen jälkeen (recovered, fix 1-3); edit 03 pytest_ok. Kaikki diff-tehtävät 6/6 ja edit 5/5 semanttisesti ok. |
| [1.20](1.20/results.md) | 6/6 | 4/5 | ei laukaissut | 03 diff pytest_ok puhtaasti (0 apply_check). Diff 6/6; edit 06 reviewer_rejected+check_fail (coverage_missing/old_string_not_found), muut edit 4/4 pytest_ok. |
| [1.21](1.21/results.md) | 5/6 | 5/5 | ei laukaissut | 03 diff pytest_ok recovered (3 apply_check). Diff 06 check_fail (6 apply_check, 2 provider_escalation, fallback ei laukaissut; päätyi provider-exhaustion/cooldown-tilanteeseen). Edit 5/5 pytest_ok, edit 06 palautui. |
| [1.22](1.22/results.md) | 5/6 | 5/5 | 03,04,06 onnistui | Diff fallback 2.4 käynnistyi 3 tehtävässä ja tuotti simulated_ok; diff 06 kuitenkin `pytest_fail(rc=1)` semanttitarkistuksessa (muutti myös `test_app.py`:n ja viittasi `format_message` ilman importia). Edit 5/5 pytest_ok. |
| [1.23](1.23/results.md) | 4/6 | 4/5 | 04,06 estetty (non_localized_paths) | Diff 04,06 päättyivät `providers_unavailable`; fallback 2.4 estyi `non_localized_paths` (fb_events=1, fallback_used=false). Diff 01-03,05 pytest_ok. Edit 04 simulated_ok mutta pytest_fail(rc=1); edit 01-03,06 pytest_ok. |
| [1.24](1.24/results.md) | 5/6 | 3/5 | 03 check_fail/error | Diff 06: fallback 2.4 laukesi ja onnistui (`apply_context_mismatch`, edit-anchor-repairit), pytest_ok - validoi ba67194-polkuparannuksen. Diff 04 pytest_ok ilman fallbackia. Diff 03 päätyi erroriin reviewer-rejectin jälkeen geneerisellä coder-poikkeuksella ennen fallback-arviointia (korjattu ec633a1, ajo tehty ennen korjausta). Edit 02,03 `providers_unavailable/skip`. |
| [1.25](1.25/results.md) | 6/6 | 4/5 | edit 03 providers_unavailable | Post-fix ba67194 mukana (`diff_path_headers` näkyy), mutta `coder_exception`-triggeriä ei havaittu; diff 03,06 fallbackit onnistuivat. Varianssiajo, ei ec633a1-validointi. |
| [1.26](1.26/results.md) | 6/6 | 4/5 | edit 03 providers_unavailable | **Post-fix-validointi (ba67194+ec633a1).** Diff 03 fallback laukesi `trigger=coder_exception` ja onnistui (pytest_ok); diff 06 fallback onnistui anchor-repaireilla. Edit 03 `providers_unavailable/skip`. |
| [1.27](1.27/results.md) | 6/6 | 5/5 | edit 05 no_run | Diff kaikki pytest_ok (01 recovered 3 apply_check). Edit 5/5 pytest_ok, 05 no_run; paljon edit_json_parse/retry/failover-kohinaa mutta lopputulos ok. |
| [1.29](1.29/results.md) | 0/6 | 5/5 | 0/3 läpäisi | Kaikki diff-ajot pysähtyivät pakollisiin tarkistuksiin. Lähtöversion `I001` näkyi Ruffin tuloksissa. |
| [1.30](1.30/results.md) | 0/6 | 5/5 | 0/2 läpäisi | Qwen2.5-Coder 14B Ollamalla. Diffin pakolliset tarkistukset estivät erillisen hyväksyntätestin kaikissa tehtävissä. |
| [1.31](1.31/results.md) | 6/7 | 3/6 | 2/3 läpäisi | Ruffin lähtötilavertailu käyttöön. Uusi `I001`-korjaustehtävä 07 läpäisi molemmissa tiloissa. Neljä tehtäväajoa päättyi kaikkien tarkistusten `not_run`-tilaan. |
| [1.32](1.32/results.md) | 6/7 | 4/6 | 2/3 läpäisi | Edit 03 läpäisi korjauskierroksen jälkeen. Edellisen ajon neljä `not_run`-tapausta pääsivät tarkistuksiin. Tehtävä 02 pysähtyi Ruffiin molemmissa tiloissa ja edit 04 Pyrightiin. |
| [1.34](1.34/README.md) | 0/7, kaikki ohitettu | 0/6, kaikki ohitettu | Ei käynnistynyt | Reviewerilta puuttui `code-review`-skill kaikissa 13 ajossa. Testerin pytest läpäisi 13/13 ja Ruff 11/13. |
| [1.35](1.35/README.md) | 7/7 | 6/6 | 02 läpäisi | Reviewer jatkoi peruspromptilla. Suorien edit-ajojen ensimmäisillä reitityskierroksilla tuli 48 skeemavirhettä. Ajo edelsi promptikorjausta `f102bf2`. |

Ajoista 1.31 alkaen tulos `pytest_ok` edellyttää myös Ruffin hyväksyntää. Samalla tehtävää 02 täsmennettiin ja lisättiin tehtävä 07. Ajojen 1.29–1.30 diff- ja edit-polut käyttivät eri pakollisia tarkistuksia.

## Johtopäätökset

- **Edit-moodi** oli stabiili 5/5 pytest_ok ajoissa 1.10–1.19 tehtävissä 01-04,06 (05 on uusi tiedosto, edit ohitetaan). 1.20:ssa edit 06 epäonnistui (`reviewer_rejected+check_fail`, coverage_missing/old_string_not_found), muut edit-tehtävät 4/4 pytest_ok. 1.21:ssa edit palautui 5/5 — 06-varianssi jatkuu seurannassa.
- **Diff→edit-fallback 2.4** voi käynnistyä, kun diff-yritykset on käytetty loppuun virheeseen `patch_check_failed`, `empty_patch` tai `apply_context_mismatch`. Muutoksen pitää kohdistua 1–4 olemassa olevaan tiedostoon, diffin on oltava ilman `/dev/null`-polkua ja ketjussa pitää olla käytettävä coder-tarjoaja. Ehdot täyttävä fallback saa yhden edit-yrityksen myös viimeisen ulomman diff-yrityksen jälkeen. Aiemmissa ajoissa fallback onnistui tehtävissä 01 ja 06.
- **Diff 03** (rename name→who): 1.15/1.16 check_fail (`apply_context_mismatch`), fallback estyi viimeisellä outer attemptilla ja terminal_status maskautui. Korjaukset 141305a:ssa (guardrail-fallback + prevented-reason, terminal_status, vahvemmat retry-promptit). 1.17: pass (0 apply_check), 1.19: pass recovered (3 apply_check), 1.20: pass puhtaasti (0 apply_check), 1.21: pass recovered (3 apply_check). Neljä peräkkäistä semanttista läpäisyä, mutta satunnaista apply_check-retryä esiintyy yhä.
- **Diff 06** (1.21–1.24): 1.21 check_fail provider-exhaustion ilman fallbackia. 1.22 fallback tuotti simulated_ok-diffin mutta pytest_fail (testimuutos/import). 1.23 fallback estyi `non_localized_paths` (`diff_paths=[]`). 1.24 fallback laukesi ja onnistui (`diff_paths`+`diff_path_headers` ok, anchor-repairit) - ba67194 validoitui; seuranta: testimuutosten esto/review.
- **Diff 03 / 1.24:** check_fail/error reviewer-rejectin jälkeen; geneerinen coder-poikkeus ohitti fallback-arvioinnin. Korjattu ec633a1:ssa (`trigger=coder_exception`); tarvitsee re-ajon.
- **Diff 04 / 1.23:** `providers_unavailable`, fallback estyi `non_localized_paths`; edit 04 simulated_ok mutta pytest_fail (`rc=1`) - seuraa edit-apply/tester-copy ja semanttista validointia.
- **Provider-health** näkyy trace/quota-yhteenvedoissa ja orchestrator-varoituksissa; 429/cooldown/failoverit selittävät osan latenssi-/vaihteluista.

## Mallien onnistuminen tehtävittäin (1.10–1.48)

Lähde: compare-runien `results.md` (osiot 6 ja 7), ajot 1.10, 1.11, 1.12, 1.13, 1.14, 1.15, 1.16, 1.17, 1.19, 1.20, 1.21, 1.22, 1.23, 1.24, 1.25, 1.26, 1.27, 1.28, 1.29, 1.30, 1.31, 1.32, 1.33, 1.34, 1.35, 1.37, 1.38, 1.39, 1.40, 1.41, 1.42, 1.43, 1.44, 1.45, 1.46, 1.47, 1.48. Luku `ok/n (f=fail,s=skip)` = tehtävät, joissa malli esiintyi osion 6 onnistuneiden mallien joukossa: `ok` = semanttinen `pytest_ok`, `f` = semanttinen `pytest_fail`, `s` = `skip/no_run/providers_unavailable`. Epäonnistumiset ovat mukana nimittäjässä ja eriteltyinä. Tämä ei laske mallikutsuja, jotka epäonnistuivat ennen kuin malli pääsi osion 6 onnistuneiden listalle; paikalliset trace-tiedostot voivat sisältää tarkemman kutsutason virhedatan. Tämä on korrelaatio, ei kontrolloitu A/B-vertailu. Päivitä: `python3 docs/compare-runs/update_model_success.py`.

### Pilvimallit

![Pilvimallit pytest_ok-onnistuminen tehtävittäin (1.10–1.48)](model-success-cloud-1.10-1.48.svg)

![Pilvimallit kokonaistulos (1.10–1.48)](model-success-cloud-pie-1.10-1.48.svg)

| Tehtävä | Diff: paras / heikoin | Edit: paras / heikoin |
|---|---|---|
| fix-the-empty-or-whitespace-only-name-bug-in-app-p | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-app-py-add-this-docstring-to-the-greet-function | paras: `gemini-3.8-flash` 8/8 (f=0,s=0) · heikoin: `nemotron-3-ultra-550b...` 10/11 (f=0,s=1) | paras: `nemotron-3-ultra-550b...` 13/13 (f=0,s=0) · heikoin: `gpt-oss-120b` 27/28 (f=0,s=1) |
| at-the-top-of-app-py-add-the-line-from-typing-impo | paras: `MiniMax-M3.1-Flash` 2/2 (f=0,s=0) · heikoin: `gemini-3.8-flash` 7/8 (f=1,s=0) | paras: `nemotron-3-ultra-550b...` 9/9 (f=0,s=0) · heikoin: `gpt-oss-120b` 15/16 (f=0,s=1) |
| extract-greeting-formatting-in-app-py-into-format | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-app-py-import-optional-from-typing-and-use-opti | paras: `nemotron-3-ultra-550b...` 2/3 (f=0,s=1) · heikoin: `gpt-oss-120b` 6/12 (f=3,s=3) | paras: `nemotron-3-ultra-550b...` 2/2 (f=0,s=0) · heikoin: `gpt-oss-120b` 4/9 (f=1,s=4) |
| add-total-cents-price-cents-quantity-percent-0-to | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-app-py-rename-the-parameter-name-to-who-in-the | paras: `nemotron-3-ultra-550b...` 9/14 (f=0,s=5) · heikoin: `MiniMax-M3.1-Flash` 0/4 (f=0,s=4) | paras: `nemotron-3-ultra-550b...` 10/10 (f=0,s=0) · heikoin: `gpt-oss-120b` 20/22 (f=0,s=2) |
| in-app-py-implement-main-argv-none-using-argparse | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-app-py-update-the-shout-function-if-name-is-not | paras: `MiniMax-M3.1-Flash` 5/5 (f=0,s=0) · heikoin: `gpt-oss-120b` 17/21 (f=1,s=3) | paras: `nemotron-3-ultra-550b...` 12/12 (f=0,s=0) · heikoin: `gpt-oss-120b` 19/21 (f=1,s=1) |
| create-a-new-file-src-new-module-py-with-a-functio | paras: `nemotron-3-ultra-550b...` 10/10 (f=0,s=0) · heikoin: `gpt-oss-120b` 18/20 (f=0,s=2) | - |
| in-pricing-py-reject-negative-quantity-or-negative | paras: `nemotron-3-ultra-550b...` 1/1 (f=0,s=0) · heikoin: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-pricing-py-repair-apply-discount-so-half-cent-d | paras: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `gpt-oss-120b` 0/1 (f=0,s=1) |
| refactor-app-py-add-a-helper-function-format-messa | paras: `gemini-3.8-flash` 8/8 (f=0,s=0) · heikoin: `gpt-oss-120b` 17/21 (f=1,s=3) | paras: `gemini-3.8-flash` 8/8 (f=0,s=0) · heikoin: `gpt-oss-120b` 18/20 (f=0,s=2) |
| fix-ruff-i001-in-test-app-py-by-sorting-the-import | paras: `gpt-oss-120b` 5/6 (f=0,s=1) · heikoin: `nemotron-3-ultra-550b...` 2/3 (f=0,s=1) | paras: `gpt-oss-120b` 5/6 (f=0,s=1) |
| in-app-py-add-subtotal-label-price-cents-quantity | paras: `gpt-oss-120b` 1/1 (f=0,s=0) | paras: `gpt-oss-120b` 1/1 (f=0,s=0) |
| in-app-py-add-main-argv-none-that-takes-a-name-and | paras: `gpt-oss-120b` 0/1 (f=0,s=1) | - |

### Paikalliset mallit

![Paikalliset mallit pytest_ok-onnistuminen tehtävittäin (1.10–1.48)](model-success-local-1.10-1.48.svg)

![Paikalliset mallit kokonaistulos (1.10–1.48)](model-success-local-pie-1.10-1.48.svg)

| Tehtävä | Diff: paras / heikoin | Edit: paras / heikoin |
|---|---|---|
| fix-the-empty-or-whitespace-only-name-bug-in-app-p | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) | - |
| in-app-py-add-this-docstring-to-the-greet-function | paras: `gemma4:e4b` 6/6 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 10/12 (f=0,s=2) | paras: `qwen2.5-coder:14b` 19/19 (f=0,s=0) · heikoin: `qwen2.5-coder:7b` 1/1 (f=0,s=0) |
| at-the-top-of-app-py-add-the-line-from-typing-impo | paras: `qwen2.5-coder:7b` 1/1 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 8/11 (f=1,s=2) | paras: `qwen2.5-coder:7b` 1/1 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 14/15 (f=0,s=1) |
| extract-greeting-formatting-in-app-py-into-format | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) | - |
| in-app-py-import-optional-from-typing-and-use-opti | paras: `gemma4:e4b` 5/6 (f=0,s=1) · heikoin: `qwen2.5-coder:14b` 4/13 (f=3,s=6) | paras: `gemma4:e4b` 3/4 (f=0,s=1) · heikoin: `qwen2.5-coder:14b` 1/10 (f=1,s=8) |
| add-total-cents-price-cents-quantity-percent-0-to | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) | - |
| in-app-py-rename-the-parameter-name-to-who-in-the | paras: `gemma4:e4b` 7/7 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 16/24 (f=0,s=8) | paras: `gemma4:e4b` 4/4 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 16/21 (f=0,s=5) |
| in-app-py-implement-main-argv-none-using-argparse | - | - |
| in-app-py-update-the-shout-function-if-name-is-not | paras: `qwen2.5-coder:7b` 1/1 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 22/26 (f=1,s=3) | paras: `qwen2.5-coder:7b` 1/1 (f=0,s=0) · heikoin: `gemma4:e4b` 3/4 (f=1,s=0) |
| create-a-new-file-src-new-module-py-with-a-functio | paras: `gemma4:e4b` 4/4 (f=0,s=0) · heikoin: `qwen2.5-coder:14b` 17/19 (f=0,s=2) | - |
| in-pricing-py-reject-negative-quantity-or-negative | - | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) |
| in-pricing-py-repair-apply-discount-so-half-cent-d | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) | paras: `qwen2.5-coder:14b` 0/1 (f=0,s=1) |
| refactor-app-py-add-a-helper-function-format-messa | paras: `gemma4:e4b` 6/7 (f=0,s=1) · heikoin: `qwen2.5-coder:7b` 0/1 (f=1,s=0) | paras: `qwen2.5-coder:14b` 24/24 (f=0,s=0) · heikoin: `qwen2.5-coder:7b` 1/1 (f=0,s=0) |
| fix-ruff-i001-in-test-app-py-by-sorting-the-import | paras: `qwen2.5-coder:14b` 13/13 (f=0,s=0) · heikoin: `gemma4:e4b` 6/6 (f=0,s=0) | paras: `qwen2.5-coder:14b` 8/8 (f=0,s=0) · heikoin: `gemma4:e4b` 4/6 (f=0,s=2) |
| in-app-py-add-subtotal-label-price-cents-quantity | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) | paras: `qwen2.5-coder:14b` 1/1 (f=0,s=0) |
| in-app-py-add-main-argv-none-that-takes-a-name-and | paras: `qwen2.5-coder:14b` 0/1 (f=0,s=1) | paras: `qwen2.5-coder:14b` 0/1 (f=0,s=1) |

## F6-päätös

Raportoiva F6 on käytettävissä valinnaisena [Security-roolina](../fi/konfiguraatio.md#security-rooli). Tässä hakemistossa olevat 1.10–1.17-ajot kuvaavat diff/edit-vertailuja. Security-roolin löydökset, väärät positiiviset ja lisäkustannus arvioidaan erillisissä vertailuajoissa.
