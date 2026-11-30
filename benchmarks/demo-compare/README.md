# demo-compare-benchmark

`demo-compare` on forgepathin diff/edit-benchmarkin kohderepo. Tässä hakemistossa ovat alkuperäisen kohderepon lähdekoodi ja testit commitista `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`. Lähdekoodipaketti sisältää myös `agent-compare-tools`-repon ajo- ja analyysiskriptit sekä kuuden tehtävän listan commitista `cc88a3db876c81d8dedb6847471e10984f7219a3`. `greet`-parametrin uudelleennimeäminen on tehtävä 03. [Tehtävälista](../agent-compare-tools/task.txt)

## Aja diff/edit-benchmark

Tarvitset Bashin, Gitin, `jq`-komennon, pytestin ja asennetun `forgepath`-komennon. Käynnistä ajo Forgepathin juuresta.

```bash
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

Ajoskripti suorittaa kuusi diff-ajoa ja viisi edit-ajoa. Uuden tiedoston tehtävä 05 ohitetaan edit-tilassa. Kukin ajo käyttää tuoretta väliaikaista Git-kopiota samasta lähtöversiosta. Päätteellä näkyvät tehtävä ja ajotila. Gitin `Enumerating objects` -tuloste kuuluu lähtöversion tallennukseen. Kun vertailuskripti päättyy onnistuneesti, käynnistysskripti ajaa analyysin samaan tuloshakemistoon.

## Tulokset

| Tiedosto tai hakemisto | Sisältö |
| --- | --- |
| `results.md` | Vertailuraportti, jossa näkyvät diff- ja edit-ajojen tulokset sekä semanttiset tarkistukset. |
| `metadata.txt` | Ajon ajankohta, lähtöcommit, tehtävälistan polku ja käytetty asetustiedosto. |
| `baseline.bundle` | Paketoidun demon lähtöversio, jota analyysi käyttää diffin testaukseen. |
| `logs/` | Forgepathin tuloste tehtävittäin ja ajotiloittain. |
| `diff/` ja `edit/` | Audit-tapahtumat ja trace-tiedostot, joista näkee muun muassa uusintayritykset ja mallikutsut. |
| `gpu/` | GPU-mittaus, jos `nvidia-smi` on saatavilla. |

Raportin `simulated_ok` kertoo onnistuneesta diff-esikatselusta. Semanttisen tarkistuksen `pytest_ok` kertoo, että ehdotettu muutos soveltui lähtöversioon ja läpäisi testit. Tehtävässä 03 analyysi tarkistaa lisäksi kutsun `greet(who="Ada")`. `skip` tarkoittaa, että semanttinen tarkistus ohitettiin. Säilytä koko tuloshakemisto, jos haluat toistaa analyysin myöhemmin.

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
