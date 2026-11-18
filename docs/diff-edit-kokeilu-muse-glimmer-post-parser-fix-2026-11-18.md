# Diff vs edit -vertailu (muse-glimmer, parserikorjauksen jälkeen)

- **Ajo aloitettu:** 2026-11-18T23:07:28+02:00
- **Raportti:** 2026-11-18T23:50:29+02:00 (`agent-compare-tools/out-compare/results.md`)
- **Kesto:** ~43 min (loki-aikaleimat 23:08:58–23:50:02)
- **Kohderepo:** `../demo-compare` (disposable-kopio)
- **Tehtävät:** `agent-compare-tools/task.txt` (6 tehtävää, EN)
- **Malli/node:** ensisijaisesti `muse-glimmer:30b-q4_K_M` (`local-ollama-muse`); edit-06:ssa timeout/failoverin jälkeen yrityksiä myös `qwen2.5-coder:32b-instruct-q3_K_M` (`local-ollama-32bq3`)
- **Metadata git_commit:** `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`
- **Vertailun konteksti:** ajettu vankan JSON-eristyksen (`core/json_utils.py`, fence-strippaus + tasapainoinen top-level `{...}`-objekti + skeemavalidointi) integroinnin jälkeen (commit `276f723` `coding-agent`-repossa). Tavoite: laskea edit-moodin 1. yrityksen muotoretryt 5/5 → 0–1/5.
- **Data:** `/home/lahtis/Asiakirjat/Oletusprojekti/agent-compare-tools/out-compare/` (`logs/*.out`, `diff/audit-03-*.jsonl`, `diff/trace-*.jsonl`, `edit/trace-*.jsonl`, ei edit-audit-tiedostoja)

## Yhteenveto

| | Diff | Edit |
|---|---|---|
| Audit-tapahtumat | 1× `apply_check` (03) | 0 |
| `simulated_ok` / onnistunut lopputulos | 6/6 (03 toipui retryllä) | 4/5 yritettyä |
| Lopullinen epäonnistuminen | 0 | 1 (06, `invalid_json`) |
| Ei ajettu | 0 | 1 (05, `no_run`, uusi tiedosto) |

**Raportointihuomio:** `results.md` merkitsee diff-03:n `check_fail(err=1,fix=1)`, koska `apply_check` kirjataan vain epäonnistumisesta. Loki ja trace osoittavat, että tehtävä **toipui** korjausyrityksellä ja tuotti oikean simuloidun diffin (katso alla).

Audit-huomiot:
- `apply_check` / `edit_check` kirjataan vain epäonnistumisista.
- `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei yksin takaa sisällön oikeellisuutta).
- Editin ensimmäisen vastauksen JSON-parse/muotovirhe ei näy `edit_check`-auditissa; se näkyy lokeissa.

## Tehtäväkohtaiset tulokset ja sisällöllinen tarkistus

| Tehtävä | Diff | Edit | Sisällöllinen arvio |
|---|---|---|---|
| 01 `app.py`: lisää docstring `greet`-funktioon: `"Return a greeting for the given name."` | `simulated_ok` | `simulated_ok` (1. vastaus ei kelvollista edit-JSONia → retry 2/3) | **Molemmat ok.** Docstring lisätty oikein. |
| 02 `app.py`: lisää alkuun `from typing import Optional` | `simulated_ok` | `simulated_ok` (1. vastaus ei kelvollista edit-JSONia → retry 2/3) | **Molemmat ok.** Import lisätty tiedoston alkuun. |
| 03 `app.py`: nimeä `greet`-parametri `name` → `who` ja päivitä runko | 1× `apply_check` epäonnistui, **toipui** retry 2/3 → lopputulos ok | `simulated_ok` (1. vastaus ei kelvollista edit-JSONia → retry 2/3) | **Molemmat lopulta ok.** `def greet(who: str)` ja `f"Hello, {who}!"`. |
| 04 `app.py`: `shout` nostaa `TypeError` jos `name` ei ole merkkijono, muuten `name.upper()` | `simulated_ok` | `simulated_ok` (1. vastaus ei kelvollista edit-JSONia → retry 2/3) | **Molemmat ok.** `if not isinstance(name, str): raise TypeError` + `return name.upper()`. |
| 05 Luo `src/new_module.py`, jossa `ping() -> str` palauttaa `"pong"` | `simulated_ok` | `no_run` | **Diff ok.** Uusi tiedosto/funktio oikein. Edit ohitus odotettu. |
| 06 Refaktoroi `app.py`: lisää `format_message(name: str, kind: str) -> str` ja päivitä `greet`/`farewell` käyttämään sitä | `simulated_ok` | **Lopullinen `invalid_json`** (ei kelvollista edit-JSONia 3 yrityksellä) | **Diff ok.** `format_message` → `f"{kind}, {name}!"`, `greet`/`farewell` refaktoroitu, `shout` ennallaan. **Edit ei tuottanut simuloitua muutosta.** |

## Diff-moodi: havainnot

- **Lopputulos sisällöllisesti 6/6 oikein.**
- **Tehtävä 03:** audit `diff/audit-03-...jsonl` sisältää yhden tapahtuman:
  - `event_type=apply_check`, `outcome=error`, `error_type=patch_check_failed`
  - `details.error="error: patch failed: app.py:1\nerror: app.py: patch does not apply"`
  - `details.attempt=1`, `details.fix_attempt=1`, `details.max_fix_attempts=3`, `details.diff_paths=[]`, `details.orchestrated=true`
- Loki (`logs/diff-03-...out`): `Patch check failed...; asking coder to fix...` → `Coder apply-fix retry 2/3...` → korjattu diff → `✅ Dry run complete`. Trace (`diff/trace-03`) sisältää 3 LLM-kutsua (planner + coder + korjaus, ~29 s / ~42 s / ~200 s). Tämä on toipunut virhe, ei lopullinen epäonnistuminen.
- Tehtävät 05 (uusi tiedosto) ja 06 (refaktorointi) onnistuivat diff-polkuna suoraan.

## Edit-moodi: havainnot

### 1) 1. yrityksen JSON-muoto epäonnistui edelleen kaikissa edit-tehtävissä (5/5)

| Tehtävä | 1. yritys | Retry 2 | Retry 3 | Lopputulos |
|---|---|---|---|---|
| 01 | invalid JSON (loki) | kelvollinen edit | — | `simulated_ok` |
| 02 | invalid JSON (loki) | kelvollinen edit | — | `simulated_ok` |
| 03 | invalid JSON (loki) | kelvollinen edit | — | `simulated_ok` |
| 04 | invalid JSON (loki) | kelvollinen edit | — | `simulated_ok` |
| 06 | invalid JSON (loki) | invalid JSON (loki) | invalid JSON (loki) | `invalid_json`, ei simulaatiota |

- Lokeissa kaikissa edit-tehtävissä: `Coder response was not valid edit JSON; retrying...`
- Ei `edit_check`-audit-tapahtumia: mikään yritys ei edennyt tiedostovalidointiin (`old_string_not_found` / `not_unique`), vaan epäonnistui JSON-parsinta/skeemavaiheessa.
- **Mittari (parserikorjauksen tavoite):** 1. yrityksen muotoretryt **5/5 → 5/5** (ei parannusta tässä ajossa).

### 2) Tehtävä 06: kallis epäonnistuminen + infra-häiriö

`logs/edit-06-...out`:
- 3 peräkkäistä “not valid edit JSON” -tilannetta (alkuperäinen + retry 2 + retry 3)
- lopputulos: `❌ The model response was not valid edit JSON.`

`edit/trace-06-...jsonl` (12 riviä):
- Planner: `local-ollama-muse` (`muse-glimmer:30b-q4_K_M`), ~27.2 s, ok.
- Coder (yritys 1): `local-ollama-muse`, ~109.9 s, ok vastaus mutta ei kelvollista edit-JSONia.
- Coder (yritys 2): `local-ollama-muse`, **~363.1 s, `error_type=SafeHTTPError`, `error_code=TIMEOUT`, `outcome=failover`**, `event=circuit_open` (cooldown ~1022.4 s, failures=1), `provider_cooldown_skip` muse-solmulle.
- Failoverin jälkeen coder-kutsu: `local-ollama-32bq3` (`qwen2.5-coder:32b-instruct-q3_K_M`), ~34.7 s, ok vastaus mutta ei kelvollista edit-JSONia.
- Coder (yritys 3): `local-ollama-32bq3`, ~22.7 s, ok vastaus mutta ei kelvollista edit-JSONia.

Edit-06 kulutti merkittävästi aikaa (~9+ min) ja epäonnistui silti parse-tasolla. Verrattuna edelliseen post-fix-ajoon (06 eteni validiin JSONiin mutta epäonnistui ankkurointiin `old_string_not_found`) tämän ajon virhemuoto oli aikaisempi (parse/skeema), eikä tulos parantunut.

## Parserikorjauksen arvio

- **Toteutus:** robusti eristys (fence-strippaus, tasapainoinen top-level `{...}`-haku merkkijonot/escapet huomioiden, jatko seuraavaan kandidaattiin, skeemavalidointi) integroitu orchestrator/engine-parsintaan ja katettu testeillä.
- **Havaittu vaikutus tässä ajossa:** ei parannusta editin 1. yrityksen muotoretryihin (5/5 säilyi), kokonaisaika samaa luokkaa (~43 min).
- **Tulkinta:** hypoteesi “malli käärii kelvollisen JSONin prose/fenceen” ei saanut vahvistusta tästä näytteestä. Todennäköisempiä syitä ovat esim. syntaktisesti rikkinäinen/trunkoitu JSON, väärä/puutteellinen skeema tai muu muoto, jota ei voida eristää kelvolliseksi `{"edits":[...]}`-objektiksi. Raakavastauksia ei ole lokitettu, joten syy ei ole suoraan varmennettavissa.
- **Johtopäätös:** parseria ei pidä pitää epäonnistuneena, mutta se ei riittänyt poistamaan pullonkaulaa; seuraava toimenpide on diagnostiikka/instrumentointi (rajattu, redaktoitu tieto epäonnistuneesta vastauksesta tai parsintavirheen luokasta), ei promptin lisätiukentaminen.

## Kesto ja tehokkuus (suuntaa-antava)

- Kokonaisajo ~43 min (23:08:58–23:50:02).
- Trace-rivit: tyypilliset diff-onnistumiset 4, diff-03 (toipuminen) 6, tyypilliset edit-onnistumiset 6, edit-06 12.
- Parserikorjauksen odotettua säästöä ei realisoitunut, koska muotoretryt säilyivät ja edit-06 oli erityisen kallis.

## Johtopäätökset ja suositukset

1. **Lisää diagnostiikka edit-JSON-epäonnistumisiin ennen uusia arvauksia.** Kirjaa (turvallisesti rajattuna/redaktoituna) miksi parsinta epäonnistui: löytyikö JSON-objektikandidaattia, oliko `json.loads`-virhe, puuttuiko `edits`/kentät, oliko vastaus tyhjä/trunkoitunut jne. Näin erotetaan “wrapper/eristysongelma”, “skeemaongelma” ja “rikkinäinen JSON”.
2. **Pidä diff oletus- ja suositeltu polku** uuteen tiedostoon, refaktorointiin, renameen ja monipaikkaisiin muutoksiin. Edit-moodi soveltuu opt-inina 1–2 pieneen paikalliseen muutokseen olemassa olevaan tiedostoon.
3. **Edit-refaktorointeja ei kannata pakottaa:** jos edit-moodia kokeillaan, pilko pieniin peräkkäisiin editeihin (yksi selkeä ankkuri kerrallaan) tai ohjaa diffille. Edellinen ajo näytti ankkurointivirheen (`old_string_not_found`), tämä ajo parse-virheen — molemmat viittaavat huonoon sopivuuteen refaktorointiin.
4. **Hyödynnä ja paranna toipumis-/raportointisignaaleja:** apply-fix-retry pelasti diff-03:n; analyysiraportoinnin tulisi erottaa “toipui check-virheen jälkeen” ja “lopullinen epäonnistuminen” (pelkkä epäonnistumisaudit ilman onnistumistapahtumaa voi näyttää lopputuloksen väärin).
5. **Toista mittaus useamman ajon yli** (malli/infra-vaihtelu huomioiden): seuraa 1. yrityksen muotoretryjä, parsintavirheluokkia, `apply_check`/`edit_check`-syitä, toipumisia ja kokonaisaikaa.
