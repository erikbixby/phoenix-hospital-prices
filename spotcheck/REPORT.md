# Hand spot-check: 32 figures

Figures from `out/prices.csv` looked up by hand in the hospitals' own raw files, independently of `src/` and
`verify/`. Two samples:

- **`sample.csv`, 20 figures across the hospitals** (2026-12-19): 16 drawn at random by `sample.py` (seed 20261219,
  at most one per hospital; facility rows without modifiers that carry a price) and 4 forced rows behind the
  page's sharpest claims as drafted then. It was drawn before Mayo's file was added to the extract, so re-running
  `sample.py` on the current `out/prices.csv` draws a different sample.
- **`sample-mayo.csv`, 12 figures at Mayo Clinic Hospital** (2026-12-19): 8 drawn at random by
  `sample.py --only 030103 --n 8`, plus 4 rows behind the page's Mayo figures (ids M9-M12). Mayo's file is 21.5 GB,
  so its lines were read by line number with `awk`; the lines are in `mayo-raw-lines.txt`.

## Result

**Raw file layer: 32 of 32 match** (20 of 20 and 12 of 12): negotiated_dollar, gross_charge, discounted_cash and
setting (plus payer and plan at Mayo) are as listed. CSV records were found by line number (header at line 3),
JSON records by index into `standard_charge_information`. No mismatches. Per-row detail is in the `raw_file_result`,
`estimator_result` and `notes` columns.

**Estimator layer: no figure could be compared.** The hospitals' online price estimators were tried for the first
sample; none gave a figure that could be set against the file:
- Abrazo (rows 17, 18): the estimator (Atex Insight, `atexinsight.com/Bar394D`) sits behind a Terms of Use click
  and then asks for deductible, out-of-pocket and coinsurance, so it estimates a patient's share by insurance rather
  than showing a cash or list price.
- Phoenix Children's (rows 3, 20): the Panacea tool (`phoenixchildrens.pt.panaceainc.com/terms`) sits behind a Terms
  of Use click.
- Banner (rows 2, 8, 10, 13): the Patient Price Estimator is personalized to insurance details.
- HonorHealth, Dignity, Valleywise: no estimator was found (guessed price-transparency URLs returned 404).

The Terms of Use gates were not clicked through. The estimator layer was not attempted for the Mayo sample.

## Findings, and how each was resolved

1. **Row 19, St. Joseph's DRG 788: $5,813 is a per-diem rate** (a price per day), not a case price. The same file
   lists case rates of $27,295 to $30,053 for the same DRG (BCBS Arizona, Aetna, United Options PPO), and Cigna per
   diems of $4,347 to $6,123. Mixing the two would misstate what a C-section costs.
   *Resolved:* `analysis/first_look.py` drops per-diem rates as prices (the rule is in its docstring; the line's
   gross charge and cash price still count). Commercial medians for the childbirth DRGs rose as a result (St.
   Joseph's C-section to $24,663), and the page says per-diem rates are left out.
2. **Row 20, Phoenix Children's comprehensive metabolic panel (80053): the claim label's "$254" is not a price in
   the file.** The sampled $892 is derived from "Percent of Total Billed Charges" (80% of the $1,115 gross); the
   fee-schedule rates for the same code run $44.59 to $61.60. The $254 ($253.80) was the hospital's commercial
   median: a median across plans that fell between two groups (fee-schedule plans at about $37-62,
   percent-of-charges plans at about $700-892) and matched no plan's actual rate.
   *Resolved:* the page doesn't build a headline on it. After a hand review of the payer crosswalk classed a
   previously unmapped plan as commercial, the median is $446, an actual plan rate (15 commercial plans, $10.56 to
   $892, seven under $100; `analysis/pch_lab_plans.csv`). The page cites those figures and says a median can fall
   between groups and that one plan can move it a long way; `public/build.py` checks those statements against the
   data. The forced row keeps its original label as an audit trail.
3. **Rows 17 and 18, Abrazo: values verified.** Cash is exactly 75% of gross in both files ($5,959.50 of $7,946;
   $1,455 of $1,940). At Arrowhead, head CT cash is 47 times the UnitedHealthcare commercial rate ($5,959.50 vs
   $126.47). Abrazo files also hold **$1.00 placeholder rates** (Aetna Commercial, Oscar).
   *Resolved:* the analysis treats negotiated rates of $1.00 or less as placeholders and drops them
   (`analysis/first_look.py`; counted on the page's scorecard), and the page's statement that Abrazo's cash price is
   a flat cut off list is checked by `public/build.py`.
4. **Code-type labels.** Several files label CPT codes as HCPCS (rows 1, 3, 4, 5, 12, 14, 16); the codes are
   identical. Row 18's file header names "VHS OF ARROWHEAD, INC" while its location_name is Abrazo Arizona Heart
   Hospital (a shared legal entity; the location is right). Row 7 carries the file note "MSDRG Base Rate".
   *Resolved:* no change needed; the extractor and the verifier both match a CPT procedure whether the file labels
   it CPT or HCPCS.
5. **Blank values.** Gross and cash are blank in the file for the HonorHealth rows, Dignity row 11, and Phoenix
   Children's cash for the metabolic panel.
   *Resolved:* the page shows a blank as "not posted", never as zero.
6. **Mayo (all 12 rows).** Most of Mayo's lines carry the note "Calculated as N% of gross charge. Zero final
   payments ... in the 12 months prior", so its negotiated rates are mostly a share of the list price.
   *Resolved:* the page says so in its Mayo caveat.
