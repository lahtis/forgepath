# Rajoitukset ja tunnetut ongelmat

← [Sisällysluettelo](./README.md)

## Sisältö

- [Nykyiset rajoitukset](#nykyiset-rajoitukset)
- [Tunnetut ongelmat / riskialueet](#tunnetut-ongelmat--riskialueet)
- [Käyttösuositukset](#käyttösuositukset)

## Nykyiset rajoitukset

- **Projektikartta ja analyysi**: Pythonille syvempi AST-analyysi; muille kielille kevyt yhteenveto.
- **Kontekstin rajaus**: tiedostovalinta ja konteksti rajataan automaattisesti (määrä/koko), joten relevantti tiedosto voi joskus jäädä pois.
- **Malliriippuvuus**: suunnitelma, katselmointi ja diff riippuvat mallin laadusta; virheelliset diffit voivat silti epäonnistua.
- **Ei automaattista commitointia**: käyttäjä tarkistaa ja committoi muutokset itse.
- **Kokeellinen työkalu**: tarkista aina tuotetut muutokset (`git diff`, testit, review).

## Tunnetut ongelmat / riskialueet

- **Provider-epävakaus / rate limitit**: ilmaiset tai kuormitetut endpointit voivat palauttaa 429/401/404/transient-virheitä. Käytä `providers check/sync`, trace-raporttia ja cooldown-havaintoja.
- **Edit/diff-moodien varianssi**: pienissä muokkauksissa edit-moodi voi olla tarkempi, mutta monimutkaisissa refaktoreissa diff voi olla sopivampi; mittaa compare-runeilla ennen oletusmuutoksia.
- **Exec-turvallisuus**: `run_shell`-guardrailit ovat best-effort, ei täydellinen turvallisuusraja. Oletus local-runner ei ole sandbox. OCI-runner on opt-in kovennus.
- **LSP/työkaluriippuvuudet**: LSP, tree-sitter, ruff, pyright/mypy, tsc/eslint jne. ovat ympäristöriippuvaisia; puuttuvat työkalut näkyvät best-effort-havaintoina.
- **Config-synkronointi**: `providers sync --apply` päivittää yksirivisiä provider-taulujen `model`-määrityksiä. Poikkeuksellinen TOML-rakenne voi vaatia arvon muokkaamisen käsin.

## Käyttösuositukset

- Aloita `--dry-run` ennen mutaatiota.
- Käytä `--json` ja/tai `--audit-log` automaatiossa.
- Tarkista `git diff` ja aja testit ennen commitia.
- Ota `run_shell` käyttöön vain tarvittaessa ja mieluiten `allowlist` + `oci`-runnerilla.
- Pidä provider-konfigi ja state_db ajan tasalla (`providers check/sync`).
