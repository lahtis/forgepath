# Käyttö

← [Sisällysluettelo](./README.md)

## Sisältö

- [Peruskäyttö](#peruskäyttö)
- [Miten diff-ajo toimii](#miten-diff-ajo-toimii)
- [Testaa ja katselmoi ehdotettu muutos](#testaa-ja-katselmoi-ehdotettu-muutos)
- [CLI-liput](#cli-liput)
- [Python-kontekstin valinta](#python-kontekstin-valinta)
- [Tietoturvakatselmus](#tietoturvakatselmus)
- [Alakomennot](#alakomennot)
  - [Paikallinen Python-auditointi](#audit)
  - [Riippuvuusauditointi](#riippuvuusauditointi)
  - [Salaisuuksien etsintä](#salaisuuksien-etsintä)
- [JSON-tapahtumavirta](#json-tapahtumavirta)
- [Poistumiskoodit](#poistumiskoodit)

## Peruskäyttö

Aja Git-repositoriossa (tai anna polku `--repo`):

```bash
forgepath "Lisää funktio X tiedostoon Y" --repo /polku/repoon
```

Prompt voidaan antaa myös stdinistä:

```bash
echo "Tehtäväkuvaus" | forgepath --repo .
```

Oletuksena agentti luo erillisen `agent/<timestamp>-...`-haaran ennen muutosten soveltamista (paitsi `--dry-run`-tilassa). Jos `roles.reviewer` on määritelty, diff katselmoidaan ennen soveltamista.

## Miten diff-ajo toimii

```mermaid
flowchart TD
    task["Käyttäjä antaa tehtävän"] --> plan["Agentti valitsee olennaiset tiedostot ja suunnittelee muutoksen"]
    plan --> diff["Malli ehdottaa rivimuutoksia diffissä"]
    diff --> review["Agentti katselmoi diffin, jos reviewer on käytössä"]
    review --> preview{"Onko --dry-run käytössä?"}
    preview -->|Kyllä| shown["Näytä diff ja lopeta soveltamatta muutosta"]
    preview -->|Ei| branch["Valmistele agenttihaara tarvittaessa. --no-branch käyttää nykyistä haaraa."]
    branch --> confirmation{"Onko --confirm käytössä?"}
    confirmation -->|Kyllä| approval{"Käyttäjä näkee diffin. Hyväksyykö hän sen?"}
    approval -->|Hylkää| stop["Lopeta soveltamatta muutosta"]
    approval -->|Hyväksyy| apply["git apply vie rivimuutokset tiedostoihin"]
    confirmation -->|Ei| apply
    apply -->|Onnistuu| done["Muutos näkyy työpuussa"]
    apply -->|Epäonnistuu| retry{"Onko korjausyrityksiä jäljellä?"}
    retry -->|Kyllä| fix["Anna soveltamisvirhe mallille"]
    fix --> diff
    retry -->|Ei| error["Ilmoita virheestä"]
```

Diff näyttää lisättävät ja poistettavat rivit. `--dry-run` päättää ajon esikatseluun ennen haaran luontia. `--confirm` pysäyttää saman ajon hyväksyntää varten, ja hyväksynnän jälkeen `git apply` soveltaa juuri näytetyn diffin. [CLI-liput ja käyttöesimerkit](#cli-liput) Jos diff koskee arkaluontoisia polkuja (esim. `.git/hooks/*` tai CI-konfiguraatiot kuten `.github/workflows/*`), soveltaminen vaatii `--confirm`-vahvistuksen; `--dry-run` näyttää varoituksen.

`--confirm` näyttää päätteessä enintään 50 ensimmäistä diff-riviä. Koko diff kannattaa tarvittaessa tarkistaa `--dry-run --save-diff tiedosto.patch` -ajolla ja avata editorissa. Laajennussuunnitelma: [confirm-diff-katselu](../suunnitelmat/confirm-diff-katselu.md).

## Testaa ja katselmoi ehdotettu muutos

Lisää alla olevat osiot ajossa käytettävään asetustiedostoon. Jos osiot ovat jo tiedostossa, päivitä niitä. Esimerkissä tarjoaja on määritetty nimellä `ollama`. Käytä omassa tiedostossasi olevaa nimeä, esimerkiksi `ollama-local`, jos loit asetukset komennolla `config init`.

```toml
[roles.reviewer]
chain = ["ollama"]
enabled = true
retry_on_changes = true

[roles.tester]
enabled = true
required_checks = ["pytest"]
```

Aja esimerkiksi diff/edit-benchmarkin `greet`-tehtävä lähdekoodipaketin mukana toimitettavalla `demo-compare`-projektilla. Benchmark-ohje luo lähtötiedostoista erillisen Git-repon ja asettaa sen polun muuttujaan `demo_repo`. Käytä samaa komentotulkkia alla olevaan ajoon. [demo-compare-benchmark](../../benchmarks/demo-compare/README.md)

```bash
forgepath \
  --repo "$demo_repo" --config ./inference.toml \
  --orchestrate --dry-run \
  "In app.py, rename the parameter name to who in the greet function and update the function body accordingly."
```

Tester soveltaa ehdotuksen väliaikaiseen tiedostokopioon ja ajaa siinä pytestin. Tässä tehtävässä diffin pitää vaihtaa parametrin nimi ja päivittää funktion runko käyttämään nimeä `who`. Jos runkoon jää `name`, `test_greet` epäonnistuu virheeseen `NameError`.

Kun testi löytää virheen, koodari saa testin yhteenvedon ja aiemman ehdotuksen. Koodari voi tehdä uuden korjausyrityksen, jos ajon yritysbudjettia on jäljellä. Jos reviewer pyytää samalla muutoksia, koodari saa myös sen palautteen. Testerin korjauskierros toimii myös ilman revieweria.

Jos pytest ei kerää yhtään testiä (poistumiskoodi 5), pakollinen pytest-tarkistus epäonnistuu ja koodari saa siitä palautteen. Reviewerin suoritusvirhe käsitellään hylkäyksenä. Ajo voi yrittää korjausta asetusten sallimissa rajoissa.

Jokainen uusi ehdotus käy kaikki pakolliset tarkistukset läpi. Jos tarkistus jää ajamatta tai virhe on yhä jäljellä yritysten loputtua, ajo päättyy virheeseen. Onnistuneessa dry-runissa näet lopullisen diffin, ja kohderepon tiedostot pysyvät ennallaan. [Tuetut tarkistukset ja asetukset](./konfiguraatio.md#testerin-pakolliset-tarkistukset)

## Python-kontekstin valinta

Diff- ja edit-ajoissa forgepath rakentaa oman Pythonin tuonti- ja kutsugraafin projektikartan AST-puista. Plannerin tiedostot tulevat ensin. Jos planner ei valitse Python-tiedostoa, tehtävässä yksikäsitteisesti nimetty tiedosto tai symboli voi toimia lähtökohtana.

Agentti lisää enintään kolme suoraan liittyvää tiedostoa ennen avainsanahakua. Ensin painavat tehtävässä nimetty symboli ja osumat symbolin nimen osiin. Esimerkiksi `selection` vastaa osaa `select` ja painaa enemmän kuin lähtötiedoston nimestä toistuva `context`. Tämän jälkeen suorat kutsujat saavat etusijan. Ajoloki kertoo suhteen ja lähderivin. Tiedosto- ja merkkirajat pätevät myös graafin valintaan.

Analyysi tukee absoluuttisia ja suhteellisia tuonteja, `src/`-asettelua ja moduulitason tuontialiaksia. Kutsut ratkaistaan yksikäsitteisiin määrittelyihin. Dynaamiset tuonnit, uudelleensidotut nimet ja epäselvät metodikutsut jäävät ratkaisematta. Samasta Python-graafista voi tehdä version 1 JSON-viennin. [JSON-vientimuoto](../graph-export.md)

### Vertaa Python-graafia ja Atlasia

Aja sama tehtävä samasta lähtöversiosta ja samoilla malliasetuksilla. Ensimmäinen ajo käyttää Forgepathin omaa Python-graafia. Toisessa ajossa `--atlas` ottaa käyttöön luotetun paikallisen Code Atlas -asennuksen. Aseta alla olevat polut vastaamaan omaa ympäristöäsi. Atlasin on sijaittava kohderepon ulkopuolella.

```bash
repo=/polku/testirepoon
config="$HOME/.config/forgepath/config.toml"
atlas=/polku/code-atlas/atlas.py
task='In app.py, rename the parameter name to who in the greet function and update the function body accordingly.'

forgepath "$task" --repo "$repo" --config "$config" --orchestrate --dry-run
forgepath "$task" --repo "$repo" --config "$config" --orchestrate --dry-run --atlas "$atlas"
```

Vertaa valittuja kontekstitiedostoja ja muutosehdotuksen tulosta samalla hyväksyntätestillä. Tarkista toteutuneet mallit tracesta, jos asetuksissa on useita tarjoajia. Atlas analysoi väliaikaista kopiota Gitin seuraamista Python-tiedostoista. Jos Atlas-analyysi epäonnistuu, ajo jatkuu avainsanahaulla ja kirjaa syyn lokiin. [Aiempi vertailu](../compare-runs/atlas-real-test.md)

## CLI-liput

Liput ovat komentorivivalintoja. Esimerkiksi `--dry-run` toimii sellaisenaan, ja `--repo PATH` tarvitsee arvoksi repositorion polun. `--repo .` tarkoittaa nykyistä hakemistoa.

| Lippu | Mitä se tekee | Milloin käytät sitä |
|---|---|---|
| `-h`, `--help` | Näyttää ajokomennon ohjeen ja poistuu. | Tarkista käytettävissä olevat liput ja niiden arvot. |
| `--repo PATH` | Valitsee kohderepositorion. Oletus on nykyinen hakemisto. | Aja agenttia toisessa repositoriossa vaihtamatta hakemistoa. |
| `--config FILE` | Käyttää antamaasi asetustiedostoa. | Valitse tietty malli- tai tarjoajakokoonpano ajoa varten. |
| `--dry-run` | Tuottaa normaalissa diff-ajossa suunnitelman ja diff-esikatselun. Ehdotusta ei sovelleta eikä agentti luo Git-haaraa. | Katso, mitä rivejä agentti ehdottaa lisättäväksi tai poistettavaksi. |
| `--confirm` | Näyttää muutoksen (päätteessä max 50 riviä) ja pyytää hyväksynnän ennen sen soveltamista diff- ja edit-ajossa. Hylkäyksessä voi antaa valinnaisen syyn, joka tallentuu redaktoituna audit-lokiin. Vaatii interaktiivisen päätteen. `--json` on yhteensopimaton, ja `--dry-run` ohittaa kysymyksen. | Tarkista ja hyväksy saman ajon ehdotus ennen tiedostojen muuttamista. |
| `--no-verify` | Ohittaa oletusdiff-polun kevyen sovelluksen jälkeisen varmennusportin (syntaksi/AST, ruff, valitut testit). | Kun haluat jättää varmistuksen tekemättä tarkoituksella. |
| `--no-branch` | Ohittaa automaattisen agenttihaaran luonnin. Sovellettavat muutokset tulevat nykyisen haaran työpuuhun. | Käytä haaraa, jonka olet jo valinnut tehtävää varten. |
| `--save-diff FILE` | Kirjoittaa viimeisimmän saatavilla olevan diffin tiedostoon. Toimii myös esikatselussa. | Säilytä ehdotus myöhempää tarkastelua varten. |
| `--verbose` | Tulostaa yksityiskohtaisempia lokiviestejä virhevirtaan (stderr). | Selvitä esimerkiksi, missä vaiheessa ajo pysähtyi. |
| `--json` | Kirjoittaa ajon tapahtumat vakiotulosteeseen, yhden JSON-objektin riville. | Käsittele suunnitelma, diff ja virheet skriptissä. |
| `--audit-log FILE` | Lisää auditointitapahtumia annettuun JSONL-tiedostoon. | Tarkista jälkikäteen esimerkiksi työkalukutsut ja muutosten soveltamisen tulos. |
| `--tool-loop` | Käyttää kokeellista ajotapaa, jossa malli voi pyytää työkaluja vaiheittain. | Kokeile tehtävää, jossa seuraava vaihe riippuu työkalun tuloksesta. |
| `--orchestrate` | Käyttää roolipohjaista diff-ajoa. Planner suunnittelee, coder tuottaa muutoksen ja asetukset määräävät valinnaiset tarkistusvaiheet. | Aja esimerkiksi asetuksissa käyttöön otettu testaus tai tietoturvakatselmus osana tehtävää. |
| `--edit-mode` | Tuottaa kohdennettuja JSON-muokkauksia olemassa oleviin tiedostoihin. Käytä yhdessä `--orchestrate`-lipun kanssa. Soveltaminen edellyttää puhdasta työpuuta. | Kokeile rajattua tekstimuutosta olemassa olevaan tiedostoon. |
| `--atlas ATLAS_PY` | Käyttää luotettua paikallista Code Atlasia Python-kontekstin valintaan diff- ja edit-ajoissa. | Aja vertailupari Forgepathin oman Python-graafin kanssa. |
| `--enable-typecheck` / `--disable-typecheck` | Ottaa valinnaisen `python_pyright`-työkalun käyttöön tai pois (ohittaa `tools.optional.pyright`). | Käytä kun haluat typecheck-työkalun saataville vain tietyssä ajossa. |
| `--enable-jedi` / `--disable-jedi` | Ottaa valinnaiset `python_goto_definition`/`python_find_references`-työkalut käyttöön tai pois. | Käytä kun jedi-navigaatio halutaan pakottaa päälle/pois. |
| `--enable-libcst` / `--disable-libcst` | Ottaa valinnaisen `python_cst_parse`-työkalun käyttöön tai pois. | Käytä kun LibCST-rakennejäsennys halutaan pakottaa päälle/pois. |
| `--enable-optional-tool NAME` / `--disable-optional-tool NAME` | Yleinen valinnaistyökalun ohitus (jedi, pyright/typecheck, libcst). Toistettavissa. | Käytä kun haluat ohjata valinnaistyökaluja nimellä skriptissä. |

Edit-tilassa koodari saa JSON-skeeman järjestelmäpromptissa myös silloin, kun diff-ajo vaihtaa edit-tilaan. Jokaisessa `edits`-listan muokkauksessa vaaditaan `path`, `old_string` ja `new_string`. Jos vastaus ei täytä skeemaa, korjauspyyntö kertoo hylkäyksen syyn ja näyttää kelvollisen JSON-esimerkin.

### Esikatsele, tallenna tai hyväksy muutos

Ensimmäinen komento näyttää ehdotuksen, toinen tallentaa sen erilliseen patch-tiedostoon ja kolmas pyytää hyväksymään kyseisessä ajossa tuotetun ehdotuksen. Jokainen komento käynnistää uuden ajon ja voi tehdä mallikutsuja.

```bash
forgepath "Lisää kuvaus greet-funktiolle" --repo . --dry-run
forgepath "Lisää kuvaus greet-funktiolle" --repo . --dry-run --save-diff ehdotus.patch
forgepath "Lisää kuvaus greet-funktiolle" --repo . --confirm
```

### Valinnainen kehoteinjektioiden tarkistus

Asenna malliriippuvuudet lähdehakemistossa komennolla `pip install -e '.[prompt-guard]'`. Valitse paikallinen Llama Prompt Guard 2 22M- tai 86M-mallihakemisto. Hakemiston tulee sisältää Transformers-konfiguraatio, nopea tokenisaattori ja safetensors-painot.

```toml
[prompt_guard]
model_path = "/polku/Llama-Prompt-Guard-2-22M"
threshold = 0.5
```

Voit vaihtaa 86M-malliin vaihtamalla hakemiston. Suhteellinen polku tulkitaan asetustiedoston hakemistosta. Ilman `model_path`-asetusta tarkistus on pois käytöstä. Varsinainen generointimalli valitaan tarjoaja-asetuksissa kuten tavallisesti.

Tarkistus arvioi tehtävänannon argumentista tai stdinistä ennen ensimmäistä mallikutsua. Se arvioi myös ajon keräämää projektiaineistoa sekä työkalukierroksilla mallille valmisteltuja tuloksia, kuten verkkohakukatkelmia ja dokumentaatiotietoja. Varoitus kertoo syötteen lähteen ja pisteet. Verkkotuloksesta näytetään palvelimen alkuperä, kun se voidaan päätellä tarkistetusta ikkunasta. Varoitus tai luokittimen virhe sallii ajon jatkua. `--json` tulostaa varoitukset status-tapahtumina, ja valinnainen auditointiloki kirjaa tarkistustilan ilman tarkistetun tekstin kopiota.

Verkkohakutuloksille voi valita `[prompt_guard]`-taulussa asetuksen `web_mode = "filter"`. Oletus `web_mode = "warn"` välittää tulokset mallille ja näyttää mahdolliset varoitukset. Suodatustilassa kynnysarvon saavuttanut tai tarkistamatta jäänyt hakutulos jätetään pois kokonaisena. Mallille kerrotaan, montako tulosta ohitettiin, ja ajo jatkuu myös tyhjällä tuloslistalla. Käyttäjän oma tehtävänanto ja muut työkalutulokset käsitellään kuten varoitustilassa.

## Tietoturvakatselmus

Kun `[roles.security]` on käytössä, `--orchestrate` raportoi Banditin löydökset ehdotuksen testikopiosta. Jos Tester ajoi Banditin samalle ehdotukselle, Security käyttää sen raporttia. Tarkistus toimii myös `--dry-run`-ajossa.

```bash
forgepath "Lisää syötteen validointi" --repo . --orchestrate --dry-run
```

Komentorivi näyttää tärkeimmät löydökset. `--json` sisältää koko rakenteisen raportin merkkijonona Securityn `status`-tapahtuman `data`-kentässä. `--audit-log` tallentaa `security_scan`-tapahtuman ja valinnaisen mallikutsun `security_review`-tapahtuman. Jos Bandit on myös Testerin pakollinen tarkistus, Tester valvoo sen läpäisyä erikseen.

[Security-roolin asetukset](./konfiguraatio.md#security-rooli)

## Alakomennot

### API budgets

Lue projektin käytön, varausten, saldon ja jäähyjen JSON-yhteenveto. Komento vaatii `--repo`-polun, projektitunnuksen ja käytössä olevan SQLite-tilan.

```bash
forgepath api-budgets report --repo . --config config.toml
```

Lisää paikalliseen tokenbudjettiin tokeneita syöttämällä JSON vakiotuloon. Palvelulle pitää olla käytössä maksullinen `balance`-sääntö ja projektitunnuksen pitää täsmätä asetuksiin. Valinnainen `expires_at` on Unix-aikaleima sekunteina. Komento palauttaa tapahtumatunnuksen.

```bash
forgepath api-budgets allocate --repo . --config config.toml <<'JSON'
{"project_id":"oma-projekti","service":"example-provider","tokens":100000}
JSON
```

[API-budjettiasetukset](konfiguraatio.md#projektin-api-budjetit)

### Analyysi, tarjoajapohjat ja simulaatio

| Komento | Käyttö |
| --- | --- |
| `forgepath analyze` | Python-tiedoston symbolit (`symbols`), rakenne (`outline`) ja kevyt tarkistus (`quality`) sekä repon riippuvuusgraafin yhteenveto (`graph`). |
| `forgepath graph export` | [Python-riippuvuusgraafin JSON-vienti](../graph-export.md). |
| `forgepath routers prepare` | Valmistelee tarjoajapohjan testausta varten. |
| `forgepath errors resolve` | Näyttää käytössä olevan virhepolitiikan ja asetusten alkuperän. |
| `forgepath errors simulate`, `archive`, `chain` | [Virhesääntöjen simulointi, arkistointi ja virtuaaliajan reititys](virhekoodit-ja-reititys.md#forgepath-blueprint-editor-and-simulation-prototyyppi). |
| `forgepath skills list` | [Listaa paikallisten taitojen metatiedot](konfiguraatio.md#roolikohtaiset-taidot). |
| `forgepath mcp login`, `tools` | [Etä-MCP-palvelimen OAuth-kirjautuminen ja työkalujen listaus](konfiguraatio.md#etä-mcp-ja-macro). |

Tarkista alakomennon argumentit lisäämällä sen perään `--help`.

### Audit

Asenna Bandit Forgepathin kanssa samaan virtuaaliympäristöön. Aja asennus esimerkiksi Forgepathin lähdekoodihakemistossa:

```bash
python -m pip install -e '.[security]'
forgepath audit --repo ./python-projekti
forgepath audit --repo ./python-projekti --json
forgepath audit --repo ./python-projekti/src --min-severity medium
forgepath audit --repo ./python-projekti --summary
```

Kohde voi olla tavallinen hakemisto. Ilman `--repo`-lippua tarkastus käyttää nykyistä hakemistoa. Forgepath kopioi tavalliset `.py`-tiedostot väliaikaiseen tarkastushakemistoon. Se ohittaa kohteen symboliset linkit, versionhallintahakemistot, yleiset virtuaaliympäristö- ja välimuistihakemistot sekä `node_modules`-hakemistot. Skannaus käyttää Banditin oletussääntöjä ja sivuuttaa kohteen omat asetukset sekä `# nosec` -poikkeukset. Ajo toimii paikallisesti, ilman kielimallia, projektin asennusta tai sen koodin suorittamista.

Tekstiraportti näyttää määrät vakavuuden, säännön ja hakemiston mukaan. `--summary` tulostaa pelkät määrät. `--min-severity medium` rajaa sekä raportin että löydöksiin perustuvan poistumiskoodin keski- ja korkean vakavuuden löydöksiin. Osittainen tarkastus palauttaa virheen ja näyttää käytettävissä olevat löydökset.

`--json` tulostaa yhden JSON-objektin, jonka kentät ovat `scanner`, `files`, `status`, `summary` ja `findings`. Löydöksissä on sääntötunnus ja -nimi, suhteellinen tiedostopolku, rivi, vakavuus ja skannerin arvio löydöksen luotettavuudesta. Raportti jättää lähdekoodikatkelmat pois.

| Koodi | Tila | Merkitys |
| --- | --- | --- |
| `0` | `clean`, `no_files` | Ei löydöksiä tai ei tarkastettavia Python-tiedostoja |
| `1` | `findings` | Tarkastus valmistui ja antoi löydöksiä |
| `4` | `error` | Tarkastus epäonnistui tai jäi osittaiseksi, esimerkiksi syntaksivirheen takia |
| `130` | `interrupted` | Käyttäjä keskeytti ajon |


#### Riippuvuusauditointi

Asenna Forgepathin `security`-lisäosa samaan virtuaaliympäristöön. Anna tarkastettavan ympäristön lukittu requirements-tiedosto:

```bash
python -m pip install -e '.[security]'
forgepath audit --repo ./python-projekti --requirements requirements.txt
forgepath audit --repo ./python-projekti --requirements requirements.txt --json
```

`--requirements` valitsee pip-audit-tarkastuksen ja ottaa käyttöön PyPI-verkkokyselyt. Forgepath lähettää julkiseen palveluun valittujen pakettien nimet ja versiot. Käytä tässä tilassa julkisten PyPI-pakettien lukittua listaa. Suhteellinen polku tulkitaan kohdehakemistosta käsin.

Syöte hyväksyy tarkat versiot kuten `platformdirs==4.14.9`, Pythonin ympäristöehdot, kommentit ja pip-toolsin SHA-256-merkinnät. Ympäristöehdot arvioidaan sillä Pythonilla, jolla Forgepath ajetaan. Listaa mukaan kaikki tarkastettavat riippuvuudet, myös transitiiviset. Forgepath tarkastaa listan paketti- ja versiotiedot ilman pakettien asennusta, riippuvuuksien ratkaisua, projektikoodin suoritusta tai asennushajautusten tarkastusta. Sisällytykset, indeksiasetukset, paikalliset paketit ja URL-viitteet aiheuttavat syötevirheen.

Tekstiraportti näyttää paketin, version, advisory-tunnisteen ja ilmoitetut korjausversiot. JSON-objekti sisältää kentät `scanner`, `packages`, `status`, `summary`, `findings` ja `skipped`. Poistumiskoodi on `0` puhtaalle tai tyhjälle tarkastukselle, `1` löydöksille, `4` virheelle tai osittaiselle tarkastukselle ja `130` keskeytykselle. Skannerin ohittamat paketit näkyvät `skipped`-listassa ja aiheuttavat koodin `4`. `--summary` tiivistää tekstiraportin.

Poetry-projektissa voit antaa lukon suoraan:

```bash
forgepath audit --repo ./python-projekti --poetry-lock poetry.lock --json
```

Forgepath lukee Poetryn 1.x- ja 2.x-muotoiset lukot. Tarkastus kattaa kaikki lukossa olevat julkiset versiot, myös vaihtoehtoiset Python- ja alustaversiot sekä kehitysryhmät. Erillisen lähteen (esimerkiksi yksityisen indeksin, Gitin tai hakemiston) paketit luetellaan ohitettuina, ja tulos merkitään osittaiseksi. Niiden nimiä, versioita tai lähdeosoitteita ei lähetetä PyPI:hin.

#### Salaisuuksien etsintä

Tarvitset `git`- ja `gitleaks`-komennot `PATH`-hakupolkuun POSIX-järjestelmässä. Integraatio on testattu Gitleaks 8.30.1:llä. Lisää virallisen julkaisun erillinen Gitleaks-binääri `PATH`-hakupolkuun. Snap-käynnistin ei tue Forgepathin erillistä Git-ajuria.

Forgepath tarkistaa ennen ajoa, että Gitleaksin `git`-alikomento tukee raporttimallia ja valittua tarkastustilaa. Esimerkiksi Gitleaks 8.16.0 on tähän liian vanha. Käytössä oleva versio näkyy tekstiraportissa ja JSON-raportin `scanner_version`-kentässä. Voit tarkistaa terminaalisi version myös komennolla `gitleaks --version`. [Gitleaksin julkaisut](https://github.com/gitleaks/gitleaks/releases)

```bash
forgepath audit --repo . --secrets
forgepath audit --repo . --secrets --git-history --json
```

`--secrets` tarkastaa Gitin stageen lisätyt muutokset. `--git-history` tarkastaa paikallisista viitteistä ja HEADista saavutettavan historian. Se käyttää paikallisia Git-objekteja ilman verkkohakua. Gitleaks käyttää oletussääntöjään, ja Forgepath ohittaa kohteen Gitleaks-asetukset, ohitustiedoston ja `gitleaks:allow`-kommentit.

Raportin löydöksessä on `rule_id`, `path`, `line` sekä historiatarkastuksessa `commit`. Havaittu salaisuus peitetään myös raportoidusta polusta, jos se esiintyy siinä. Tarkastus on paikallinen ja toimii ilman kielimallia. Poistumiskoodit ovat `0` puhtaalle tarkastukselle, `1` löydöksille, `4` tarkastusvirheelle ja `130` keskeytykselle.

##### TruffleHog tiedostoskannerina

Valitse TruffleHog erikseen ja lisää sen erillinen binääri `PATH`-hakupolkuun. Integraatio on testattu versiolla 3.100.1.

```bash
forgepath audit --repo . --secrets --secret-scanner trufflehog --summary
forgepath audit --repo . --secrets --secret-scanner trufflehog --json
```

TruffleHog tarkastaa hakemiston nykyiset tavalliset tekstitiedostot, myös stageen lisäämättömät tiedostot. Se ohittaa symboliset linkit, versionhallintahakemistot, yleiset virtuaaliympäristö- ja välimuistihakemistot sekä arkistot ja binäärit. Gitleaks on `--secrets`-valinnan oletusskanneri ja tarjoaa stagen sekä historian tarkastuksen.

TruffleHog toimii paikallisessa tunnistustilassa. Automaattiset päivitykset ja avainten aktiivisuuden tarkistukset ovat pois käytöstä. Löydös sisältää tunnistimen, suhteellisen tiedostopolun ja rivin, jos skanneri ilmoitti sen. JSON-raportissa näkyvät myös `scanner_version` ja `verification: "disabled"`. Arkaluonteiset arvot jäävät raportin ulkopuolelle. [TruffleHogin julkaisut](https://github.com/trufflesecurity/trufflehog/releases)

### Config

```bash
forgepath config path [--repo PATH] [--config FILE]
forgepath config show [--repo PATH] [--config FILE] [--json]
forgepath config validate [--repo PATH] [--config FILE]
forgepath config init [--global | --repo PATH | --path FILE] [--force]
```

### Hardware

```bash
forgepath hardware        # CPU/RAM/OS, GPUt jos gpu-detector asennettu
forgepath hardware --json # koneystävällinen tuloste
# Valinnainen GPU-tunnistus: pip install -e .[hardware]
```

### Providers

```bash
forgepath providers check   [--repo PATH] [--config FILE] [--no-mark] [--suggest] [--task-class CLASS] [--apply] [--force-apply]
forgepath providers suggest [--repo PATH] [--config FILE] [--no-mark] [--task-class CLASS] [--apply] [--force-apply]
forgepath providers sync    [--repo PATH] [--config FILE] [--apply] [--no-mark]
forgepath providers stats   [--repo PATH] [--config FILE] [--json] [--provider NAME] [--model NAME] [--task-class CLASS]
forgepath providers quotas  [--repo PATH] [--config FILE] [--import-limits FILE] [--provider NAME] [--model NAME] [--json]
forgepath providers probe   [--repo PATH] [--config FILE] [--registry builtin|file] [--registry-file FILE] [--provider ID ...] [--json] [--timeout S] [--max-bytes N] [--chat-probe] [--output FILE] [--export-limit-draft DIR]
forgepath providers pack    <source-dir> --output FILE [--json]
forgepath providers inspect <package.fpp> [--json]
forgepath providers validate <package.fpp> [--json]
forgepath providers test    <package.fpp> [--json]
forgepath providers install <package.fpp> [--config-dir DIR] --yes [--json]
forgepath providers list    [--config-dir DIR] [--json]
forgepath providers export  <provider-id> --output FILE [--config-dir DIR] [--json]
forgepath providers remove  <provider-id> [--config-dir DIR] [--json]
forgepath providers rollback <provider-id> [--config-dir DIR] [--json]
```

- `providers check`: kysyy providerin `/v1/models`-endpointista, normalisoi mallitunnukset ja raportoi puuttuvat konfiguroidut mallit; voi merkitä ne `state_db`:hen (`NOT_FOUND`) seuraavia ajoja varten.
- `providers check --suggest` / `providers suggest`: näyttää dataan perustuvia korvausehdotuksia (saatavuus + `state_db.model_stats` + provider_health/quarantine). `--task-class` painottaa task-luokkakohtaista evidenssiä (`model_stats_task_class`, esim. `rename`, `refactor`). Ei kirjoita configia oletuksena. `--apply` tekee datavetoisen 1:1-korvauksen vain kun `agent.auto_sync_models=apply`, malli on puuttuva/quarantined, ehdokas on high-confidence/best_evidence/family_match/riittävä otos eikä ambigu, ja kohde löytyy `/models`-listasta. Kirjoitus tekee aikaleimatun varmuuskopion `~/.config/forgepath/backup/`-hakemistoon, kommenttisäilyttävän TOML-rivipäivityksen ja `config_model_sync`-audit-eventin. `--json`/CI vaatii `--force-apply`. Kirjoitus tapahtuu vain eksplisiittisellä CLI-komennolla.
- `providers sync` näyttää oletuksena ehdotetut mallivaihdot. `--apply` vaihtaa provider-taulujen yksirivisten `model`-määritysten arvot, säilyttää muun tekstin ja luo alkuperäisestä konfigista aikaleimatun varmuuskopion hakemistoon `~/.config/forgepath/backup/` (luodaan tarvittaessa). Jos mallimääritystä ei voida paikantaa varmasti, synkronointi keskeytyy ennen kirjoittamista. `--no-mark` estää puuttuvien mallien merkitsemisen tilatietokantaan. Kirjoitus tapahtuu vain eksplisiittisellä CLI-komennolla, ei ajonaikaisesti.
- `providers stats`: näyttää paikalliset, opt-in mallikohtaiset laatutilastot `state_db`:stä (kutsut/onnistumiset/virheet/latenssi/failure_class-jakauma). `--task-class` näyttää task-luokkakohtaiset aggregaatit. Ei tallenna promptteja tai sisältöä.
- `providers quotas` näyttää kaikkien konfiguroitujen tarjoajien tilatietokantaan tallennetut kiintiöhavainnot ja tuodut rajat. [Kiintiöiden tallennus ja tuonti](./havainnointi-ja-audit.md#kiintiöiden-tallennus-ja-tarkastelu)
- `providers probe`: lukee builtin tai annetun provider-registryn ja tekee read-only discovery-proben (models/catalog) safe urllib -apureilla. Ei tee chat-probea oletuksena; `--chat-probe` lähettää yhden minimaalisen `max_tokens=1`, `stream:false` -pyynnön valitulle mallille. Raportti ei sisällä API-avaimia/raakabodyja; rate-limit-headerit allowlistataan. `--registry-file` käyttää omaa registry-JSONia (sama skeema). `--export-limit-draft DIR` kirjoittaa **vain eksplisiittisesti** draft-limit-skeletonit (tuntemattomat `null`, `draft=true`, ei reitityspolitiikan automaattimuutosta). Tämä on discovery-työkalu, ei `limits/*.json`-kiintiötiedoston korvike. [Virhekoodit ja reititys](./virhekoodit-ja-reititys.md)

- `providers pack/inspect/validate/test`: käsittelee paikallista ForgePath Provider Package -pakettia (`.fpp`, ZIP). `pack` luo paketin lähdehakemistosta ja lisää `checksums.json`-tarkistussummat. `validate` tarkistaa rakenteen, sallitut tiedostot, tarkistussummat ja virhepohjan resolvoinnin. `test` ajaa paketin deklaratiiviset testitapaukset (`test-cases.toml`).
- `providers install/list/export/remove/rollback`: asentaa validoidun paketin paikalliseen ForgePath-konfiguraatioon (`~/.config/forgepath/providers/<id>/`, asennushistoria `provider-packages/`). `install` vaatii `--yes`-vahvistuksen nähtyjen kohde-/viitemuutosten jälkeen, tekee atomisen asennuksen ja säilyttää varmuuskopion. `remove` säilyttää varmuuskopion ja `rollback` palauttaa edellisen varmuuskopion.

### Trace report

```bash
forgepath trace report <trace.jsonl>
forgepath trace report <trace.jsonl> --json
```

Raportoi latenssi/TTFT/tokenit, virheet/failoverit/cooldownit, selection/provider/node-jakaumat sekä provider-escalations/fallbackit.

## JSON-tapahtumavirta

`--json` tulostaa eventit JSON Lines -muodossa. Tämä sopii automaatioon/agentti-integraatioon.

Tyypillisiä eventtejä: `status`, `plan`, `patch`, `success`, `error`.

Suositus automaatioajoon:

```bash
forgepath "Tehtäväkuvaus" --repo . --dry-run --json
```

Katso myös [Havainnointi ja auditointi](./havainnointi-ja-audit.md) ja [AGENTS.md](../../AGENTS.md).

## Poistumiskoodit

| Koodi | Merkitys |
|---:|---|
| `0` | Onnistui |
| `2` | Konfiguraatiovirhe |
| `3` | Repo/Git-virhe |
| `4` | Agentin/ajon virhe |
| `130` | Keskeytys (Ctrl+C: ensimmäinen pyyntö yrittää siistin lopetuksen, toinen pakottaa keskeytyksen) |
