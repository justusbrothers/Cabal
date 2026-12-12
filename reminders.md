# Reminders

## From 2026-12-12 session (post-Convergence Whatnot export)

- [ ] **Run quantify over the zero-stock parts** so stock numbers get fixed. These dropped out of the `2026-12-16_whatnot_upload.csv` because they exist in InvenTree with no stock:
  - `CB_DC_ABSOLUTEFLASH-022`
  - `CB_MAR_AVENGERS_V9-002`
  - `CB_MAR_IRONMAN_V8-013`
  - `CB_DC_LOBO_V4-010`
  - `CB_IMG_ODIN-006B`
  - `CB_BAD_PLANETDEATH-003`
  - `CB_IMG_REDCOAT-022`
  - `CB_IMG_REDCOAT-022B`
  - Also check the parts behind MetalWiz's and Na's sub bundles (missing from export entirely — likely not found as Parts): `CB_DHC_CYBERPUNK2077J-002`, `CB_INV_FIELDGUIDE-001`

- [ ] **Add a dropped/zero-stock check to the Sunday prep flow** — report which IPNs get skipped by Syncroth (not found in InvenTree or zero stock) so missing line items are visible without log spelunking.

- [x] ~~**Connect Vanguard to the pipeline** so we get the PDF output from it as part of the flow.~~ Done — convergence stage 5 (`stage_vanguard_pdf`) splits the syncroth lists into regulars vs sub-pulls and drops `{date}_vanguard_game_day_strategy_report.pdf` into the results zip. Deploy + run a show to confirm.