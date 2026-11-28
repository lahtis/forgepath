# Käyttö

← [Sisällysluettelo](./README.md)

## Sisältö

- [Peruskäyttö](#peruskäyttö)
- [CLI-liput](#cli-liput)
- [Python-kontekstin valinta](#python-kontekstin-valinta)
- [Tietoturvakatselmus](#tietoturvakatselmus)
- [Alakomennot](#alakomennot)
- [JSON-tapahtumavirta](#json-tapahtumavirta)
- [Poistumiskoodit](#poistumiskoodit)

## Peruskäyttö

Aja Git-repositoriossa (tai anna polku `--repo`):

```bash
coding-agent "Lisää funktio X tiedostoon Y" --repo /polku/repoon
```

Prompt voidaan antaa myös stdinistä:

```bash
echo "Tehtäväkuvaus" | coding-agent --repo .
```

Oletuksena agentti luo erillisen `agent/<timestamp>-...`-haaran ennen muutosten soveltamista (paitsi `--dry-run`-tilassa). Jos `roles.reviewer` on määritelty, diff katselmoidaan ennen soveltamista.

## Python-kontekstin valinta

Diff- ja edit-ajoissa coding-agent rakentaa oman Pythonin tuonti- ja kutsugraafin projektikartan AST-puista. Plannerin tiedostot tulevat ensin. Jos planner ei valitse Python-tiedostoa, tehtävässä yksikäsitteisesti nimetty tiedosto tai symboli voi toimia lähtökohtana.

Agentti lisää enintään kolme suoraan liittyvää tiedostoa ennen avainsanahakua. Ensin painavat tehtävässä nimetty symboli ja osumat symbolin nimen osiin. Esimerkiksi `selection` vastaa osaa `select` ja painaa enemmän kuin lähtötiedoston nimestä toistuva `context`. Tämän jälkeen suorat kutsujat saavat etusijan. Ajoloki kertoo suhteen ja lähderivin. Tiedosto- ja merkkirajat pätevät myös graafin valintaan.

Analyysi tukee absoluuttisia ja suhteellisia tuonteja, `src/`-asettelua ja moduulitason tuontialiaksia. Kutsut ratkaistaan yksikäsitteisiin määrittelyihin. Dynaamiset tuonnit, uudelleensidotut nimet ja epäselvät metodikutsut jäävät ratkaisematta. Ulkoisen Code Atlasin valinnainen käyttötapa on kuvattu projektin etusivulla. [Code Atlas -integraatio](../../README.md)

## CLI-liput

| Lippu | Kuvaus |
|---|---|
| `--repo PATH` | Kohderepositorio (oletus: nykyinen hakemisto) |
| `--config FILE` | Käytettävä `config.toml` |
| `--dry-run` | Luo suunnitelman ja diff-ehdotuksen ilman muutoksia |
| `--no-branch` | Sovella muutokset nykyiseen haaraan |
| `--confirm` | Kysy hyväksyntä ennen `git apply`a (interaktiivinen, ei `--json`) |
| `--verbose` | Yksityiskohtaisempi lokitus (stderr) |
| `--save-diff FILE` | Tallenna viimeisin diff tiedostoon |
| `--json` | Tulosta eventit JSON Lines -muodossa |
| `--audit-log FILE` | Opt-in JSONL audit-loki |
| `--tool-loop` | Kokeellinen tool-calling -silmukka (opt-in) |
| `--orchestrate` | Roolipohjainen orkestrointi diff-flow’ssa (opt-in, J5-runko) |
| `--edit-mode` | Edit-moodi orkestroinnissa: JSON-muokkaukset olemassa oleviin tiedostoihin (`--orchestrate` mukana) |

Esimerkkejä:

```bash
coding-agent "Tehtäväkuvaus" --repo . --config ./config.toml
coding-agent "Tehtäväkuvaus" --dry-run
coding-agent "Tehtäväkuvaus" --no-branch
coding-agent "Tehtäväkuvaus" --verbose
coding-agent "Tehtäväkuvaus" --save-diff out.patch
coding-agent "Tehtäväkuvaus" --json
coding-agent "Tehtäväkuvaus" --confirm
coding-agent "Tehtäväkuvaus" --audit-log audit.jsonl
coding-agent "Tehtäväkuvaus" --tool-loop
coding-agent "Tehtäväkuvaus" --orchestrate
coding-agent "Tehtäväkuvaus" --orchestrate --edit-mode
```

## Tietoturvakatselmus

Kun `[roles.security]` on otettu käyttöön, `--orchestrate` tarkastaa ehdotetun diffin. Tarkistus toimii myös `--dry-run`-ajossa.

```bash
coding-agent "Lisää syötteen validointi" --repo . --orchestrate --dry-run
```

Löydökset näkyvät komentorivillä. `--json`-tilassa onnistuneen tarkistuksen `status`-tapahtuman `data` sisältää JSON-raportin merkkijonona. `--audit-log` tallentaa `security_review`-tapahtuman ja löydösten metatiedot. Löydös tai tarkistuksen virhe ei itsessään muuta ajon lopputulosta.

[Security-roolin asetukset](./konfiguraatio.md#security-rooli)

## Alakomennot

### Config

```bash
coding-agent config path [--repo PATH] [--config FILE]
coding-agent config show [--repo PATH] [--config FILE] [--json]
coding-agent config validate [--repo PATH] [--config FILE]
coding-agent config init [--global | --repo PATH | --path FILE] [--force]
```

### Hardware

```bash
coding-agent hardware        # CPU/RAM/OS, GPUt jos gpu-detector asennettu
coding-agent hardware --json # koneystävällinen tuloste
# Valinnainen GPU-tunnistus: pip install -e .[hardware]
```

### Providers

```bash
coding-agent providers check [--repo PATH] [--config FILE] [--no-mark]
coding-agent providers sync  [--repo PATH] [--config FILE] [--apply] [--no-mark]
coding-agent providers stats [--repo PATH] [--config FILE] [--json] [--provider NAME] [--model NAME]
coding-agent providers quotas [--repo PATH] [--config FILE] [--import-limits FILE] [--provider NAME] [--model NAME] [--json]
```

- `providers check`: kysyy providerin `/v1/models`-endpointista, normalisoi mallitunnukset ja raportoi puuttuvat konfiguroidut mallit; voi merkitä ne `state_db`:hen (`NOT_FOUND`) seuraavia ajoja varten.
- `providers sync` näyttää oletuksena ehdotetut mallivaihdot. `--apply` vaihtaa kyseiset `model`-arvot, säilyttää muut TOML-arvot ja luo alkuperäisestä tiedostosta `.bak`-varmuuskopion. Kirjoitus voi muuttaa tiedoston muotoilua ja poistaa kommentteja. `--no-mark` estää puuttuvien mallien merkitsemisen tilatietokantaan.
- `providers stats`: näyttää paikalliset, opt-in mallikohtaiset laatutilastot `state_db`:stä (kutsut/onnistumiset/virheet/latenssi/failure_class-jakauma). Ei tallenna promptteja tai sisältöä.
- `providers quotas` näyttää kaikkien konfiguroitujen tarjoajien tilatietokantaan tallennetut kiintiöhavainnot ja tuodut rajat. [Kiintiöiden tallennus ja tuonti](./havainnointi-ja-audit.md#kiintiöiden-tallennus-ja-tarkastelu)

### Trace report

```bash
coding-agent trace report <trace.jsonl>
coding-agent trace report <trace.jsonl> --json
```

Raportoi latenssi/TTFT/tokenit, virheet/failoverit/cooldownit, selection/provider/node-jakaumat sekä provider-escalations/fallbackit.

## JSON-tapahtumavirta

`--json` tulostaa eventit JSON Lines -muodossa. Tämä sopii automaatioon/agentti-integraatioon.

Tyypillisiä eventtejä: `status`, `plan`, `patch`, `success`, `error`.

Suositus automaatioajoon:

```bash
coding-agent "Tehtäväkuvaus" --repo . --dry-run --json
```

Katso myös [Havainnointi ja auditointi](./havainnointi-ja-audit.md) ja [AGENTS.md](../../AGENTS.md).

## Poistumiskoodit

| Koodi | Merkitys |
|---:|---|
| `0` | Onnistui |
| `2` | Konfiguraatiovirhe |
| `3` | Repo/Git-virhe |
| `4` | Agentin/ajon virhe |
| `130` | Keskeytys |
