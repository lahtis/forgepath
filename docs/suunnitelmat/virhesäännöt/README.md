# Virhesäännöt (luonnos)

Data-first -speksi Forgepathin virheiden tunnistukselle ja politiikalle.

## Tiedostot

- `errors.default.toml` — säännöt (when -> code) + policyt (cooldown/retry/hint)
- `errors.cases.toml` — tapaukset (status/body_code/text -> expect_code/expect_cooldown)
- `check_errors.py` — lint + case-runner (stdlib-only)

## Ajo

```bash
python3 -I docs/suunnitelmat/virhesäännöt/check_errors.py \
  docs/suunnitelmat/virhesäännöt/errors.default.toml \
  docs/suunnitelmat/virhesäännöt/errors.cases.toml
```

## Seuraava askel

- Siirrä ydinlogiikka `src/forgepath/core/error_rules.py`:iin.
- Lisää CLI: `forgepath errors check ...`
- Kytke normalisointi/reititys käyttämään samaa sääntödataa (ilman provider-if-haaroja).
