# Forgepath

Paikallinen kokeellinen Git-koodausagentti, joka hyödyntää OpenAI-yhteensopivia
rajapintoja (esim. Ollama paikallisesti ja ilmaiset pilvi-API:t).

Roolikohtainen monimalli- ja monipalvelureititys voi yhdistää paikallisia ja
pilvimalleja samaan varaketjuun ja vaihtaa automaattisesti seuraavaan
käyttökelpoiseen malliin. [Reitityksen arkkitehtuuri](./docs/fi/arkkitehtuuri.md#monimalli--ja-monipalvelureititys)

## Pika-aloitus

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .

forgepath config init --global
forgepath "Lisää lyhyt docstring funktioon X" --repo /polku/repoon --dry-run
```

`--dry-run` näyttää ehdotetut rivimuutokset esikatseluna ja jättää työpuun ennalleen. [CLI-liput ja käyttöesimerkit](./docs/fi/kaytto.md#cli-liput)

Useimmat valinnaiset Python-riippuvuudet voi asentaa `all`-lisäryhmällä. Prompt Guard asennetaan erikseen ryhmällä `prompt-guard`. Se sisältää terminaalikomennot `forgepath status` ja `forgepath monitor` sekä benchmarkin Python-työkalut. [Asennusohje](./docs/fi/aloitus.md#asennus)

```bash
python -m pip install -e '.[all]'
```

## Dokumentaatio

- **[Dokumentaation etusivu](docs/README.md)**
- **[Suomenkielinen dokumentaatio (TOC)](./docs/fi/README.md)**
  - [Aloitus](./docs/fi/aloitus.md)
  - [Käyttö](./docs/fi/kaytto.md)
  - [Prompt Guard ja verkkohakutulosten suodatus](./docs/fi/kaytto.md#valinnainen-kehoteinjektioiden-tarkistus)
  - [Konfiguraatio](./docs/fi/konfiguraatio.md)
  - [Arkkitehtuuri](./docs/fi/arkkitehtuuri.md)
  - [Turvallisuus](./docs/fi/turvallisuus.md)
  - [Havainnointi ja auditointi](./docs/fi/havainnointi-ja-audit.md)
  - [Tiedonhaku ja työkalut](./docs/fi/tiedonhaku-ja-tyokalut.md)
  - [Rajoitukset ja tunnetut ongelmat](./docs/fi/rajoitukset-ja-tunnetut-ongelmat.md)
  - [Kehittäminen](./docs/fi/kehitys.md)

- [GTK4-työpöytäsovellus](src/forgepath/ui/gtk4/README.md)
- [egui-virhesääntöeditori ja simulaatio](src/forgepath/ui/egui/README.md)

## Projektin sisäiset dokumentit

- [BACKLOG.md](./BACKLOG.md)
- [Kehityssuunnitelmat](docs/suunnitelmat/README.md)
- [CHANGELOG.md](./CHANGELOG.md)
- [AGENTS.md](./AGENTS.md)
- [Suunta / visio](./docs/direction.md)
- [Compare runs](./docs/compare-runs/README.md)
- [demo-compare-benchmark](./benchmarks/demo-compare/README.md)

## Tila

Kokeellinen työkalu. Tarkista aina tuotetut muutokset (`git diff`), aja testit ja käytä `--dry-run` ennen mutaatiota. Oletusmuutospolku on diff-workflow; `--tool-loop` ja `--orchestrate` ovat opt-in.

## Python-riippuvuusgraafi

Diff- ja edit-ajot käyttävät oletuksena Forgepathin omaa Pythonin tuonti- ja kutsugraafia. Saman graafin voi viedä Forgepathin version 1 JSON-muotoon. [Python-kontekstin valinta](docs/fi/kaytto.md#python-kontekstin-valinta) · [JSON-vientimuoto](docs/graph-export.md)

Atlas on valinnainen vertailupolku kontekstivalinnalle. [Native- ja Atlas-vertailu](docs/fi/kaytto.md#vertaa-python-graafia-ja-atlasia)

## Lisenssi

- AGPL-3.0-or-later
- © 2026 - Tuomas Lähteenmäki
