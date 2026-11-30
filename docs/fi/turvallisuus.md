# Turvallisuus

← [Sisällysluettelo](./README.md)

## Sisältö

- [Perusperiaate](#perusperiaate)
- [Työkalujen validointi ja rajaukset](#työkalujen-validointi-ja-rajaukset)
- [run_shell ja exec-runnerit](#run_shell-ja-exec-runnerit)
- [OCI-runner (opt-in)](#oci-runner-opt-in)
- [Auditointi ja salaisuudet](#auditointi-ja-salaisuudet)
- [Tunnetut rajat](#tunnetut-rajat)

## Perusperiaate

`forgepath` käyttää **best-effort guardraileja**, ei täydellistä turvallisuusrajaa. Työkalusuoritus, komentorajaukset ja prompttien data-erottelu vähentävät riskiä, mutta ne eivät korvaa sandboxia, käyttöoikeusrajoja tai ihmisen tarkistusta.

## Työkalujen validointi ja rajaukset

- Työkalujen suoritus käyttää keskitettyä argumenttivalidointia (`ToolRegistry.execute`/validointi).
- Repo-polkuja rajoitetaan perusrajoituksin; polut ulos reposta estetään työkaluissa, joissa se on relevanttia.
- Mutaatiotyökalut estetään dry-run/tool-loop -rajoitusten mukaisesti.
- `run_tests`/`run_linter`/`run_typecheck`/`run_tsc`/`run_eslint` ajavat rajattuja paikallisia validointikomentoja (`shell=False`, best-effort havaintoja), ei sandboxia.
- Promptit/työkalutulokset käsitellään datana (ei ohjeina) kontekstissa.

## run_shell ja exec-runnerit

`run_shell` on **oletuksena pois käytöstä**. Se rekisteröidään vain kun `[tools.exec] enabled = true`.

### Oletus: local + allowlist

- `runner = "local"`
- `mode = "allowlist"`
- vaatii `argv`-listan, joka täsmää konfiguroituun allowlistiin
- ajaa `shell=False`
- ei sandboxia

### Restricted-shell

- `mode = "restricted-shell"` on eksplisiittinen opt-in
- sallii `command`-merkkijonon/argv-muunnoksen
- yhä guardrailit: cwd repo-rajattu, timeout-cap, `stdin=DEVNULL`, output-rajaus, env-allowlist-sanitointi, blocklist, audit

### Exec-guardrailit

- repo-cwd-rajaus
- timeout-cap (`timeout_max`)
- `stdin=DEVNULL`
- output-rajaus/truncate
- env-allowlist-sanitointi (vain sallitut env-muuttujat)
- allowlist/blocklist-tarkistus
- auditointi (policy/argv/runner/status)

Nämä ovat **best-effort guardraileja, eivät turvallisuusrajaa**.

## OCI-runner (opt-in)

`runner = "oci"` ajaa komennon OCI-kontissa. Oletus executable on `docker`, `podman` tuettu.

```toml
[tools.exec]
enabled = true
mode = "allowlist"
runner = "oci"
oci_executable = "docker"
oci_image = "python:3.12-slim"
oci_network = "none"
oci_read_only_root = true
```

Tyypillinen kovennus:

- repo mountataan `/work`:iin
- cwd tarkistetaan repo-juuren alle
- env välitetään vain allowlistin mukaan (`-e`)
- oletus `--network none`
- read-only rootfs + `/tmp` tmpfs
- cpu/mem/pids/extra args konfiguroitavissa

Rajoitukset:

- OCI on **opt-in-kovennus**, ei täydellinen turvallisuusraja.
- Jos `oci_executable` puuttuu, ajo epäonnistuu selkeästi (ei hiljaista fallbackia localiin).
- Container image ja host-konfiguraatio vaikuttavat turvallisuuteen.

## Auditointi ja salaisuudet

- Audit-loki on opt-in (`--audit-log`, `agent.audit_log`, `FORGEPATH_AUDIT_LOG`).
- Audit kirjaa työkalu/git-tapahtumia ja metadataa; argumentit redaktoidaan.
- Älä kirjaa salaisuuksia, API-avaimia, täysiä HTTP-bodyja tai koko tiedostosisältöjä lokiin.
- API-avaimet annetaan env-muuttujina/`.env`:ssä, ei `config.toml`:iin.

Katso: [Havainnointi ja auditointi](./havainnointi-ja-audit.md).

## Projektimuisti

Projektimuisti on opt-in ja oletuksena pois (`[memory].enabled=false`). 

- **Luku/haku:** read-only; projektieristetty `project_id`:llä.
- **Kirjoitus/poisto:** vaatii `memory.allow_write=true` ja erillisen kutsuluvan. Oletuksena pois.
- **Cloud-konteksti:** `allow_cloud_context=false` oletuksena estää muistitodisteiden/`memory_search`-tulosten altistamisen cloud-kohteelle. Konservatiivinen guard tarkistaa coder-role chainin tierit.
- **Fail-open:** sallittu vain provider-virheille; käyttöoikeusesto ei fail-openaa.
- **Ulkoiset adapterit:** `gbrain`/`mcp` ovat config-hookkeja; ilman erillistä toteutettua adapteria ei tehdä implisiittistä ulkoista muistiyhteyttä.

Katso: [Muisti](./konfiguraatio.md#muisti).

## Koodimuutosten tietoturvakatselmus

Valinnainen [Security-rooli](./konfiguraatio.md#security-rooli) etsii ehdotetusta diffistä mahdollisia haavoittuvuuksia. Se raportoi löydökset käyttäjälle ja antaa ne reviewerille itsenäisesti tarkistettaviksi. Löydökset perustuvat mallin arvioon ehdotetusta muutoksesta.

## Tunnetut rajat

- Ei täyttä sandbox-eristystä oletuksena.
- `local-restricted-shell` on korkeamman riskin tila; käytä vain tietoisesti.
- Blocklistit eivät kata kaikkia vaarallisia komentoja.
- LLM:n tuottama diff/komento voi olla virheellinen tai haitallinen; tarkista muutokset (`git diff`, testit, audit/trace).
- Oletus sandbox valituille rooleille/CI ja bwrap-runner ovat myöhempää kehitystä (ks. BACKLOG).
