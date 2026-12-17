# forgepath – suomenkielinen dokumentaatio

Tämä hakemisto sisältää `forgepath`-projektin käyttäjä- ja ylläpitodokumentaation suomeksi.

## Sisällysluettelo

1. **Aloitus**
   - [Perusominaisuudet ja laajennetut ominaisuudet](./ominaisuudet.md)
   - [Asennus ja vaatimukset](./aloitus.md)
   - [Ensimmäinen konfiguraatio](./aloitus.md#ensimmäinen-konfiguraatio)
   - [Nopea tarkistus](./aloitus.md#nopea-tarkistus)
2. **Käyttö**
   - [CLI-komennot ja liput](./kaytto.md)
   - [JSON-tapahtumavirta](./kaytto.md#json-tapahtumavirta)
   - [Alakomennot: config, hardware, providers](./kaytto.md#alakomennot)
   - [Poistumiskoodit](./kaytto.md#poistumiskoodit)
3. **Provider-paketit (FPP)**
   - [Paikallinen paketinhallinta](./provider-paketit.md)
   - [Paketointi, validointi, testaus ja asennus](./provider-paketit.md#komennot)
   - [Asennuspolut, vienti ja rollback](./provider-paketit.md#asennuspolut)
   - [Suunnitelma ja formaatti](../suunnitelmat/provider-package-and-blueprint-editor.md)
4. **Konfiguraatio**
   - [Kokonaiset TOML-esimerkit](./konfiguraatioesimerkit.md)
     - [Kahden palvelimen solmupooli](./konfiguraatioesimerkit.md#5-kahden-palvelimen-solmupooli)
     - [Pilvi- ja paikallissolmut samassa poolissa](./konfiguraatioesimerkit.md#6-pilvi--ja-paikallissolmut-samassa-poolissa)
   - [Konfiguraation resoluutio](./konfiguraatio.md#resoluutio)
   - [Providerit ja roolit](./konfiguraatio.md#providerit-ja-roolit)
   - [Mallipalvelujen käyttöönotto palveluittain](./providerit/README.md)
     - [Cohere](./providerit/cohere.md)
   - [Agent-asetukset](./konfiguraatio.md#agent-asetukset)
   - [Node-pooli](./konfiguraatio.md#node-pooli)
   - [Etä-MCP ja Macro](./konfiguraatio.md#etä-mcp-ja-macro)
   - [Monimalli- ja monipalvelureititys](./arkkitehtuuri.md#monimalli--ja-monipalvelureititys)
   - [Exec ja run_shell](./konfiguraatio.md#exec-ja-run_shell)
   - [Termit](./konfiguraatio.md#termit)
5. **Arkkitehtuuri ja työkalut**
   - [Arkkitehtuuri](./arkkitehtuuri.md)
   - [Tietovirta ja roolit](./arkkitehtuuri.md#roolit)
   - [Tiedonhaku ja työkalupolitiikka](./tiedonhaku-ja-tyokalut.md)
   - [UI-kerros ja vaihdettava käyttöliittymä](../suunnitelmat/ui-kerros.md)
6. **Turvallisuus ja havainnointi**
   - [Prompt Guard ja verkkohakutulosten suodatus](./kaytto.md#valinnainen-kehoteinjektioiden-tarkistus)
   - [Security-roolin käyttöönotto](./konfiguraatio.md#security-rooli)
   - [Turvallisuusrajat ja runnerit](./turvallisuus.md)
   - [Havainnointi ja auditointi](./havainnointi-ja-audit.md)
7. **Viite**
   - [Virhekoodit ja mallien reititys](./virhekoodit-ja-reititys.md)
   - [Malli-identiteetti](./malli-identiteetti.md)
   - [Mallihavainnot](./mallihavainnot.md)
   - [Rajoitukset ja tunnetut ongelmat](./rajoitukset-ja-tunnetut-ongelmat.md)
   - [Kehittäminen](./kehitys.md)

## Projektin sisäiset dokumentit

- [BACKLOG.md](../../BACKLOG.md) – vaiheistus, nykytila ja avoimet työt
- [CHANGELOG.md](../../CHANGELOG.md) – muutoshistoria
- [AGENTS.md](../../AGENTS.md) – ohjeet agentti-/automaatiotyölle repossa
- [Diff/edit-benchmark](../../benchmarks/demo-compare/README.md) – käynnistys, asetukset ja raportin tulkinta
- [Aiemmat vertailuajot](../compare-runs/README.md) – raportit ja mittarit
- [Kehityssuunnitelmat](../suunnitelmat/README.md) – tarjoajayhteensopivuus, arviointi ja projektimuisti
- [Dokumentaation etusivu](../README.md) – myös kokeilut ja lähdekoodin kartta

## Huomautus kieliversioista

Tämä on suomenkielinen dokumentaatio. Englanninkielinen versio suunnitellaan myöhemmin; tiedostorakenne pyritään pitämään käännösystävällisenä.
