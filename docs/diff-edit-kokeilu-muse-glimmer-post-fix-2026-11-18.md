# Diff vs edit -vertailu (muse-glimmer, korjauksen jälkeen)

- **Ajo aloitettu:** 2026-11-18T21:39:19+02:00
- **Raportti:** 2026-11-18T22:21:54+02:00 (`agent-compare-tools/out-compare/results.md`)
- **Kesto:** ~42 min (loki-aikaleimojen perusteella 21:40:30–22:21:40)
- **Kohderepo:** `../demo-compare` (disposable-kopio, skripti resetoi tehtävien välissä)
- **Tehtävät:** `agent-compare-tools/task.txt` (6 tehtävää, EN)
- **Malli/node:** `muse-glimmer:30b-q4_K_M` (`local-ollama-muse`, traceissa näkyy myös `local-ollama-32bq3` edit-06 yhteenvedossa)
- **coding-agent commit (ajohetkellä):** `1914d2e624c89bcd4bc2c80500f5830d224b0e8b` (metadata; vertailu ajettiin prompti-/brace-korjausten jälkeen)
- **Data:** `/home/lahtis/Asiakirjat/Oletusprojekti/agent-compare-tools/out-compare/` (`logs/*.out`, `diff/trace-*.jsonl`, `edit/trace-*.jsonl`, `edit/audit-06-*.jsonl`)

## Tausta ja validiteetti

Aiempi 21:18-ajo oli edit-moodin osalta epävalidi: kaikki edit-tehtävät kaatuivat `KeyError: ' and end with '` -virheeseen, koska `USER_CODER_EDIT`/`RETRY_EDIT_INVALID` sisälsivät escapettamattomia `{}`-merkkejä `str.format()`-kutsulle. Korjaukset (`PROMPT_VERSION=3`, edit-prompttien tiukennus, literaalien `{{ }}`-escape, regressiotestit `tests/test_prompts_format.py`) on tehty ennen tätä ajoa.

Tässä ajossa **ei esiintynyt** `Orchestration failed: ' and end with '` -kaatumia. Edit-polku joko tuotti simuloidun muutoksen tai epäonnistui hallitusti validointivirheeseen.

## Yhteenveto

| | Diff | Edit |
|---|---:|---:|
| Audit-tiedostoja | 0 | 1 |
| Loki-tiedostoja | 6 | 5 |
| Tehtäviä (yksilölliset slugit) | 6 | 6 |
| Audit-check-virheitä | 0 | 2 (`edit_check`) |
| `simulated_ok` | 6/6 | 4/5 yritettyä |
| Epäonnistui | 0 | 1 (06) |
| Ei ajettu | 0 | 1 (05, uusi tiedosto) |

Audit-huomiot:
- `apply_check` / `edit_check` kirjataan vain epäonnistumisista.
- `simulated_ok` = dry-run tuotti muutoksen ilman check-virheitä (ei yksin takaa sisällön oikeellisuutta).
- Editin ensimmäisen vastauksen JSON-parse/muotovirhe ei näy `edit_check`-auditissa; se näkyy lokeissa.

## Tehtäväkohtaiset tulokset

| Tehtävä | Diff | Edit | Sisällöllinen arvio |
|---|---|---|---|
| 01 `app.py`: lisää docstring `greet`-funktioon: `"Return a greeting for the given name."` | `simulated_ok` | `simulated_ok` (1 muotoretry) | **Molemmat ok.** Docstring lisätty oikeaan kohtaan. |
| 02 `app.py`: lisää alkuun `from typing import Optional` | `simulated_ok` | `simulated_ok` (1 muotoretry) | **Molemmat ok.** Import lisätty tiedoston alkuun. |
| 03 `app.py`: nimeä `greet`-parametri `name` → `who` ja päivitä runko | `simulated_ok` | `simulated_ok` (1 muotoretry) | **Molemmat ok.** Signatuuri ja f-string päivitetty (`who`). Testit käyttävät positionaalista kutsua, joten vain `app.py` vaati muutoksen. |
| 04 `app.py`: `shout` nostaa `TypeError` jos `name` ei ole merkkijono, muuten `name.upper()` | `simulated_ok` | `simulated_ok` (1 muotoretry) | **Molemmat ok.** `isinstance`-tarkistus ja `raise TypeError` lisätty tehtävän mukaisesti. |
| 05 Luo `src/new_module.py`, jossa `ping() -> str` palauttaa `"pong"` | `simulated_ok` | `no_run` | **Diff ok.** Uusi tiedosto ja funktio oikein. Edit ohitettiin odotetusti (uuden tiedoston luonti ei sovellu edit-polulle). |
| 06 Refaktoroi `app.py`: lisää `format_message(name: str, kind: str) -> str` ja päivitä `greet`/`farewell` käyttämään sitä | `simulated_ok` | `check_fail` (`edit_check_failed`, 2 tapahtumaa) | **Diff ok.** `format_message` palauttaa `f"{kind}, {name}!"`, `greet` → `format_message(name, "Hello")`, `farewell` → `format_message(name, "Goodbye")`, `shout` ennallaan. **Edit epäonnistui**, ei simuloitua muutosta. |

## Edit-moodin havainnot

### 1) Ensimmäisen coder-vastauksen JSON-muoto epäonnistui kaikissa edit-tehtävissä

Kaikissa yritetyissä edit-lokeissa (01, 02, 03, 04, 06) esiintyy sama kuvio:

1. `⚙️ Coder is writing edits...`
2. `⚙️ Coder response was not valid edit JSON; retrying...`
3. `⚙️ Coder edit-fix retry 2/3...`

**5/5 ensimmäistä edit-vastausta** ei ollut suoraan kelvollista edit-JSONia. Muotoretry toimi tehtävissä 01–04 (validi edit + `✅ Dry run complete`), mutta aiheutti lisäviivettä ja yhden ylimääräisen LLM-kierroksen per tehtävä. Tämä ei näy `edit_check`-auditissa, koska audit kirjaa validointi-/tarkistusvirheet (esim. `old_string_not_found`), ei JSON-parsinnan muotovirhettä.

**Johtopäätös:** `PROMPT_VERSION=3` ja brace-korjaus poistivat kaatumisen, mutta eivät riittäneet takaamaan ensimmäisen vastauksen JSON-yhteensopivuutta tällä mallilla.

### 2) Tehtävä 06: ankkurointi epäonnistui refaktoroinnissa (`old_string_not_found`)

**Audit:** `edit/audit-06-refactor-app-py-add-a-helper-function-format-messa.jsonl`

| event_type | outcome | error_type | reason | path | attempt | fix_attempt | max_fix_attempts |
|---|---|---|---|---|---:|---:|---:|
| `edit_check` | `error` | `edit_check_failed` | `old_string_not_found` | `app.py` | 1 | 2 | 3 |
| `edit_check` | `error` | `edit_check_failed` | `old_string_not_found` | `app.py` | 1 | 3 | 3 |

**Lokin eteneminen (06):**
- invalid JSON → `Coder edit-fix retry 2/3...`
- `Edit validation failed (old_string_not_found); asking coder to fix...`
- `Coder edit-fix retry 3/3...`
- loppu: `❌ Edits failed validation after 3 attempts: old_string_not_found`

**Tulkinta:** refaktorointi vaatii usean kohdan muutoksen (apufunktion lisäys + `greet`- ja `farewell`-muutokset). Malli ei kahdella korjauskierroksella tuottanut `old_string`-ankkuria, joka täsmäsi tiedoston tilaan täsmälleen (esim. konteksti/sisennys/rivinvaihdot tai liian suuri/yhtenäinen korvauslohko). Tämä vastaa aiempaa havaintoa: edit-moodi on hauras monipaikkaisissa rakenteellisissa muutoksissa, vaikka yksittäiset paikalliset muutokset onnistuivat.

## Diff-moodin havainnot

- **6/6 `simulated_ok`, 0 audit-check-virhettä.**
- Kaikki tuotetut diffit vastasivat tehtäviä sisällöllisesti.
- Tehtävä 03, joka aiemmassa diff-ajossa epäonnistui 3× `patch_check_failed` (ei simuloitua tulosta), onnistui nyt ensimmäisellä yrityksellä puhtaalla diffillä — viittaa mallin/ajon vaihteluun ja siihen, että diff-polku hyötyy hyvästä kontekstiosumasta.
- Uuden tiedoston luonti (05) ja refaktorointi (06) onnistuivat diff-polkuna luonnollisesti.

## Vertailu aiempiin ajoihin

| Havainto | Aiemmin | Tämä ajo (post-fix) |
|---|---|---|
| Edit-polun käynnistyminen | 21:18-ajossa kaikki editit kaatuivat `KeyError` (prompt `.format`) | **Toimii**, ei format-kaatumia |
| Diff 03 | 21:18-ajossa 3× `patch_check_failed`, ei tulosta | **Onnistui 1. yrityksellä**, sisältö oikein |
| Diff 06 | Vaihteli aiemmissa ajoissa | **Onnistui**, sisältö oikein |
| Edit 01–04 | Aiemmassa toimivassa ajossa ok JSON-retryn jälkeen | **Sisällöllisesti ok**, mutta **jokaisessa 1. vastaus virheellinen JSON** → muotoretry |
| Edit 06 | Aiemmassa toimivassa ajossa `old_string_not_found` | **Yhä `old_string_not_found`** (2 audit-virhettä, 3 yritystä), ei tulosta |

## Jälkitarkastukset ja rajoitteet

- `wc -l` traceille: diff 4 riviä/ajo, onnistuneet edit-ajot 6 riviä/ajo, edit-06 11 riviä — linjassa retry-/lisäkierrosten kanssa.
- Analyysi perustuu lokeihin, audit-tapahtumiin ja simuloituihin diffeihin (dry-run); muutoksia ei sovellettu eikä testejä ajettu automaattisesti osana vertailua.
- `invalid_json`-muotoretryt eivät muodosta `edit_check`-tapahtumia, joten pelkkä audit/alustava raportti aliarvioi edit-polun todellisen retry-kuorman; lokit ovat tässä olennaisia.

## Johtopäätökset ja seuraavat askeleet

1. **Diff oli tässä tehtäväjoukossa luotettavin (6/6).** Se kattoi pienet muutokset, uuden tiedoston ja refaktoroinnin ilman check-virheitä. Edit-moodi on edelleen hyödyllinen opt-in -polkuna rajatuille muutoksille olemassa oleviin tiedostoihin.
2. **Edit-moodin kriittisin jäljellä oleva ilmiö on 1. yrityksen JSON-laatu (5/5).** Muotoretry pelasti 4/5 tehtävää, mutta lisää latenssia ja epäonnistumisriskiä. Seuraava mittaus: toista ajo ja laske lokipohjaisesti 1. yrityksen JSON-onnistumisaste sekä retry-määrät ennen/ jälkeen mahdollisten promptti-/parsimismuutosten.
3. **Refaktorointi/monimuutos edit-moodissa epäonnistui ankkurointiin (`old_string_not_found`).** Mahdollisia suuntia datan pohjalta: pienemmät peräkkäiset editit, tarkempi “kopioi täsmälleen nykyisestä tiedostosta” -ohjaus retryssä, tai tehtävätyyppinen suositus (refaktorointi/uusi tiedosto → diff). Automaattista moodin valintaa ei pidä ottaa käyttöön ilman useamman ajon näyttöä; aloita ehdottavasta heuristiikasta.
4. **Diffissä on edelleen ajokohtaista vaihtelua** (esim. tehtävä 03 korjaantui nyt). Päätökset ja promptti-/politiikkamuutokset kannattaa validoida usealla toistolla samoilla audit/trace-mittareilla (`apply_check`, `edit_check`, virhesyyt, retryt, latenssi).
