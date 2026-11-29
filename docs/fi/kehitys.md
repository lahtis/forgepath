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

[Asennusohjeessa](./aloitus.md#asennus) on komento kaikkien valinnaisten ryhmien asentamiseen samalla kertaa sekä ohje Tree-sitterin kielioppien lisäämiseen.

## Testit ja laadunvarmistus

Aja testit:

```bash
PYTHONPATH=src python3 -m pytest -q
```

Lint (jos käytössä ympäristössä):

```bash
python3 -m ruff check src tests
```

Huom: osa validointityökaluista on ympäristöriippuvaisia; projektin oma CI/testikäytäntö voi vaihdella.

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
