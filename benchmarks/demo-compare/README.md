# demo-compare-benchmark

`demo-compare` on coding-agentin diff/edit-benchmarkin kohderepo. Tässä hakemistossa ovat alkuperäisen kohderepon lähdekoodi ja testit commitista `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`. Lähdekoodipaketti sisältää myös `agent-compare-tools`-repon ajo- ja analyysiskriptit sekä kuuden tehtävän listan commitista `cc88a3db876c81d8dedb6847471e10984f7219a3`. `greet`-parametrin uudelleennimeäminen on tehtävä 03. [Tehtävälista](../agent-compare-tools/task.txt)

## Valmistele testirepo

Aja komennot coding-agentin lähdekoodin tai puretun lähdekoodipaketin juuresta. Tarvitset Gitin, pytestin ja asennetun `coding-agent`-komennon.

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

## Aja diff/edit-vertailu

Tarvitset lisäksi `jq`-komennon. Molemmat skriptit löytyvät samasta lähdekoodipaketista. Aseta `benchmark_config` käyttämääsi asetustiedostoon. Käytä juuri luotua testirepoa, sillä ajoskripti palauttaa sen tiedostot ja poistaa seuraamattomat tiedostot tehtävien välissä.

```bash
compare_tools="$PWD/benchmarks/agent-compare-tools"
benchmark_config="$HOME/.config/coding-agent/config.toml"
benchmark_out="$(mktemp -d)"
bash "$compare_tools/compare-run.sh" \
  "$demo_repo" "$compare_tools/task.txt" "$benchmark_out" "$benchmark_config"
bash "$compare_tools/analyze.sh" "$benchmark_out"
```

Ajoskripti suorittaa kaikki kuusi tehtävää diff-tilassa ja viisi edit-tilassa. Uuden tiedoston tehtävä ohitetaan edit-tilassa. Raportti tallentuu hakemistoon `$benchmark_out/results.md`. Lokit, audit-tapahtumat ja trace-tiedostot jäävät samaan tuloshakemistoon.

## Aja greet-perustesti

Valitse olemassa oleva asetustiedostosi, jossa Planner, Coder ja Reviewer käyttävät haluamaasi mallia. Alla oleva komento käyttää globaalia asetustiedostoa. Jos haluat myös ehdotetun muutoksen testituloksen, ota asetuksiin käyttöön `[roles.tester]`, jossa `enabled = true` ja `chain` viittaa tiedostossa määritettyyn tarjoajaan.

```bash
coding-agent \
  --repo "$demo_repo" --config "$HOME/.config/coding-agent/config.toml" \
  --orchestrate --dry-run \
  "In app.py, rename the parameter name to who in the greet function and update the function body accordingly."
```

Onnistuneessa ajossa diff muuttaa parametrin ja rungon käyttämään nimeä `who`. `--dry-run` jättää testirepon työhakemiston ennalleen. Aloita uusi vertailu uudesta kopiosta, jos sovelsit edellisellä ajolla muutoksia testirepoon.
