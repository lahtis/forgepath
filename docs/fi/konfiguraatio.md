# Konfiguraatio

← [Sisällysluettelo](./README.md)

## Sisältö

- [Resoluutio](#resoluutio)
- [Perusrakenne](#perusrakenne)
- [Kokonaiset TOML-esimerkit](./konfiguraatioesimerkit.md)
- [Providerit ja roolit](#providerit-ja-roolit)
- [Agent-asetukset](#agent-asetukset)
- [Projektin API-budjetit](#projektin-api-budjetit)
- [Paikalliset inferenssipalvelimet](#paikalliset-inferenssipalvelimet)
- [LAN-inferenssipalvelimet](#lan-inferenssipalvelimet)
- [Node-pooli](#node-pooli)
- [Exec ja run_shell](#exec-ja-run_shell)
- [Hot reload ja .env](#hot-reload-ja-env)
- [Termit](#termit)

## Resoluutio

Konfiguraatio luetaan `config.toml`-tiedostosta tai `pyproject.toml`:n `[tool.forgepath]`-osiosta. Resoluutio on **replace-prioriteetti** (ei yhdistelyä):

1. `--config <path>` (jos tiedosto on `pyproject.toml`, luetaan `[tool.forgepath]`)
2. `./config.toml` (cwd)
3. `./pyproject.toml` jos sisältää `[tool.forgepath]`
4. `<repo>/config.toml`
5. `<repo>/pyproject.toml` jos sisältää `[tool.forgepath]`
6. Globaali XDG: `~/.config/forgepath/config.toml`

Ensimmäinen löytyvä/valittu konfigi määrittää käytetyn asetuksen. Jos konfigia ei löydy, oletuspolku on `./config.toml` ja lataus epäonnistuu selkeästi (CLI exit-koodi `2`).

Hallintakomennot:

```bash
forgepath config path [--repo PATH] [--config FILE]
forgepath config show [--repo PATH] [--config FILE] [--json]
forgepath config validate [--repo PATH] [--config FILE]
forgepath config init [--global | --repo PATH | --path FILE] [--force]
```

## Perusrakenne

```toml
[providers.<nimi>]
base_url = "https://..."
model = "..."
api_key_env = "ENV_VAR_NAME"
timeout = 120

[roles.planner]
chain = ["provider-a", "provider-b"]

[roles.coder]
chain = ["provider-a"]

[roles.reviewer] # valinnainen
chain = ["provider-a"]

[agent]
cooldown_seconds = 900
```

Salaisuuksia ei tallenneta konfigiin; käytä `api_key_env`-viittauksia ympäristömuuttujiin tai globaaliin `.env`-tiedostoon.

## Providerit ja roolit

Palvelukohtaiset osoitteet, avaimet ja TOML-esimerkit ovat [mallipalvelujen käyttöönotto-ohjeissa](./providerit/README.md).

### Provider

| Kenttä | Tyyppi | Kuvaus |
|---|---|---|
| `base_url` | string | OpenAI-yhteensopivan API:n perusosoite |
| `model` | string | Mallin tunnus |
| `api_key_env` | string | API-avaimen ympäristömuuttuja; tyhjä = ei vaadita |
| `api_key_optional` | bool | Oletus `false`. Arvolla `true` reititin käyttää `api_key_env`-avainta, kun se on saatavilla, ja sallii pyynnön ilman avainta, kun muuttuja on tyhjä tai puuttuu. Sama kenttä toimii `[nodes.<nimi>]`-osiossa. |
| `timeout` | int | Pyyntöaikakatkaisu sekunteina |
| `models_response_max_bytes` | int | Mallilistan lukuraja tavuina komennoille `providers check` ja `providers sync`. Oletus 65 536 (64 KiB). Sallittu alue 1–16 777 216 tavua (enintään 16 MiB). |
| `max_ctx` | int | Kontekstikokoarvio (oletus 4096) |
| `num_ctx` | int | Ollaman valinnainen konteksti-ikkuna tokeneina. Asetus välitetään suoraan Ollaman `/api/chat`-pyyntöön ja toimii oletuksena myös reitityksen `max_ctx`-arvona. |
| `supports_tools` | bool | Tool-calling -tuki (provider-riippuvainen) |
| `extra_body` | table/dict | Valinnaiset vendor-kohtaiset lisäkentät chat-payloadiin. Yhdistetään pyyntöön, mutta ei saa ylikirjoittaa `model/messages/stream`. Arvot redaktoidaan audit/trace/LLM-IO-lokeista (vain avainnimet). |

Voit muuttaa Ollaman konteksti-ikkunaa lisäämällä tarjoajan olemassa olevaan osioon `num_ctx`-rivin. Arvo annetaan positiivisena kokonaislukuna ja luetaan seuraavaan ajoon. `base_url` voi edelleen päättyä `/v1`. Kun asetus puuttuu, mallikutsut kulkevat OpenAI-yhteensopivan rajapinnan kautta.

```toml
num_ctx = 8192
```

Forgepathin smoke-benchmarkissa `gemma4:e4b` katkesi viidesti noin 4096 tokenin kohdalla. Kun konteksti nostettiin 8192 tokeniin, uusinta-ajon kaikki 50 Ollama 2:n kutsua onnistuivat, myös kaksi vanhan rajan ylittänyttä kutsua (4401 ja 5219 tokenia). Kokonaiskesto vaihteli uusinta-ajoissa 4 minuutista 8 sekunnista 7 minuuttiin 40 sekuntiin. Reititys ja korjauskierrokset vaihtelivat ajojen välillä, joten kokonaiskestosta ei voi päätellä kontekstiasetuksen vaikutusta nopeuteen. [Benchmark-vertailu](../compare-runs/1.39/README.md)

Konteksti sisältää sekä syötteen että vastauksen. Jos haluat rajata myös generoitujen tokenien määrää, aseta tarjoajan `extra_body.max_tokens`. Forgepath välittää sen Ollaman natiivissa pyynnössä `num_predict`-asetuksena.

Jos OpenRouterin mallilista ylittää oletusrajan, lisää olemassa olevaan `[providers.openrouter]`-osioon esimerkiksi seuraava rivi.

```toml
models_response_max_bytes = 1048576 # 1 MiB
```

### Roolit

Pakolliset: `planner`, `coder`. Valinnaiset: `reviewer`, `tester`, `security`.

```toml
[roles.coder]
chain = ["ollama-local", "openrouter-free"]
enabled = true
retry_on_changes = true
model = ""          # valinnainen roolikohtainen mallivihje
provider = ""       # valinnainen roolikohtainen provider-vihje
prefer_tags = []    # vaikuttaa poolivalintaan kun pooli käytössä
temperature = 0.0   # valinnainen roolikohtainen oletus
```

Huomioita:

- `chain` määrittää fallback-järjestyksen roolille.
- Jos `api_key_env` nimeää ympäristömuuttujan ja sen arvo puuttuu, kyseinen endpoint ohitetaan. Tyhjä `api_key_env` sopii palveluun, joka toimii ilman avainta.
- `reviewer` tarkistaa ehdotetun lopputuloksen alkuperäistä tehtävää ja suunnitelmaa vasten ennen soveltamista tai dry-run-hyväksyntää. Mahdollisella korjauskierroksella coder tarkistaa palautteen tehtävää ja diffiä vasten.
- `tester` on valinnainen orkestroidussa ajossa (`--orchestrate`). Aseta `[roles.tester]`-osioon `enabled = true`. Pelkkää pytest-havaintoa varten määritä myös `chain` käyttämään olemassa olevaa tarjoajan nimeä. Pakollisia tarkistuksia varten määritä `required_checks`. Tester soveltaa ehdotetun diffin väliaikaiseen kopioon ja välittää tarkistusten yhteenvedon reviewerille, jos rooli on käytössä. Tämä toimii myös `--dry-run`-ajossa. Kopio sisältää Gitin seuraamat tiedostot sekä seuraamattomat tiedostot, joita Git ei ohita. Gitin metatiedot jäävät repon työhakemistoon.
- `prefer_tags` vaikuttaa vain kun node-pooli on konfiguroitu.

#### Vastausvaraus mallille ja roolille

Aseta roolin oletus avaimella `roles.<rooli>.response_tokens`. Plannerin ja Coderin aiemmat `agent.*_response_tokens`-asetukset toimivat roolin oletuksena, kun roolitaulusta puuttuu arvo.

```toml
[roles.coder]
chain = ["groq", "ollama-local"]
response_tokens = 3000

[providers.groq.model_response_tokens.coder]
"openai/gpt-oss-120b" = 8000

[providers.ollama-local.model_response_tokens.coder]
"qwen2.5-coder:7b" = 1500
```

Arvot lisätään olemassa oleviin tarjoaja-asetuksiin. Solmupoolissa vastaava taulu on `nodes.<solmu>.model_response_tokens.<rooli>`. Jokaisen malliyrityksen vastausvaraus valitaan järjestyksessä mallin ja roolin ohitus, roolin oletus, tarjoajan pyyntöoletus ja automaattinen varaus. Syötebudjetti on käytössä oleva konteksti-ikkuna vähennettynä toteutuneella vastausvarauksella. Reititin laskee jaon uudelleen mallin vaihtuessa.

### Roolikohtaiset taidot

Asenna `pip install 'forgepath[skills]'` ja lisää asetukset käyttämääsi TOML-tiedostoon.
Taidot ovat käytössä `--orchestrate`-ajoissa mallia käyttävillä rooleilla `planner`, `coder`,
`reviewer` ja `security`. Security käyttää taidon ohjeita silloin, kun sen mallikatselmus
käynnistyy. Tester suorittaa tarkistukset ilman mallia.

```toml
[skills]
directory = ".forgepath/skills"

[skills.roles]
coder = ["python-style"]
reviewer = ["code-review"]

[skills.triggers]
python-style = ["python", "pytest"]
```

Suhteellinen polku alkaa asetustiedoston hakemistosta. Voit käyttää myös absoluuttista
polkua tai `~/`-alkuista polkua. Jos luot asetukset ohjelmallisesti ilman tiedostoa,
suhteellinen polku alkaa kohderepon juuresta.
`forgepath skills list` ja `--orchestrate` luovat määritetyn hakemiston ja sen
puuttuvat ylähakemistot automaattisesti. Esimerkiksi `directory = "~/.config/forgepath/skills"`
antaa usean repon käyttää samaa hakemistoa.

Taito löydetään, kun asetetun hakemiston suorassa alihakemistossa on `SKILL.md`.
Löytö lukee YAML-otsakkeen ja rekisteröi nimen, kuvauksen ja tiedostopolun.
Komento `forgepath skills list [--repo PATH] [--config FILE] [--json]` näyttää
löydetyt taidot ja niiden roolisidonnat. Viallisen otsakkeen tiedot näkyvät
listauksen varoituksena tai JSON-tuloksen virheissä.

Yllä oleva asetus löytää esimerkiksi tiedoston
`.forgepath/skills/python-style/SKILL.md`. Käytä
[Agent Skills -muotoa](https://agentskills.io/specification), jossa YAML-otsakkeen
`name` vastaa paketin hakemiston nimeä ja `description` kuvaa taidon. Kirjoita
varsinaiset ohjeet otsakkeen alle Markdownina. Esimerkiksi `[Ohjeet](references/style.md)`
tai koodilainaus `references/style.md` tuo kyseisen UTF-8-tiedoston roolin kontekstiin.
Pidä viitepolut välilyönnittöminä. Lyhyt viite mahtuu mukaan kokonaan. Pidemmästä
viitteestä paikallinen haku poimii enintään kolme katkelmaa alkuperäisen tehtävän
sanaosumien perusteella. Yhdestä viitteestä voi päätyä kontekstiin enintään 4 KiB.
Binääriviitteet ja pitkät viitteet ilman sanaosumia ohitetaan. Haku lukee enintään
2 MiB kustakin viitteestä ja yhteensä 8 MiB roolia kohti. Yhden roolin
taidon ohjeiden ja viitteiden yhteinen raja on 32 KiB, ja ohjeet saavat tilan ensin.

Kun taidolla on `skills.triggers`-listaus, vähintään yhden sanan tai ilmauksen pitää
esiintyä alkuperäisessä tehtävässä kokonaisena. Haku ohittaa kirjainkoon ja tasaa
välilyönnit. Esimerkissä reviewer saa `code-review`-ohjeet aina, kun rooli ajetaan.
Ajossa näkyy aktivoidun taidon nimi, rooli ja aktivointisyy. Viitetiedoston lukuvirhe tai
ohjeiden kokorajan ylitys keskeyttää ajon. Jos valinnainen
`SKILL.md` puuttuu, sen YAML-otsake on virheellinen tai siinä ei ole ohjetekstiä,
Forgepath kirjaa varoituksen ja jatkaa roolin sisäänrakennetulla promptilla. Muut
kelvolliset roolille valitut taidot täydentävät promptia entiseen tapaan.

Löydetyt taidot ovat oletusarvoisesti passiivisia. Forgepath lataa ohjetekstin ja
viitteet vasta, kun valitsemasi asetustiedosto sitoo taidon ajettavaan rooliin
ja mahdollinen hakusanaehto täyttyy. Paketin ilmoittamat työkaluluvat sivuutetaan.

Kopioi tarkistamasi paketit asetettuun hakemistoon esimerkiksi
[Anthropicsin kokoelmasta](https://github.com/anthropics/skills) tai
[VoltAgentin hakemiston](https://github.com/VoltAgent/awesome-agent-skills) linkkien kautta.
Forgepath välittää ohjetekstin roolille valitun mallipalvelun kautta. Integraatio
kattaa `SKILL.md`-tekstin sekä siitä suoraan viitatut `references/`-tekstit.
Pakettien skriptit, liitetiedostot ja työkalulupakentät jäävät lataajan käsittelyn ulkopuolelle.

[Reviewerin ja Testerin käyttöönottoesimerkki](./kaytto.md#testaa-ja-katselmoi-ehdotettu-muutos)

#### Testerin pakolliset tarkistukset

Määritä orkestroidun diff-ajon tarkistukset projektin `config.toml`-tiedostossa. Pakollisia tarkistuksia ajava testeri toimii paikallisesti ilman malliketjua.

```toml
[roles.tester]
enabled = true
required_checks = ["ruff", "pytest"]
```

Jos käytät `pyproject.toml`-tiedostoa, testerin otsikko on `[tool.forgepath.roles.tester]`. Määritä tarjoajat sekä planner- ja coder-roolit samaan tiedostoon `tool.forgepath`-etuliitteellä. Forgepathin oma `pyproject.toml` sisältää esimerkin paikallisella Ollamalla ja kaikilla viidellä tarkistuksella. Kun samassa hakemistossa on myös `config.toml`, valitse `pyproject.toml` ajossa lipulla `--config pyproject.toml`.

Voit valita listaan yhden tai useamman tarkistuksen. Testeri ajaa tarkistukset
listan järjestyksessä ja raportoi jokaisen tuloksen erikseen. Yllä olevassa
esimerkissä Ruff tarkistaa tyylin ja tuonnit ennen pytestiä.
Jos haluat myös muotoilutarkistuksen, käytä listaa
`required_checks = ["ruff", "ruff-format", "pytest"]`. Muotoilutarkistus
raportoi, mitkä tiedostot Ruff muotoilisi, ja jättää ehdotuksen sisällön ennalleen.

| Nimi | Tarkistus |
| --- | --- |
| `pytest` | `python3 -m pytest -q` |
| `ruff` | `python3 -m ruff check .` |
| `ruff-format` | `python3 -m ruff format --check .` |
| `mypy` | `python3 -m mypy .` |
| `pyright` | `python3 -m pyright .` |
| `eslint` | ESLint projektin juuressa. Työkalu etsitään ensin `npx --no-install` -komennolla ja sitten `PATH`-hakupolusta. |
| `bandit` | Estää uudet Bandit-löydökset Python-tiedostoissa valitusta vakavuusrajasta alkaen. Asenna valinnainen `forgepath[security]` samaan ympäristöön kuin Forgepath. |

Python-työkalujen pitää olla käytettävissä sillä `python3`:lla, jolla testeri ajaa tarkistukset. ESLint ja sen tarvitsemat riippuvuudet pitää olla saatavilla myös väliaikaisesta kopiosta. Gitin ohittamat polut, kuten tyypillinen `node_modules/`, jäävät pois kopiosta.

Jokainen tarkistus ajetaan omassa väliaikaisessa kopiossaan, johon ehdotettu muutos on sovellettu. Käytössä oleva reviewer saa jokaisen tarkistuksen tilan ja lyhyen yhteenvedon. Jos tarkistus löytää virheen, koodari saa yhteenvedon ja voi korjata ehdotusta jäljellä olevien yritysten puitteissa myös ilman revieweria. Kun reviewer hylkää ehdotuksen ja sen `retry_on_changes` on pois päältä, ajo päättyy ilman uutta yritystä.

Aseta `ruff_fix_imports = true` ja lisää `ruff` Testerin `required_checks`-listaan, kun haluat Ruffin lajittelevan edit-ehdotuksen muuttamien Python-tiedostojen tuonnit ennen pakollisia tarkastuksia. Lisää myös `pytest` listaan, jos haluat testata korjatun ehdotuksen. Tuontikorjaus käyttää vain sääntöä I001. Valinnainen `ruff_format_edits = true` ajaa myös Ruffin muotoilijan ehdotuksen muuttamille Python-tiedostoille samassa testikopiossa. Reviewer ja hyväksyntätarkastukset saavat korjatun ehdotuksen.

Ruffin esikäsittely käyttää ehdotuksen diffissä näkyviä Python-tiedostoja. Jos edit-operaatiot kumoavat toisensa, tiedosto jää esikäsittelyn ulkopuolelle. Käytössä oleva audit-loki kirjaa esikäsittelyasetukset ja tuloksen tapahtumana `ruff_preprocess`. Benchmarkin `baseline-delta-v1` vertaa edelleen ehdotuksen Ruff-löydöksiä lähtöversion löydöksiin.

Kun J5:n diff-ajon yritykset loppuvat ja pakolliset tarkastukset valmistuvat hylkäävällä tuloksella, orkestroija voi tehdä yhden lisäyrityksen edit-tilassa. Tämä koskee enintään neljän olemassa olevan tiedoston muutoksia. Koodari saa Testerin löydökset, ja edit-ehdotus käy läpi samat pakolliset tarkastukset. Puuttuva tai virheeseen päättynyt tarkastus estää hyväksynnän.

Forgepath pyytää edit-vastausta JSON-objektina Ollaman OpenAI-yhteensopivassa rajapinnassa ja palveluissa, joissa `supports_json_mode = true`. Palvelukohtainen `extra_body.response_format` voi määrittää esimerkiksi JSON-skeeman. Forgepath validoi saadut editit ennen käyttöä.

Bandit käyttää oletuksena rajaa `high`. Valitse `medium` tai `low` asetuksella `bandit_min_severity`, kun haluat estää myös kyseisen tason uudet löydökset. Raja on inklusiivinen.

```toml
[roles.tester]
enabled = true
required_checks = ["bandit"]
bandit_min_severity = "medium"
```

Kun `bandit` on listalla, testeri skannaa Gitin työkopiosta valmistetun väliaikaisen lähtökopion ja muutosehdotuksen samoilla asetuksilla. Vertailu tunnistaa löydöksen tiedostopolun, säännön ja lähdekoodikohdan perusteella. Pelkkä rivinumeron siirtymä sallitaan. Tarkastusvirhe kummassa tahansa skannauksessa estää hyväksynnän ja päättää tarkastuksen ilman koodarin korjausyritystä. Valmistuneen tarkastuksen uudet löydökset voivat käynnistää rajatun korjaus- ja uusintatarkastuksen.

Korjattu ehdotus käy kaikki pakolliset tarkistukset uudelleen läpi. Soveltaminen edellyttää, että kaikki tarkistukset läpäistään. Puuttuva tai aikakatkaistu tarkistus sekä ratkaisematta jäänyt virhe yritysten loputtua päättävät ajon virheeseen. Pytestin tyhjä testikokoelma lasketaan ajamatta jääneeksi.

Pakolliset tarkistukset toimivat myös dry-runissa ja diff-ajon siirtyessä automaattisesti edit-tilaan. Suoraan käynnistetty edit-ajo ajaa koko `required_checks`-listan, kun listassa on `ruff-format` tai kun Ruffin tuontikorjaus tai automaattimuotoilu on käytössä. Muuten suoraan käynnistetty edit-ajo ajaa Banditin, jos se on määritetty pakolliseksi, tai käyttää pytest-havaintoa Testerin ollessa käytössä. Paketoidun diff/edit-benchmarkin molemmat ajotavat käyttävät samoja asetustiedoston pakollisia tarkistuksia. [Benchmarkin Ruff-arviointi](../../benchmarks/demo-compare/README.md#ruff-ja-lähtöversion-virheet)

Jos ehdotusta ei saada sovellettua testikopioon, ajoloki näyttää Gitin virheviestin. Samat tiedot löytyvät trace-lokin `tester_candidate_prepare`-tapahtuman `stage`- ja `detail`-kentistä. Ajamatta jääneet pakolliset tarkistukset merkitään tilaan `not_run`.

### Security-rooli

Asenna `forgepath[security]` samaan ympäristöön kuin Forgepath. Ota rooli käyttöön seuraavalla asetuksella ja aja agentti lipulla `--orchestrate`:

```toml
[roles.security]
enabled = true
```

Security raportoi Banditin löydökset juuri ehdotetusta muutoksesta. Jos Tester on jo skannannut ehdotuksen, Security käyttää sen raporttia. Muussa tapauksessa Security skannaa muutoksen omassa väliaikaisessa kopiossaan. Raportti sisältää ehdotuksen kaikkien tarkastettujen tiedostojen löydökset. Tester vertaa edelleen lähtöversioon ja estää hyväksynnän omien pakollisten tarkastustensa perusteella.

Rooli on oletuksena pois käytöstä ja toimii myös orkestroidussa dry-runissa. Securityn raportti ja tarkastusvirhe ovat neuvoa-antavia. Banditin ollessa pakollinen Tester-tarkastus, sen virhe estää hyväksynnän myös silloin, kun Security raportoi saman virheen.

Valinnainen kielimallitulkinta arvioi löydösten merkitystä, priorisoi niitä ja ehdottaa puolustavia korjauksia. Valitse omassa konfiguraatiossasi määritelty tarjoaja:

```toml
[roles.security]
enabled = true
triage = true
chain = ["ollama-local"]
```

Aseta `triage = false` pelkkää staattista tarkastusta varten myös silloin, kun tarjoajaketju on määritelty. Jos asetusta ei ole, määritelty ketju ottaa tulkinnan käyttöön. Tulkinta käynnistyy vain onnistuneen skannauksen löydöksistä. Malli saa tehtävän, diffin ja korkeintaan 20 löydöstä vakavuusjärjestyksessä. Se voi liittää tulkintoja vain annettuihin löydöstunnuksiin.

Reviewer saa skannauksen tilan ja samat enintään 20 löydöstä sekä mahdollisen tulkinnan. `--json` sisältää koko rakenteisen Bandit-raportin Securityn tilatapahtumassa. Valinnainen audit-loki kirjaa `security_scan`-tapahtuman ja mallia kutsuttaessa erillisen `security_review`-tapahtuman. Securityn reititys ohittaa yhteisen solmupoolin. Käytä paikallista tarjoajaa, jos haluat pitää myös mallille lähetetyn aineiston paikallisena.

## Agent-asetukset

`[agent]`-osio:

| Kenttä | Oletus/tyyppi | Kuvaus |
|---|---|---|
| `cooldown_seconds` | `900` | Provider/node-cooldownin perusarvo |
| `max_cooldown_seconds` | `3600` | Cooldownin yläraja |
| `max_llm_calls_per_run` | `40` | LLM-kutsujen yläraja per ajo |
| `max_quota_attempts_per_account` | `1` | Tilikohtaisten quota-virheiden (`insufficient_quota`/`QUOTA_EXCEEDED`) enimmäismäärä per ajo samalla provider/base_url/API-key-tilillä. Kun raja täyttyy, muut saman tilin mallit ohitetaan vain tämän ajon sisällä; epäonnistunut malli saa normaalin cooldownin. Seuraava ajo tekee yhden tunnistusyrityksen ja voi sitten estää saman tilin muut mallit taas tämän ajon sisällä. |
| `max_planner_retries` | `1` | Orkestroidun plannerin korjausyrityksiä ensimmäisen vastauksen jälkeen. Arvo `0` poistaa korjausyritykset. |
| `max_diff_attempts_per_provider` | `3` | Diff-orkestroinnin content-failure-yritysten yläraja per provider ennen eskalaatiota seuraavaan coder-provideriin |
| `tool_loop` | `false` | Tool-loop oletuksena |
| `lan_allowlist` | `[]` | Sallitut yksityiset IP-osoitteet mallipalvelimille |
| `hot_reload` | `false` | Lataa config uudelleen muuttuessa (opt-in) |
| `auto_sync_models` | `"off"` | Mallikorvausehdotusten tila: `off`, `suggest`, `apply`. `suggest` näyttää dataan perustuvia ehdotuksia ilman config-kirjoitusta. `apply` sallii datavetoisen 1:1-korvauksen vain `providers suggest/check --apply` -komennolla guardrailien läpäistyä (`.bak`, kommenttisäilyttävä patch, audit, ei `--json`/CI ilman `--force-apply`). |
| `state_db` | `"auto"` (oletuspolku) | SQLite-tila (health/cooldown/kiintiö/mallilaatu). Oletuksena päällä (`auto` = globaali XDG-datapolku). Anna halutessasi oma SQLite-tiedoston polku. Poista käytöstä arvolla `false` tai tyhjällä merkkijonolla. |
| `model_help_db` | `""` | Mallikatalogin SQLite-tiedosto, esimerkiksi `~/.config/forgepath/data/help.sql`. Polun `~` laajennetaan. |
| `model_help_routing` | `false` | Käyttää katalogitageja rooliketjun ehdokkaiden kokeelliseen pisteytykseen, kun myös tietokantapolku on asetettu. |
| `audit_log` | `""` | Opt-in audit-lokin polku |

Katalogikokeilu lukee käyttäjän ja automaattiset tagit täsmällisellä tarjoaja–malli-tunnisteella. Roolin `prefer_tags` ja muutamat yleiset tagit vaikuttavat rooliketjun ehdokkaiden järjestykseen. Pakollinen työkalutuki tarkistetaan edelleen päätepisteen asetuksista. Ensisijaisen poolin ja erikseen valitun roolimallin kokeilujärjestys säilyy. Puuttuva katalogitieto antaa mallille neutraalin tagipisteen.

`[agent.rate_limits]` määrittää kiintiöihin perustuvan mallivalinnan, 429-odotuksen ja uusinnat. [Asetukset ja käyttöesimerkki](./virhekoodit-ja-reititys.md#ennakoiva-reititys)

Engine- ja orkestroiduissa diff/edit-ajoissa plannerin pitää palauttaa JSON-objekti, jossa `files_to_read` on lista tiedostopoluista ja `plan` on ei-tyhjä merkkijono. Jos vastaus hylätään, planner saa tarkistusvirheen palautteena seuraavassa yrityksessä. Kun `[agent].max_planner_retries` on käytetty tai mallikutsu epäonnistuu muusta kuin vastauksen validointivirheestä, ajo päättyy ennen coder-vaihetta.

## Projektin API-budjetit

Aseta `[api_budgets].project_id` ja pidä `[agent].state_db` käytössä. Reititin kirjaa projektin käytön tarjoajan tai poolisolmun tunnisteen ja `tier`-arvon mukaan. Reittityypit ovat `free`, `paid` ja `local`. Käytössä oleva maksullinen reitti tarvitsee oman säännön myös varaketjussa.

Säännön tilat ovat `balance` (paikallinen saldo maksulliselle reitille), `period` (jaksoittainen tokenraja) ja `unlimited`. Valinnainen maksullisen reitin rahakatto käyttää asetuksiin kirjattuja mallikohtaisia syöte- ja vastaushintoja. [TOML-esimerkit](../suunnitelmat/projekti-ja-palvelukohtaiset-api-budjetit.md#toteutettu-tallennusrajapinta) · [Raportti ja tokenlisäys](kaytto.md#api-budgets)

## Paikalliset inferenssipalvelimet

Voit määrittää samaan asetustiedostoon useita paikallisia mallipalvelimia. Anna jokaiselle palvelimelle tai mallille oma `[providers.*]`-osio, jossa on sen `base_url` ja `model`. Esimerkiksi kaksi Ollama-instanssia voivat käyttää nimiä `ollama-tyoasema` ja `ollama-palvelin`. [TOML-esimerkki](../examples/inference-servers.toml)

| Palvelin | Esimerkin tarjoajan nimi | Esimerkin `base_url` | Palvelimen ohje |
| --- | --- | --- | --- |
| llama.cpp | `llamacpp` | `http://127.0.0.1:8081/v1` | [Käyttöönotto](./providerit/llamacpp.md) |
| LocalAI | `localai` | `http://127.0.0.1:8080/v1` | [Käyttöönotto](./providerit/localai.md) |
| vLLM | `vllm` | `http://127.0.0.1:8000/v1` | [Käyttöönotto](./providerit/vllm.md) |
| SGLang | `sglang` | `http://127.0.0.1:30000/v1` | [Käyttöönotto](./providerit/sglang.md) |
| Ollama | `ollama` | `http://127.0.0.1:11434/v1` | [Käyttöönotto](./providerit/ollama.md) |

Esimerkissä llama.cpp käyttää porttia `8081` ja LocalAI porttia `8080`, joten ne voivat toimia samalla koneella yhtä aikaa. Käynnistä llama.cpp valitsimella `--port 8081` tai aseta `base_url` vastaamaan käytössä olevaa porttia. Käytä chat-mallia ja sille sopivaa chat-templaattia. Jos palvelin vaatii avaimen, aseta `api_key_env` viittaamaan avaimesi ympäristömuuttujaan. Lisää toisella koneella toimivan palvelimen IP-osoite LAN-sallintalistaan. [LAN-asetukset](#lan-inferenssipalvelimet)

### Valitse asetustiedosto

Aja komennot repon juuressa samassa komentotulkissa. Jos paikalliset palvelimet on jo määritetty globaaleihin asetuksiisi, valitse olemassa oleva tiedosto.

```bash
inference_config="$HOME/.config/forgepath/config.toml"
```

Jos haluat testata Ollamaa erillisellä asetustiedostolla, luo tiedosto kerran. Komento luo yhden Ollama-tarjoajan mallille `qwen2.5-coder:14b` osoitteeseen `http://localhost:11434/v1`.

```bash
forgepath config init --path ./inference.toml
```

Valitse tiedosto. Jos `inference.toml` on jo olemassa, voit valita sen suoraan. Git ohittaa repon juuressa olevan `inference.toml`-tiedoston.

```bash
inference_config=./inference.toml
```

Jos Ollamassasi on käytössä toinen malli, katso tunnus komennolla `ollama list` ja päivitä tiedoston `model`-kenttä. Jos haluat testata muita palvelimia, lisää niille omat `[providers.*]`-osiot TOML-esimerkistä sitä mukaa kuin otat ne käyttöön. Aseta `base_url` vastaamaan palvelimen osoitetta ja kopioi `model`-kenttään tunnus palvelimen `GET /v1/models` -vastauksesta. Jos poistat Ollaman tiedostosta, aseta `[roles.planner]`- ja `[roles.coder]`-ketjuihin tiedostoon jäävän tarjoajan nimi. [TOML-esimerkki](../examples/inference-servers.toml)

### Yhteensopivuuden tarkistus

Tarkista ensin, että agentti pystyy lukemaan valitun asetustiedoston. Aja sitten live-testi samalla tiedostolla.

```bash
forgepath config validate --config "$inference_config"
FORGEPATH_INFERENCE_CONFIG="$inference_config" \
  PYTHONPATH=src python3 -m pytest -q -rs tests/test_inference_compatibility.py
```

Live-testi tarkistaa kunkin sallitun paikallis- tai LAN-osoitteen mallin `/v1/models`-rajapinnasta ja pyytää lyhyen tekstivastauksen `/v1/chat/completions`-rajapinnasta agentin omalla sovittimella. Yhdellä paikallisella tarjoajalla onnistunut ajo antaa tuloksen `6 passed` eli viisi simuloitua testiä ja yhden live-testin. Jos haluat nähdä kunkin testatun tarjoajan nimen, vaihda `-q` valitsimeen `-v`.

Jos saat virheen `Connection refused`, tarkista, että kyseinen palvelin on käynnissä asetetussa osoitteessa ja portissa. Jos `/v1/models` palauttaa `404`, tarkista, että osoite kuuluu mallipalvelimelle ja että `base_url` sisältää sen API-polun. Jos otit asetukset monen palvelimen esimerkistä, poista testitiedostosta käyttämättömät tarjoajat ja niiden nimet rooliketjuista.

Jos haluat tarkistaa vain mallilistat, voit ajaa alla olevan komennon. Se kysyy mallilistan kaikilta asetustiedoston tarjoajilta, myös pilvipalveluilta. `--no-mark` estää puuttuvien mallien merkitsemisen tilatietokantaan.

```bash
forgepath providers check --config "$inference_config" --no-mark
```

Ilman `FORGEPATH_INFERENCE_CONFIG`-muuttujaa pytest ajaa simuloidut testit ja ohittaa live-testin.

## LAN-inferenssipalvelimet

Lisää mallipalvelimen IP-osoite luotettuun konfiguraatioon ja määritä palvelimen URL tarjoajalle tai poolisolmulle. Esimerkiksi:

```toml
[agent]
lan_allowlist = ["192.168.50.20", "fd00::20"]

[providers.lan]
base_url = "http://192.168.50.20:8000/v1"
model = "local-model"

[roles.planner]
chain = ["lan"]

[roles.coder]
chain = ["lan"]
```

Lista hyväksyy yksittäiset RFC 1918:n yksityiset IPv4-osoitteet ja IPv6:n ULA-osoitteet. Lisää IPv6-osoite URL-osoitteeseen hakasulkeissa, esimerkiksi `http://[fd00::20]:8000/v1`. Tyhjä lista säilyttää oletuskäytöksen.

Sama lista koskee tarjoajien ja poolisolmujen mallipyyntöjä sekä tarjoajien `/models`-tarkistuksia. Lisättyyn osoitteeseen käytetään konfiguroitua porttia ja suoraa yhteyttä. Paikallispolku estää uudelleenohjaukset. Käytä HTTPS:ää, jos mallipyynnöt tai avaimet pitää suojata lähiverkossa.

## Node-pooli

Valinnainen J4-pooli: `[nodes.<nimi>]` ja `[pool]`. Ilman niitä käytetään nykyistä provider/chain-logiikkaa.

```toml
[nodes.local]
endpoint = "http://localhost:11434/v1"
provider_type = "openai_compat"
models = ["qwen2.5-coder:14b"]
priority = 1
tags = ["local", "fast"]
max_concurrent = 4

[pool]
max_attempts_per_request = 3
base_cooldown_seconds = 900
max_cooldown_seconds = 3600
failure_threshold = 2
```

Pooli tukee prioriteetti/least-loaded/tag-valintaa, node-tason health/cooldownia ja fallbackia chainiin.

Kokonainen esimerkki näyttää roolien tagivalinnan, kaksi lähiverkon solmua ja
paikallisen varaketjun. [Kahden palvelimen solmupooli](./konfiguraatioesimerkit.md#5-kahden-palvelimen-solmupooli)

Pilvisolmuun voi määrittää julkisen HTTPS-osoitteen ja `api_key_env`-kentän.
[Pilvi- ja paikallissolmut samassa poolissa](./konfiguraatioesimerkit.md#6-pilvi--ja-paikallissolmut-samassa-poolissa)

## Exec ja run_shell

`run_shell` on **oletuksena pois käytöstä**. Ota käyttöön vain erikseen:

```toml
[tools.exec]
enabled = true
mode = "allowlist"
runner = "local"            # local | oci | bwrap
sandbox_profile = "off"     # off | ci | always (opt-in)
sandbox_runner = "bwrap"    # bwrap | oci (käytetään kun profiili aktivoi sandboxin)
timeout_max = 120
env_allowlist = ["PATH", "HOME", "LANG", "LC_ALL", "TERM", "VIRTUAL_ENV"]
denylist = [["git", "push"]]
commands = [["git", "status"], ["python3", "-m", "pytest", "-q"]]

# OCI-runner (opt-in)
oci_executable = "docker"   # docker | podman
oci_image = "python:3.12-slim"
oci_network = "none"
oci_read_only_root = true
oci_memory = "512m"
oci_cpus = "1.0"
oci_pids_limit = 128
oci_extra_args = []

# bwrap-runner (opt-in, Linux)
bwrap_executable = "bwrap"
bwrap_network = "none"      # none | host
bwrap_read_only_root = true
bwrap_extra_args = []
```

`runner` ja `sandbox_runner` hyväksyvät myös arvot `firejail` ja `runsc`. Bubblewrapin tunniste on `bwrap`.

- `runner = "firejail"` käyttää asetusta `firejail_executable` (oletus `firejail`) ja tarvitsee olemassa olevan, luotetun `firejail_profile`-tiedoston absoluuttisen polun repon ulkopuolelta. Profiili määrittää tiedostojärjestelmän rajoitukset. Sen pitää sallia projektin työhakemisto ja järjestelmän Python. Forgepath pyytää erillisen verkkonimiavaruuden ja tarkistaa verkko-, tiedostojärjestelmä- ja prosessinimiavaruudet ennen ajettavan komennon käynnistystä. [Firejailin ohje](https://manpages.debian.org/trixie/firejail/firejail.1.en.html)
- `runner = "runsc"` käyttää OCI-asetuksia ja pyytää konttimoottorilta `runsc`-ajonaikaisen ympäristön. Moottoriin pitää rekisteröidä gVisor. [gVisorin Docker-ohje](https://gvisor.dev/docs/user_guide/quick_start/docker/)


| Kenttä | Kuvaus |
|---|---|
| `enabled` | Rekisteröi `run_shell`-työkalun |
| `mode` | `allowlist`: tarkka argumenttilistan vastaavuus, suoritus ilman komentotulkkia |
| `runner` | `local`: paikallinen prosessi; `oci`: docker/podman; `bwrap`: bubblewrap (Linux) |
| `sandbox_profile` | Opt-in: `ci` nostaa `local`→sandbox CI-ympäristössä, `always` aina |
| `sandbox_runner` | Sandbox-runner profiilille (`bwrap` tai `oci`) |
| `timeout_max` | Suurin sallittu timeout sekunteina |
| `env_allowlist` | Child-prosessille/kontille välitettävät env-muuttujat |
| `denylist` | Estetyt argv-komennot (täsmäosuma, tarkistetaan ennen allowlistia) |
| `commands` | Allowlist-argv-komennot (täsmäosuma) |
| `oci_*` / `bwrap_*` | Sandbox-runnerien asetukset (verkko, rajat, read-only rootfs) |

Aiempi `mode = "restricted-shell"` aiheuttaa asetusvirheen. Vaihda tilaksi `allowlist` ja määritä käyttämäsi komennot erillisinä argumenttilistoina kentässä `commands`.

## Git-mutaatiotyökalut (opt-in)

`git_add`, `git_commit` ja `git_checkout` ovat **oletuksena pois käytöstä**. Ne ovat mutatoivia työkaluja ja vaativat erillisen luvan + vahvistuksen.

```toml
[tools.git_write]          # alias: [tools.git]
enabled = false            # alias: allow_mutations
require_confirm = true
protected_branches = ["main", "master"]
require_clean_checkout = true
```

| Kenttä | Kuvaus |
|---|---|
| `enabled` / `allow_mutations` | Ottaa mutaatiotyökalut käyttöön |
| `require_confirm` | Vaatii `confirm=true` tool-kutsussa |
| `protected_branches` | Commit estetään näillä haaroilla (myös detached HEAD estetään) |
| `require_clean_checkout` | Estää branch-vaihdon/luonnin likaisessa työpuussa |

Turvarajat: ei `--amend/--no-verify/--force/--allow-empty`, ei file-restorea `git_checkout`:ssa (vain branch switch/create), tiukka branch/ref-validointi, eksplisiittinen paths-staging, salaisuustiedostojen perussanitoja (`.env*`, `*.pem`, `*.key`).

## Valinnaiset työkalut

Osa raskaammista/valinnaisista työkaluista (jedi, pyright/basedpyright, LibCST) voidaan ohjata configilla. `auto` (oletus) rekisteröi työkalun vain jos riippuvuus on saatavilla; `enabled` rekisteröi aina; `disabled` piilottaa työkalun.

```toml
[tools.optional]
jedi = "auto"      # auto | enabled | disabled
pyright = "auto"   # auto | enabled | disabled
libcst = "auto"    # auto | enabled | disabled
```

CLI-ohitukset: `--enable-typecheck`/`--disable-typecheck`, `--enable-jedi`/`--disable-jedi`, `--enable-libcst`/`--disable-libcst`, sekä yleinen `--enable-optional-tool NAME` / `--disable-optional-tool NAME` (`jedi|pyright|typecheck|libcst`).

Katso turvallisuusrajat: [Turvallisuus](./turvallisuus.md).

## Etä-MCP ja Macro

Forgepath käyttää määritettyjä paikallisia MCP-työkaluja `--tool-loop`-ajossa.
Etätyökalun antaminen työkalusilmukan mallin suoraan käyttöön edellyttää
palvelinasetusta `allow_model_calls = true`. Orkestroidussa ajossa voit
hakea tiketin tai dokumentin osaksi kontekstia ennen ensimmäistä
mallikutsua. Sekä asetusten `allowed_tools`-lista että palvelimen ilmoittama
`readOnlyHint = true` vaaditaan työkalun kutsumiseen.

Lisää seuraavat asetukset käyttämääsi konfiguraatioon. [Macron MCP-ohje](https://macro.com/docs/AI/mcp/overview)

```toml
[mcp]
enabled = true
loading_strategy = "lazy"

[mcp.servers.macro]
transport = "streamable-http"
url = "https://mcp-server.macro.com/mcp"
oauth = true
allowed_tools = []
```

```bash
forgepath mcp login macro
forgepath mcp tools macro
```

Kirjautuminen käyttää selainta, S256-PKCE:tä ja kertakäyttöistä paluukutsua
osoitteeseen `127.0.0.1`. `--no-browser` tulostaa linkin avaamatta selainta.
Forgepath säilyttää tunnukset käyttäjäkohtaisen datahakemiston yksityisessä
`mcp-oauth/`-välimuistissa. Vanhenemisen yhteydessä käytettävissä oleva
päivitystunnus uudistaa tunnuksen. Jos kirjautuminen on tehtävä uudelleen,
aja `forgepath mcp login macro`.

`mcp tools` näyttää palvelimen ilmoittamat syöteskeemat ja käyttöoikeusvihjeet.
Lisää tarvitsemasi lukutyökalut `allowed_tools`-listaan niiden tarkoilla nimillä.
Tee JSON-tiedosto, esimerkiksi `mcp-context.json`. Korvaa alla oleva työkalunimi
ja sovita argumentit listauksessa näkyvään skeemaan. Tiedostoon voi määrittää
enintään kahdeksan kutsua.

```json
[
  {
    "tool": "mcp.macro.TYÖKALUN_NIMI",
    "arguments": {"id": "TIKETIN_TAI_DOKUMENTIN_TUNNISTE"}
  }
]
```

```bash
forgepath "Toteuta tiketissä pyydetty muutos" --repo . --orchestrate --dry-run --mcp-context mcp-context.json
```

Forgepath tekee tiedostossa nimetyt kutsut ennen suunnittelua ja antaa niiden
rajatun tuloksen suunnittelijan ja koodarin mallikontekstiin lähdeaineistona.
Valitse näille rooleille paikalliset mallipalvelut, jos aineiston pitää pysyä
poissa pilvimallien kontekstista. Epäonnistunut esihaku keskeyttää ajon.

Muille julkisille HTTPS-palvelimille voi käyttää samoja asetuksia. OAuth-palvelin
voi rekisteröidä julkisen asiakkaan dynaamisesti tai käyttää asetettua
`oauth_client_id`-tunnusta. Laajuudet voi määrittää `oauth_scopes`-listalla.
Bearer-tunnusta käyttävälle palvelimelle valitse `bearer_token_env` ja anna
tunnus nimetyssä ympäristömuuttujassa. HTTP-asiakas käsittelee
JSON- ja SSE-vastaukset POST-pyyntöihin sekä palvelimen antaman istuntotunnuksen.

### Paikallinen MCP-palvelin

Samalla koneella ajettavalle Streamable HTTP -palvelimelle voit antaa esimerkiksi
osoitteen `http://localhost:8080/mcp`. Myös `127.0.0.1` ja `[::1]` käyvät.
Forgepath avaa loopback-yhteyden suoraan ja torjuu uudelleenohjaukset.

```toml
[mcp]
enabled = true

[mcp.servers.local]
transport = "streamable-http"
url = "http://localhost:8080/mcp"
allowed_tools = []
```

`forgepath mcp tools local` näyttää palvelimen työkalut. Lisää haluamasi
lukutyökalut `allowed_tools`-listaan ja käytä esihakutiedostossa tunnusta
`mcp.local.TYÖKALUN_NIMI`. Jos paikallinen palvelin vaatii bearer-tunnuksen,
määritä `bearer_token_env`. Jos asetus puuttuu, pyyntö lähtee ilman
`Authorization`-otsikkoa. Jos asetettu muuttuja on tyhjä tai puuttuu, pyyntö
keskeytetään ennen yhteyden avaamista. Forgepathin OAuth-kirjautuminen on käytössä
julkisille HTTPS-palvelimille. Esimerkin osoite edellyttää, että siinä on
käynnissä MCP-palvelin, joka tarjoaa `/mcp`-päätepisteen.

### MCP:n Python-rajapinta

Paketti `forgepath.core.mcp` vie `McpStdioClient`- ja `McpHttpClient`-asiakkaat
sekä `login_oauth`-kirjautumisfunktion. MCP-operaatioiden virheet ilmoitetaan
`McpClientError`-poikkeuksella. Jos palvelin palautti HTTP-virhekoodin,
sen voi lukea poikkeuksen `status_code`-kentästä. Pelkkä importointi ei
käynnistä prosessia, muodosta yhteyttä eikä avaa selainta.

## Muisti

Valinnainen paikallinen projektimuisti. Oletuksena pois käytöstä (`enabled = false`, `provider = "none"`), eikä muistia luoda tai käytetä.

```toml
[memory]
enabled = false
provider = "none"          # none | sqlite | gbrain | mcp
max_context_tokens = 4096
max_results = 10
project_isolation = true
allow_cloud_context = false
allow_write = false
fail_open = true

[memory.providers.sqlite]
path = "~/.local/share/forgepath/memory.db"

# Tulevat ulkoiset adapterihookit (ei täyttä runtime-toteutusta tässä buildissa)
[memory.providers.gbrain]
server = ""

[memory.providers.mcp]
server = ""
tool = ""
```

| Kenttä | Kuvaus |
|---|---|
| `enabled` | Ottaa muistin käyttöön. Oletus `false`. |
| `provider` | `none`, `sqlite`, `gbrain`, `mcp`. Oletus `none`. |
| `max_context_tokens` | Muistin kontekstiin lisättävän sisällön budjetti (varattu konfiguraatioon). |
| `max_results` | Haun tulosraja. |
| `project_isolation` | Rajaa muistin projektitunnisteella (repo-polku). |
| `allow_cloud_context` | Sallii muistin käytön myös cloud-kohteeseen menevässä kontekstissa. Oletus `false`. |
| `allow_write` | Sallii kirjoituksen/poiston erillisellä kutsuluvalla. Oletus `false`. |
| `fail_open` | Provider-virheessä jatka ilman muistia. Käyttöoikeuden esto ei fail-open. |
| `providers.sqlite.path` | SQLite-tiedoston polku. Hakemisto ja tietokanta luodaan laiskasti ensimmäisellä käytöllä. |

**Turvarajat:**

- Haku/luku on read-only-polku; kirjoitus ja poisto vaativat `allow_write = true` ja erillisen kutsuluvan (`allow_write=True`).
- Kun coder-role chain voi käyttää ei-local-provideria eikä `allow_cloud_context` ole `true`, muistitodisteita/`memory_search`-työkalua ei altisteta cloud-kontekstiin.
- `gbrain`/`mcp` ovat konfiguraatiohookkeja; tämä build ei tee implisiittistä ulkoista muistiyhteyttä. Jos adapteria ei ole konfiguroitu/runtime ei tue sitä, `fail_open=true` palautuu `NullMemory`-käyttäytymiseen ja `fail_open=false` antaa virheen.
- SQLite-projektimuisti eristetään `project_id`:llä; sama DB-tiedosto voi sisältää usean projektin merkinnät, mutta haku/kirjoitus/poisto rajataan projektitunnisteeseen.

## Hot reload ja .env

- **`.env` (valinnainen):** oletuksena `~/.config/forgepath/.env` (XDG-käyttäjäkohtainen). Tiedosto ladataan vain käyttäjäkohtaisesta turvallisesta polusta, ei projektin/jaetun repon `.env`:stä.
- **Asetukset:** `[agent].load_dotenv = true|false` (oletus `true`), `[agent].dotenv_path = "/home/user/.config/forgepath/.env"` (oletus tyhjä = XDG-oletuspolku). CLI-käynnistyksen voi estää myös `FORGEPATH_LOAD_DOTENV=0`.
- **Prioriteetti:** olemassa olevat ympäristömuuttujat voittavat oletuksena. Hot-reload/reload päivittää vain dotenv-tiedostosta ladattuja/siinä olevia avaimia, ei ylikirjoita muita shell-ympäristömuuttujia yllättäen.
- **Turva:** salaisuusarvoja ei kirjoiteta lokiin/traceen/virheilmoituksiin. Käytä `api_key_env`-viittauksia konfigissa. Suositus: `chmod 600 ~/.config/forgepath/.env`. Liian avoimista oikeuksista annetaan varoitus.
- **Config hot reload**: aseta `[agent].hot_reload = true`, jos haluat configin uudelleenlatauksen kesken pitkän ajon. Virheellinen uusi config jätetään huomioimatta ja vanha config pysyy käytössä.

## Termit

| Termi | Merkitys |
|---|---|
| **Provider** | OpenAI-yhteensopiva malliendpoint ja sen asetukset |
| **Role** | Agentin rooli (planner/coder/reviewer/tester) |
| **Chain** | Roolin fallback-järjestys providereille |
| **Node** | Poolissa käytettävä suorituspääte (endpoint + mallit + rajat) |
| **Pool** | Node-valinnan ja health/cooldownin hallinta |
| **Runner** | Komennon suorittaja: `local` tai `oci` |
| **Audit** | Opt-in JSONL-loki työkalukutsuista ja git-toimista |
| **Trace** | Opt-in/havainnointitapahtumat LLM/provider-valinnoista ja latensseista |
| **Memory** | Opt-in paikallinen projektimuisti (oletus pois); haku/luku ja erikseen luvitettu kirjoitus |

## GTK4 UI -asetusten jako

GTK4-UI erottaa asetukset tallennuskohteen mukaan:

- **Projektitiedosto** (`~/.config/forgepath/projects/*.toml`, per projekti): projektin nimi/polku/muistiinpanot, provider-valinnat/roolit/fallbackit/node pool, reititysgraafi, mallikohtaiset `model_context_windows`- ja `model_response_tokens`-overrideit, projektin run-oletukset (`dry_run_default`, `no_branch_default`), projektikohtaiset polku-/rakennevalinnat.
- **Ohjelman omat asetukset** (`~/.config/forgepath/ui/gtk4/settings.toml`, globaali): kieli/UI-oletukset, paikalliset ohjelmapolut, chat/MCP/notes-asetukset ja konekohtaiset ajo-/turva-asetukset (`routing_state_db`, `lan_allowlist`, prompt guard, `run_shell`/`git_write`, OCI/bwrap, `tool_loop_default`, `hot_reload`, `auto_sync_models`, `rate_limits_enabled`). Globaali `core_config_path` säilyy vain yhteensopivuuden fallbackina, jos projektissa ei ole omaa polkua.

Pythonin asetustiedoston polkukenttä on poistettu projektin ja ohjelman asetusikkunoista. Tallennettu `core_config_path` luetaan edelleen TOML-tiedostoista. GTK4:n muodostaessa ajokohtaisen konfiguraation se täydentää pohjakonfiguraatiosta puuttuvat avaimet projektin TOML-tiedostoon tallennetuista Pythonin lisäosioista, kuten `[api_budgets]`. [GTK4:n projektiasetukset](../../src/forgepath/ui/gtk4/docs/fi/projektiasetukset.md#asetustiedostot)

Sääntö: projektikohtainen data tallennetaan projektitiedostoon; ohjelman/koneen omat asetukset tallennetaan ohjelman omiin asetuksiin. Vanhoista projektitiedostoista luetaan siirrettävät koneasetukset vielä yhteensopivuussyistä fallbackina, mutta UI tallentaa ne jatkossa globaaliin asetustiedostoon.
