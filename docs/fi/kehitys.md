# Kehittäminen

← [Sisällysluettelo](./README.md)

## Sisältö

- [Kehitysympäristö](#kehitysympäristö)
- [Testit ja laadunvarmistus](#testit-ja-laadunvarmistus)
- [Paikallinen ajo](#paikallinen-ajo)
- [Diff/edit-benchmark](#diffedit-benchmark)
- [Dokumentaatio ja muutoshallinta](#dokumentaatio-ja-muutoshallinta)

## Kehitysympäristö

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

[Asennusohjeessa](./aloitus.md#asennus) on komento yleisimpien valinnaisten ryhmien asentamiseen samalla kertaa sekä ohje Tree-sitterin kielioppien lisäämiseen.

## Testit ja laadunvarmistus

Aja ensin Ruffin tarkistus. Se raportoi muun muassa syntaksi- ja tuontivirheet.
Mypy ja Pyright ovat erillisiä tyyppitarkistimia.

```bash
python3 -m ruff check src tests
```

MCP-muutoksissa aja ensin kohdistetut testit ja lopuksi koko testisarja.

```bash
PYTHONPATH=src python3 -m pytest -q tests/test_mcp*.py
PYTHONPATH=src python3 -m pytest -q
```

MCP:n HTTP- ja OAuth-testit käyttävät testivastauksia ja simuloitua paluukutsua.
Jos tarvitset oikean HTTP-yhteyden integraatiotestiin, käytä testille avattua
paikallista palvelinta. Salli selaimen ja ulkoisen verkon käyttö vain erikseen
valituissa live-tarkistuksissa.

Suorita Ruffin automaattikorjaus erillisenä, hyväksyttynä vaiheena rajatuille
tiedostoille ja tarkasta syntynyt diff. Korjaa löydöksen syy. Päivitä vanhentunut
testi, kun vaadittu käyttäytyminen muuttuu, ja säilytä vastaavat väittämät.
Perustele poikkeus lint-sääntöön, jos projekti tarvitsee sellaisen.

## Paikallinen ajo

```bash
forgepath "Tehtäväkuvaus" --repo . --dry-run
forgepath "Tehtäväkuvaus" --repo . --json
forgepath "Tehtäväkuvaus" --repo . --orchestrate --dry-run
```

Konfiguraation tarkistus:

```bash
forgepath config validate --repo .
forgepath providers check --repo .
```

## Diff/edit-benchmark

Benchmark vertaa samoja tehtäviä diff- ja edit-ajotavoilla. Käynnistä vertailu Forgepathin juuresta komennolla `./benchmarks/run-compare.sh`. Käytä toistoissa samaa tehtävälistaa, lähtöversiota ja tarjoajaketjuja, kun vertailet tuloksia. Skripti tallentaa jokaisen ajon omaan numeroituun hakemistoonsa. [Benchmarkin käyttö ja tulosten tulkinta](../../benchmarks/demo-compare/README.md)

## Dokumentaatio ja muutoshallinta

- Käyttäjä-/käyttödokumentaatio: `docs/fi/`
- Arkkitehtuuri: `docs/fi/arkkitehtuuri.md`
- Suunnitelma/backlog: [BACKLOG.md](../../BACKLOG.md)
- [Valinnaisen MCP-integraation kehityssuunnitelma](../suunnitelmat/mcp-integraatio.md)
- Muutokset: [CHANGELOG.md](../../CHANGELOG.md)
- Agentti/automaatio-ohjeet: [AGENTS.md](../../AGENTS.md)
- Vertailuajot: [docs/compare-runs/README.md](../compare-runs/README.md)

Kun teet muutoksia:

- päivitä relevantti dokumentaatio
- lisää/päivitä testit tarpeen mukaan
- päivitä `CHANGELOG.md`
- pidä BACKLOG linjassa toteutetun ja seuraavan työn kanssa
