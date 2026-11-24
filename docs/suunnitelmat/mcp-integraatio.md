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
```

**Memory Manager** soveltaa käyttöoikeuksia, projektieristystä ja kontekstibudjettia ennen muistipalvelun kutsua ja ennen tulosten lisäämistä mallin kontekstiin. Orkestrointi, reititys ja roolit käyttävät muistia kontekstikerroksen kautta.

**Memory Provider Interface** tarjoaa yhteisen rajapinnan muistihakuun ja tallennukseen. NullMemory edustaa tilaa, jossa pysyvää muistia ei käytetä. SQLite toimii paikallisesti. GBrain voidaan liittää palvelukohtaisella adapterilla yleisen MCP-yhteyden kautta, kuten alla olevassa TOML-esimerkissä. MCP-yhteyttä käyttävät tarjoajat edellyttävät erikseen asennettavaa `mcp`-lisää ja nimenomaista käyttöönottoa.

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
transport = "stdio"
command = "gbrain"
args = ["serve"]
```

Paikallinen SQLite käyttää esimerkissä kotihakemiston tietokantaa, jossa muistimerkinnät rajataan projektiin. `max_results` rajaa haun tulosten määrää ja `max_context_tokens` mallin kontekstiin lisättävän muistisisällön kokoa. `fail_open = true` antaa agentin jatkaa ilman muistia palveluvirheen jälkeen. Käyttöoikeudet, projektieristys ja pilveen lähettämisen esto ovat voimassa myös virhetilanteissa.

GBrain-esimerkissä käyttäjä asentaa MCP-asennuslisän ja GBrainin erikseen, valitsee `provider = "gbrain"` ja ottaa muistin käyttöön asetuksella `enabled = true`. Palvelimen käynnistyskomento on esimerkin oletus, joka tarkistetaan valitun GBrain-version mukaan. Työkaluluvat määritetään erikseen.

## SHL:stä sovellettavat ratkaisut

- SHL:n `TranslationProvider` määrittelee yhteisen rajapinnan ja `LocalTranslatorAdapter` muuntaa palvelukohtaisen vastauksen yhteiseen tulosmuotoon. MCP:ssä sama malli sopii yhteyden elinkaaren, työkalujen listauksen ja kutsujen kapselointiin. Tulos säilyttää palvelimen ja työkalun tunnisteet sekä kutsun tilan. SHL:n lähteet ovat `shl/engine/translation/providers/base.py` ja `providers/local_translator.py`.
- SHL:n `MemoryManager` alustaa konfiguroidun palvelun vasta tarvittaessa ja erottaa haun tallennuksesta. Sen `ensure_space()` voi alustuksessa luoda tilan ja tallentaa tunnisteen konfiguraatioon. MCP:ssä projektin muistitila tulee luotetusta konfiguraatiosta ja hakukäyttö ei saa luoda tilaa tai tehdä muita kirjoituksia. GBrain on esimerkki erikseen käyttöön otettavasta muistipalvelusta. SHL:n lähde on `shl/engine/translation/memory/memory_manager.py`.
- SHL:n `router.py` luokittelee palveluvirheitä ja ohittaa tilapäisesti poissa käytöstä olevia tarjoajia. MCP:ssä vastaava rajaus tehdään palvelinkohtaisesti. Aikakatkaisu voi tulla palvelimen tekemän kirjoituksen jälkeen, joten ensimmäisessä versiossa vältetään automaattisia uusintakutsuja ja siirtymistä toiseen palvelimeen.
- Suoraan siirrettävää SHL-koodia on vähän. Käännöspyyntö, kieliparivälimuistit ja MyMemory-asiakas kuuluvat käännösalaan. Coding-agentissa suoraan hyödynnettäviä osia ovat [työkalurekisteri](../../src/coding_agent/core/tools/registry.py), [tulosten tiivistys](../../src/coding_agent/core/tools/result.py) ja [audit-loki](../../src/coding_agent/core/audit.py). Rekisterin nykyinen argumenttivalidointi kattaa vain perustarkistuksia, ja lokitus voi sisältää argumenttien tiivistelmän ja poikkeuksen tekstiä. MCP tarvitsee työkalun syöteskeeman validoinnin ja rajatun audit-sisällön.

## Toteutusjärjestys

1. **Asennuslisä ja asetukset.** Lisää `mcp`-asennuslisä ja lataa sen riippuvuudet vasta, kun integraatio otetaan käyttöön. Määritä palvelinkohtainen konfiguraatio, projektikohtainen sallittujen työkalujen lista sekä rajat yhteyden muodostukselle, työkalujen listaukselle ja kutsuille. Testaa tavallinen asennus ja oletuksena pois kytketty tila.
2. **Paikallinen `stdio`-kokeilu.** Toteuta konfiguroitava adapteri ja liitä yksi erikseen sallittu, vain lukeva työkalu rekisteriin. Käytä palvelinkohtaisia nimiä ja estä törmäykset olemassa olevien työkalujen kanssa. Tarkista syöteskeema ja lupa ennen kutsua. Rajaa palvelinprosessille annettava ympäristö ja tiedostopääsy. Pelkkä `stdio`-yhteys ei eristä prosessia projektin ulkopuolisista tiedostoista. Testaa luvan puuttuminen, nimien törmäys, aikakatkaisu, prosessin sulkeminen ja agentin ajon jatkuminen palvelinvirheen jälkeen.
3. **Projektieristys ja auditointi.** Sido istunnot, välimuistit ja muistipalvelun tunnisteet projektiin. Käsittele palvelimen työkalukuvaukset ja vastaukset ulkoisena datana. Kirjaa käyttöoikeuspäätös, projekti, palvelin, työkalu, kohde, kesto ja lopputulos olemassa olevaan audit-lokiin sen ollessa käytössä. Rajaa kutsujen sisältö ja palvelimen virhetekstit pois lokista. Testaa eristys kahdella projektilla, jotka käyttävät samaa palvelinta.
4. **Valinnainen Streamable HTTP.** Lisää erikseen määritettävät kohdeosoitteet. Estä projektidatan siirto oletuksena ja näytä käyttäjälle kohde sekä lähetettävät tietoluokat ennen luvan antamista. Tarkista lupa ja suodata salaisuudet ennen lähetystä. Sovella samaa tiedonsiirtopolitiikkaa myös paikalliseen `stdio`-palvelimeen, jos se välittää tietoa pilveen. Testaa HTTP-yhteys paikallisella testipalvelimella sekä estetty tiedonsiirto ja lokien suodatus.
5. **Valinnainen muistipalvelu.** Kokeile GBrainia tai muuta sopivaa tarjoajaa ensin pelkällä haulla. Lisää tallennus omalla luvallaan ja varmista, että työkalukutsun argumentit eivät voi vaihtaa projektin muistitilaa. Testaa, että haku ei luo muistitilaa, kirjoitus estyy ilman lupaa ja aikakatkaisu ei käynnistä kirjoitusta uudelleen.
