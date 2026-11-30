# Python-riippuvuusgraafin JSON-vienti

`forgepath.core.graph_export.export_graph(graph, output_path)` kirjoittaa `PythonGraph`-graafin UTF-8-koodattuun JSON-tiedostoon ja palauttaa tiedoston polun. Voit käyttää `build_repo_map()`-funktion jo rakentamaa `python_graph`-graafia.

JSON-vienti toimii ilman Code Atlas -asennusta. Se käyttää Forgepathin omaa graafia ja Pythonin standardikirjastoa. Forgepathin vientikoodi kuuluu projektin AGPL-3.0-or-later-lisenssin piiriin. [Lisenssi](../LICENSE)

Erikseen asennettavan Atlasin voi valita kontekstivertailuun CLI-valitsimella `--atlas`.

## Vienti ja katselu

Aja Forgepathin lähdekoodihakemistossa.

```sh
sh docs/view-graph.sh
```

Käynnistin vie nykyisen hakemiston graafin väliaikaiseen hakemistoon ja avaa selaimessa paikallisen HTTP-osoitteen. Katselin lataa graafin automaattisesti. Pidä käynnistin käynnissä katselun ajan ja pysäytä se terminaalissa painamalla Ctrl+C. Jos selain ei avaudu, kopioi tulostettu HTTP-osoite selaimeen. Voit antaa tarkasteltavan projektin polun esimerkiksi komennolla `sh docs/view-graph.sh ../toinen-projekti`.

Jos haluat tallentaa JSON-tiedoston myöhempää käyttöä varten, vie se erikseen.

```bash
forgepath graph export --repo . -o graph-export.json
```

Oletuskohde on `graph-export.json` nykyisessä hakemistossa. Kun avaat HTML-sivun suoraan levyltä, voit valita aiemmin viedyn graafin tiedostovalitsimella. Katselin lataa 3D-kirjaston verkosta ja lukee graafin selaimessa. [3D-katselin](graph-viewer.html)

Benchmarkin voi ajaa ilman katselinta tai katselimen kanssa:

```bash
# Diff/edit-benchmark ilman graafikatselinta
./benchmarks/run-compare.sh ~/.config/forgepath/config.toml

# Sama benchmark graafikatselimen kanssa
./benchmarks/run-compare.sh --view-graph ~/.config/forgepath/config.toml
```

`--view-graph` käynnistää `docs/view-graph.sh`:n taustalle, vie demo-compare-repon graafin, avaa paikallisen selainkatselimen (`127.0.0.1`, `?live=1`) ja näyttää tehtävän tilan sekä soveltuvista muutosehdotuksista muodostetun graafin.

## Versio 1

```json
{
  "version": 1,
  "files": ["app.py", "test_app.py"],
  "definitions": {
    "greet": ["app.py"]
  },
  "edges": [
    {
      "source": "test_app.py",
      "target": "app.py",
      "kind": "call",
      "line": 5,
      "symbol": "greet",
      "confidence": "resolved_static"
    }
  ]
}
```

- `files` luettelee analysoitujen Python-tiedostojen polut suhteessa repon juureen.
- `definitions` on symbolihakemisto. Avaimet ovat `casefold()`-normalisoituja nimiä ja arvot tiedostopolkuja. Alkuperäinen kirjoitusasu ja määrittelyrivien numerot edellyttävät erillistä aineistoa.
- `edges` sisältää graafin ratkaistut suhteet. Suhde kulkee `source`-tiedoston tuonnista tai kutsusta `target`-tiedostoon. `line` on lähdetiedoston rivinumero alkaen yhdestä. `kind` on nykyisessä graafissa `import` tai `call`. `symbol` voi olla `null`. `confidence` kuvaa suhteen varmuustasoa.

Tiedostot, hakemiston avaimet ja hakemiston polkulistat lajitellaan. Särmät lajitellaan lähteen, kohteen, tyypin, rivin, symbolin ja varmuustason mukaan. Lajittelussa `null` käsitellään tyhjänä symbolina. Muiden kenttien ollessa samat `null` tulee ennen tyhjää merkkijonoa.
