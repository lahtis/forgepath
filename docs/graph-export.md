# Python-riippuvuusgraafin JSON-vienti

`forgepath.core.graph_export.export_graph(graph, output_path)` kirjoittaa `PythonGraph`-graafin UTF-8-koodattuun JSON-tiedostoon ja palauttaa tiedoston polun. Voit käyttää `build_repo_map()`-funktion jo rakentamaa `python_graph`-graafia.

JSON-vienti toimii ilman Code Atlas -asennusta. Se käyttää Forgepathin omaa graafia ja Pythonin standardikirjastoa. Forgepathin vientikoodi kuuluu projektin AGPL-3.0-or-later-lisenssin piiriin. [Lisenssi](../LICENSE)

Erikseen asennettavan Atlasin voi valita kontekstivertailuun CLI-valitsimella `--atlas`.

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
