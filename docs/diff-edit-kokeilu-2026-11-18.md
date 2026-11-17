# Diff vs edit -moodin kokeiluvertailu (2026-11-18)

Tämä dokumentti tiivistää yhden kokeilukierroksen havainnot `coding-agent`in orkestrointipoluista:
- **diff-polku**: `--orchestrate --dry-run`
- **edit-polku**: `--orchestrate --edit-mode --dry-run`

Vertailu tehtiin ulkoisella ajoskriptillä (`compare-run.sh`) ja analysoitiin loki-/audit-datasta (`analyze.sh`, `logs/*.out`, `audit-*.jsonl`, `trace-*.jsonl`). Fokus oli rakenteellisessa soveltuvuudessa ja simuloidun muutoksen sisällöllisessä oikeellisuudessa.

## Koeympäristö

- **Kohderepo:** `demo-compare` (kopio demo-projektista), haara `agent/20261117-211135-lis-app-py-hyn-funktio-title-c`, commit `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`
- **Lähdetiedosto (`app.py`):** `greet(name)`, `farewell(name)`, `shout(name)`; testit `test_app.py`
- **Ajo:** `coding-agent --repo <repo> --orchestrate [--edit-mode] --dry-run --audit-log ...`, `CODING_AGENT_TRACE_FILE` per ajo; repo resetoitiin tehtävien välissä (`git checkout -- . && git clean -fd`)
- **Mallit (Ollama, OpenAI-yhteensopiva endpoint):** `qwen2.5-coder:32b-instruct-q3_K_M`, `qwen3-coder:30b`, `qwen2.5-coder:14b`
- **Huomio analyysistä:** `apply_check`/`edit_check` kirjataan audit-lokiin vain epäonnistumisista. `simulated_ok` (dry-run tuotti muutoksen ilman check-virheitä) ei takaa sisällön oikeellisuutta; simuloitu diffi on tarkistettava lokeista. `details.fix_attempt` kuvaa korjausyritystä (1–3).

## Tehtäväsetti (EN, 6 tehtävää)

1. Lisää `greet`-funktioon docstring: `"Return a greeting for the given name."`
2. Lisää `app.py`:n alkuun: `from typing import Optional`
3. Nimeä `greet`-funktion parametri `name` → `who` ja päivitä funktion runko (rajattu `app.py`:hen)
4. Päivitä `shout`: jos `name` ei ole merkkijono, nosta `TypeError`; muuten palauta `name.upper()`
5. Luo `src/new_module.py`, jossa `ping()` palauttaa `"pong"` (uusi tiedosto; edit-ajo ohitettu heuristiikalla)
6. Refaktoroi: lisää `format_message(name: str, kind: str) -> str` ja käytä sitä `greet`/`farewell`-funktioissa (`Hello, {name}!` / `Goodbye, {name}!`)

Lisäksi aiemmassa kierroksessa ajettiin vastaava suomenkielinen setti ja FI/EN-yhdistelmä; kielen vaihto ei poistanut päävikaluokkia.

## Tulokset mallikohtaisesti (sisällöllinen tarkistus lokeista)

Merkinnät: **OK** = simuloitu muutos sisällöllisesti oikea, **Fail** = ei hyväksyttävää tulosta, **Toipui** = check-virheitä retryillä mutta lopullinen simulaatio syntyi, **n/a** = ei ajettu.

### `qwen2.5-coder:32b-instruct-q3_K_M`

| # | Diff | Edit | Huomio |
|---|---|---|---|
| 1 | OK | OK | Molemmat tuottivat oikean docstringin `greet`iin (ei duplikaattia, toisin kuin aiemmalla mallilla). Edit: JSON-retry → onnistui. |
| 2 | OK | OK | Import lisätty alkuun; edit vaati JSON-retryjä mutta tuotti oikean tuloksen. |
| 3 | **Toipui → OK** | OK | Diff: 2× `patch_check_failed` (`test_app.py`) + 3. yritys tuotti oikean `app.py`-muutoksen. Edit: `name→who` oikein `app.py`:ssä. |
| 4 | OK | OK | `isinstance`-tarkistus + `TypeError` oikein molemmissa. |
| 5 | OK | n/a | Uusi tiedosto diff-polulla oikein. |
| 6 | Fail | OK | Diff: 3× `patch_check_failed`. Edit: lisäsi `format_message`-apufunktion ja päivitti `greet`/`farewell` toiminnallisesti oikein (`shout` ennallaan). |

**Yhteenveto:** paras kokonaisuus tässä otoksessa. Edit tuotti sisällöllisesti oikean tuloksen tehtävissä 1–4 ja 6 (usein JSON-retryjen jälkeen). Diff epäonnistui vain refaktoroinnissa (6) ja vaati toipumisen tehtävässä 3.

### `qwen3-coder:30b`

| # | Diff | Edit | Huomio |
|---|---|---|---|
| 1 | OK | OK | Oikea docstring `greet`iin. |
| 2 | OK | Fail | Edit: `old_string_not_found` (fix 2–3), ei muutosta. |
| 3 | Fail | OK | Diff: 3× `patch_check_failed`. Edit: `name→who` oikein `app.py`:ssä. |
| 4 | OK | OK | Validointi oikein molemmissa. |
| 5 | OK | n/a | Uusi tiedosto oikein. |
| 6 | OK | OK | Diff tuotti toimivan refaktoroinnin. Edit toiminnallisesti ok (greet/farewell säilyivät), mutta toteutus poikkesi suoraviivaisimmasta muodosta (eri kind-arvot/haararakenne). |

**Yhteenveto:** vahva diff-refaktoroinnissa (6), mutta edit-importti (2) epäonnistui ja diff ei saanut tehtävää 3 läpi. Hyvä vaihtoehto etenkin kun GPU-mahtu/toiminta suosii tätä mallia.

### `qwen2.5-coder:14b`

| # | Diff | Edit | Huomio |
|---|---|---|---|
| 1 | Fail | OK | Diff: 3× `patch_check_failed`. Edit: docstring oikein. |
| 2 | OK | Fail | Edit: `invalid_json` (3 yritystä). |
| 3 | **Fail (sisältö)** | OK | Diff läpäisi simulaation mutta oli **virheellinen**: runko käytti `who`-muuttujaa mutta parametrin nimi jäi `name` (rikkoo ajon). Edit tuotti oikean muutoksen. |
| 4 | OK | OK | Validointi oikein. |
| 5 | OK | n/a | Uusi tiedosto oikein. |
| 6 | Fail | Fail | Diff: `patch_check_failed` (app.py + test_app.py). Edit: `invalid_json`. |

**Yhteenveto:** heikompi luotettavuus. `invalid_json` toistui, diff tuotti myös semanttisesti rikkinäisen mutta rakenteellisesti soveltuvan muutoksen (3) — korostaa, ettei check/simulaatio riitä laadun varmistukseen.

## Havaitut vikaluokat

- **`patch_check_failed` (diff):** konteksti/hunkit eivät vastaa tiedoston tilaa; toistui erityisesti tehtävissä 3 ja 6 sekä vaihdellen mallista riippuen. Retryt auttoivat osassa tapauksista (32B-q3/tehtävä 3).
- **`invalid_json` (edit):** malli ei tuottanut kelvollista edit-JSONia rajatussa yritysmäärässä; yleinen pienemmällä mallilla ja satunnaisesti muillakin (usein toipui retryillä 30B/32B-q3 ajoissa).
- **`old_string_not_found` / `old_string_not_unique` (edit):** kohdistus ei täsmää tai osuu useaan kohtaan (esim. EN-muotoilu tehtävässä 3 tuotti aiemmin `not_unique`).
- **Validi mutta väärä sisältö:** duplikaatit/virheellinen rakenne (aiemmat ajot), väärä sijoitus (FI-docstring moduulitasolle), puutteellinen refaktorointi (apu puuttui) tai epäjohdonmukainen muutos (14B/tehtävä 3). `simulated_ok` vaatii aina manuaalisen/automatisoidun sisällötarkistuksen.

## Johtopäätökset ja suositukset

1. **Mallivalinta vaikuttaa selvästi:** 32B-q3 ja 30B olivat tässä otoksessa selvästi luotettavampia kuin 14B. 32B-q3 tuotti parhaat edit-tulokset; 30B onnistui paremmin diff-refaktoroinnissa (6). 30B:n etu voi olla myös parempi mahtuminen GPU-muistiin.
2. **Moodin valinta tehtävätyypin mukaan:**
   - **Edit-moodi:** rajatut muutokset olemassa oleviin tiedostoihin, kun kohde on yksiselitteinen.
   - **Diff-polku:** uudet tiedostot, suuremmat/rakenteelliset muutokset ja refaktoroinnit (tai pilko refaktorointi pienempiin askeliin).
3. **Promptaus ja kohdistus:** editissä vaadi riittävä, uniikki konteksti `old_string`ille ja korosta että `new_string` korvaa kokonaan; yksinkertaisissa lisäyksissä (esim. import alkuun) käytä vakaata ankkuria. Diffissä kontekstin osuvuus on kriittinen.
4. **Kielen vaikutus:** FI/EN-vertailu ei poistanut pääongelmia; yksiselitteinen tehtävänkuvaus on tärkeämpää kuin kieli sinänsä.
5. **Failover:** node-poolin fallback eri malliin auttaa ensisijaisesti pyyntö-/infravirheissä, ei automaattisesti tapauksissa joissa malli tuottaa huonon mutta “onnistuneen” vastauksen (esim. check-epäonnistumiset sisäisissä retryissä).
6. **Seuranta:** jatka audit/trace-vertailuja, kirjaa sisällön oikeellisuus (ei vain check-status) ja käytä tuloksia backlogin priorisointiin (promptti/konteksti, edit-JSON-luotettavuus, diff-konteksti, malliprofiilit).

## Liittyvät artefaktit

- Vertailuajurit: `agent-compare-tools/compare-run.sh`, `agent-compare-tools/analyze.sh`
- Datan lähteet: `out-compare/logs/*.out`, `out-compare/diff|edit/audit-*.jsonl`, `out-compare/diff|edit/trace-*.jsonl`, `out-compare/results.md`
- Taustasuunnitelma: `coding-agent/BACKLOG.md` (“Seuraava kokeilu- ja priorisointisuunnitelma (diff vs edit, dataohjattu)”)
