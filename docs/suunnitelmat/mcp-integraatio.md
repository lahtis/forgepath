# Valinnainen MCP-integraatio

Tämä kehityssuunnitelma täydentää [backlogin MCP-kohtaa](../../BACKLOG.md#valinnainen-tulevaisuuden-mcp-integraatio). Model Context Protocol (MCP) toisi coding-agentin työkalusilmukkaan erikseen valittavia ulkoisia työkaluja ja muistipalveluita. Työ on itsenäinen tulevaisuuden optio. Perusasennus toimii ilman MCP-riippuvuuksia.

## Erillinen asennus ja käyttöönotto

Ehdotettu jakelutapa on valinnainen `mcp`-asennuslisä nykyisten `hardware`- ja `navigation`-lisien tapaan. Toteutuksen jälkeen sen voisi asentaa komennolla `pip install 'coding-agent[mcp]'` tai kehitysympäristöön komennolla `pip install -e '.[mcp]'`. Nämä ovat suunniteltuja asennuskomentoja.

Asennuslisä tuo MCP-asiakkaan riippuvuudet. Integraatio pysyy oletuksena pois käytöstä myös asennuksen jälkeen. Käyttöönotto vaatii palvelimen määrittämisen ja projektikohtaiset työkaluluvat. Käyttäjä asentaa tai määrittää haluamansa MCP-palvelimen erikseen. Jos MCP on konfiguroitu käyttöön mutta asennuslisä puuttuu, agentti ilmoittaa puuttuvasta lisästä ja muut työkalut pysyvät käytettävissä.

## Ehdotus arkkitehtuuriksi

```mermaid
flowchart TD
    subgraph Agent["Coding-agent"]
        Core["Orchestrator · Router · Context"]
        Roles["Planner · Coder · Reviewer · Tester"]
        Core --- Roles
    end
    Core --> Manager["Memory Manager"]
    Manager --> Interface["Memory Provider Interface"]
    Interface --> Null["NullMemory · Ei pysyvää muistia"]
    Interface --> SQLite["SQLite · Paikallinen projektimuisti"]
    Interface --> GBrain["GBrain · Palvelukohtainen adapteri"]
    Interface --> MCP["MCP-adapteri · Ulkoinen muistipalvelu"]
    Core --> Loop["Työkalusilmukka"]
    Loop --> Catalog["Paikallinen MCP-luettelo ja valinta"]
    Catalog --> Client["Tarvittaessa avattava MCP-asiakas"]
    GBrain --> Client
    MCP --> Client
```

**Memory Manager** soveltaa käyttöoikeuksia, projektieristystä ja kontekstibudjettia ennen muistipalvelun kutsua ja ennen tulosten lisäämistä mallin kontekstiin. Orkestrointi, reititys ja roolit käyttävät muistia kontekstikerroksen kautta.

**Memory Provider Interface** tarjoaa yhteisen rajapinnan muistihakuun ja tallennukseen. NullMemory edustaa tilaa, jossa pysyvää muistia ei käytetä. SQLite toimii paikallisesti. GBrain voidaan liittää palvelukohtaisella adapterilla yleisen MCP-yhteyden kautta, kuten alla olevassa TOML-esimerkissä. MCP-yhteyttä käyttävät tarjoajat edellyttävät erikseen asennettavaa `mcp`-lisää ja nimenomaista käyttöönottoa.

## Työkalujen dynaaminen löytäminen ja tarvelataus

Nykyinen työkalusilmukka muodostaa sisäisistä työkaluista rekisterin ja lähettää kaikki sen määrittelyt mallille kutsumalla `reg.specs()`. Työkalu suoritetaan, kun mallin palauttama nimi löytyy rekisteristä ja argumentit läpäisevät tarkistukset. Työkalujen `priority_group`-, `source_type`- ja `use_when`-metatietoja voidaan käyttää valinnan lähtötietoina. [Työkalusilmukka](../../src/coding_agent/core/engine.py) · [Työkalurekisteri](../../src/coding_agent/core/tools/registry.py)

Tarvelatauksen paikallisessa luettelossa on palvelintunnus, työkalun nimi, kategoriat ja lyhyt kuvaus. Luettelo kootaan konfiguraatiosta ja aikaisemman löydön välimuistista. Mallille näytettävä tunnus yhdistää konfiguroidun palvelintunnuksen ja kyseisen palvelimen työkalun nimen, esimerkiksi `gbrain.memory_search`. Kylmällä välimuistilla palvelimen konfiguroidut kategoriat auttavat valitsemaan, missä palvelimessa työkaluja kannattaa etsiä.

| Vaihe | Toiminta |
| --- | --- |
| Löytäminen | Lue paikallinen luettelo. Kun määrittely puuttuu ja tehtävä viittaa sallittuun palvelimeen, avaa yhteys kyseiseen palvelimeen ja hae sen työkalulista sivutettuna. |
| Valinta | Suodata ensin projektin, roolin ja ajotilan luvat. Valitse sitten tehtävälle sopivat työkalut avainsanojen, kategorioiden ja lähdeprioriteetin avulla. |
| Aktivointi | Hae tarvittaessa valitun palvelimen ajantasainen lista ja lisää valittujen työkalujen täydet määrittelyt seuraavaan mallikutsuun. |
| Suoritus | Kun malli pyytää aktivoitua työkalua, tarkista lupa ja argumentit voimassa olevaa skeemaa vasten. Kutsu työkalua `tools/call`-pyynnöllä. |

`tools/list` palauttaa palvelimen työkalujen kuvaukset ja syöteskeemat. Työkalujen semanttinen haku ja mallille näkyvän osajoukon valinta ovat agentin tehtäviä. Yhteys tarvitaan palvelimelta tehtävään listaukseen ja suoritukseen. Kelvollinen välimuisti mahdollistaa valinnan ja tarvittaessa skeeman näyttämisen ennen yhteyden avaamista, jos paikallinen lupa ja välimuistin käyttöehdot ovat edelleen voimassa. [MCP:n työkaluspesifikaatio](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)

Valinta alkaa paikallisista säännöistä. Valinnainen hybridivalinta antaa mallille mahdollisuuden pyytää kesken tehtävän lisää työkaluja rajatusta luettelosta tai nimetystä kategoriasta. Aktivointipyyntö päivittää mallin seuraavan kierroksen työkalut. Työkalumäärittelyt kootaan kierroskohtaisesti, jolloin vanhentuneet skeemat eivät jää keskusteluhistoriaan. Työkalun nimi, sen löytyminen luettelosta tai mallin pyyntö eivät anna käyttöoikeutta.

Esimerkiksi Groqin cooldownin selvitys alkaa koodin ja testien lukemisella. Aiempiin vertailuajoihin viittaava löydös voi johtaa diagnostiikkatyökalun valintaan. Projektimuistia voidaan hakea, jos historiatietoa tarvitaan ja hakuun on lupa. Verkkohaku tulee harkittavaksi, jos paikalliset lähteet eivät riitä.

### Latauspolitiikka

MCP otetaan erikseen käyttöön. Käyttöönotetun integraation oletus on `lazy`. Latauspolitiikka määrittää, milloin palvelimia käytetään. Valintapolitiikka määrittää, miten työkalut poimitaan mallin kontekstiin.

| Strategia | Toiminta |
| --- | --- |
| `eager` | Aktivoi sallitut MCP-työkalut käynnistyksessä määritettyihin kapasiteettirajoihin asti. |
| `lazy` | Valitse tehtävään sopivat työkalut ja avaa tarvittavat yhteydet käytön yhteydessä. |
| `manual` | Anna käyttäjän valita palvelin tai työkalut. Käyttäjän valinta käynnistää tarvittavan löydön ja aktivoinnin. |
| `hybrid` | Aktivoi käynnistyksessä sallittujen perustyökalujen joukko `autoload`-asetuksella ja muut työkalut tarpeen mukaan. |
| `disabled` | Ohita MCP-toiminnot. Sama vaikutus on asetuksella `enabled = false`. |

Ehdotetut asetukset `config.toml`-tiedostoon. GBrainin komento ja työkalun nimi ovat esimerkkejä, jotka tarkistetaan valitusta palvelinversiosta.

```toml
[mcp]
enabled = true
loading_strategy = "lazy"
max_active_servers = 3
max_active_tools = 8
max_tool_schema_tokens = 2400
discovery_cache_ttl = 3600
idle_timeout = 300

[mcp.discovery]
enabled = true
cache_enabled = true
refresh_on_startup = false

[mcp.selection]
strategy = "hybrid"  # rules, hybrid
allow_dynamic_loading = true
max_dynamic_loads = 3

[mcp.servers.gbrain]
enabled = true
autoload = false
transport = "stdio"
command = "gbrain"
args = ["serve"]
categories = ["memory", "knowledge"]
allowed_tools = ["memory_search"]

[mcp.servers.cloudflare]
enabled = false
autoload = false
transport = "streamable-http"
url = "https://example.workers.dev/mcp"
categories = ["research", "external"]
allowed_tools = []
```

`[mcp.discovery].enabled` sallii automaattisen löydön paikallisten vihjeiden perusteella. Käyttäjän valitseman työkalun aktivointi voi edelleen tarvita `tools/list`-kutsun. `refresh_on_startup` on erikseen valittava esilataus. Käyttäjän valintaan perustuvassa tilassa löytö edellyttää käyttäjän toimintaa. Esimerkin HTTP-osoite on paikkamerkki.

Välimuisti sidotaan projektiin, palvelinkonfiguraatioon ja käyttöoikeuksien laajuuteen. `discovery_cache_ttl` ja `idle_timeout` annetaan sekunteina. Välimuisti noudattaa käytössä olevan protokollaversion tallennus- ja voimassaoloehtoja. Palvelin- tai käyttöoikeusmuutos vanhentaa välimuistin, samoin palvelimen lähettämä `notifications/tools/list_changed`, jos asiakkaan käyttämä versio ja palvelin tukevat ilmoituksia. Päivitys tehdään, kun kyseistä palvelinta seuraavan kerran tarvitaan. [MCP:n työkaluspesifikaatio](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)

Palvelinraja koskee samanaikaisia yhteyksiä ja prosesseja. Poista sulkemisen yhteydessä aktiiviset palvelintyökalut mallin seuraavalta kierrokselta, mutta säilytä käyttökelpoinen luettelovälimuisti. Sulje käyttämätön yhteys tai prosessi joutoajan jälkeen ja vapauta ajon resurssit myös virheen tai peruutuksen yhteydessä. Työkaluraja ja skeemojen tokenbudjetti koskevat kerralla mallille näytettäviä MCP-määrittelyjä. Kun raja tulee vastaan, poista vähiten olennainen käyttämätön määrittely tai ilmoita kapasiteettirajasta. [MCP:n yhteystavat](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports)

### Liitos nykyiseen työkalusilmukkaan

- **Rekisteri ja valinta.** Lisää paikallinen MCP-luettelo ja valitsin `core/mcp/`-pakettiin. Kokoa valitut määrittelyt nykyisen `ToolRegistry`n ja työkalusilmukan kautta. Sama osajoukon muodostus voi myöhemmin rajata sisäisten työkalujen kuvauksia.
- **Yhteydet ja kutsut.** Palvelinkohtainen asiakas vastaa listauksesta, kutsuista, aikakatkaisuista ja sulkemisesta. Toteuta ensin `stdio` ja lisää Streamable HTTP toisena yhteystapana. Käytä samaa asiakasta, kun Memory Managerin palvelukohtainen adapteri viittaa konfiguroituun MCP-palvelimeen.
- **Suoritus ja tulokset.** Tarkista aktivoitu työkalutunnus, ajantasainen lupa ja JSON Schema ennen kutsua. Vie tulos nykyiseen tulosten tiivistykseen ja kirjaa kutsu olemassa olevaan audit-lokiin sen ollessa käytössä.

### Mittarit ja hyväksymiskriteerit

Kirjaa traceen löydettyjen, valittujen, aktivoitujen ja kutsuttujen työkalujen lukumäärät, mallille lähetettyjen skeemojen tokenarvio ja valittujen mutta käyttämättä jääneiden työkalujen määrä. Mittaa lisäksi yhteyden avaus- ja kutsulatenssit, onnistumiset, virheluokat sekä välimuistin osumat ja uudelleenlistaukset. Vertaa samoilla tehtävillä eager- ja lazy-tilojen kontekstikustannusta, valintojen osuvuutta ja tehtävän onnistumista. Esimerkiksi sadan 300 tokenin määrittelyn sijaan viisi määrittelyä kuluttaisi arviolta 1 500 tokenia. Käytännön säästö mitataan toteutuneesta mallipyynnöstä.

Tarvelatauksen hyväksymistesteissä paikallinen tehtävä ei käynnistä yhtään MCP-palvelinta. Välimuistin puuttuessa relevantti tehtävä listaa vain tarvitsemansa palvelimen työkalut ja sisältää mallipyynnössä valittujen työkalujen skeemat. Malli voi löytää lisätyökalun kesken tehtävän sallitun budjetin puitteissa. Testaa myös sivutus, vanhentunut ja muuttunut lista, yhteyksien uudelleenkäyttö, joutoajan jälkeinen sulkeminen, kapasiteettirajat sekä poistetun käyttöluvan vaikutus välimuistista löytyvään työkaluun.

## Mahdolliset muistipalvelut

| Tarjoaja tai liitäntätapa | Käyttötarkoitus |
| --- | --- |
| NullMemory | Agentin käyttö ilman pysyvää muistia |
| SQLite | Kevyt paikallinen projektimuisti |
| GBrain | Pitkäaikainen muisti palvelukohtaisen adapterin kautta |
| Mem0 | Tekoälyagenttien muistijärjestelmä |
| Zep | Ajallinen tietograafi ja muisti |
| MCP | Yleinen liitäntätapa ulkoisille muistipalveluille |
| Custom | Käyttäjän oma muistipalvelu yhteisen rajapinnan kautta |

Taulukko sisältää toteutusvaihtoehtoja. Ensimmäinen ulkoisen muistin kokeilu rajataan yhteen tarjoajaan ja pelkkään hakuun.

## Muistimerkinnän elinkaari ja pilvisiirtymä

Anna muistimerkinnälle tunniste, projektitunniste, tyyppi, tiivistelmä ja lähdeviite. Sovi yhteiseen tietomalliin lisäksi valinnaiset haara-, commit- ja ajotunnisteet, luonti- ja päivitysajat, varmuus, tila, arkaluonteisuus, skeemaversio ja sisällön tiiviste. Esimerkkityyppejä ovat arkkitehtuuripäätös, vahvistettu korjaus, testitulos, rajoite ja avoin ongelma. Erota vahvistetut tiedot hypoteeseista ja vanhentuneista merkinnöistä. Käyttäjän ohjeet ja nykyinen lähdekoodi ovat ensisijaisia, kun muistimerkintä on ristiriidassa niiden kanssa.

Poistetun merkinnän pitää poistua hausta, välimuistista ja sen pohjalta rakennetuista indekseistä. Testaa myös varmuuskopiosta palautus ja varmista, että poisto huomioidaan palautuksen jälkeen.

Tarkista tiedonsiirtolupa mallikutsun todellisen kohteen mukaan jokaisella yrityksellä, myös varamalliin siirryttäessä. Kun paikallinen malli vaihtuu pilvimalliin, kokoa konteksti kohteen luvista alkaen uudelleen. Rajaa pois kielletyt muistimerkinnät ja niistä muodostetut tiivistelmät myös aiemmista viesteistä. Erota pilvimuistista hakemisen lupa siitä, saako muistituloksia lähettää pilvimallille. Sama sääntö koskee kaikkia agenttirooleja.

Hyväksyntätestissä paikallinen malli saa sallittua projektimuistia ja sen jälkeen tapahtuva varamallikutsu pilveen saa vain kohteelle sallittua sisältöä. Testaa projektien eristys sekä poistettu muistimerkintä myös varmuuskopiosta palautuksen jälkeen.

## Muistin konfiguraatioesimerkki

Alla on ehdotus `config.toml`-asetuksiksi tulevaa toteutusta varten. `[memory]` määrittää muistin yhteiset asetukset, ja `provider` valitsee käytettävän tarjoajan.

```toml
[memory]
enabled = false
provider = "sqlite"  # none, sqlite, gbrain
max_context_tokens = 4096
max_results = 10
project_isolation = true
allow_cloud_context = false
fail_open = true

[memory.providers.sqlite]
path = "~/.local/share/coding-agent/memory.db"

[memory.providers.gbrain]
server = "gbrain"
```

Paikallinen SQLite käyttää esimerkissä kotihakemiston tietokantaa, jossa muistimerkinnät rajataan projektiin. `max_results` rajaa haun tulosten määrää ja `max_context_tokens` mallin kontekstiin lisättävän muistisisällön kokoa. `fail_open = true` antaa agentin jatkaa ilman muistia palveluvirheen jälkeen. Käyttöoikeudet, projektieristys ja pilveen lähettämisen esto ovat voimassa myös virhetilanteissa.

GBrain-esimerkissä käyttäjä asentaa MCP-asennuslisän ja GBrainin erikseen, valitsee `provider = "gbrain"` ja ottaa muistin käyttöön asetuksella `enabled = true`. `server = "gbrain"` viittaa yllä olevaan MCP-palvelinkonfiguraatioon. Työkaluluvat määritetään erikseen.

## SHL:stä sovellettavat ratkaisut

- SHL:n `TranslationProvider` määrittelee yhteisen rajapinnan ja `LocalTranslatorAdapter` muuntaa palvelukohtaisen vastauksen yhteiseen tulosmuotoon. MCP:ssä sama malli sopii yhteyden elinkaaren, työkalujen listauksen ja kutsujen kapselointiin. Tulos säilyttää palvelimen ja työkalun tunnisteet sekä kutsun tilan. SHL:n lähteet ovat `shl/engine/translation/providers/base.py` ja `providers/local_translator.py`.
- SHL:n `MemoryManager` alustaa konfiguroidun palvelun vasta tarvittaessa ja erottaa haun tallennuksesta. Sen `ensure_space()` voi alustuksessa luoda tilan ja tallentaa tunnisteen konfiguraatioon. MCP:ssä projektin muistitila tulee luotetusta konfiguraatiosta ja hakukäyttö ei saa luoda tilaa tai tehdä muita kirjoituksia. GBrain on esimerkki erikseen käyttöön otettavasta muistipalvelusta. SHL:n lähde on `shl/engine/translation/memory/memory_manager.py`.
- SHL:n `router.py` luokittelee palveluvirheitä ja ohittaa tilapäisesti poissa käytöstä olevia tarjoajia. MCP:ssä vastaava rajaus tehdään palvelinkohtaisesti. Aikakatkaisu voi tulla palvelimen tekemän kirjoituksen jälkeen, joten ensimmäisessä versiossa vältetään automaattisia uusintakutsuja ja siirtymistä toiseen palvelimeen.
- Suoraan siirrettävää SHL-koodia on vähän. Käännöspyyntö, kieliparivälimuistit ja MyMemory-asiakas kuuluvat käännösalaan. Coding-agentissa suoraan hyödynnettäviä osia ovat [työkalurekisteri](../../src/coding_agent/core/tools/registry.py), [tulosten tiivistys](../../src/coding_agent/core/tools/result.py) ja [audit-loki](../../src/coding_agent/core/audit.py). Rekisterin nykyinen argumenttivalidointi kattaa vain perustarkistuksia, ja lokitus voi sisältää argumenttien tiivistelmän ja poikkeuksen tekstiä. MCP tarvitsee työkalun syöteskeeman validoinnin ja rajatun audit-sisällön.

## Toteutusjärjestys

1. **Asennuslisä ja asetukset.** Lisää `mcp`-asennuslisä ja lataa sen riippuvuudet vasta, kun integraatio otetaan käyttöön. Määritä palvelinkohtainen konfiguraatio, projektikohtainen sallittujen työkalujen lista sekä rajat yhteyden muodostukselle, työkalujen listaukselle ja kutsuille. Testaa tavallinen asennus ja oletuksena pois kytketty tila.
2. **Paikallinen `stdio`-kokeilu.** Toteuta konfiguroitava adapteri ja liitä yksi erikseen sallittu, vain lukeva työkalu rekisteriin. Käytä palvelinkohtaisia nimiä ja estä törmäykset olemassa olevien työkalujen kanssa. Tarkista syöteskeema ja lupa ennen kutsua. Rajaa palvelinprosessille annettava ympäristö ja tiedostopääsy. Pelkkä `stdio`-yhteys ei eristä prosessia projektin ulkopuolisista tiedostoista. Testaa luvan puuttuminen, nimien törmäys, aikakatkaisu, prosessin sulkeminen ja agentin ajon jatkuminen palvelinvirheen jälkeen.
3. **Projektieristys ja auditointi.** Sido yhteydet, välimuistit ja muistipalvelun tunnisteet projektiin. Käsittele palvelimen työkalukuvaukset ja vastaukset ulkoisena datana. Kirjaa käyttöoikeuspäätös, projekti, palvelin, työkalu, kohde, kesto ja lopputulos olemassa olevaan audit-lokiin sen ollessa käytössä. Rajaa kutsujen sisältö ja palvelimen virhetekstit pois lokista. Testaa eristys kahdella projektilla, jotka käyttävät samaa palvelinta.
4. **Tarvelataus.** Rajaa ensin `stdio`-kokeilun mallille näkyvät määrittelyt paikallisen luettelon ja sääntövalinnan perusteella. Lisää välimuisti, yhteyksien elinkaari ja mittarit. Lisää sen jälkeen mallin mahdollisuus pyytää työkaluja kesken tehtävän.
5. **Valinnainen Streamable HTTP.** Lisää erikseen määritettävät kohdeosoitteet. Estä projektidatan siirto oletuksena ja näytä käyttäjälle kohde sekä lähetettävät tietoluokat ennen luvan antamista. Tarkista lupa ja suodata salaisuudet ennen lähetystä. Sovella samaa tiedonsiirtopolitiikkaa myös paikalliseen `stdio`-palvelimeen, jos se välittää tietoa pilveen. Testaa HTTP-yhteys paikallisella testipalvelimella sekä estetty tiedonsiirto ja lokien suodatus.
6. **Valinnainen muistipalvelu.** Kokeile GBrainia tai muuta sopivaa tarjoajaa ensin pelkällä haulla. Lisää tallennus omalla luvallaan ja varmista, että työkalukutsun argumentit eivät voi vaihtaa projektin muistitilaa. Testaa, että haku ei luo muistitilaa, kirjoitus estyy ilman lupaa ja aikakatkaisu ei käynnistä kirjoitusta uudelleen.
7. **Muistimerkinnät ja mallin kohde.** Toteuta [muistimerkinnän elinkaari ja pilvisiirtymän tarkistukset](#muistimerkinnän-elinkaari-ja-pilvisiirtymä). Varmista kohdekohtainen kontekstin muodostus ennen kuin muistisisältö voidaan ottaa käyttöön pilvimallille.
