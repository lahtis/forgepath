# Asetukset ja profiilit

## Asetustiedosto

GTK4 UI:n asetukset tallennetaan tiedostoon:

- `~/.config/forgepath/ui/gtk4/settings.toml`

## Ohjelma-asetukset (GUI)

Ohjelma-asetuksissa voi valita:

- kielen
- dry-run -oletuksen
- mallikatalogin hakemiston
- egui-editorin ohjelmatiedoston polun
- **Scaffold-profiilin** (projektirakenteen suositusprofiili)

Tekstikentät ja valintalaatikot ovat omalla asetusrivillään otsikon vieressä. AI-perusasetusten automaatti- ja käsivalinta näkyy samalla rivillä arvokentän kanssa. Tallenna muutokset **Tallenna**-painikkeella.

Valitse **Ohjelman asetukset → egui-editorin ohjelmatiedosto**. Voit kirjoittaa polun tai valita tiedoston **Selaa**-painikkeella. **Tallenna** kirjoittaa sen `settings.toml`-tiedoston `egui_bin`-asetukseen. Tyhjä kenttä poistaa asetuksen.

## Scaffold-profiili

Saatavilla olevat profiilit:

- `python_minimal`
- `python_modular`
- `gtk4_rust`
- `forgepath_monorepo`
- `custom`

Profiili on suositus (ei automaattinen refaktorointi).

### Chat-komennot

- `/rakenne` — näyttää profiilin esikatselun (puuttuvat/olemassa olevat kansiot, `.gitignore`-rivien puutteet ja puuttuvat pohjatiedostot)
- `/rakenne luo` — luo vain puuttuvat kansiot, lisää puuttuvat `.gitignore`-rivit ja luo puuttuvat pohjatiedostot (ei ylikirjoita olemassa olevia)

Myös englanninkielinen alias toimii: `/scaffold`, `/scaffold create`.

### .gitignore

Scaffold-profiili voi ehdottaa `.gitignore`-rivejä profiilin mukaan (Python/Rust/monorepo).
Jos `.gitignore` puuttuu, se luodaan. Jos se on olemassa, lisätään vain puuttuvat rivit.

### AGENTS.md ja docs/CONTEXT.md

Scaffold voi luoda puuttuvat pohjatiedostot:
- `AGENTS.md` (projektin agentti-/työohjeet, profiilikohtainen build/test-komento)
- `docs/CONTEXT.md` (tehtävän konteksti/syötteet/tulokset/tarkistus)

Tiedostoja ei ylikirjoiteta, jos ne ovat jo olemassa. Generointi on deterministinen (ei AI:ta).

Uuden projektin luonti-ikkunassa on valinnat **Luo .gitignore** ja **Luo AGENTS.md- ja docs/CONTEXT.md-pohjat** (oletuksena päällä). Ne käyttävät valittua scaffold-profiilia.

Projektin asetuksissa on `.gitignore`-editori (Siftcode-tyylinen lista): voit lisätä/poistaa rivejä ja tallentaa `.gitignore`-tiedoston suoraan. "Palauta profiilin oletukset" täyttää listan valitun scaffold-profiilin oletusriveillä.

## Notes recall (MVP)

Muistiinpanojen recall-vihjeet asetetaan toistaiseksi `settings.toml`-tiedostossa:

```toml
[notes_recall]
enabled = true
show_panel = true
inject_into_planner = true
sources = ["AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "docs", "README.md"]
max_files = 3
max_snippets = 3
```

Kun `enabled=true` ja `show_panel=true`, planning-chat näyttää “Liittyviä muistiinpanoja” -paneelin paikallisten osumien perusteella.


## AI-perusasetukset

Avaa **Asetukset → AI-perusasetukset** ja anna Plannerin ja Coderin repokarttojen merkkirajat. Tyhjä kenttä käyttää Python-konfiguraation arvoa tai sen oletusta. Arvo `0` jättää repokartan pois. Tallenna asetukset ennen seuraavaa diff-ajoa. GTK4 välittää arvot ajon tilapäisessä konfiguraatiossa.

Samassa kohdassa voi asettaa Plannerin ja Coderin vastausvaraukset tokeneina. Valitse konteksti-ikkunalle palvelu ja malli pudotusvalikoista. Valikot käyttävät paikallisesta konfiguraatiosta ja katalogeista löytyviä mallitietoja, mukaan lukien aktiivisen projektin paikalliset yhteydet. Valitse pudotusvalikosta **Automaattinen**, jos haluat käyttää Python-konfiguraatiota tai sen oletusta. **Manuaalinen** avaa tokenimäärän syöttökentän. Tallenna muutokset ennen seuraavaa ajoa.

## Solmupooli (Nodes)

Avaa päävalikosta **Solmupooli (Nodes)** ja valitse olemassa oleva solmu pudotusvalikosta. Lomakkeella voi muokata osoitetta, pilkuilla eroteltuja malleja, samanaikaisuusrajaa, RPM-rajaa, aikakatkaisua, konteksti-ikkunaa ja prioriteettia. **Solmupoolin yhteiset rajat** avaa koko poolia koskevat asetukset. Tyhjä rajakenttä käyttää ajon oletusta.

Ikkuna näyttää aktiivisen ajokonfiguraation tiedostopolun. Tallenna valitun solmun muutokset ennen kuin vaihdat toiseen solmuun. Jos lähde on `pyproject.toml`, arvot tallennetaan `[tool.forgepath]`-taulun alle. Jos tiedostoa on muutettu toisessa ikkunassa tai editorissa, avaa solmupooli uudelleen ennen tallentamista.

Jos konfiguraatiossa ei ole solmuja, kirjoita uuden solmun tunniste ja valitse **Lisää solmu**. Täytä osoite ja mallit ja paina **Tallenna**. Tarvittaessa voit antaa API-avaimen ympäristömuuttujan nimen. Valitse tallennettu solmu ja paina **Liitä projektiin**. Ensimmäinen liitos ottaa projektissa käyttöön erikseen valitut poolisolmut. Voit liittää lisää solmuja samalla tavalla. Solmun määritys tallennetaan ajokonfiguraatioon ja liitos projektin asetuksiin.

Solmun tagi `local` kuvaa paikallista osoitetta. Projektin poolilistassa myös konfiguraation `tier = "local"` merkitään paikalliseksi. `slow` tarkoittaa 1–4 pyyntöä minuutissa ja `fast` vähintään viittä. Ilman RPM-arvoa nopeustagia ei näytetä. Tagit kuvaavat määritettyä pyyntökattoa, ja reititysjärjestys valitaan erikseen.

AI-perusasetusten palvelu- ja mallivalinnat alkavat tyhjinä. Valitse palvelu ja malli tallennetun rajan katsomista tai muokkaamista varten. **Poista mallin ohitus** palauttaa valitulle mallille Python-konfiguraation arvon, kun tallennat asetukset.
