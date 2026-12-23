# Forgepathin ominaisuudet

## Perusominaisuudet

- **Git-koodausagentti komentorivillä.** Valitse kohderepo lipulla `--repo` ja anna tehtävä argumenttina tai vakiotulon kautta. [Peruskäyttö](./kaytto.md#peruskäyttö)
- **Suunnitelma ja rivimuutokset.** Agentti kartoittaa repon, valitsee tehtävälle olennaiset tiedostot ja tuottaa Git-diffin. Python-kontekstin valinnassa se hyödyntää AST-analyysiä sekä tuonti- ja kutsugraafia. [Diff-ajo](./kaytto.md#miten-diff-ajo-toimii) · [Python-konteksti](./kaytto.md#python-kontekstin-valinta)
- **Esikatselu ja hyväksyntä.** `--dry-run` näyttää ehdotuksen soveltamatta sitä, `--save-diff` tallentaa sen tiedostoon ja `--confirm` pyytää hyväksynnän ennen soveltamista. [CLI-liput](./kaytto.md#cli-liput)
- **Git-haaran hallinta.** Forgepath soveltaa muutokset oletuksena agenttihaaraan. `--no-branch` kohdistaa muutokset nykyisen haaran työpuuhun. [Git-työnkulku](./arkkitehtuuri.md#git-työnkulku)
- **Paikalliset mallit ja pilvimallit.** OpenAI-yhteensopivat palvelut, kuten paikallinen Ollama ja valitut pilvipalvelut, voi yhdistää roolikohtaisiin malliketjuihin. Virhetilanteessa reititin voi siirtyä seuraavaan käyttökelpoiseen malliin. GTK4-projektiasetuksissa varapalvelut voi määrittää roolikohtaisesti (`role_backup_services`), jolloin sama palvelu voi olla varalla useassa roolissa (ei peräkkäin jonossa). [Mallipalvelut](./providerit/README.md) · [Reititys](./arkkitehtuuri.md#monimalli--ja-monipalvelureititys)
- **Konfiguraation hallinta.** `forgepath config` näyttää käytössä olevan asetustiedoston, tarkistaa asetukset ja luo aloituspohjan. Palvelukohtaiset API-avaimet annetaan ympäristömuuttujien kautta. [Konfiguraatio](./konfiguraatio.md)
- **Tulosteet automaatioon.** `--json` antaa suunnitelman, diffiehdotuksen, tilaviestit ja virheet JSONL-tapahtumina. `--verbose` lisää diagnostiikkaa, ja poistumiskoodi kertoo ajon tuloksen. [Tapahtumavirta](./kaytto.md#json-tapahtumavirta) · [Poistumiskoodit](./kaytto.md#poistumiskoodit)

## Laajennetut ominaisuudet

### Ajotavat ja tarkistukset

- **Roolipohjainen orkestrointi.** `--orchestrate` jakaa työn suunnittelijan ja koodarin kesken. Asetuksilla voi lisätä testaajan, tietoturvaroolin ja katselmoijan sekä ottaa käyttöön korjauskierroksia. [Orkestroitu ajo](./kaytto.md#testaa-ja-katselmoi-ehdotettu-muutos)
- **Kohdennetut tekstimuokkaukset.** `--orchestrate --edit-mode` käyttää JSON-muokkauksia olemassa oleviin tiedostoihin. Soveltaminen edellyttää puhdasta työpuuta. Orkestroija voi rajatuissa tilanteissa yrittää edit-tilaa myös diff-ajon jälkeen. [Edit-tila](./kaytto.md#cli-liput) · [Tarkistukset ja uusintayritykset](./konfiguraatio.md#testerin-pakolliset-tarkistukset)
- **Pakolliset testit ja staattiset tarkistukset.** Testeri voi tarkistaa diffiehdotuksen väliaikaisissa työkopioissa pytestillä, Ruffilla, mypyllä, Pyrightilla, ESLintillä ja Banditilla. Valitut pakolliset tarkistukset toimivat ehdotuksen hyväksyntäehtoina. [Testerin asetukset](./konfiguraatio.md#testerin-pakolliset-tarkistukset)
- **Tietoturvakatselmus.** Security-rooli raportoi ehdotetun muutoksen Bandit-löydökset katselmoijalle. Löydöksiin voi liittää valinnaisen mallin tulkinnan. [Security-rooli](./konfiguraatio.md#security-rooli)
- **Roolikohtaiset taidot.** `forgepath[skills]` tukee paikallisia `SKILL.md`-paketteja. `forgepath skills list` näyttää löydetyt taidot. Orkestroija lataa aktivoidun taidon ohjeet ja rajatut viitteet roolin kontekstiin roolisidonnan ja mahdollisten hakusanojen perusteella. [Taitojen asetukset](./konfiguraatio.md#roolikohtaiset-taidot)

### Työkalut, haku ja muisti

- **Kokeellinen työkalusilmukka.** `--tool-loop` antaa mallin käyttää työkaluja vaiheittain esimerkiksi tiedostojen lukemiseen, muokkaamiseen, koodin etsimiseen sekä Git-historian ja testitulosten tarkasteluun. [Työkalusilmukka](./tiedonhaku-ja-tyokalut.md#tool-loopin-budjetointi-ja-havainnot)
- **Semanttinen haku ja koodinavigaatio.** Paikallinen SQLite-vektori-indeksi tukee koodihakua. Valinnaiset Tree-sitter-, Jedi- ja LSP-integraatiot laajentavat jäsentämistä ja symbolien, määritelmien sekä viitteiden hakua. [Semanttinen haku](./tiedonhaku-ja-tyokalut.md#semanttinen-haku-ja-indeksi) · [LSP ja analyysi](./tiedonhaku-ja-tyokalut.md#lsp-ja-staattinen-analyysi)
- **Python-graafin vienti ja vaihtoehtoinen kontekstihaku.** `forgepath graph export` vie tuonti- ja kutsugraafin JSONiksi. `--atlas` käyttää valinnaista paikallista Code Atlasia kontekstitiedostojen etsimiseen. [Graafin vienti](../graph-export.md) · [Atlas](./kaytto.md#vertaa-python-graafia-ja-atlasia)
- **Dokumentaatio, pakettirekisterit ja verkkohaku.** Työkalut hakevat paketti- ja versiotietoja PyPIstä, npm:stä ja crates.io:sta. Valinnainen `web_search` käyttää paikallista SearXNG:tä tai yleistä JSON-hakurajapintaa. [Hakutyökalut](./tiedonhaku-ja-tyokalut.md#webdocsregistry--työkalut)
- **MCP-työkalut ja projektimuisti.** Työkalusilmukka tukee sallittuja paikallisia `stdio`- ja etä-HTTP-lukutyökaluja. Orkestroitu ajo voi hakea etäkontekstia ennen suunnittelua. SQLite-projektimuisti rajaa muistihaun kohdeprojektiin. [Etä-MCP ja Macro](./konfiguraatio.md#etä-mcp-ja-macro) · [Projektimuisti](./konfiguraatio.md#muisti)
- **Rajattu komentoajo.** Valinnainen `run_shell` suorittaa sallittujen argumenttilistojen komentoja paikallisesti tai erikseen määritetyssä OCI-, Bubblewrap-, Firejail- tai gVisor-ympäristössä. Opt-in `sandbox_profile` voi nostaa execin sandboxiin CI:ssä/aina. [Komentoajon asetukset](./konfiguraatio.md#exec-ja-run_shell)
- **Turvalliset Git-mutaatiot (opt-in).** `git_add`/`git_commit`/`git_checkout` (vain branch-operaatiot) vaativat `[tools.git_write]`-luvan ja vahvistuksen; suojatut haarat, clean-checkout, ref-validointi ja salaisuussanitoja estävät yleisimmät virheet. [Git-mutaatiotyökalut](./konfiguraatio.md#git-mutaatiotyökalut-opt-in)

### Reititys, ylläpito ja raportointi

- **Solmupoolit ja kiintiöreititys.** Valinnainen solmupooli voi huomioida prioriteetin, kuormituksen ja tunnisteet. Kiintiöreititys voi käyttää tarjoajien rajatiedostoja ja ajon aikana havaittuja kiintiöitä. [Solmupooli](./konfiguraatio.md#node-pooli) · [Kiintiöreititys](./virhekoodit-ja-reititys.md#ennakoiva-reititys)
- **Projektin API-budjetit.** SQLite-kirjanpito seuraa ilmaisten, maksullisten ja paikallisten reittien käyttöä. Maksulliset reitit voi rajata myös varaketjuissa. [Budjettiasetukset](konfiguraatio.md#projektin-api-budjetit) · [GTK4:n budjettinäkymä](../../src/forgepath/ui/gtk4/README.md#api-budgets)
- **Mallien saatavuus ja laatutilastot.** `forgepath providers` tarkistaa mallien saatavuuden, ehdottaa korvaavia malleja, synkronoi asetuksia erillisestä pyynnöstä ja raportoi laatu- sekä kiintiötietoja. [Tarjoajakomennot](./kaytto.md#providers) · [Mallien laatupisteet](./virhekoodit-ja-reititys.md#mallien-laatupisteet)
- **Jäljitys ja audit-loki.** Valinnainen trace tallentaa mallikutsujen latenssia, tokenimääriä ja reititysvalintoja. `forgepath trace report` koostaa tiedot raportiksi. `--audit-log` kirjaa esimerkiksi työkalukutsut sekä haaran luonnin ja muutosten soveltamisen. [Havainnointi ja auditointi](./havainnointi-ja-audit.md)
- **Itsenäiset tietoturva-auditoinnit.** `forgepath audit` tukee Python-koodin Bandit-tarkastusta, lukittujen riippuvuuksien pip-audit-tarkastusta ja salaisuuksien etsintää Gitleaksilla tai TruffleHogilla. Skannerit vaativat omat riippuvuutensa. [Audit-komento](./kaytto.md#audit)
- **Laitteistotiedot.** `forgepath hardware` näyttää käyttöjärjestelmän, suorittimen ja muistin sekä valinnaisen GPU-tunnistuksen tulokset. [Hardware-komento](./kaytto.md#hardware)
- **Toistettava diff/edit-benchmark.** Repon vertailuskriptit ajavat tehtävät samoista Git-lähtötiloista ja tarkistavat ehdotuksia muun muassa pytestillä ja Ruffilla. [Benchmarkin käyttö](../../benchmarks/demo-compare/README.md)
