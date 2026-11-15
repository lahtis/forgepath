# coding-agent

Paikallinen kokeellinen Git-koodausagentti, joka hyödyntää OpenAI-yhteensopivia
rajapintoja (esim. Ollama paikallisesti ja ilmaiset pilvi-API:t).

## Mitä se tekee

1. **Planner**: analysoi projektikartan ja tehtävän, ehdottaa luettavat tiedostot ja suunnitelman.
2. **Context**: rakentaa tiiviin Python-repokartan (AST) ja lukee pyydetyt tiedostot.
3. **Coder**: tuottaa unified diff -muutokset.
4. **Git apply**: soveltaa diffin `git apply` -komennolla ja yrittää korjata virheitä uudelleen.

## Vaatimukset

- Python 3.11+
- Git
- Vähintään yksi OpenAI-yhteensopiva malliendpoint:
  - paikallinen [Ollama](https://ollama.com) (`/v1/chat/completions`), ja/tai
  - pilvi-API, jonka avain on asetettu ympäristömuuttujaan (esim. `OPENROUTER_API_KEY`)

## Asennus

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Konfiguraatio

Asetukset luetaan `config.toml`-tiedostosta (oletus: nykyinen hakemisto, tai `--config`).

Esimerkki:

```toml
[providers.ollama-local]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:32b"
api_key_env = ""        # tyhjä = ei vaadita (Ollama)
timeout = 120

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
```

- `chain` määrittää fallback-järjestyksen roolille.
- Jos `api_key_env` puuttuu/ei ole asetettu, kyseinen endpoint ohitetaan.

## Käyttö

Aja Git-repositoriossa (tai anna polku `--repo`):

```bash
coding-agent "Lisää funktio X tiedostoon Y" --repo /polku/repoon
```

Vaihtoehdot:

```bash
coding-agent "Tehtäväkuvaus" --repo . --config ./config.toml
coding-agent "Tehtäväkuvaus" --dry-run              # luo suunnitelman ja ehdotetun diffin ilman muutoksia
coding-agent "Tehtäväkuvaus" --no-branch            # sovella muutokset nykyiseen haaraan (ei automaattista agenttihaaraa)
```

Oletuksena agentti luo erillisen `agent/<timestamp>-...`-haaran ennen muutosten soveltamista (paitsi `--dry-run`-tilassa).

## Rajoitukset (nykytila)

- Projektikartta sisältää nyt myös muiden kuin Python-tiedostojen kevyen yhteenvedon, mutta syvällinen analyysi (AST) tehdään yhä vain Pythonille.
- Tiedostovalinta ja konteksti rajataan automaattisesti (määrä/koko), joten hyvin suurissa tehtävissä relevantti tiedosto voi joskus jäädä pois.
- Suunnitelma ja diff riippuvat mallin laadusta; virheelliset diffit voivat epäonnistua.
- Ei automaattista commitointia eikä erillistä reviewer-vaihetta ajossa.
- Kokeellinen työkalu – tarkista aina tuotetut muutokset (`git diff`).

## Kehitys

Katso `BACKLOG.md` vaiheistetusta suunnitelmasta.
