# Inferenssipalvelimien yhteensopivuus, arviointijärjestelmä ja yhteisölähtöinen arkkitehtuuri

**Projekti:** coding-agent  
**Päivämäärä:** 25.11.2026  
**Tila:** Suunnitelma  
**Lisenssi:** AGPL  
**Tyyppi:** Arkkitehtuuri ja jatkokehitys

## 1. Tausta

Coding-agentin tavoitteena on tarjota avoimen lähdekoodin koodausagentti, joka pystyy hyödyntämään paikallisia kielimalleja, lähiverkon inferenssipalvelimia sekä ulkoisia tekoälypalveluita.

Nykyinen arkkitehtuuri sisältää jo useita jatkokehitystä tukevia ominaisuuksia:

- Konfiguraatiopohjainen provider-järjestelmä.
- OpenAI-yhteensopivat API-rajapinnat.
- Roolipohjainen agenttiarkkitehtuuri.
- Providerien reititys.
- Cooldown ja failover.
- Virheiden normalisointi.
- Turvalliset HTTP-apurit.
- JSONL-trace- ja audit-lokit.
- Diff- ja edit-toimintatilat.
- Compare-runs-vertailutestit.

Näiden ominaisuuksien pohjalta voidaan laajentaa järjestelmää ilman, että nykyistä arkkitehtuuria tarvitsee tarpeettomasti korvata.

## 2. Yhteisölähtöinen suunnitteluperiaate

Coding-agentia kehitetään avoimen lähdekoodin yhteisölle, ei yksittäisen kehittäjän tai laitteistokokoonpanon tarpeisiin.

Kehittäjän oma työasema toimii yhtenä testausympäristönä, mutta se ei määritä järjestelmän arkkitehtuuria.

Keskeiset suunnitteluperiaatteet:

- Laitteistoriippumattomuus.
- Inferenssimoottoririippumattomuus.
- Palveluntarjoajariippumattomuus.
- Konfiguraatiolähtöisyys.
- Siirrettävyys.
- Laajennettavuus.
- Valinnaiset integraatiot.
- Käyttäjän päätäntävalta.
- Yksityisyys ja tietoturva.
- Käyttökustannusten hallinta.

Paikalliset, lähiverkossa toimivat, pilvipohjaiset ja hybridimuotoiset suoritusympäristöt ovat tasavertaisia vaihtoehtoja.

Yksittäinen inferenssimoottori tai kaupallinen palvelu ei saa muodostua järjestelmän ytimen pakolliseksi riippuvuudeksi.

## 3. Dokumentaation kielilinjaus

Projektin kehitysdokumentaation ensisijainen kieli on suomi.

Lähdekoodi, tunnisteet, koodikommentit ja docstringit kirjoitetaan englanniksi.

Muiden kielten dokumentaatiotuki toteutetaan tarpeen mukaan projektin ja yhteisön kehittyessä.

Monikielisen dokumentaation ylläpito ei saa tässä kehitysvaiheessa muodostua ydintoiminnallisuuden kehittämisen esteeksi.

## 4. Paikallisten inferenssipalvelimien laajentaminen

Ollama on yksi tuettu inferenssipalvelin, ei coding-agentin arkkitehtuurin perusta.

Mahdollisia tuettavia inferenssipalvelimia:

| Inferenssipalvelin | Rajapinta | Prioriteetti |
|---|---|---|
| Ollama | OpenAI / natiivi | Nykyinen |
| llama.cpp | OpenAI-yhteensopiva | Korkea |
| LocalAI | OpenAI-yhteensopiva | Korkea |
| vLLM | OpenAI-yhteensopiva | Korkea |
| SGLang | OpenAI-yhteensopiva | Korkea |
| LM Studio | OpenAI-yhteensopiva | Normaali |
| KoboldCpp | OpenAI-yhteensopiva | Normaali |
| TabbyAPI | OpenAI-yhteensopiva | Normaali |
| Xinference | OpenAI-yhteensopiva | Normaali |
| Text Generation WebUI | OpenAI-yhteensopiva | Normaali |
| Jan | OpenAI-yhteensopiva | Normaali |
| TensorRT-LLM | Palvelinkerroksesta riippuva | Myöhemmin |

Prioriteetit ovat alustavia kehitysehdotuksia. Rajapintojen todellinen yhteensopivuus vahvistetaan testeillä.

Coding-agent ei vastaa inferenssipalvelimien asentamisesta, mallien suorittamisesta tai näytönohjainten hallinnasta.

Inferenssipalvelin vastaa omasta laitteistostaan ja mallien suorittamisesta.

## 5. Yhtenäinen provider-arkkitehtuuri

Tavoitteena on käyttää mahdollisimman pitkälle yhteistä OpenAI-yhteensopivaa sovitinta.

```text
Coding Agent
    |
Provider Router
    |
Provider Capabilities
    |
Protocol Adapter
    |
    +-- Local endpoints
    +-- LAN endpoints
    +-- Cloud endpoints
```

Palvelimen sijainti ja API-protokolla käsitellään erillisinä ominaisuuksina.

Uutta palveluntarjoajaa varten ei lähtökohtaisesti kirjoiteta omaa sovitinta, jos yhteinen rajapinta riittää.

Erillinen sovitin toteutetaan silloin, kun palvelun protokolla tai toiminnallisuus sitä edellyttää.

### 5.1 Konfiguraatio

[TOML-esimerkki](../examples/inference-servers.toml) kattaa llama.cpp:n, LocalAI:n, vLLM:n ja SGLangin. [Käyttöönotto ja yhteensopivuustestit](../fi/konfiguraatio.md#paikalliset-inferenssipalvelimet) kuvaavat mallin tunnisteen, localhost- ja LAN-osoitteet sekä tarjoajan valinnan rooliketjuun.

Portteja, mallien tunnisteita tai palvelinten osoitteita ei kovakoodata järjestelmän ytimeen.

### 5.2 Mahdolliset sovittimet

Looginen tavoiterakenne:

```text
providers/
    base.py
    openai_compatible.py
    capabilities.py
    discovery.py
    registry.py
```

Mahdolliset myöhemmät natiivit sovittimet:

```text
    ollama_native.py
    anthropic.py
    gemini.py
```

Hakemistorakenne on ehdotus. Nykyiset moduulit kartoitetaan ennen uusien moduulien toteuttamista.

## 6. Providerien ominaisuuksien tunnistaminen

OpenAI-yhteensopivuus ei tarkoita kaikkien ominaisuuksien täydellistä yhteensopivuutta.

Providerien ja mallien ominaisuuksia tulee voida tunnistaa erikseen.

| Ominaisuus | Käyttötarkoitus |
|---|---|
| Chat completions | Perustoiminnallisuus |
| Streaming | Reaaliaikainen vastaus |
| Tool calling | Agentin työkalut |
| Parallel tool calling | Rinnakkaiset työkalukutsut |
| Structured outputs | Rakenteelliset vastaukset |
| JSON schema | Vastausten validointi |
| Model discovery | Mallien listaus |
| Usage reporting | Tokenien seuranta |
| Cost reporting | Kustannusten seuranta |
| Reasoning | Päättelyasetukset |
| Context limits | Kontekstin hallinta |
| Health check | Käytettävyyden seuranta |

Ominaisuuden tila voi olla:

- Tuettu.
- Ei tuettu.
- Tuntematon.

Mahdollinen tietorakenne:

```python
from dataclasses import dataclass


@dataclass
class ProviderCapabilities:
    chat_completions: bool | None = None
    streaming: bool | None = None
    tool_calling: bool | None = None
    parallel_tool_calling: bool | None = None
    structured_outputs: bool | None = None
    json_schema: bool | None = None
    model_discovery: bool | None = None
    usage_reporting: bool | None = None
    cost_reporting: bool | None = None
    reasoning: bool | None = None
```

Ominaisuustietoja voidaan saada:

- Käyttäjän konfiguraatiosta.
- Providerin ilmoittamista metatiedoista.
- Mallikohtaisista metatiedoista.
- Valinnaisista yhteensopivuustesteistä.
- Aikaisemmin vahvistetuista havainnoista.

Pelkkä `/v1/models`-rajapinta ei riitä kaikkien ominaisuuksien tunnistamiseen.

Automaattiset testipyynnöt eivät saa aiheuttaa käyttäjälle odottamattomia kustannuksia.

## 7. Ominaisuuskohtainen reititys

Provider Routeria voidaan laajentaa huomioimaan tehtävän edellyttämät ominaisuudet.

Esimerkiksi:

| Rooli | Mahdollinen vaatimus |
|---|---|
| Planner | Rakenteellinen JSON-vastaus |
| Coder | Riittävä konteksti ja koodintuotanto |
| Reviewer | Koodin analysointi |
| Tester | Työkalukutsut |
| Tool loop | Tool calling |
| Evaluation judge | Rakenteellinen pisteytys |

Reitityksessä huomioidaan:

- Käyttäjän määrittämä prioriteetti.
- Providerin käytettävyys.
- Mallin ominaisuudet.
- Kontekstirajoitukset.
- Cooldown.
- Kiintiöt.
- Kustannusrajat.
- Tietosuojapolitiikka.

Tuntematonta ominaisuutta ei automaattisesti tulkita tuetuksi tai tukemattomaksi.

## 8. Cerebras-provider

Cerebras on ulkoinen inferenssipalvelu, joka tarjoaa OpenAI-yhteensopivan rajapinnan.

Sen keskeinen kiinnostuksen kohde on suuri tokenien tuotantonopeus.

Cerebras voidaan ottaa mukaan valinnaisena providerina.

```toml
[providers.cerebras]
base_url = "https://api.cerebras.ai/v1"
api_key_env = "CEREBRAS_API_KEY"
model = "qwen-3.8-27b"
timeout = 120
```

Konfiguraatiokentät ja mallin saatavuus tarkistetaan ennen käyttöönottoa.

Erillistä Cerebras SDK:ta ei lisätä pakolliseksi riippuvuudeksi, mikäli yhteinen OpenAI-sovitin riittää.

### 8.1 Testattavat ominaisuudet

- Chat completions.
- Streaming.
- Tool calling.
- Structured outputs.
- Reasoning.
- Tokenien raportointi.
- Kustannusten raportointi.
- HTTP 429 -virheiden käsittely.
- Retry-After.
- Cooldown.
- Failover.
- Diff- ja edit-toimintatilat.

### 8.2 Mallien arviointi

Alustavia testattavia malleja:

- Qwen 3.8 27B.
- GPT-OSS 120B.

Mallien soveltuvuutta eri agenttirooleihin ei päätellä pelkästään valmistajan benchmark-tuloksista.

Saatavuus, hinnoittelu ja käyttökiintiöt tarkistetaan ajantasaisesta dokumentaatiosta.

Cerebrasia ei oletusarvoisesti luokitella pysyvästi maksuttomaksi provideriksi.

## 9. Evaluation & Benchmark Framework

OpenRouterin Ori Eval tarjoaa hyödyllisen vertailukohdan coding-agentin oman arviointijärjestelmän kehittämiseen.

Keskeinen periaate:

> Julkinen benchmark ei vastaa oman sovelluksen todellista työkuormaa.

Coding-agentin mallien ja providerien soveltuvuutta arvioidaan todellisilla koodausagentin tehtävillä.

Nykyinen compare-runs-järjestelmä toimii jatkokehityksen perustana.

Ori Evalia ei lisätä pakolliseksi riippuvuudeksi.

Arviointijärjestelmä säilytetään Python-pohjaisena ja provider-riippumattomana.

### 9.1 Arvioinnin kohteet

- Kielimallit.
- Providerit.
- Inferenssipalvelimet.
- Agenttiroolit.
- Promptit.
- Diff-tila.
- Edit-tila.
- Tool loop.
- Orkestrointi.
- Reitityspolitiikat.
- Virheenkäsittely.
- Kontekstin muodostaminen.

### 9.2 Deterministinen arviointi

Ensisijainen arviointitapa perustuu objektiivisesti tarkistettaviin tuloksiin.

- JSON-validointi.
- JSON Schema -validointi.
- Diff-validointi.
- Git-operaatioiden onnistuminen.
- Työkalukutsujen tarkistaminen.
- Yksikkötestien läpäisy.
- Integraatiotestien läpäisy.
- Staattinen koodianalyysi.
- Syntaksin oikeellisuus.
- Odotettujen tiedostomuutosten tarkistaminen.

Pakollisen hyväksymiskriteerin epäonnistumista ei saa korvata hyvillä laatupisteillä.

### 9.3 Valinnainen LLM-tuomari

Toista kielimallia voidaan käyttää laadulliseen arviointiin.

Arviointikohteita:

- Koodin ylläpidettävyys.
- Luettavuus.
- Arkkitehtuurin noudattaminen.
- Ohjeiden noudattaminen.
- Tarpeettomien muutosten välttäminen.
- Ratkaisun tarkoituksenmukaisuus.

LLM-tuomari voi käyttää paikallista tai ulkoista provideria.

Tuomarin arvio ei korvaa deterministisiä testejä.

Tuomarin malli, prompti ja arviointikriteerit tallennetaan tulosten yhteyteen.

### 9.4 Pisteytysjärjestelmä

Alustava esimerkki:

| Arviointikohde | Pisteet |
|---|---:|
| Koodin toiminnallisuus | 30 |
| Testien läpäisy | 25 |
| Diff- ja edit-oikeellisuus | 15 |
| Ohjeiden noudattaminen | 10 |
| Työkalukutsujen oikeellisuus | 10 |
| Suoritusnopeus | 5 |
| Kustannustehokkuus | 5 |
| **Yhteensä** | **100** |

Painotukset ovat konfiguroitavia.

Tehtävään soveltumattomia mittareita ei tulkita automaattisesti epäonnistumisiksi.

Laatu, nopeus ja kustannukset raportoidaan myös erillisinä mittareina.

## 10. Suorituskyvyn mittaaminen

Arviointiajoista voidaan kerätä:

- Kokonaissuoritusaika.
- Ensimmäisen tokenin viive.
- Tokenia sekunnissa.
- Syötetokenit.
- Tulostokenit.
- Välimuistista hyödynnetyt tokenit.
- API-kutsujen määrä.
- Retry-yritykset.
- Failover-tapahtumat.
- Työkalukutsujen määrä.
- Kustannukset.
- Testien läpäisyprosentti.
- Onnistuneet ja epäonnistuneet tehtävät.

Puuttuvaa kustannus- tai tokenitietoa ei merkitä nollaksi.

Paikallisen inferenssin API-kustannus ja todellinen infrastruktuurikustannus käsitellään erillisinä asioina.

Laitteistokohtainen telemetria voi olla valinnainen lisäominaisuus, mutta se ei kuulu provider-arkkitehtuurin pakollisiin vaatimuksiin.

## 11. Inferenssipalvelimien vertailu

Compare-runs-järjestelmää voidaan hyödyntää myös inferenssipalvelimien vertailussa.

| Mittari | Ollama | llama.cpp | LocalAI | vLLM | SGLang |
|---|---|---|---|---|---|
| Diff-tila | — | — | — | — | — |
| Edit-tila | — | — | — | — | — |
| Streaming | — | — | — | — | — |
| Tool calling | — | — | — | — | — |
| JSON-validointi | — | — | — | — | — |
| Tokenia/s | — | — | — | — | — |
| Suoritusaika | — | — | — | — | — |
| Testien läpäisy | — | — | — | — | — |

Vertailukelpoisuutta varten tallennetaan mahdollisuuksien mukaan:

- Mallin tarkka tunniste ja versio.
- Kvantisointi.
- Konteksti-ikkuna.
- Generointiparametrit.
- Inferenssipalvelimen versio.
- Käytetty chat template.
- Tehtävä ja lähtötilanne.
- Agentin versio.
- Käytetty konfiguraatio.
- Toistettujen ajojen määrä.

Saman mallin käyttäminen ei yksin takaa vertailukelpoisuutta, mikäli palvelimien generointiasetukset poikkeavat toisistaan.

## 12. Regressiotestaus

Jokaisesta havaitusta virheestä pyritään muodostamaan toistettava regressiotesti.

| Havaittu ongelma | Regressiotesti |
|---|---|
| HTTP 429 | Rate limit -käsittely |
| Retry-After | Odotusajan noudattaminen |
| Circuit breaker | Cooldownin käynnistyminen |
| Provider ei vastaa | Failover |
| Virheellinen diff | Diff-validointi |
| Virheellinen JSON | Rakenteellinen validointi |
| Epäonnistunut edit | Korjausyritys |
| Virheellinen työkalukutsu | Tool call -validointi |
| Tukematon API-parametri | Capability-validointi |
| Katkennut streaming | Virheenkäsittely |
| Kontekstirajan ylitys | Kontekstin hallinta |

Aikaisempien compare-runs-testisarjojen, mukaan lukien 1.17-testisarjan, havaintoja voidaan hyödyntää regressiotestien muodostamisessa.

Jo olemassa olevia regressiotestejä ei toteuteta uudelleen.

## 13. Arviointijärjestelmän mahdollinen rakenne

```text
evaluation/
    runner.py
    metrics.py
    assertions.py
    scoring.py
    judge.py
    regression.py
    report.py
    config.py

evals/
    planner.toml
    coder.toml
    reviewer.toml
    tool_loop.toml
    diff.toml
    edit.toml
    failover.toml
```

Mahdolliset CLI-komennot:

```bash
coding-agent eval run
coding-agent eval compare
coding-agent eval report
coding-agent eval regression
```

Ennen uusien komentojen toteuttamista selvitetään, voidaanko nykyisiä compare-runs-komentoja laajentaa.

Taaksepäin yhteensopivuus säilytetään mahdollisuuksien mukaan.

## 14. Turvallisuus ja yksityisyys

Nykyisiä turvallisia HTTP-apureita ja virhenormalisointia hyödynnetään kaikissa uusissa integraatioissa.

Vaatimukset:

- API-avaimia ei tallenneta trace- tai audit-lokeihin.
- API-avaimet luetaan turvallisesti konfiguroiduista lähteistä.
- Paikalliset ja lähiverkon endpointit käsitellään erillisen turvallisuuspolitiikan mukaisesti.
- Ulkoisten palveluiden HTTPS-vaatimukset säilytetään.
- Automaattinen palvelinten tunnistaminen ei ohita verkkoturvallisuusrajoituksia.
- Lähdekoodia ei lähetetä ulkoiselle providerille vastoin käyttäjän politiikkaa.
- Paikallisesta providerista ei siirrytä automaattisesti pilvipalveluun ilman siihen annettua lupaa.
- Arviointitehtävät suoritetaan eristetyssä testiympäristössä.
- Arviointijärjestelmässä on kustannus- ja suoritusrajat.
- Ulkoisten mallien vastauksia käsitellään epäluotettavana datana.

Täysin paikallinen käyttö säilytetään mahdollisena ilman pakollisia ulkoisia palveluita.

## 15. Testausstrategia

### 15.1 Yksikkötestit

Yksikkötestien tulee toimia ilman:

- Näytönohjainta.
- Ollamaa.
- Ulkoisia inferenssipalvelimia.
- API-avaimia.
- Internetyhteyttä.

### 15.2 Integraatiotestit

Integraatiotesteissä voidaan käyttää simuloituja API-palvelimia.

Testattavia tilanteita:

- OpenAI-yhteensopivat vastaukset.
- Provider-kohtaiset poikkeamat.
- Streaming.
- Virheelliset vastaukset.
- HTTP-virheet.
- Tool calling.
- Capability discovery.
- Cooldown ja failover.

### 15.3 Todelliset yhteensopivuustestit

Todellisia inferenssipalvelimia käyttävät testit ovat valinnaisia.

Testit voidaan suorittaa erikseen paikallisissa, LAN- ja pilviympäristöissä.

Maksulliset testit edellyttävät käyttäjän nimenomaista käyttöönottoa.

## 16. Toteutusvaiheet

### Vaihe A – Nykytilan kartoitus

- [ ] Kartoita nykyinen provider-arkkitehtuuri.
- [ ] Tarkista nykyinen konfiguraatioskeema.
- [ ] Kartoita nykyiset capability-ominaisuudet.
- [ ] Kartoita compare-runs-toiminnallisuus.
- [ ] Tunnista puuttuvat ominaisuudet.
- [ ] Vältä päällekkäisiä toteutuksia.

### Vaihe B – Provider-yhteensopivuus

- [x] Lisää oletuksena tyhjä `[agent].lan_allowlist`. Yksittäiset yksityiset IPv4- ja IPv6 ULA -osoitteet voidaan sallia tarjoajien ja poolisolmujen mallipyynnöille sekä tarjoajien mallilistauksille. [Konfiguraatio ja esimerkki](../fi/konfiguraatio.md#lan-inferenssipalvelimet)

- [ ] Yhtenäistä OpenAI-yhteensopivan rajapinnan käyttö.
- [x] Lisää konfiguraatioesimerkit llama.cpp:lle, LocalAI:lle, vLLM:lle ja SGLangille.
- [x] Lisää simuloidut HTTP-sopimustestit ja valinnaiset ajot oikeita palvelimia vastaan. Varmennus kattaa mallilistauksen ja tavallisen chat-vastauksen.
- [ ] Testaa llama.cpp.
- [ ] Testaa LocalAI.
- [ ] Testaa vLLM.
- [ ] Testaa SGLang.
- [ ] Testaa muut palvelimet yhteisön tarpeiden mukaan.
- [ ] Dokumentoi vahvistettu yhteensopivuus.

### Vaihe C – Capability discovery

- [x] Korjaa reitittimen ennenaikainen keskeytys. Yhteensopiva poolisolmu voidaan valita, vaikka rooliketjun kaikki tarjoajat karsiutuvat ominaisuusvaatimusten tai poissulun vuoksi.

- [ ] Määrittele yhteinen ominaisuustietorakenne.
- [ ] Toteuta provider- ja mallikohtaiset ominaisuustiedot.
- [ ] Hyödynnä nykyistä mallien tunnistamista.
- [ ] Toteuta ominaisuustietojen välimuisti.
- [ ] Toteuta valinnaiset yhteensopivuustestit.
- [ ] Laajenna reititystä ominaisuuksien perusteella.

### Vaihe D – Cerebras

- [ ] Tarkista API-yhteensopivuus.
- [ ] Lisää konfiguraatioesimerkki.
- [ ] Tarkista mallien saatavuus.
- [ ] Testaa virhenormalisointi.
- [ ] Testaa cooldown ja failover.
- [ ] Suorita diff- ja edit-vertailut.
- [ ] Dokumentoi kustannukset ja rajoitukset.

### Vaihe E – Evaluation Framework

- [ ] Laajenna compare-runs-järjestelmää.
- [ ] Toteuta deterministiset arviointikriteerit.
- [ ] Toteuta konfiguroitava pisteytys.
- [ ] Toteuta yhtenäinen mittaritietorakenne.
- [ ] Toteuta vertailuraportit.
- [ ] Toteuta regressiovertailu.
- [ ] Toteuta valinnainen LLM-tuomari.

### Vaihe F – Dokumentaatio ja yhteisö

- [ ] Dokumentoi providerien lisääminen.
- [ ] Dokumentoi inferenssipalvelimien yhteensopivuus.
- [ ] Dokumentoi arviointitestien kirjoittaminen.
- [ ] Dokumentoi turvallisuuspolitiikat.
- [ ] Dokumentoi paikallinen ja hybridikäyttö.
- [ ] Mahdollista yhteisön tuottamat yhteensopivuustulokset.
- [ ] Laajenna dokumentaation kielitukea tarpeen mukaan.

## 17. Hyväksymiskriteerit

Suunnitelman tavoitteet katsotaan saavutetuiksi, kun:

1. Uusi OpenAI-yhteensopiva inferenssipalvelin voidaan ottaa käyttöön ilman lähdekoodimuutoksia, mikäli sen ominaisuudet ovat yhteensopivia.
2. Providerien ja mallien ominaisuudet voidaan määrittää tai tunnistaa.
3. Reititys huomioi tehtävän edellyttämät ominaisuudet.
4. Nykyinen cooldown-, failover- ja virheenkäsittely toimii uusien providerien kanssa.
5. Arviointijärjestelmä toimii sekä paikallisilla että ulkoisilla malleilla.
6. Arviointitulokset ovat mahdollisimman toistettavia.
7. Deterministiset testit ovat ensisijaisia.
8. LLM-tuomari on valinnainen.
9. Yksikkötestit eivät edellytä tiettyä laitteistoa tai ulkoista palvelua.
10. Käyttäjä hallitsee tietosuojaa, infrastruktuuria ja kustannuksia.
11. Täysin paikallinen käyttö säilyy mahdollisena.
12. Nykyinen toiminnallisuus ei tarpeettomasti rikkoudu.

## 18. Rajaukset

Tämän suunnitelman tavoitteena ei ole:

- Rakentaa omaa inferenssimoottoria.
- Korvata Ollamaa.
- Hallita näytönohjaimia.
- Pakottaa käyttäjää tiettyyn pilvipalveluun.
- Lisätä pakollista TypeScript- tai Bun-riippuvuutta.
- Korvata nykyistä compare-runs-järjestelmää ilman perusteltua tarvetta.
- Toteuttaa kaikkia mahdollisia provider-kohtaisia ominaisuuksia välittömästi.

## 19. Lähteet

### Cerebras

- https://inference-docs.cerebras.ai/quickstart
- https://inference-docs.cerebras.ai/llms.txt
- https://inference-docs.cerebras.ai/models/overview
- https://inference-docs.cerebras.ai/support/rate-limits
- https://inference-docs.cerebras.ai/support/error

### OpenRouter

- https://openrouter.ai/blog/announcements/ori-eval/
- https://openrouter.ai/skills/spawn-ori-eval
- https://openrouter.ai/docs/guides/features/structured-outputs
- https://openrouter.ai/docs/cookbook/administration/usage-accounting

### Inferenssipalvelimet

- https://github.com/ggml-org/llama.cpp
- https://localai.io/
- https://github.com/vllm-project/vllm
- https://github.com/sgl-project/sglang
- https://lmstudio.ai/
- https://github.com/LostRuins/koboldcpp

### Projektin sisäinen dokumentaatio

- `README.md`
- `AGENTS.md`
- `BACKLOG.md`
- `CHANGELOG.md`
- `docs/architecture.md`
- `docs/direction.md`
- `docs/compare-runs/`

## 20. Pitkän aikavälin tavoite

Coding-agentista kehitetään yhteisölähtöinen, laajennettava ja palveluntarjoajariippumaton koodausagentti.

Käyttäjä voi valita omat kielimallinsa, inferenssipalvelimensa, infrastruktuurinsa ja reitityspolitiikkansa.

Mallien ja palveluiden soveltuvuus todetaan todellisilla tehtävillä eikä pelkästään valmistajien ilmoittamilla benchmark-tuloksilla.

Järjestelmän tulee kehittyä uusien inferenssipalvelimien, mallien ja rajapintojen mukana ilman, että sen ydintä tarvitsee jatkuvasti kirjoittaa uudelleen.

Ollama on yksi vaihtoehto muiden joukossa. Sama periaate koskee kaikkia paikallisia ja ulkoisia inferenssipalveluita.
