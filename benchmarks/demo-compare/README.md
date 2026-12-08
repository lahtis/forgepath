# demo-compare-benchmark

`demo-compare` on forgepathin diff/edit-benchmarkin kohderepo. Tässä hakemistossa ovat alkuperäisen kohderepon lähdekoodi ja testit commitista `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`. Lähdekoodipaketti sisältää myös `agent-compare-tools`-repon ajo- ja analyysiskriptit sekä siitä jatketun seitsemän tehtävän listan. `greet`-parametrin uudelleennimeäminen on tehtävä 03. [Tehtävälista](../agent-compare-tools/task.txt)

## Aja diff/edit-benchmark

Tarvitset Bashin, Gitin ja `jq`-komennon. Asenna Forgepath ja benchmarkin Python-riippuvuudet `all`-lisäryhmällä. Käynnistä ajo Forgepathin juuresta.

```bash
python -m pip install -e '.[all]'
./benchmarks/run-compare.sh
```

Voit antaa oman asetustiedoston argumenttina. Ilman argumenttia skripti käyttää `FORGEPATH_CONFIG`-muuttujaa, jos se on asetettu, tai globaalia tiedostoa `${XDG_CONFIG_HOME:-$HOME/.config}/forgepath/config.toml`. Skripti lisää projektin `.venv/bin`-hakemiston hakupolun alkuun, jos se on olemassa.

```bash
# Diff/edit-benchmark ilman graafikatselinta
./benchmarks/run-compare.sh ~/.config/forgepath/config.toml

# Sama benchmark graafikatselimen kanssa
./benchmarks/run-compare.sh --view-graph ~/.config/forgepath/config.toml
```

Skripti varaa seuraavan `docs/compare-runs/1.x`-hakemiston. Esimerkiksi `1.19`-hakemiston jälkeen vuorossa on `1.20`. Nimet kuten `1.18-retry` eivät vaikuta numerointiin. Käynnistyksen `Benchmark output` -rivi näyttää polun. Keskeytetty ajo säilyttää varaamansa hakemiston ja siihen jo kirjoitetut tiedostot.

Ajoskripti suorittaa seitsemän diff-ajoa ja kuusi edit-ajoa. Uuden tiedoston tehtävä 05 ohitetaan edit-tilassa. Kukin ajo käyttää tuoretta väliaikaista Git-kopiota samasta lähtöversiosta. Päätteellä näkyvät tehtävä ja ajotila. Gitin `Enumerating objects` -tuloste kuuluu lähtöversion tallennukseen. Kun vertailuskripti päättyy onnistuneesti, käynnistysskripti ajaa analyysin samaan tuloshakemistoon.

### Seuraa benchmarkia terminaalissa

Yllä oleva `.[all]`-asennus sisältää terminaalituen. Käynnistä monitori interaktiivisessa päätteessä. Pelkän tekstitulosteen saat jättämällä `--monitor`-valitsimen pois.

```bash
./benchmarks/run-compare.sh --monitor
```

`--monitor` toimii myös `--suite extended`- ja `--view-graph`-valitsimien kanssa. Ensimmäinen tila on `Preparing benchmark`. Monitori näyttää valmistelun jälkeen tehtävän numeron, diff- tai edit-tilan, analyysin tilan sekä mallikutsut, virheet ja päivittyvät cooldown-laskurit. Ajon tehtävät käyttävät samaa live-lokia. Näkymä jää auki, kun analyysi valmistuu. `q` sulkee monitorin ja palauttaa benchmarkin tekstitulosteen ajon päätyttyä.

![Forgepathin benchmark-monitori terminaalissa](../../docs/compare-runs/img/bencmark-monitor.png)

Näppäin `5` avaa Errors-välilehden ja `6` Cooldowns-välilehden. Cooldowns näyttää, milloin tarjoajan ja mallin jäähy päättyy.

Voit seurata ajoa myös toisesta päätteestä. Kopioi käynnistimen tulostaman `Benchmark trace` -rivin polku ja anna se komennolle `forgepath monitor POLKU`. Sama polku toimii myös ajon päätyttyä.

### Watchdog (koko ajon jumiutumisvahti)

`scripts/watchdog.py` on erillinen stdlib-skripti, joka tappaa komennon jos edistystä ei tule. Se täydentää Forgepathin per-pyyntö timeoutteja (se valvoo koko ajoa).

Seuraa tuloskansiota, älä koko repoa. Ajoskriptit päivittävät ajokohtaisen `docs/compare-runs/1.x/.heartbeat`-tiedoston tehtäväkohtaisesti, joten watchdog näkee edistymisen myös pitkän tapauksen aikana.

```bash
python3 scripts/watchdog.py \
  --workdir docs/compare-runs \
  --stall 1800 \
  --log /tmp/opencode/forgepath-watchdog.log \
  -- bash benchmarks/run-compare.sh --suite smoke
```

Monitorin kanssa sama toimii, kun watchdog ajetaan samassa interaktiivisessa päätteessä (monitori vaatii TTY:n). Watchdog välittää tulosteen läpi:

```bash
python3 scripts/watchdog.py \
  --workdir docs/compare-runs \
  --stall 1800 \
  --log /tmp/opencode/forgepath-watchdog.log \
  -- bash benchmarks/run-compare.sh --monitor --suite smoke
```

Huom: `--workdir docs/compare-runs` on turvallinen oletus, koska uudet tulostiedostot ja `.heartbeat` näkyvät siinä. Tarkin tapa on seurata nimenomaan ajokohtaista hakemistoa (`--workdir docs/compare-runs/1.x --heartbeat docs/compare-runs/1.x/.heartbeat`), mutta 1.x-numero selviää vasta kun ajo on varannut hakemiston. `--output-counts` pidä pois päältä.

## Tulokset

Jos tehtävä päättyy tilaan `providers_unavailable`, benchmark keskeytyy. Siihen asti kirjoitetut lokit, trace- ja audit-tiedostot säilyvät tuloshakemistossa. Keskeytyneestä vertailusta ei muodosteta automaattista loppuraporttia.

| Tiedosto tai hakemisto | Sisältö |
| --- | --- |
| `results.md` | Vertailuraportti, jossa näkyvät diff- ja edit-ajojen tulokset sekä semanttiset tarkistukset. |
| `metadata.txt` | Ajon ajankohta, lähtöcommit, tehtävälistan polku ja käytetty asetustiedosto. |
| `baseline.bundle` | Paketoidun demon lähtöversio, jota analyysi käyttää diffin testaukseen. |
| `ruff-baseline.json` | Lähtöversion Ruff-löydökset ja tehtävän 07 odotetun korjauksen tarkistussumma. |
| `logs/` | Forgepathin tuloste tehtävittäin ja ajotiloittain. |
| `logs/benchmark-trace.jsonl` | Koko vertailun live-trace, joka sisältää tehtävä- ja ajotilamerkinnät. |
| `diff/` ja `edit/` | Audit-tapahtumat ja trace-tiedostot, joista näkee muun muassa uusintayritykset ja mallikutsut. |
| `gpu/` | GPU-mittaus, jos `nvidia-smi` on saatavilla. |

Raportin `simulated_ok` kertoo onnistuneesta diff-esikatselusta. Semanttisen tarkistuksen `pytest_ok` kertoo, että ehdotettu muutos soveltui lähtöversioon ja läpäisi testit. Tehtävässä 03 analyysi tarkistaa lisäksi kutsun `greet(who="Ada")`. `skip` tarkoittaa, että semanttinen tarkistus ohitettiin. Säilytä koko tuloshakemisto, jos haluat toistaa analyysin myöhemmin.

### Ruff ja lähtöversion virheet

Benchmark tallentaa lähtöversion Ruff-löydökset ennen mallikutsuja. Tarkistus käyttää sääntöjä `E4,E7,E9,F,I` samoilla asetuksilla molemmissa ajotavoissa. Löydöksiä verrataan tiedoston, sääntökoodin, viestin, löydöksen koodikohdan ja esiintymiskertojen perusteella. Raportin osio 8 näyttää lähtöversion löydökset. Uusi löydös hylkää ehdotuksen (`ruff_fail(new=…)`), ja Ruffin ajovirhe näkyy tilana `ruff_error`.

Tehtävässä 07 mallin pitää korjata lähtöversion `I001` lajittelemalla `test_app.py`:n tuonnit ja säilyttää tiedoston muu sisältö. Muissa tehtävissä sama vanha löydös saa jäädä. Tehtävässä 02 käytetään lisättyä `Optional`-tuontia tyyppimerkinnässä, jotta pyydetty muutos voi läpäistä Ruffin.

Forgepathin juuresta ajettu `ruff check` ohittaa demo-fixturen tarkoituksellisen `I001`-löydöksen. Benchmark ajaa Ruffin eristetyillä asetuksilla omassa lähtökopiossaan ja tarkistaa tehtävän 07 korjauksen.

Jos valitset `ruff`:in Forgepathin pakollisiin testeritarkistuksiin, koodari saa benchmarkin Ruff-palautteen jo korjauskierroksella. Benchmark käyttää asetustiedoston pakollisia testeritarkistuksia sekä diff- että edit-ajossa. Raportin erillinen hyväksyntätarkistus ajaa pytestin ja Ruffin myös ilman testeriasetusta. Aiemmat ajot ilman tallennettua Ruff-lähtötilaa analysoidaan niiden alkuperäisillä ehdoilla.

Kun tarkistus jää ajamatta testikopion valmisteluvirheen takia, etsi `logs/`-hakemiston ajolokista rivi `Tester preparation failed`. Gitin virheviesti tallentuu myös kyseisen ajon `tester_candidate_prepare`-trace-tapahtumaan.

## Valitse tuloshakemisto itse

Voit ajaa skriptit myös erikseen. Valitse uusi tai tyhjä tuloshakemisto.

```bash
export PATH="$PWD/.venv/bin:$PATH"
compare_tools="$PWD/benchmarks/agent-compare-tools"
benchmark_config="${XDG_CONFIG_HOME:-$HOME/.config}/forgepath/config.toml"
benchmark_out="$(mktemp -d)"
bash "$compare_tools/compare-run.sh" \
  "$PWD/benchmarks/demo-compare" "$compare_tools/task.txt" "$benchmark_out" "$benchmark_config" &&
bash "$compare_tools/analyze.sh" "$benchmark_out"
```

Voit myös ajaa pelkän `analyze.sh`-skriptin uudelleen antamalla sille aiemman tuloshakemiston polun. Se lukee olemassa olevat tiedostot ja kirjoittaa `results.md`-raportin uudelleen ilman mallikutsuja. Jos annat ajoskriptille oman Git-repon, ajot perustuvat sen nykyiseen committiin. Pidä kyseinen repo käytettävissä myös raportointia varten.

## Valmistele testirepo yksittäisajoa varten

Aja tämä vaihe, jos haluat luoda oman repon yksittäisajoa varten. Aja komennot forgepathin lähdekoodin tai puretun lähdekoodipaketin juuresta. Tarvitset Gitin, pytestin ja asennetun `forgepath`-komennon.

```bash
benchmark_dir="$PWD/benchmarks/demo-compare"
demo_repo="$(mktemp -d)"
cp "$benchmark_dir"/{.gitignore,app.py,test_app.py} "$demo_repo"/
git -C "$demo_repo" init -q
git -C "$demo_repo" add -- .
git -C "$demo_repo" -c user.name="Coding Agent Demo" \
  -c user.email="demo@example.invalid" commit -qm "Initial demo-compare snapshot"
python3 -m pytest -q "$demo_repo/test_app.py"
```

## Aja greet-perustesti

Valitse olemassa oleva asetustiedostosi, jossa Planner, Coder ja Reviewer käyttävät haluamaasi mallia. Alla oleva komento käyttää globaalia asetustiedostoa. Jos haluat myös ehdotetun muutoksen testituloksen, ota asetuksiin käyttöön `[roles.tester]`, jossa `enabled = true` ja `chain` viittaa tiedostossa määritettyyn tarjoajaan.

```bash
forgepath \
  --repo "$demo_repo" --config "$HOME/.config/forgepath/config.toml" \
  --orchestrate --dry-run \
  "In app.py, rename the parameter name to who in the greet function and update the function body accordingly."
```

Onnistuneessa ajossa diff muuttaa parametrin ja rungon käyttämään nimeä `who`. `--dry-run` jättää testirepon työhakemiston ennalleen. Aloita uusi vertailu uudesta kopiosta, jos sovelsit edellisellä ajolla muutoksia testirepoon.

## Laajempi benchmark

Nopea nykyinen sarja on oletus. Aja laajempi sarja ForgePath-repon juuresta käyttäen omaa asetustiedostoasi.

```sh
./benchmarks/run-compare.sh --suite extended ~/.config/forgepath/config.toml
```

Laajemmassa sarjassa on kahdeksan tehtävää, joihin kuuluu regressiokorjaus, refaktorointi, usean tiedoston muutos, CLI-toiminnallisuus, syötteiden validointi ja laskentavirheen korjaus. Jokainen soveltuva tehtävä ajetaan sekä diff- että edit-tilassa samalta lähtöcommitilta. Tehtäväkohtaiset pytest-tarkistukset ajetaan ehdotukselle osana orkestrointia, joten niiden palaute on käytettävissä korjauskierroksilla. Ajuri merkitsee havainnot lähteellä `benchmark` ja antaa jokaiselle tehtävälle eksplisiittisen tehtäväluokan.

Koko ajon raportti sisältää myös varamalleihin tai edit-tilaan siirtyneet ajot. Laatuhistoriassa kukin arvioitu ehdotus kirjautuu sille mallille ja sille tilalle, jossa se tehtiin. Kun haluat vertailla yksittäisiä malleja samoissa oloissa, käytä kullekin ajolle samaa konfiguraatiota ja vaihda vain coder-ketjuun valittu yksittäinen malli. Yhteinen `agent.state_db` antaa vertailla benchmark- ja live-pisteitä samalla komennolla. [Laatupisteiden asetukset](../../docs/fi/virhekoodit-ja-reititys.md#mallien-laatupisteet)
