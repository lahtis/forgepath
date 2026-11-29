# demo-compare-benchmark

`demo-compare` on forgepathin diff/edit-benchmarkin kohderepo. Tässä hakemistossa ovat alkuperäisen kohderepon lähdekoodi ja testit commitista `1914d2e624c89bcd4bc2c80500f5830d224b0e8b`. Lähdekoodipaketti sisältää myös `agent-compare-tools`-repon ajo- ja analyysiskriptit sekä kuuden tehtävän listan commitista `cc88a3db876c81d8dedb6847471e10984f7219a3`. `greet`-parametrin uudelleennimeäminen on tehtävä 03. [Tehtävälista](../agent-compare-tools/task.txt)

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

## Aja diff/edit-vertailu

Aja forgepathin juuressa seuraava komento. Se valitsee seuraavan vapaan `docs/compare-runs/1.x`-hakemiston, ajaa vertailun ja kirjoittaa raportin samaan hakemistoon. Esimerkiksi `1.19`-ajon jälkeen tulos menee kansioon `1.20`. Nimet, joissa on pääte kuten `1.18-retry`, eivät vaikuta numerointiin.

```bash
./benchmarks/run-compare.sh
```

Oletus on Forgepathin globaali asetustiedosto. Anna halutessasi toinen polku komennolla `./benchmarks/run-compare.sh ./inference.toml`. Skripti käyttää projektin `.venv`-ympäristöä, jos se on olemassa.

### Valitse tuloshakemisto itse

Tarvitset Gitin, pytestin, `forgepath`-komennon ja `jq`-komennon. Aja vertailu suoraan mukana toimitetuista lähtötiedostoista forgepathin juuressa. Ajoskripti luo jokaista ajoa varten tuoreen väliaikaisen Git-kopion. Jos annat oman Git-repon, kopio perustuu sen nykyiseen committiin. Valitse uusi tai tyhjä tuloshakemisto. Paketoidun demon tarkka lähtöversio tallentuu tulosten mukana tiedostoon `baseline.bundle` analyysia varten.

```bash
compare_tools="$PWD/benchmarks/agent-compare-tools"
benchmark_config="$HOME/.config/forgepath/config.toml"
benchmark_out="$(mktemp -d)"
bash "$compare_tools/compare-run.sh" \
  "$PWD/benchmarks/demo-compare" "$compare_tools/task.txt" "$benchmark_out" "$benchmark_config"
bash "$compare_tools/analyze.sh" "$benchmark_out"
```

Ajoskripti suorittaa kaikki kuusi tehtävää diff-tilassa ja viisi edit-tilassa. Uuden tiedoston tehtävä ohitetaan edit-tilassa. Raportti tallentuu hakemistoon `$benchmark_out/results.md`. Lokit, audit-tapahtumat ja trace-tiedostot jäävät samaan tuloshakemistoon.

## Aja greet-perustesti

Valitse olemassa oleva asetustiedostosi, jossa Planner, Coder ja Reviewer käyttävät haluamaasi mallia. Alla oleva komento käyttää globaalia asetustiedostoa. Jos haluat myös ehdotetun muutoksen testituloksen, ota asetuksiin käyttöön `[roles.tester]`, jossa `enabled = true` ja `chain` viittaa tiedostossa määritettyyn tarjoajaan.

```bash
forgepath \
  --repo "$demo_repo" --config "$HOME/.config/forgepath/config.toml" \
  --orchestrate --dry-run \
  "In app.py, rename the parameter name to who in the greet function and update the function body accordingly."
```

Onnistuneessa ajossa diff muuttaa parametrin ja rungon käyttämään nimeä `who`. `--dry-run` jättää testirepon työhakemiston ennalleen. Aloita uusi vertailu uudesta kopiosta, jos sovelsit edellisellä ajolla muutoksia testirepoon.
