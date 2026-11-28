# Aloitus

← [Sisällysluettelo](./README.md)

## Sisältö

- [Mitä coding-agent tekee](#mitä-coding-agent-tekee)
- [Vaatimukset](#vaatimukset)
- [Asennus](#asennus)
- [Ensimmäinen konfiguraatio](#ensimmäinen-konfiguraatio)
- [Nopea tarkistus](#nopea-tarkistus)
- [Lisenssi](#lisenssi)

## Mitä coding-agent tekee

`coding-agent` on paikallinen kokeellinen Git-koodausagentti, joka hyödyntää OpenAI-yhteensopivia rajapintoja (esim. Ollama paikallisesti ja ilmaiset pilvi-API:t).

Oletuspolku:

1. **Planner** – analysoi projektikartan ja tehtävän, ehdottaa luettavat tiedostot ja suunnitelman.
2. **Context** – rakentaa tiiviin Python-repokartan (AST) ja lukee pyydetyt tiedostot.
3. **Coder** – tuottaa unified diff -muutokset.
4. **Reviewer** *(valinnainen)* – arvioi diffiä ennen soveltamista.
5. **Git apply** – soveltaa diffin `git apply` -komennolla ja yrittää korjata virheitä uudelleen.

Lisäksi saatavilla on kokeelliset opt-in-polut: `--tool-loop` ja `--orchestrate` (ks. [Käyttö](./kaytto.md)).

## Vaatimukset

- Python 3.11+
- Git
- Vähintään yksi OpenAI-yhteensopiva malliendpoint:
  - paikallinen [Ollama](https://ollama.com) (`/v1/chat/completions`), ja/tai
  - pilvi-API, jonka avain on asetettu ympäristömuuttujaan (esim. `OPENROUTER_API_KEY`)

## Asennus

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

`pyproject.toml` määrittää pakolliset riippuvuudet kohdassa `[project].dependencies` ja lisäryhmät kohdassa `[project.optional-dependencies]`. Piste viittaa nykyiseen projektiin. `-e` tekee asennuksesta muokattavan, joten lähdekoodin muutokset näkyvät heti ajossa.

Voit korvata perusasennuksen viimeisen komennon tällä, jos haluat kaikki nykyiset lisäryhmät kerralla.

```bash
python -m pip install -e '.[dev,navigation,treesitter,semantic,hardware]'
```

Jos tarvitset vain yhden ryhmän, käytä esimerkiksi komentoa `python -m pip install -e '.[dev]'`.

| Ryhmä | Mitä se asentaa |
| --- | --- |
| `dev` | Pytest ja Ruff |
| `navigation` | Jedi Python-navigointiin |
| `treesitter`, `semantic` | Tree-sitter-jäsenninkirjasto |
| `hardware` | GPU-tunnistuksen `gpu-detector` |

Tree-sitter-jäsenninkirjaston lisäksi tarvitset käyttämiesi kielten kieliopit. JavaScriptin sekä TypeScriptin ja TSX:n saat komennolla `python -m pip install tree-sitter-javascript tree-sitter-typescript`. LSP-kielipalvelin ja [Code Atlas](../../README.md#valinnainen-code-atlas) asennetaan erikseen, jos otat ne käyttöön.

## Ensimmäinen konfiguraatio

Asetukset luetaan `config.toml`-tiedostosta. Oletusresoluutio (replace-prioriteetti, ei yhdistelyä): `--config` → `./config.toml` → `<repo>/config.toml` → globaali XDG `~/.config/coding-agent/config.toml`. Ensimmäinen löytyvä/valittu konfigi määrittää käytetyn asetuksen.

Luo konfigi:

```bash
coding-agent config init --global
# tai repo-kohtainen
coding-agent config init --repo .
```

Minimiesimerkki (Ollama + OpenRouter):

```toml
[providers.ollama-local]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:32b"
api_key_env = ""        # tyhjä = ei vaadita (Ollama)
timeout = 300

[providers.openrouter-free]
base_url = "https://openrouter.ai/api/v1"
model = "qwen/qwen-2.5-coder-32b-instruct:free"
api_key_env = "OPENROUTER_API_KEY"
timeout = 120

[roles.planner]
chain = ["openrouter-free", "ollama-local"]

[roles.coder]
chain = ["ollama-local", "openrouter-free"]

[roles.reviewer]
chain = ["openrouter-free", "ollama-local"]

[agent]
cooldown_seconds = 900
```

API-avaimet voi asettaa ympäristömuuttujiin tai globaaliin `~/.config/coding-agent/.env`-tiedostoon. CLI lataa sen automaattisesti käynnistyessä; olemassa olevat ympäristömuuttujat eivät ylikirjoitu.

Lisää konfiguraatiosta: [Konfiguraatio](./konfiguraatio.md).

## Nopea tarkistus

Tarkista laitteisto ja konfiguraatio:

```bash
coding-agent hardware
coding-agent config validate --config ./config.toml
coding-agent providers check --config ./config.toml
```

Aja turvallinen dry-run:

```bash
coding-agent "Lisää lyhyt docstring funktioon X" --repo /polku/repoon --dry-run
```

## Lisenssi

- AGPL-3.0-or-later
- © 2026 - Tuomas Lähteenmäki
