# UI-kerros ja vaihdettava käyttöliittymä

Tila: terminaalin tilanäkymä on toteutettu. Laajempi rajapintasopimus ja paikallinen API ovat suunnitteilla. Tarkoitus on pitää Forgepathin ydin ja CLI erillään käyttöliittymistä, jotta UI voidaan vaihtaa tai rakentaa myöhemmin ilman ydinlogiikan uudelleenkirjoitusta.

## Periaate

- **Core/CLI on tuote-ytimen vakaa osa.** Agenttilogiikka, provider/reititys, työkalut, turvallisuus, audit/trace, Git-työnkulku, konfiguraatio ja eval/benchmark kuuluvat ytimeen.
- **UI on vaihdettava asiakas.** Desktop-, web-, mobiili-, voice- tai muu käyttöliittymä käyttää ydintä rajapinnan kautta. Jos käyttäjä ei ole tyytyväinen UI:hin, sen voi vaihtaa toiseen.
- **Ei erikoiskohtelua UI:lle ytimessä.** UI ei saa vaatia ydinlogiikan haarautumista tiettyä käyttöliittymää varten. Ydin tarjoaa yleiset sopimukset; UI tulkitsee ja esittää ne.

## Ytimen vastuulla

- Ajopolut: `run`, `--dry-run`, `--edit-mode`, `--tool-loop`, `--orchestrate`, config/provider/trace/graph-komennot.
- Turva ja hallinta: repo-rajaukset, `--confirm`, audit, salaisuuksien käsittely, tool-policy, sandbox/runner-asetukset.
- Havainnointi: JSONL-eventit, trace, audit, exit-koodit, virheluokat, provider/model-tilastot.
- Konfiguraatio: `config.toml`, resoluutio, validointi, replace-prioriteetti.

## UI-kerroksen vastuulla

- Esittäminen ja vuorovaikutus: chat, diff-esikatselu, hyväksynnät, lokit, dashboardit, hälytykset.
- Käyttäjäkokemus: desktop/web/mobile/voice/TUI, tilan visualisointi, asetusten muokkaus.
- Valinnaiset tuoteominaisuudet: live-havainnointi, agenttien välinen viestintänäkymä, blueprint/Canvas-tyylinen muokkaus, puhekäyttö, Android-asiakas.

Nämä eivät kuulu suoraan ytimeen. Ne rakennetaan erillisinä sovelluksina tai kerroksina, jotka käyttävät ytimen rajapintoja.

## Vakaa sopimus (tavoite)

UI-kerros saa luottaa seuraaviin rajapintoihin:

| Rajapinta | Tarkoitus | Nykytila |
|---|---|---|
| CLI-komennot ja liput | Deterministinen ajo ja hallinta | Käytössä |
| `--json` JSONL-eventit | Koneellisesti luettava ajovirta | Käytössä |
| Exit-koodit ja virheluokat | Automaatio ja virheenkäsittely | Käytössä |
| Trace JSONL / `trace report` | Havainnointi, latenssi, valintapolut | Käytössä |
| Audit JSONL | Turva- ja muutosjälki | Käytössä (opt-in) |
| Config-skeema/resoluutio | Yhteinen asetusten malli | Käytössä |
| Paikallinen API/daemon | Pitkäkestoiset UI-istunnot, streamaus, ohjaus | Suunnitteilla |

Terminaalikerros käyttää [trace JSONL -tiedostoa](../fi/havainnointi-ja-audit.md#trace). Forgepathin mukana toimitetut näkymät käyttävät samaa tietueiden koostetta kuin `trace report`. Erillinen asiakas voi lukea myös `forgepath trace report POLKU --json` -koosteen. CLI-ajon JSONL, trace ja audit ovat erillisiä virtoja. Niiden käyttötapa on kuvattu [havainnointiohjeessa](../fi/havainnointi-ja-audit.md).

### Asiakkaan liittäminen

- **Ajon ohjaus.** Käytä CLI:n normaalia ajopolkua ja `--dry-run`-lippua ehdotusten esikatseluun. `--confirm` käyttää interaktiivista päätettä ja on erillinen `--json`-ajosta. Terminaalin `status` ja `monitor` lukevat vain jäljitystiedostoa.
- **Ajon tapahtumat.** `--json` kirjoittaa stdoutiin yhden JSON-objektin riviä kohti. Objektissa ovat `type`, `message` ja `data`. Käytä `type`-kenttää tapahtuman käsittelyyn ja `message`-kenttää esittämiseen. `patch`-tapahtuman `data` voi sisältää diffin. Tulkitse muut `data`-arvot tapahtumatyypin mukaan.
- **Lopputulos.** CLI:n poistumiskoodi kertoo prosessin lopputuloksen. `0` tarkoittaa onnistumista, `2` argumentti- tai konfiguraatiovirhettä, `3` repo- tai Git-virhettä, `4` ajonaikaista virhettä ja `130` keskeytystä.
- **Yhteensopivuus.** Säilytä käytössä olevien kenttien merkitys ja lisää uusi tieto uusina kenttinä tai tapahtumatyyppeinä. Asiakas voi ohittaa tuntemattomat kentät ja tyypit. Jos sopimusta täytyy muuttaa yhteensopimattomasti, julkaise siitä erillinen versio.

## Mahdolliset tulevat UI-kerrokset

- **TUI/desktop:** kevyt terminaali- tai desktop-näkymä ajolle, diffille, hyväksynnälle ja lokeille.
- **Web/dashboard:** reaaliaikainen havainnointi agenttien toiminnasta, virheistä, kiintiöistä, tehtävistä ja suorituskyvystä.
- **Agenttien välinen viestintä UI:** näkyvä näkymä delegointiin, viesteihin ja tulosten tarkistukseen; itse viestintäprotokolla ja oikeudet erillisessä runtime/adapterikerroksessa.
- **Mobiili/voice:** etäohjaus ja ilmoitukset; voi käyttää samaa paikallista API:a tai etärelettä.
- **Blueprint/Canvas:** muokkausnäkymä, joka esittää muutokset ennen applya; varsinainen muutos kulkee ytimen normaalin validointi/apply-polun läpi.

## Ei-tavoitteet

- Ei UI-kohtaista logiikkaa ytimeen.
- Ei salaisuuksien tai käyttöoikeuksien ohitusta UI:n vuoksi.
- Ei toista muutospolkua, joka ohittaa diff/edit-validoinnin, confirm-, audit- tai Git-säännöt.
- Ei “kaikki yhdessä” -sovellusta ytimen sisällä; ydin pysyy modulaarisena.

## Seuraavat askeleet

1. Määrittele UI:n tarvitsemat ydinsopimukset (event-skeema, virheet, tila, komennot).
2. Pidä `--json`, trace ja audit taaksepäinyhteensopivina ja versioituina tarvittaessa.
3. Arvioi kevyt paikallinen daemon/API, kun ensimmäinen UI tarvitsee pitkäkestoista istuntoa tai reaaliaikaista streamausta.
4. Toteuta ensimmäinen UI erillisenä projektina/kerroksena, ei core-hakemistoon kytkettynä oletuspolkuna.

## Terminaalin tilanäkymä

`status` ja `monitor` ovat käytettävissä valinnaisella `terminal`-lisäryhmällä. [Asennus, komennot ja näppäimet](../fi/havainnointi-ja-audit.md#terminaalin-tilanäkymä)

1. Käytä lähteenä olemassa olevaa trace JSONL -tiedostoa. Polku annetaan komennolle tai luetaan ympäristömuuttujasta `FORGEPATH_TRACE_FILE`. Käytä samoja laskentasääntöjä kuin trace-raportissa.
2. Sijoita käyttöliittymät `src/forgepath/ui/terminal/`-pakettiin. Richin `status` tulostaa tilannekuvan. Textualin `monitor` näyttää yhteenvedon, providerit, mallikutsut ja tapahtumat välilehdillä.
3. Päivitä näkymä sekunnin välein tiedoston muuttuessa. Rajaa luku viimeiseen 512 KiB:uun, ohita keskeneräinen JSONL-rivi ja jatka seurantaa, kun puuttuva tiedosto ilmestyy. Tarjoa päivityksen jäädytys ja manuaalinen päivitys.
4. Tarkista komentojen argumentit, puuttuva tiedosto, lokin kasvu ja vaihto sekä käyttöliittymän näppäinoikotiet. Lisää työjonon, Git-haarojen ja pysyvien kiintiöiden näkymät, kun niiden tarvitsemat tietolähteet kytketään monitoriin.
