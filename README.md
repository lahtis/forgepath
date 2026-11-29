# coding-agent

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

coding-agent config init --global
coding-agent "Lisää lyhyt docstring funktioon X" --repo /polku/repoon --dry-run
```

`--dry-run` näyttää ehdotetut rivimuutokset esikatseluna ja jättää työpuun ennalleen. [CLI-liput ja käyttöesimerkit](./docs/fi/kaytto.md#cli-liput)

Jos haluat kaikki valinnaiset riippuvuusryhmät, käytä seuraavaa asennuskomentoa. [Asennusohje](./docs/fi/aloitus.md#asennus)

```bash
python -m pip install -e '.[dev,navigation,treesitter,semantic,hardware]'
```

## Dokumentaatio

- **[Dokumentaation etusivu](docs/README.md)**
- **[Suomenkielinen dokumentaatio (TOC)](./docs/fi/README.md)**
  - [Aloitus](./docs/fi/aloitus.md)
  - [Käyttö](./docs/fi/kaytto.md)
  - [Konfiguraatio](./docs/fi/konfiguraatio.md)
  - [Arkkitehtuuri](./docs/fi/arkkitehtuuri.md)
  - [Turvallisuus](./docs/fi/turvallisuus.md)
  - [Havainnointi ja auditointi](./docs/fi/havainnointi-ja-audit.md)
  - [Tiedonhaku ja työkalut](./docs/fi/tiedonhaku-ja-tyokalut.md)
  - [Rajoitukset ja tunnetut ongelmat](./docs/fi/rajoitukset-ja-tunnetut-ongelmat.md)
  - [Kehittäminen](./docs/fi/kehitys.md)

## Projektin sisäiset dokumentit

- [BACKLOG.md](./BACKLOG.md)
- [Kehityssuunnitelmat](docs/suunnitelmat/README.md)
- [CHANGELOG.md](./CHANGELOG.md)
- [AGENTS.md](./AGENTS.md)
- [Suunta / visio](./docs/direction.md)
- [Compare runs](./docs/compare-runs/README.md)
- [demo-compare-testiprojekti](./examples/demo-compare/README.md)

## Tila

Kokeellinen työkalu. Tarkista aina tuotetut muutokset (`git diff`), aja testit ja käytä `--dry-run` ennen mutaatiota. Oletusmuutospolku on diff-workflow; `--tool-loop` ja `--orchestrate` ovat opt-in.

## Valinnainen Code Atlas

```bash
coding-agent "Update context selection" --repo /polku/repoon --dry-run \
  --atlas /polku/code-atlas/atlas.py
```

Diff- ja edit-ajot käyttävät oletuksena coding-agentin omaa Pythonin tuonti- ja kutsugraafia. [Python-kontekstin valinta](docs/fi/kaytto.md#python-kontekstin-valinta)

`--atlas` käyttää erikseen asennettua, luotettua Code Atlasia diff- ja orkestrointiajoissa, myös edit-moodissa. Python-lähtötiedoston perusteella Atlas voi lisätä enintään kolme siihen liittyvää tiedostoa nykyisen kontekstibudjetin sisällä. Ajon tilaviesti näyttää lisätyt tiedostot. Jos Atlas-ajo epäonnistuu, agentti jatkaa hakusanavalinnalla.

Osoita `--atlas` analysoitavan repon ulkopuoliseen asennukseen. Atlas ajetaan väliaikaiselle kopiolle Gitin seuraamista Python-tiedostoista rajatulla ympäristöllä. Pilotin prosessi käyttää paikallisen käyttäjän oikeuksia, joten käytä luotettua Atlas-asennusta.

## Lisenssi

- AGPL-3.0-or-later
- © 2026 - Tuomas Lähteenmäki
