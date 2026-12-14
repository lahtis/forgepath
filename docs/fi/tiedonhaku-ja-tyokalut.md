# Tiedonhaku ja työkalupolitiikka

← [Sisällysluettelo](./README.md)

## Sisältö

- [Lähdeprioriteetti](#lähdeprioriteetti)
- [Repo-kartta ja Python-symbolit](#repo-kartta-ja-python-symbolit)
- [Semanttinen haku ja indeksi](#semanttinen-haku-ja-indeksi)
- [LSP ja staattinen analyysi](#lsp-ja-staattinen-analyysi)
- [Web/docs/registry -työkalut](#webdocsregistry--työkalut)
- [Tool-loopin budjetointi ja havainnot](#tool-loopin-budjetointi-ja-havainnot)

## Lähdeprioriteetti

Agentin tiedonhakupolitiikka suosii paikallista ja luotettavaa evidenssiä:

1. **Repo-tiedostot ja paikallinen konteksti** (`read_file`, `list_dir`, `glob_files`, `grep`, `semantic_search`, symbolit)
2. **Git-historia** (`git_status`, `git_diff`, `git_log`, `git_blame`, `git_show`, repo-evidence)
3. **Versiotarkka dokumentaatio** (`fetch_docs`)
4. **Pakettirekisterit** (`package_info`: PyPI/npm/crates.io)
5. **Web-haku** (`web_search`) vain viimeisenä keinona, opt-in ja rajoitettu

Tavoite: välttää arvailua ja pitää muutokset repo-kontekstin mukaisina.

## Repo-kartta ja Python-symbolit

Repo-kartta tiivistää Python-tiedostojen määrittelyt Pythonin omalla AST-jäsentimellä. Tavallinen diff-ajo käyttää yhteistä rajattua AST-välimuistia kartan ja myöhemmin valittujen tiedostojen symboliyhteenvetojen muodostamiseen. `python_symbols` näyttää myös sisäkkäiset luokat, funktiot ja metodit sekä niiden täydet nimet. Python-analyysi hyväksyy UTF-8-tiedostot, joissa on BOM, sekä isot `.PY`-tiedostopäätteet.

Repo-kartta ja vektori-indeksi ohittavat repon ulkopuolelle osoittavat symboliset linkit. Git-repossa semanttinen indeksointi käyttää `git ls-files --cached --others --exclude-standard` -listaa, joten `.gitignore`-säännöt huomioidaan; lisäksi käytössä ovat oletusohituslistat (`.venv`, `node_modules`, binäärit, suuret tiedostot). Indeksi päivittyy inkrementaalisesti mtime-pohjaisesti (`semantic_index_build`). Mallille kootun tiedostokontekstin merkkirajaan sisältyvät otsikot, erottimet ja lukuvirhe- tai ohitusilmoitukset.

## Semanttinen haku ja indeksi

`semantic_search` tukee:

- **vector**: paikallinen SQLite-indeksi + hashing-embeddingit (offline)
- **lexical/AST-fallback**: käytetään kun indeksiä ei ole tai vector-haku ei sovi

Indeksin rakennus:

- tool-loopissa: `semantic_index_build`
- oletuspolku: `.forgepath_index.sqlite3`
- ohitus: `FORGEPATH_INDEX_PATH`

## LSP ja staattinen analyysi

- **Tree-sitter** jäsentää indeksoitavia tiedostoja, kun kielioppi on asennettu. Se käyttää uudelleen saman kielen jäsennintä ja välttää päällekkäiset lohkot esimerkiksi luokan ja sen metodien kohdalla. Katkaistun lohkon loppurivi vastaa tallennettua tekstiä. [Kielioppien asennus](./aloitus.md#asennus)
- **LSP** käyttää `FORGEPATH_LSP_COMMAND`-muuttujassa määritettyä stdio-kielipalvelinta symbolien, määritelmien, viittausten, hover-tietojen, diagnostiikan, kooditoimintojen ja uudelleennimeämisten hakuun. Yksittäisen stdio-pyynnön tai ilmoituksen oletusaikakatkaisu on 15 sekuntia, minkä jälkeen asiakas sulkee palvelinprosessin.
- **`lsp_apply_workspace_edit`** soveltaa `changes`- ja `documentChanges`-kenttien tekstimuokkauksia repon sisällä. Se käyttää UTF-16-sijainteja, säilyttää olemassa olevat rivinvaihdot, validoi muokkaukset ensin ja yrittää palauttaa tiedostot kirjoitusvirheen jälkeen. Työkalu on käytettävissä kirjoittavassa ajossa.
- **Python-navigaatio (kevyt/valinnainen):** `python_outline` tuottaa AST+symtable-rajauksen (importit, symbolit, sama-tiedoston kutsuhierarkia, scope-yhteenveto). `python_goto_definition` ja `python_find_references` käyttävät `jedi`ä jos asennettu; `python_pyright` käyttää `basedpyright/pyright` CLI:tä jos asennettu; `python_cst_parse` käyttää `libcst`:iä jos asennettu. Valinnaiset työkalut rekisteröidään laiskasti ja niiden saatavuus ohjataan `[tools.optional]`-asetuksilla (`auto|enabled|disabled`) sekä CLI-lipuilla `--enable/--disable-typecheck|jedi|libcst` tai `--enable/--disable-optional-tool NAME`. `auto` piilottaa työkalun jos riippuvuus puuttuu; `enabled` rekisteröi työkalun ja se palauttaa `status="unavailable"` jos riippuvuus puuttuu ajossa.
- **Validointityökaluihin** kuuluvat `python_validate`, `run_tests`, `run_linter`, `run_typecheck`, `run_tsc` ja `run_eslint`. Valinnainen `python_pyright` (basedpyright/pyright CLI, `[tools.optional].pyright`) tuottaa tyyppidiagnostiikkaa jos asennettu. Aikakatkaistun komennon tulos sisältää siihen asti kertyneen tulosteen.

Nämä ovat ympäristöriippuvaisia havaintoja, eivät itsessään todistetta oikeellisuudesta.

## Web/docs/registry -työkalut

- `package_info`: paketin olemassaolo, versiot, riippuvuudet rekistereistä.
- `fetch_docs`: versiotietoista dokumentaatiota/linkkejä (freshness/source-priority).
- `web_search`: valinnainen haku paikallisen SearXNG:n (`FORGEPATH_SEARXNG_URL`) tai yleisen JSON-hakurajapinnan (`FORGEPATH_SEARCH_API_URL`) kautta. Työkalu käyttää ulkoista hakua viimeisenä keinona ja hylkää kyselyt, jotka näyttävät sisältävän paikallista koodia, polkuja tai salaisuuksia.

### Paikallinen SearXNG

Lisää SearXNG:n `settings.yml`-tiedostossa `json` olemassa olevaan `search.formats`-listaan ja käynnistä SearXNG uudelleen. `html` pitää web-käyttöliittymän käytössä. [SearXNG:n hakurajapinta](https://docs.searxng.org/dev/search_api.html)

```yaml
search:
  formats:
    - html
    - json
```

```bash
export FORGEPATH_SEARXNG_URL=http://localhost:8080/
forgepath "Selvitä tunnetun pytest-virheen syy" --repo . --tool-loop --dry-run
```

Osoitteeksi käy `localhost`, `127.0.0.1` tai `[::1]`. Forgepath kutsuu
`/search`-rajapintaa suoraan. Jos kumpikin hakutausta on asetettu, Forgepath
valitsee SearXNG:n. Paikallinen SearXNG välittää hakusanan sille määritetyille
hakukoneille. [SearXNG:n hakuparametrit](https://docs.searxng.org/dev/search_api.html#parameters)

## Projektimuisti

Valinnainen paikallinen projektimuisti on oletuksena pois päältä. Kun `[memory].enabled=true`, tool-loop voi saada käyttöön `memory_search`-työkalun (read-only) ja konservatiivisen muistitodisteen promptiin.

- **Eristys:** haku/kirjoitus/poisto rajataan `project_id`:hen (repo-polku), kun `project_isolation=true`.
- **Cloud-suoja:** jos coder-role chain voi käyttää ei-local-provideria eikä `allow_cloud_context=true`, muistia ei injektoida promptiin eikä `memory_search`-työkalua rekisteröidä.
- **Kirjoitus:** kirjoitus/poisto vaativat `allow_write=true` konfigissa ja erillisen kutsuluvan; oletuksena pois.
- **Fail-open:** provider-virhe voi fail-openata tyhjäksi; käyttöoikeuden esto ei fail-openaa.

Katso asetukset: [Muisti](./konfiguraatio.md#muisti).

## Tool-loopin budjetointi ja havainnot

Tool-loop on kokeellinen opt-in (`--tool-loop` / `agent.tool_loop`).

- Työkaluspeceissä on reititysmetatieto: `priority_group`, `source_type`, `use_when`.
- Tulokset tiivistetään/trunkoidaan token-arvion ja vaiheen perusteella.
- Tulosmeta sisältää mm. `reliability`, `confidence`, `stale_risk`, varoitukset.
- Tool-loop seuraa ristiriitoja/vanhentumisriskejä ja ylläpitää relevance-priorisoitua scratchpad-muistia pitkissä sessioissa.

Oletusmuutospolku on edelleen diff-workflow; `--orchestrate` tarjoaa roolipohjaisen diff-orkestroinnin opt-inina.

Työkalusilmukka voi tallentaa merkittäviä havaintoja, kuten työkalun virheen, projektin `scratch/run-*.md`-tiedostoon. Kansio syntyy ensimmäisestä muistiinpanosta. Forgepath ohittaa kansion Gitin paikallisella `info/exclude`-säännöllä. Esikatseluajo ei kirjoita muistiinpanoja.

Työkalusilmukka lukee ajon alussa enintään kolmen uusimman muistiinpanotiedoston lopusta enintään 1 000 tavua kustakin. Havainnot annetaan mallille taustatietona.
