# demo-compare

Coding-agentin testiprojekti sisältää `greet`-, `farewell`- ja `shout`-funktiot ja niiden testit. Lähdekoodiversio perustuu erillisen `demo-compare`-repon committiin `1914d2e`.

## Valmistele testirepo

Aja komennot coding-agentin lähdekoodin tai puretun lähdekoodipaketin juuresta. Tarvitset Gitin, pytestin ja asennetun `coding-agent`-komennon.

```bash
demo_repo="$(mktemp -d)"
cp examples/demo-compare/{.gitignore,app.py,test_app.py} "$demo_repo"/
git -C "$demo_repo" init -q
git -C "$demo_repo" add -- .
git -C "$demo_repo" -c user.name="Coding Agent Demo" \
  -c user.email="demo@example.invalid" commit -qm "Initial demo-compare snapshot"
python3 -m pytest -q "$demo_repo/test_app.py"
```

## Aja greet-perustesti

Valitse olemassa oleva asetustiedostosi, jossa Planner, Coder ja Reviewer käyttävät haluamaasi mallia. Alla oleva komento käyttää globaalia asetustiedostoa. Jos haluat myös ehdotetun muutoksen testituloksen, ota asetuksiin käyttöön `[roles.tester]`, jossa `enabled = true` ja `chain` viittaa tiedostossa määritettyyn tarjoajaan.

```bash
coding-agent \
  --repo "$demo_repo" --config "$HOME/.config/coding-agent/config.toml" \
  --orchestrate --dry-run \
  "In app.py, rename the parameter name to who in the greet function and update the function body accordingly."
```

Onnistuneessa ajossa diff muuttaa parametrin ja rungon käyttämään nimeä `who`. `--dry-run` jättää testirepon työhakemiston ennalleen. Aloita uusi vertailu uudesta kopiosta, jos sovelsit edellisellä ajolla muutoksia testirepoon.
