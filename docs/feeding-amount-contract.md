# Feeding amount and timezone contract

## Decision

- Canonical bottle-milk amount unit: `ml`.
- `core_feeding.amount` keeps its numeric value; `core_feeding.amount_unit`
  records `ml` explicitly for bottle feedings of formula, breast milk, and
  fortified breast milk.
- Solid-food quantity remains in `SolidFoodDetail.total_amount_g`; it must not
  reuse the milk amount contract.
- API clients should send both `amount` and `amount_unit: "ml"`. Legacy clients
  that omit the unit remain compatible and are normalized to `ml` on write.
- Bridge accepts a missing unit from the unmodified upstream API as legacy
  implied `ml`, rejects any explicit non-`ml` unit, and sends `amount_unit:
  "ml"` to the customized API.

No numeric conversion is planned. The reversible Django migration only adds the
unit column and labels existing bottle-milk amounts as `ml`.

## Production evidence collected on 2026-07-29

The production database was inspected read-only through the established NAS
maintenance path:

- 1,562 feeding rows; 1,556 carry an amount.
- All 1,556 amount rows came from the audited Meiyou `amount_ml` import path.
- Range: 10–210; p10: 90; median: 120; p90: 170.
- Thirty evenly spaced, de-identified samples were all formula bottle feedings
  with values consistent with milliliters.
- The test database contains 19 additional native/test amount rows, all
  160–210 and consistent with milliliters.
- The upstream API test fixture value `2.5` is synthetic legacy test data, not
  production family data.
- The sole production account currently has timezone `UTC`. This was not
  changed during the read-only audit. Switching it to `Asia/Shanghai` changes
  natural-day summary boundaries and requires an explicit production decision.

## Migration and rollback

Before deployment:

```bash
python manage.py migrate --plan
python manage.py audit_feeding_amounts --json --sample-size 30
```

Apply only after the persistent database is backed up:

```bash
python manage.py migrate core 0040
python manage.py audit_feeding_amounts --fail-on-ambiguous
```

Rollback removes only the explicit unit labels and schema field; it never
changes amount values:

```bash
python manage.py migrate core 0039
```

## Timezone semantics

- Stored timestamps remain timezone-aware.
- Baby Buddy activates the signed-in account timezone for Web requests.
- Naive Web form timestamps are interpreted in that active account timezone.
- Bridge always sends timezone-aware ISO 8601 timestamps and computes “today”
  using its configured IANA timezone, currently `Asia/Shanghai`.
- Daily summaries use the account/Bridge natural-day boundary, never the
  browser machine's implicit timezone.

## Open production decision

Confirm whether the production account should remain on `UTC` or move to
`Asia/Shanghai`. The product code and tests support both, but Baby Buddy and
Bridge must use the same configured IANA timezone before HBL-01 is considered
complete.
