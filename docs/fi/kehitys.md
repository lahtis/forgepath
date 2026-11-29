# Kehittäminen

← [Sisällysluettelo](./README.md)

## Sisältö

- [Kehitysympäristö](#kehitysympäristö)
- [Testit ja laadunvarmistus](#testit-ja-laadunvarmistus)
- [Paikallinen ajo](#paikallinen-ajo)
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

Lähdekoodijakelu (`.tar.gz`, sdist) sisältää `tests/`-hakemiston ja inferenssitestien tarvitsemat esimerkkiasetukset. Pura arkisto, asenna testiriippuvuudet komennolla `python3 -m pip install -e '.[dev]'` ja aja sama pytest-komento puretun paketin juuresta. Wheel-asennus sisältää ajonaikaisen agentin. [Testien ajo-ohje](../../tests/README.md)

Lint (jos käytössä ympäristössä):

```bash
python3 -m ruff check src tests
```

Huom: osa validointityökaluista on ympäristöriippuvaisia; projektin oma CI/testikäytäntö voi vaihdella.

## Paikallinen ajo

```bash
coding-agent "Tehtäväkuvaus" --repo . --dry-run
coding-agent "Tehtäväkuvaus" --repo . --json
coding-agent "Tehtäväkuvaus" --repo . --orchestrate --dry-run
```

Konfiguraation tarkistus:

```bash
coding-agent config validate --repo .
coding-agent providers check --repo .
```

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
