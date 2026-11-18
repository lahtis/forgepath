# Diff vs edit -kokeilu: `muse-glimmer:30b-q4_K_M` (2026-11-18)

Tämä dokumentti tiivistää kokeiluajon, jossa `coding-agent`in diff- ja edit-orkestrointipolkuja vertailtiin paikallisella **`muse-glimmer:30b-q4_K_M`** -mallilla (Ollama, OpenAI-yhteensopiva endpoint). Analyysi perustuu `compare-run.sh`/`analyze.sh` -tuotoksiin ja lokien sisällölliseen tarkistukseen (`out-compare/logs/*.out`, `audit-*.jsonl`, `trace-*.jsonl`, `results.md`).

## Koeympäristö

- **Kohderepo:** `demo-compare` (kopio demo-projektista), haara `agent/20261117-211135-lis-app-py-hyn-funktio-title-c`, commit `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`
- **Lähdetiedosto (`app.py`):** `greet(name)`, `farewell(name)`, `shout(name)`; testit `test_app.py`
- **Ajo:** `coding-agent --repo <repo> --orchestrate [--edit-mode] --dry-run --audit-log ...`, `CODING_AGENT_TRACE_FILE` per ajo; repo resetoitiin tehtävien välissä (`git checkout -- . && git clean -fd`)
- **Tehtävälista:** `task.txt` (6 englanninkielistä tehtävää), vertailu diff- ja edit-polulla
- **Malli:** `muse-glimmer:30b-q4_K_M` (ensisijainen node/pooli-konfiguraatiossa kokeiluhetkellä; metadata ei tallenna mallinimeä erikseen)
- **Ajankohta:** metadata `2026-11-18T20:24:41+02:00`, raportti `2026-11-18T20:57:12+02:00` (koko ajo ~32,5 min, 11 ajoa lokien mukaan)

### Tulkintahuomiot

- `apply_check` / `edit_check` kirjataan audit-lokiin vain epäonnistumisista. `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä, mutta **ei takaa sisällön oikeellisuutta**.
- `details.fix_attempt` kuvaa korjausyritystä (1–3). Raportin `check_fail(err=...)` perustuu audit-virhetapahtumiin: jos ajo toipuu myöhemmällä yrityksellä ja tuottaa simulaation, loki on ratkaiseva (ks. tehtävä 3/diff).

## Tehtäväsetti (EN)

1. Lisää `greet`-funktioon docstring: `"Return a greeting for the given name."`
2. Lisää `app.py`:n alkuun rivi: `from typing import Optional`
3. Nimeä `greet`-funktion parametri `name` → `who` ja päivitä funktion runko (rajattu `app.py`:hen)
4. Päivitä `shout`: jos `name` ei ole merkkijono, nosta `TypeError`; muuten palauta `name.upper()`
5. Luo `src/new_module.py`, jossa `ping()` palauttaa `"pong"` (uusi tiedosto; edit ohitettu heuristiikalla)
6. Refaktoroi: lisää `format_message(name: str, kind: str) -> str` ja käytä sitä `greet`/`farewell`-funktioissa (`Hello, {name}!` / `Goodbye, {name}!`)

## Yhteenveto tuloksista

| # | Tehtävä | Diff (loki) | Edit (loki) | Sisältö oikein? |
|---|---|---|---|---|
| 1 | Docstring `greet`iin | `simulated_ok` | `simulated_ok` (JSON-retry → ok) | **Kyllä / Kyllä** (edit käytti yksittäisiä lainausmerkkejä docstringissä; toiminnallisesti kelvollinen) |
| 2 | `Optional`-import alkuun | `simulated_ok` | `simulated_ok` (JSON-retry → ok) | **Kyllä / Kyllä** |
| 3 | `greet`: `name` → `who` | 1× `apply_check`-virhe (fix 1) → **toipui**, simulaatio ok (fix 2) | `simulated_ok` (JSON-retry → ok) | **Kyllä / Kyllä** (`app.py` päivitetty oikein; `test_app.py` ennallaan, positioargumenttikutsu säilyy toimivana) |
| 4 | `shout`: `TypeError` jos ei `str` | `simulated_ok` | `simulated_ok` (JSON-retry → ok) | **Kyllä / Kyllä** (nostaa `TypeError` ilman viestiä; täyttää pyydetyn ehdon) |
| 5 | Uusi `src/new_module.py` (`ping`) | `simulated_ok` | `no_run` (ohitettu) | **Kyllä / n/a** |
| 6 | Refaktorointi `format_message` + `greet`/`farewell` | `simulated_ok` | **`check_fail`** (`old_string_not_found`, fix 2–3) | **Kyllä / Ei** (ei lopullista edit-muutosta) |

**Kokonaiskuva:** 6/6 tehtävää sai vähintään yhden sisällöllisesti oikean simuloidun ratkaisun (diff 5 suoraan/toipuen, edit 4). Edit epäonnistui vain refaktoroinnissa (6); diff onnistui refaktoroinnissa ja kaikissa muissa paitsi vaati yhden retry-toipumisen tehtävässä 3.

## Havainnot lokeista

- **Diff-polku:** tuotti oikeat muutokset tehtävissä 1, 2, 4, 5 ja 6. Tehtävässä 3 ensimmäinen `git apply --check` epäonnistui (`app.py`), mutta korjausyritys 2 tuotti soveltuvan ja sisällöllisesti oikean diffin (`greet(who)` + `Hello, {who}!`). Auditissa näkyy vain epäonnistunut yritys; lopputulos oli onnistunut simulaatio.
- **Edit-polku:** tuotti oikeat simulaatiot tehtävissä 1–4. Jokaisessa näistä näkyi aluksi “not valid edit JSON” ja onnistuminen retryllä (fix 2), eli JSON-muodon noudattaminen vaati yhden korjauskierroksen mutta ei estänyt lopputulosta. Tehtävä 6 epäonnistui validoinnissa (`old_string_not_found`, yritykset/edit-määrät vaihtelivat retryissä) eikä tuottanut muutosta.
- **Pienet laatuhuomiot:** edit-tehtävän 1 docstring oli yksittäisillä lainausmerkeillä (kelvollinen Python-docstring, mutta eri tyyli kuin kolmoislainaus). Tehtävän 4 toteutukset nostivat `TypeError` ilman viestiä (tehtävänannon mukainen minimitoteutus).
- **Ei havaittu:** `invalid_json`-lopputulosta, `old_string_not_unique`-virheitä eikä semanttisesti rikkinäisiä mutta checkin läpäisseitä muutoksia (vrt. aiempi 14B-havainto tehtävässä 3).

## Vertailu aiempiin malliajoihin (sama EN-setti)

| Malli | Vahvuudet tässä otoksessa | Heikkoudet tässä otoksessa |
|---|---|---|
| **`muse-glimmer:30b-q4_K_M`** | Diff kattoi myös refaktoroinnin (6) ja toipui 3:ssa; edit 1–4 oikein; ei semanttisia regressioita. | Edit-refaktorointi (6) epäonnistui (`old_string_not_found`); edit vaati JSON-retryjä. |
| **`qwen2.5-coder:32b-instruct-q3_K_M`** | Edit 1–4 ja 6 oikein; diff toipui 3:ssa. | Diff-refaktorointi (6) epäonnistui. |
| **`qwen3-coder:30b`** | Diff-refaktorointi (6) ja edit 1,3,4,6 toiminnallisesti ok. | Edit-importti (2) `old_string_not_found`; diff 3 epäonnistui. |
| **`qwen2.5-coder:14b`** | Osa diff/edit-tehtävistä ok. | `invalid_json` toistui, diff 1/6 epäonnistui, diff 3 tuotti semanttisesti rikkinäisen muutoksen. |

**Tulkinta:** `muse-glimmer:30b-q4_K_M` suoriutui tässä ajossa kokonaisuutena hyvin ja oli erityisesti diff-polulla kilpailukykyinen (mukaan lukien refaktorointi 6, jossa 32B-q3:n diff epäonnistui aiemmin). Edit-puolella se hävisi 32B-q3:lle tehtävässä 6, mutta vältti aiemmissa ajoissa nähdyt `invalid_json`-lopputulokset ja sisällölliset virheet. Yksi ajo / yksi tehtäväsetti ei riitä yleiseen paremmuusjärjestykseen; tulos tukee sen pitämistä vahvana paikallisena vaihtoehtona vertailupoolissa.

## Johtopäätökset

1. **Moodivalinta:** uudet tiedostot ja refaktoroinnit pysyvät vahvasti diff-puolella; rajatut muokkaukset (1–4) onnistuivat hyvin molemmilla, mutta edit vaati usein yhden JSON-retryn.
2. **Jäljellä oleva kipupiste:** edit-refaktorointi (6) epäonnistui `old_string_not_found` -kohdistukseen — viittaa tarpeeseen vahvistaa uniikkia/riittävää kontekstia `old_string`-valinnassa ja refaktorointien pilkkomista.
3. **Diffin luotettavuus:** yksi toipunut `patch_check_failed` (3) on hyväksyttävä, mutta korostaa kontekstin/hunkkien merkitystä.
4. **Validointi:** simulaatio/check ei korvaa sisällön tarkistusta; tässä ajossa ei havaittu piilevää semanttista virhettä, mutta se on edelleen mahdollinen.
5. **Seurava askel datan pohjalta:** toista sama setti (ja/tai laajempi) vakauden arvioimiseksi, paranna edit-kohdistusohjeita/refaktoroinnin pilkkomista, ja harkitse sisällöllisen validoinnin (esim. testiajo simuloidulle muutokselle) lisäämistä dry-run-polkuun.

## Artefaktit

- Ajo- ja analyysiskriptit: `agent-compare-tools/compare-run.sh`, `agent-compare-tools/analyze.sh`
- Raakadata: `agent-compare-tools/out-compare/logs/*.out`, `out-compare/diff|edit/audit-*.jsonl`, `out-compare/diff|edit/trace-*.jsonl`, `out-compare/results.md`
- Aiempi vertailu: `docs/diff-edit-kokeilu-2026-11-18.md`
