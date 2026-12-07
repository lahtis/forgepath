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

- **Mallin ulostulo on epäluotettava syöte.** Diff, patch, komento, selitys ja triage voivat olla virheellisiä tai haitallisia. Älä mergeä mallin muutosta suoraan ilman tarkistusta.
- **Eristä muutos:** aja agentti puhtaassa branchissa/worktreessä. Tarkista `git diff`, aja testit ja deterministiset tarkistimet (esim. `ruff`, `bandit`, `semgrep`, projektin omat testit) ennen mergeä.
- **Ihminen hyväksyy merge:n.** Malli ei saa olla automaattinen merge-auktoriteetti tuotantokoodiin.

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

Vanhan `restricted-shell`-asetuksen migraatio kuvataan [konfiguraatio-ohjeessa](konfiguraatio.md#exec-ja-run_shell).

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

## bwrap-runner (opt-in, Linux)

`runner = "bwrap"` on kevyt Linux-sandbox-vaihtoehto OCI:lle. Se käyttää `bubblewrap`ia (`bwrap`) ja samaa `ExecRunner`-rajapintaa/allowlist-politiikkaa kuin local/OCI.

```toml
[tools.exec]
enabled = true
mode = "allowlist"
runner = "bwrap"
bwrap_executable = "bwrap"
bwrap_network = "none"   # none | host
bwrap_read_only_root = true
# bwrap_extra_args = ["--new-session"]
```

Tyypillinen profiili:

- erilliset Linux-namespacet (`--unshare-pid/ipc/uts`, oletuksena myös `--unshare-net`)
- `--die-with-parent`, `--proc /proc`, `--dev /dev`, `--tmpfs /tmp`
- järjestelmähakemistot bindataan read-onlyna (vain olemassa olevat polut)
- repo bindataan `/work`:iin (kirjoitettava), cwd rajataan repo-juuren alle
- env välitetään vain allowlistin mukaan (`--clearenv` + `--setenv`)

Rajoitukset:

- bwrap on **opt-in-kovennus**, ei täydellinen turvallisuusraja.
- Vaatii Linuxin ja toimivan `bwrap`-asennuksen; puuttuessa ajo epäonnistuu selkeästi.
- Oletusprofiili bindaa hostin järjestelmähakemistoja read-onlyna yhteensopivuuden vuoksi; tämä ei ole sama kuin minimaalinen OCI-image.
- Ei automaattista fallbackia local/OCI-runneriin.

## Auditointi ja salaisuudet

- Audit-loki on opt-in (`--audit-log`, `agent.audit_log`, `FORGEPATH_AUDIT_LOG`).
- Audit kirjaa työkalu/git-tapahtumia ja metadataa; argumentit ja details-kentät redaktoidaan/scrubbataan best-effort-periaatteella.
- Trace/CLI/logit käyttävät salaisuusscrubbausta; silti älä kirjaa salaisuuksia, API-avaimia, täysiä HTTP-bodyja tai koko tiedostosisältöjä lokiin. Redaktio ei korvaa salaisten arvojen pitämistä pois konfigista ja tulosteista.
- **Käytäntö:** ei salaisuuksia konfigiin, lokeihin, traceen, audit-tapahtumiin, CLI-tulosteisiin tai mallikontekstiin. Uusien tietopolkujen on käytettävä keskitettyä redaktiota/scrubbausta ja regressiotestejä. `tests/test_redaction.py` sisältää allow/deny-regressiotestit ja automaattiset guard-testit (tunnetut sinkit, raaka JSONL, CLI stderr, src stderr-allowlist, CLI stdout JSON).
- API-avaimet annetaan env-muuttujina/`.env`:ssä, ei `config.toml`:iin. `.env` ladataan vain käyttäjäkohtaisesta turvallisesta polusta (oletus `~/.config/forgepath/.env`), ei projektireposta; liian avoimista oikeuksista varoitetaan.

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

Valinnainen [Security-rooli](./konfiguraatio.md#security-rooli) raportoi ehdotetun muutoksen Bandit-löydökset käyttäjälle ja Reviewerille. Se käyttää Testerin raporttia, jos Bandit on jo ajettu samalle ehdotukselle.

**Periaate: SAST + LLM triage, ei LLM-only-skanneri.**

- Mikään malli ei “tunne” Python-turvallisuutta luotettavasti itsessään. Pienet paikallismallit (esim. 7B/8B) eivät sovellu ensisijaiseen haavoittuvuusanalyysiin: ne voivat missata bugeja ja tuottaa vääriä hälytyksiä.
- Bandit tuottaa löydökset, joihin valinnainen mallin tulkinta voi liittää kontekstin, korjausehdotuksen, kiireellisyyden ja tarpeen ihmisen tarkastukselle.
- LLM ei saa esittää varmaa haavoittuvuutta ilman työkalun/lähteen/konkreettisen kooditodisteen tukea. Tuettomat väitteet merkitään epävarmoiksi.
- Jos riittävää mallikapasiteettia ei ole, käytä deterministic-only-tarkistusta. Pieni malli ei saa olla oletus security-analyysiroolissa.
- Mallin tuottama koodi, patch, komento, selitys ja triage ovat epäluotettavaa dataa, kunnes validointi, testit ja review hyväksyvät ne. Myös mallisyötteet/mallitiedostot/workspace-data ovat osa hyökkäpintaa.

## Bandit-auditoinnin tarkastetut havainnot

Ensimmäisessä koko repon auditissa Bandit ilmoitti 2 107 havaintoa. Sovelluskoodissa oli 113 havaintoa, joista yksi oli korkea (B602) ja kuusi keskitasoa.

- **B602 ja B604:** korjaus poisti komentotulkin valinnan prosessiajureista. `run_shell` käyttää konfiguroidun sallintalistan täsmällisiä argumenttilistoja.
- **B608:** `StateDB.save_quota_limits` ja `StateDB.load_quota_limits` lisäävät SQL-tekstiin vakioidun sarakelistan. Syötearvot sidotaan parametreina.
- **B108:** OCI-ajurin `/tmp` on kontin tmpfs-liitospiste. Redaktiotestin `/tmp` on testisyötteen esimerkkipolku.
- **B101:** kutsukohtien analysoijan argumenttitarkistus käyttää eksplisiittistä poikkeusta. Pytestin `assert`-lauseet ovat odotettuja testihavaintoja.

J5:n Bandit-tarkastus tallentaa kunkin ehdotuksen lähtötilan vertailua varten muistiin. Näin portin lähtötaso vastaa tiedostoja, joihin patch sovelletaan. Koko projektin auditointi näyttää myös olemassa olevat löydökset. [Auditointikomennon käyttö](kaytto.md#audit)

## Python-riippuvuuksien auditointi

`forgepath audit --requirements requirements.txt` tai `forgepath audit --poetry-lock poetry.lock` tarkistaa lukitun pakettilistan tunnettuja PyPI:n tietoturvailmoituksia vasten. Verkkokyselyihin käytetään paketinnimiä ja versioita. Syötteen pitää kattaa tarkastettavan ympäristön transitiiviset riippuvuudet. Skannerin ohittama paketti tekee tarkastuksesta osittaisen. [Riippuvuusauditoinnin käyttö](kaytto.md#riippuvuusauditointi)

## Salaisuuksien tarkastus

`forgepath audit --secrets` skannaa staged-muutokset Gitleaksilla ja `--git-history` vaihtaa kohteeksi paikallisen Git-historian. Forgepath käyttää metatietomallia, joka jättää avaimet, salasanalöydösten arvot, lähderivit ja commit-viestit raportin ulkopuolelle. Gitleaksin oma tuloste jää skanneriprosessin ja Forgepathin välille. [Salaisuuksien etsintä](kaytto.md#salaisuuksien-etsintä)

Vaihtoehto `--secrets --secret-scanner trufflehog` tarkastaa paikalliset tekstitiedostot ja raportoi löydöksistä vain metatiedot. Skannaus käynnistyy ainoastaan tällä valinnalla ja käyttää paikallista tunnistusta avainten verkkovarmennuksen ollessa pois käytöstä. [TruffleHogin käyttö](kaytto.md#trufflehog-tiedostoskannerina)

## Tunnetut rajat

- Ei täyttä sandbox-eristystä oletuksena.
- Blocklistit eivät kata kaikkia vaarallisia komentoja.
- LLM:n tuottama diff/komento voi olla virheellinen tai haitallinen; tarkista muutokset (`git diff`, testit, audit/trace).
- Oletus sandbox valituille rooleille/CI on myöhempää kehitystä (ks. BACKLOG).
