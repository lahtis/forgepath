# forgepath – suunta ja tavoitemalli

## Visio

**forgepath** on paikallinen, Git-tietoinen koodausagentti, joka toimii OpenAI-yhteensopivien mallien päällä (paikallinen Ollama ja pilvipalvelut samassa ketjussa/fallbackissa). Tavoite on olla **OpenCode-tyylinen työkalu, mutta hallittavampi ja läpinäkyvämpi**:

- **Muokkaus ei ole yhden mallin varassa:** agentti tukee useita muokkausstrategioita (diff, rajattu edit, tuleva rakenteellinen muokkaus, kokotiedosto vain tarvittaessa) ja valitsee/ehdottaa niitä tehtävän ja datan mukaan.
- **Turva ja jäljitettävyys ovat oletuksia:** muutokset kulkevat yhteisen esikatselu-, tarkistus-, hyväksyntä- ja Git-polun läpi (dry-run, branch, apply-check, confirm, audit/trace).
- **Paikallinen ensin, pilvi apuna:** sama työnkulku toimii paikallisilla malleilla ja ilmaisilla/maksullisilla OpenAI-yhteensopivilla rajapinnoilla, vikainsietoisesti.
- **Dataohjattu kehitys:** ominaisuudet ja oletukset perustuvat mitattuihin ajoihin (audit/trace/lokit), ei oletuksiin mallin käyttäytymisestä.

Lyhyesti: ei vain “malli kirjoittaa koodia”, vaan **luotettava muutosharness** — suunnittelu, konteksti, muokkaus, validointi ja soveltaminen hallitusti.

## Nykyinen perusta (mihin rakennetaan)

Projektissa on jo toimiva ydin, jonka päälle suuntaa jatketaan:

- **Ajettavuus ja konfiguraatio:** asennettava paketti, `config.toml` + XDG-resoluutio (replace), roolit/ketjut/providerit/nodet/pooli (opt-in), CLI ja `config`-komennot.
- **Turvallinen Git-työnkulku:** repo-/haaratila näkyvissä, agenttihaara, `--dry-run`, `--save-diff`, diffin validointi/apply-check ja korjausyritykset, `--confirm`, opt-in audit-loki.
- **Muokkauspolut:** oletuksena diff-työnkulku; `--edit-mode` (JSON-muokkaukset olemassa oleviin tiedostoihin, validointi/simulaatio/transaktio); `--tool-loop` ja `--orchestrate` (opt-in) roolipohjaiseen ajoon.
- **Konteksti ja ymmärrys:** Python AST -kartta/symbolit, tree-sitter-chunkkaus (valinnainen), semanttinen haku/indeksi, git-historia/evidenssi, LSP-työkaluja (haku, navigointi, diagnostiikka, rajattu workspace-edit), paikallinen haku/grep.
- **Luotettavuus ja havainnointi:** OpenAI-yhteensopiva provider-kerros, retry/fallback/cooldown/circuit-breaker, node-pooli (perus), virhenormalisointi, JSONL-trace ja trace-raportti, perus-redaktio.
- **Laatu ja käytännöt:** testikanta, moduulirakenne, keskitetyt promptit, turvalliset HTTP-apurit, lähdeprioriteetti- ja työkalupolitiikka.

Viimeaikainen oppi vertailuajoista: parseritoleranssi (robusti JSON-eristys) on parantunut, mutta edit-moodin luotettavuus riippuu edelleen mallin tuottamasta muodosta/skeemasta ja muutoksen soveltuvuudesta (pienet paikalliset muutokset vs. refaktorointi/monimuutos). Diff-polku on osoittautunut vahvimmaksi yleispoluksi.

## Ohjaavat periaatteet

1. **Yhteinen muutospolku:** kaikki muokkausstrategiat (diff, edit, rakenteellinen, kokotiedosto) tuottavat lopulta tarkastettavan muutoksen, joka kulkee saman validoinnin, esikatselun, testaus-/katselmointi- ja hyväksyntäpolun kautta ennen soveltamista.
2. **Turva ja hallinta ennen automaatiota:** ei hiljaisia destructive-muutoksia; salaisuudet eivät päädy konfigiin/lokeihin/traceen; käyttäjä hallitsee apply/confirm/branch-käyttäytymistä.
3. **Alkuperäistä lähdekoodia kunnioittaen:** automaattiset muokkaukset kohdistuvat rajattuihin alueisiin; vältetään kokotiedoston uudelleenkirjoitusta (esim. AST-unparse koko tiedostolle), jotta muotoilu, kommentit ja sivuvaikutukset säilyvät.
4. **Oikea työkalu oikeaan muutokseen:** diff yleis- ja monimuutoksiin/refaktorointeihin/uusiin tiedostoihin; rajattu edit pieniin paikallisiin korjauksiin; rakenteellinen muokkaus nimettyihin koodirakenteisiin (kun toteutettu ja mitattu luotettavaksi).
5. **Paikallinen + pilvi, vikainsietävästi:** useat providerit/nodet, selkeä fallback, budjetit ja havainnointi; ei yksittäisen mallin tai endpointin varaan lukittumista.
6. **Mittaa, älä arvaa:** promptti-, parseri-, moodi- ja reititysvalinnat validoidaan vertailuajoilla (audit/trace/lokit). Automaatio (esim. moodivalinta) otetaan käyttöön vasta datan osoittaessa hyödyn.
7. **Inkrementaalinen yhteensopivuus:** säilytä nykyiset CLI-liput, `--json`-eventit, poistumiskoodit ja konfiguraatiolinja; laajenna opt-inina ja taaksepäinyhteensopivasti.

## Seuraava suunta (tiekartta)

### 1. Lähitulevaisuus — luotettavuus, diagnostiikka ja kovennus

Tavoite: tehdä nykyisistä poluista ennustettavat ja mitattavat.

- **Edit-moodin diagnostiikka:** lisää rajattu, turvallinen instrumentointi JSON-parse/eristysvirheisiin (syyluokka: ei kandidaattia / rikkinäinen JSON / skeemavirhe / tyhjä tai trunkoitunut vastaus), jotta seuraavat korjaukset kohdistuvat todelliseen syyhyn. Mittaa 1. yrityksen onnistuminen, retryt ja kokonaisaika.
- **Diff/apply-raportointi ja -robustius:** erottele raportoinnissa ja mieluiten auditissa “check epäonnistui mutta toipui” vs. “lopullinen epäonnistuminen”; jatka konteksti-/kohdistusparannuksia datan osoittamiin `patch_check_failed`-tapauksiin.
- **Moodiohjaus (ehdottava):** dokumentoitu ja myöhemmin heuristinen suositus — diff oletuksena ja aina uusiin tiedostoihin/refaktorointeihin/renameen/monimuutokseen; edit vain 1–2 pieneen paikalliseen muutokseen olemassa olevaan tiedostoon. Ei pakollista automaatiota ilman mittaustukea.
- **Salaisuudet ja turvallisuus:** yhtenäistä API-avainten/tokenien maskaus kaikissa ulostuloissa (audit/trace/lokit/virheet/konfigitulosteet) ja lisää valinnainen erillinen salaisuussäilö (esim. XDG `.env`, `api_key_env`-malli säilyttäen) ilman avainten kirjoitusta konfigiin tai lokeihin. (Backlog F2/F3.)
- **Testit ja regressiosuoja:** laajenna testejä parseri-, orkestrointi- ja virhepoluille erityisesti havaittujen vikamallien ympärille.

### 2. Seuraava iso askel — yhtenäinen muokkausmalli ja Structural Edit

Tavoite: antaa mallille tarkoituksenmukainen muokkausrajapinta ilman, että mikään strategia ohittaa turvallisuuspolkua.

- **Yhtenäinen muutosputki:** Planner/Context → Coder valitsee muutosstrategian → (diff | edit | structural | full-file) → yhteinen simulointi/diff-esikatselu → validointi → tester/reviewer (opt-in) → confirm → git apply. Sama audit/trace/dry-run-käyttäytyminen kaikille.
- **Structural Edit (Python ensin):**
  - Kohdistus nimettyihin rakenteisiin (esim. funktio, metodi, luokka) ja rajattuihin operaatioihin (korvaa/lisää rakenne, lisää import) käyttäen **Python AST:ia** sijainnin ja rajojen määrittämiseen.
  - **Muutos tehdään alkuperäiseen lähdetekstiin** vain kohdealueella; ei kokotiedoston `ast.unparse()`-uudelleenkirjoitusta. Tavoite: kommentit, tyhjätilat ja muu muotoilu säilyvät mahdollisimman hyvin.
  - Tuloksena syntyy normaali diff/esikatselu nykyiseen putkeen; syntaksin ja tarvittaessa testien/työkalujen validointi ennen hyväksyntää.
- **Tree-sitter ja LSP rooleissaan:** Tree-sitter laajempaan kielitukeen ja rakennetunnistukseen; LSP semanttiseen tietoon ja (kun turvallista) työtilatason operaatioihin kuten `lsp_apply_workspace_edit`. Nämä täydentävät, eivät korvaa, yhteistä validointi- ja sovelluspolkua.
- **AST-kutsuskannaus ja koodifaktat (F1):** geneerinen, turvallinen (ei koodin ajoa) call-site/faktaerotin `code_intel`/analyysin tueksi (auditointi, API-käyttö, konteksti), Python stdlib -painotteisesti ensin.

### 3. Kyvykkyys, konteksti ja orkestrointi

- **Parempi kohdistus ja konteksti:** tarkempi symboli-/viite-/määrittelytieto (AST + LSP + haku + semanttinen indeksi) vähentämään virheellisiä editejä/diffejä.
- **Rooli- ja työkalupolkujen syventäminen (J5):** tester/reviewer-integraation laajennus, tool-loopin roolitus, hallittu koordinointi ilman rinnakkaisia ristiriitaisia muutoskanavia.
- **Lähdetieto ja tuoreus:** jatka git-evidenssin, versiotietoisen dokumentaation/pakettitiedon ja rajatun web-haun käyttöä lähdeprioriteetin mukaisesti.

### 4. Resilienssi, suorituskyky ja monipalvelut

- **Provider/node-pooli (J4 jatko):** budjetit (kutsut/tokenit/kustannus), latenssi- ja health-pohjainen valinta, jonotus/rinnakkaisuus ja tarvittaessa async/streaming — säilyttäen failover- ja cooldown-logiikan sekä trace-jäljitettävyyden.
- **Kustannus- ja laatutietoisuus:** mittaa ja raportoi käytetty aika, yritykset, mallit/nodet ja onnistumis/toipumisaste tehtävätyypeittäin.
- **Pitkäkestoiset käyttötavat (tarpeen mukaan):** valinnainen konfiguraation/policyn uudelleenlataus turvallisissa rajapinnoissa, kun siirrytään kohti jatkuvampaa agentti-/palvelukäyttöä (F4/F5).

### 5. Käyttäjäkokemus

- **Selkeämpi palaute:** paremmat syyt virheille, retryn vaiheille ja valinnoille (miksi diff/edit, miksi toipui/epäonnistui), sekä luettavammat dry-run/esikatseluraportit.
- **Interaktiivisuus:** sujuvampi `--confirm`/hyväksyntävirta, vapaaehtoinen hylkäyssyy (kun toteutettu), ja jatkossa mahdollinen rikkaampi terminaali-/TUI-kokemus.
- **Integraatiot:** pidä CLI ja `--json`-rajapinta ensiluokkaisina, jotta editori- ja automaatiokäyttö (esim. putkitus, CI, ulkoiset työkalut) pysyy luotettavana.
- **Vaihdettava UI-kerros:** core/CLI pysyvät erillään käyttöliittymästä. Tulevat UI:t (desktop/web/mobiili/voice/TUI) rakennetaan erillisinä asiakkaina vakaan sopimuksen päälle; käyttäjä voi vaihtaa UI:n ilman ydinlogiikan muutosta. [Suunnitelma](suunnitelmat/ui-kerros.md)

## Ei-tavoitteet (nyt)

- Ei automaattista commit/push -toimintaa ilman erillistä hallittua päätöstä.
- Ei sokeaa automaattista moodivalintaa tai mallireititystä ilman mittausnäyttöä.
- Ei kokotiedoston AST-pohjaista uudelleenkirjoitusta muotoilun/kommenttien kustannuksella.
- Ei salaisuuksien tallentamista jaettuun konfiguraatioon tai loki-/trace-aineistoon.
- Ei rinnakkaisia, toisistaan erillisiä muutosputkia, jotka ohittavat yhteisen validoinnin ja hyväksynnän.

## Miten etenemme

- **Pienin todennettava askel kerrallaan:** toteuta, testaa, mittaa (audit/trace/lokit/vertailuajot), päivitä backlog ja dokumentaatio.
- **Säilytä yhteinen ydin:** parseri-, konteksti-, reititys- ja muutosputken parannukset palvelevat kaikkia moodeja.
- **Priorisoi datan mukaan:** kun mittaus osoittaa todellisen pullonkaulan (esim. skeema vs. syntaksi vs. ankkurointi vs. apply), korjaa sitä — ei oiretta.

*Tämä dokumentti kuvaa tavoitesuunnan. Konkreettinen tilanne, tarkat tehtävät ja hyväksyntäkriteerit pidetään ajan tasalla `BACKLOG.md`:ssä ja muussa `docs/`-dokumentaatiossa.*
