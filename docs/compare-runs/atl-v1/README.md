# ATL-v1: Forgepathin Python-graafi ja Atlas

Tässä kokeessa verrataan Forgepathin omaa Python-graafia ja `--atlas`-kontekstivalintaa samalla [ATL-tehtävällä](task.md). Tehtävässä nimetään uudelleen `select_files_for_task` ja päivitetään sen kutsujat. Lähtöprojekti rakennettiin olemassa olevalla `real-test-tool/prepare-fixture.sh`-skriptillä. Pohjan kaksi testiä läpäistiin, ja erillinen nimeämisen hyväksyntätesti hylkäsi tarkoituksella alkuperäisen toteutuksen. Käsin tehty nimenmuutos ja kutsujien päivitys läpäisivät kaikki kolme testiä.

- Ajoajankohta: 29.11.2026, Europe/Helsinki.
- Forgepathin lähtöcommit: `f3132d6b23d9be947900833b1b057470712c2c20`.
- `real-test`-lähdecommit: `d22ead92d5b3d5ccadc25439ba4b2df9df42863c`. Testikohteen luonut `real-test-tool`-commit: `0111363ef23a4076671f672540815b781f8c8ca7`.
- Luodun testikohteen lähtöcommit: `ad6e2c283b1c27f852ce1e48a19ffce3e2c1f9a9`.
- Käytetyn `atlas.py`-tiedoston SHA-256: `25bee24ef093256ac3231e03b39857dc1e52296a8b2bd0631f92e8f25a611489`.
- Kaikki roolit käyttivät paikallista Ollamaa ja mallia `qwen2.5-coder:14b`. Ajot käyttivät samaa konfiguraatiota, kahdeksan mallikutsun budjettia ja 150 sekunnin ajokohtaista aikarajaa.
- Ajot vuorottelivat polkujen järjestystä. Ehdotettu diff testattiin erillisessä Git-kopiossa, kun ajo tuotti diffin. Testit sisälsivät kohteen regressiotestit ja saman ulkopuolisen hyväksyntätestin.

## Toista yksi vertailupari

Alla olevat komennot ajetaan Forgepathin juuresta. Aseta paikallisen Atlas-asennuksen polku ja käytä yllä kirjattuja `real-test`- ja `real-test-tool`-versioita. Malliasetukset ovat [ollama.toml](ollama.toml)-tiedostossa.

```bash
export PATH="$PWD/.venv/bin:$PATH"
work="$(mktemp -d)"
tools="$(realpath ../real-test-tool)"
atlas="$HOME/koodi/repo2/aichat/code-atlas/atlas.py"
config="$PWD/docs/compare-runs/atl-v1/ollama.toml"
task="$(cat docs/compare-runs/atl-v1/task.md)"
bash "$tools/prepare-fixture.sh" ../real-test "$work/fixture"

# Valinnainen katselin toimii vertailuajojen rinnalla.
# sh docs/view-graph.sh "$work/fixture" &
# viewer_pid=$!
# trap 'kill "$viewer_pid" 2>/dev/null || true' EXIT

for mode in forgepath atlas; do
  out="$work/$mode"
  mkdir "$out"
  args=()
  if [[ "$mode" == atlas ]]; then args=(--atlas "$atlas"); fi
  exit_code=0
  PYTHONDONTWRITEBYTECODE=1 XDG_CONFIG_HOME="$work/xdg" \
    FORGEPATH_TRACE_FILE="$out/trace.jsonl" \
    timeout 150s forgepath "$task" \
      --repo "$work/fixture" --config "$config" --orchestrate --dry-run --json \
      --audit-log "$out/audit.jsonl" --save-diff "$out/diff.patch" "${args[@]}" \
      >"$out/events.jsonl" 2>"$out/stderr.log" || exit_code=$?
  printf '%s\n' "$exit_code" >"$out/exit-code"
  if [[ -f "$out/trace.jsonl" ]]; then
    forgepath trace report "$out/trace.jsonl" >"$out/trace-report.txt"
  fi
  if [[ -f "$out/diff.patch" ]]; then
    git clone -q "$work/fixture" "$out/check"
    if git -C "$out/check" apply --recount --whitespace=nowarn "$out/diff.patch"; then
      (cd "$out/check" && PYTHONPATH="$PWD" python3 -m pytest -q -p no:cacheprovider . "$tools/rename_acceptance.py")
    fi
  fi
done
```

`events.jsonl` sisältää valmistuneen orkestroinnin tilaviestit, myös kontekstitiedostot ja Reviewerin tuloksen. Aikakatkaisun yhteydessä orkestroitu CLI voi jättää tapahtumat tulostamatta. Trace- ja audit-lokit kuvaavat siihen mennessä kirjattuja vaiheita.

## Tulokset

| Kontekstipolku | Aikakatkaisut | Hyväksyntätestin läpäisyt |
| --- | ---: | ---: |
| [forgepath](forgepath/result.md) | 3/3 | 0/3 |
| [atlas](atlas/result.md) | 3/3 | 0/3 |

Kummaltakaan polulta ei saatu hyväksyntätestin läpäissyttä muutosta. Jokaisessa ajossa `git apply --check` hylkäsi vähintään kaksi ehdotusta, koska diffin ympäröivät rivit eivät vastanneet tiedostoa `selection/context.py`. Viidessä ajossa orkestrointi ehti vaihtaa edit-tilaan ennen aikarajaa. Tuloksesta ei voi päätellä, kumpi polku ratkaisee tehtävän luotettavammin.

### Kontekstivalinta kiinteällä lähtötiedostolla

Erillinen vertailu ilman mallikutsuja käytti lähtötiedostoa `selection/context.py` ja samaa tehtävänantoa. Alla ovat tällä yhteisellä syötteellä valitut tiedostot. [Valintaloki](context-probe.json)

- **forgepath** — `selection/context.py`, `selection/diff_workflow.py`, `selection/edit_workflow.py`, `selection/atlas.py`
- **atlas** — `selection/context.py`, `selection/diff_workflow.py`, `selection/edit_workflow.py`, `selection/atlas.py`

Molemmat polut löysivät samat tiedostot samassa järjestyksessä.
