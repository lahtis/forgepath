# Forgepath GTK4 UI (opt-in, Linux, Rust)

Erillinen GTK4/Libadwaita-käyttöliittymä Forgepathille. UI on asiakas: ydin/CLI pysyy vakiona.

Käynnistä käyttöliittymä repositorion juuresta:

```bash
cargo run --locked --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui
```

Cloud Model Help saves checked models to the selected project's TOML file under
`provider_model_candidates`. The execution configuration uses those lists for
model switching. Model capability and role tags remain in the SQLite catalog.

## Sisällysluettelo

- [Suunnitteluchat ja suunnitelma-ajon jatkaminen komennoilla `/run`, `/pause` ja `/continue`](docs/fi/suunnitteluchat.md)
- [Mallit ja palveluyhteydet](docs/fi/mallit-ja-yhteydet.md)
- [Pilvipalveluntarjoajien katalogi](docs/fi/palveluntarjoajakatalogi.md)
- [Projektiasetukset](docs/fi/projektiasetukset.md)
  - [Prompt Guard -tarkistus](docs/fi/projektiasetukset.md#prompt-guard--tarkistus)
  - [Prompt Guard -mallien lataaminen](docs/fi/projektiasetukset.md#prompt-guard--mallien-lataaminen)
  - [Verkkohakutulosten suodatus](docs/fi/projektiasetukset.md#verkkohakutulosten-suodatus)
- [Solmupooli (Nodes)](docs/fi/asetukset-ja-profiilit.md#solmupooli-nodes)
- [Ajohistoria](docs/fi/ajohistoria.md)
- [Virhesäännöt ja simulointi](docs/fi/virhesaannot.md)
- [Kehitys ja testaus](docs/fi/kehitys.md)
- [Asetukset, AI-perusasetukset ja profiilit](docs/fi/asetukset-ja-profiilit.md)
- [Kehityssuunnitelmat](docs/fi/README.md#suunnitelmat)

## Pilvimallien päivitys

**Pilvimallien valinta-apu → Päivitä** rajaa tagien ja hintojen päivityksen ilmaisiin, vain maksullisiin tai hintatasoltaan tuntemattomiin malleihin. Voit valita useita ryhmiä kerralla. [Päivityksen käyttö ja nykyiset rajaukset](docs/fi/projektiasetukset.md#mallit-ja-palvelut)

### API budgets

Select a project, then open **Cloud model help → API budgets and usage**. The window uses the run configuration and routing database for that project. Enable SQLite state and configure `api_budgets.project_id` in the Python configuration used for that run. Select a service and route to inspect its usage. Enabled paid balance routes accept local token allocations. Export saves a JSON summary for all reported routes.
