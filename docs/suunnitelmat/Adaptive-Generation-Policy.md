ForgePath virheenkäsittely- ja reititysarkkitehtuurin lämpötila.

Adaptive Generation Policy – mukautuva generointipolitiikka.

[Toteutussuunnitelma thinkingille ja lämpötilalle](malli-ja-palvelukohtainen-thinking.md) määrittelee Mallirajojen valinnat, periytymisen ja automaattiset vaihdot.

Keskeiset ominaisuudet:
- Datavetoinen TOML-konfiguraatio.
- Malli- ja agenttikohtaiset lämpötila-asetukset.
- Lämpötilan automaattinen säätäminen virhetyypin perusteella.
- Toistuvien virheiden ja jumitilanteiden tunnistaminen.
- Kontekstin täydentäminen tarvittaessa.
- Mallin tai agenttiroolin automaattinen vaihtaminen.
- Yritys-, token- ja kustannusrajat.
- Visuaalinen simulointi Rust/egui-snarl Policy Editorissa.
- SQLite-pohjainen suorituskykytilastointi.
- Benchmark-tuloksiin perustuva mallikohtainen optimointi.
Arkkitehtuuriperiaate: yhteinen sääntömoottori mahdollisuuksien mukaan, mutta erilliset toimintapolitiikat palveluntarjoajien virheille ja tekoälymallien tuottaman työn virheille.

Prioriteetti: nykyisen datavetoisen virheenkäsittelyjärjestelmän valmistumisen jälkeen.


Tekisin siitä kuitenkin datavetoisen ominaisuuden, en kovakoodattua lämpötilan nostamista jokaisen epäonnistumisen jälkeen.

Oleellista olisi erottaa palveluntarjoajan virheet mallin tuottaman työn virheistä.

| **Virhetilanne** | **Toimenpide** |
|---|---|
| HTTP 429 | Kiintiönhallinta ja palveluntarjoajan vaihto |
| HTTP 503 | Cooldown ja uudelleenyritys |
| Virheellinen JSON | Lämpötilan laskeminen tai rakenteisen vastauksen pakottaminen |
| Virheellinen unified diff | Muotovirheen korjaaminen |
| Syntaksivirhe | Diagnostiikka takaisin koodarille |
| Sama looginen virhe toistuu | Lämpötilan maltillinen nostaminen |
| Puuttuva konteksti | Kontekstin täydentäminen |
| Toistuva testivirhe | Korjaaja-agentin tai mallin vaihtaminen |
| Arkkitehtuurivirhe | Palautus suunnittelija-agentille |



Adaptive Generation Policy
Tästä voisi muodostua oma konfiguroitava toimintapolitiikkansa nykyisen virhepolitiikan rinnalle.

Esimerkiksi alustava TOML-määritys:

```bash
schema_version = 1


[generation]
adaptive = true
max_attempts = 5
default_temperature = 0.2
max_temperature = 0.7
reset_on_success = true

[[rule]]
id = "repeated-logic-failure"
when = { failure = "logic_error", repeated = 2 }
action = { temperature_delta = 0.2 }

[[rule]]
id = "invalid-output"
when = { failure = "format_error" }
action = { temperature = 0.1 }

[[rule]]
id = "missing-context"
when = { failure = "context_missing" }
action = { refresh_context = true }

[[rule]]
id = "repeated-test-failure"
when = { failure = "test_failure", repeated = 3 }
action = { switch_model = true }

[[rule]]
id = "architecture-failure"
when = { failure = "architecture_error" }
action = { return_to_role = "planner" }
```

Tämä on ehdotus uudeksi skeemaksi, ei ForgePathin nykyinen tuettu konfiguraatio.

Agenttikohtaiset asetukset
Eri agenttirooleille voisi määritellä omat lähtöarvot.

| **Agentti** | **Esimerkkilämpötila** |
|---|---|
| Suunnittelija | 0.4 |
| Ratkaisuehdotusten tuottaja | 0.7 |
| Koodari | 0.2 |
| Korjaaja | 0.3 |
| Tarkastaja | 0.1 |
| Testaaja (ohjelmallinen) | Ei sovellu |
| Dokumentoija | 0.3 |

Nämä olisivat lähtöarvoja benchmark-testeille, eivät yleispäteviä optimiarvoja. Kaikki mallit eivät tue lämpötilan säätämistä, ja eri malliperheet käyttäytyvät eri tavalla.

**Yhteys Policy Editoriin**
Nykyistä Rustilla ja egui-snarl-kirjastolla rakennettavaa editoria voisi myöhemmin laajentaa simuloimaan myös agenttien epäonnistumisia.

Virhesolmusta voisi haarautua esimerkiksi seuraaviin toimintoihin:

```bash
Test failure
    │
    ▼
Repeated failure?
    │
    ├── No ──► Retry with diagnostics
    │
    └── Yes
         │
         ▼
    Adjust temperature
         │
         ▼
    Generate candidate
         │
         ▼
    Run tests
         │
         ├── Pass ──► Reset temperature
         │
         └── Fail ──► Switch model
```
Oppiva mallikohtainen optimointi

* Kun tähän yhdistetään ForgePathin SQLite-pohjainen diagnostiikka ja benchmark-järjestelmä, voitaisiin kerätä tietoa siitä, millaiset asetukset todella toimivat eri malleilla.

* Tallennettavia tietoja voisivat olla mallin nimi, agenttirooli, tehtävätyyppi, lämpötila, yritysten määrä, tokenikulutus, suoritusaika, testitulokset ja lopullinen onnistuminen.

* Näin ForgePath voisi myöhemmin valita asetuksia mitattujen tulosten perusteella sen sijaan, että kaikki mallit käyttäisivät samoja oletusarvoja.

Nykyinen virheenkäsittely hallitsee palveluiden toimintavarmuutta. Adaptive Generation Policy puolestaan hallitsisi mallien tuottaman työn laatua ja epäonnistumisista palautumista.

Pitäisin nämä kahtena erillisenä toimintapolitiikkana, mutta mahdollisuuksien mukaan saman yleiskäyttöisen sääntömoottorin päällä. Se olisi myös hyvä jatkokehityskohde sen jälkeen, kun saat nykyisen virheenkäsittelyjärjestelmän valmiiksi.
