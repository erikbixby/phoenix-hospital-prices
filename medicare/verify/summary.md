# Independent check — Medicare by setting, commercial ÷ Medicare

Built only from the rules in RULES.md ('Inputs', 'Codes', 'The rules'); none of the main pipeline's code read (`src/`, `out/`, `public/`, `tests/`). After `python3 -I src/fetch.py` and `python3 -I verify/fetch.py`: `python3 -I verify/verify.py`.

## Headline (Table 2, Phoenix Children's excluded)

- Pairs: 463 included (+16 pediatric excluded) across 31 hospitals
- **Median multiple overall: 2.1419×** (with the 0.9951 340B-remedy offset on OPPS rates: 2.1525×; without Wickenburg CAH: 2.1300×)
- Pairs below 1.0×: **56** of 463
  - Dignity Health - Arizona General Hospital Laveen 47562: 3812.02 / 6451.0759 = 0.5909×
  - Dignity Health - Arizona General Hospital Mesa 47562: 3812.02 / 6451.0759 = 0.5909×
  - Abrazo West Campus 49505: 2372.00 / 3820.5825 = 0.6208×
  - Abrazo West Campus 29881: 2372.00 / 3491.4940 = 0.6794×
  - Abrazo Arrowhead Campus 49505: 2666.00 / 3820.5825 = 0.6978×
  - Abrazo Arrowhead Campus 29881: 2650.00 / 3491.4940 = 0.7590×
  - Abrazo Cave Creek Hospital 49505: 2900.25 / 3820.5825 = 0.7591×
  - Abrazo Cave Creek Hospital 29881: 2650.75 / 3491.4940 = 0.7592×
  - Abrazo Arizona Heart Hospital 49505: 2988.25 / 3820.5825 = 0.7821×
  - Dignity Health - Arizona General Hospital Laveen 49505: 3162.28 / 3820.5825 = 0.8277×
  - Dignity Health - Arizona General Hospital Mesa 49505: 3162.28 / 3820.5825 = 0.8277×
  - Abrazo Arizona Heart Hospital 29881: 2988.25 / 3491.4940 = 0.8559×
  - Abrazo West Campus 47562: 5531.50 / 6451.0759 = 0.8575×
  - Abrazo Arrowhead Campus 47562: 5676.00 / 6451.0759 = 0.8799×
  - Abrazo Cave Creek Hospital 47562: 5676.00 / 6451.0759 = 0.8799×
  - Abrazo Central Campus 49505: 3372.25 / 3820.5825 = 0.8827×
  - Abrazo Arizona Heart Hospital 80048: 7.61 / 8.4600 = 0.8995×
  - Abrazo Arrowhead Campus 80048: 7.61 / 8.4600 = 0.8995×
  - Abrazo Cave Creek Hospital 80048: 7.61 / 8.4600 = 0.8995×
  - Abrazo Central Campus 80048: 7.61 / 8.4600 = 0.8995×
  - Abrazo West Campus 80048: 7.61 / 8.4600 = 0.8995×
  - Abrazo Arizona Heart Hospital 85025: 6.99 / 7.7700 = 0.8996×
  - Abrazo Arrowhead Campus 85025: 6.99 / 7.7700 = 0.8996×
  - Abrazo Cave Creek Hospital 85025: 6.99 / 7.7700 = 0.8996×
  - Abrazo Central Campus 85025: 6.99 / 7.7700 = 0.8996×
  - Abrazo West Campus 85025: 6.99 / 7.7700 = 0.8996×
  - Abrazo Arizona Heart Hospital 80053: 9.50 / 10.5600 = 0.8996×
  - Abrazo Arrowhead Campus 80053: 9.50 / 10.5600 = 0.8996×
  - Abrazo Cave Creek Hospital 80053: 9.50 / 10.5600 = 0.8996×
  - Abrazo Central Campus 80053: 9.50 / 10.5600 = 0.8996×
  - Abrazo West Campus 80053: 9.50 / 10.5600 = 0.8996×
  - Abrazo Arizona Heart Hospital 80061: 12.05 / 13.3900 = 0.8999×
  - Abrazo Arrowhead Campus 80061: 12.05 / 13.3900 = 0.8999×
  - Abrazo Cave Creek Hospital 80061: 12.05 / 13.3900 = 0.8999×
  - Abrazo Central Campus 80061: 12.05 / 13.3900 = 0.8999×
  - Abrazo West Campus 80061: 12.05 / 13.3900 = 0.8999×
  - Abrazo Arizona Heart Hospital 72148: 230.13 / 254.6080 = 0.9039×
  - Abrazo Arrowhead Campus 72148: 230.13 / 254.6080 = 0.9039×
  - Abrazo Cave Creek Hospital 72148: 230.13 / 254.6080 = 0.9039×
  - Abrazo Central Campus 72148: 230.13 / 254.6080 = 0.9039×
  - Abrazo West Campus 72148: 230.13 / 254.6080 = 0.9039×
  - Abrazo Arizona Heart Hospital 47562: 5855.50 / 6451.0759 = 0.9077×
  - Abrazo Central Campus 47562: 5855.50 / 6451.0759 = 0.9077×
  - Valleywise Health Medical Center 49505: 3517.00 / 3820.5825 = 0.9205×
  - Chandler Regional Medical Center 49505: 3647.00 / 3820.5825 = 0.9546×
  - Abrazo Central Campus 29881: 3372.25 / 3491.4940 = 0.9658×
  - Abrazo Arizona Heart Hospital 70450: 108.97 / 111.5588 = 0.9768×
  - Abrazo Arrowhead Campus 70450: 108.97 / 111.5588 = 0.9768×
  - Abrazo Cave Creek Hospital 70450: 108.97 / 111.5588 = 0.9768×
  - Abrazo Central Campus 70450: 108.97 / 111.5588 = 0.9768×
  - Abrazo West Campus 70450: 108.97 / 111.5588 = 0.9768×
  - Abrazo Arizona Heart Hospital 74177: 368.12 / 372.2769 = 0.9888×
  - Abrazo Arrowhead Campus 74177: 368.12 / 372.2769 = 0.9888×
  - Abrazo Cave Creek Hospital 74177: 368.12 / 372.2769 = 0.9888×
  - Abrazo Central Campus 74177: 368.12 / 372.2769 = 0.9888×
  - Abrazo West Campus 74177: 368.12 / 372.2769 = 0.9888×

### Median multiple per group

- imaging: 2.8971×
- labs: 2.9541×
- scopes: 2.2365×
- surgery: 1.4200×

### Median multiple per code

| code | group | n | median | Medicare facility (WI 1.0741 / CLFS / PFS TC) |
|---|---|---|---|---|
| 70450 | imaging | 31 | 3.4745 | 111.5588 |
| 72148 | imaging | 29 | 2.4095 | 254.6080 |
| 74177 | imaging | 31 | 2.8992 | 372.2769 |
| 76700 | imaging | 31 | 2.7623 | 111.5588 |
| 77067 | imaging | 22 | 3.1743 | 88.3200 |
| 80048 | labs | 31 | 2.9551 | 8.4600 |
| 80053 | labs | 31 | 2.9545 | 10.5600 |
| 80061 | labs | 31 | 3.0948 | 13.3900 |
| 85025 | labs | 31 | 2.9537 | 7.7700 |
| 43239 | scopes | 30 | 2.4808 | 967.8280 |
| 45378 | scopes | 30 | 2.4195 | 992.3414 |
| 45380 | scopes | 30 | 1.8803 | 1276.9150 |
| 47562 | surgery | 29 | 1.1580 | 6451.0759 |
| 49505 | surgery | 29 | 1.2717 | 3820.5825 |
| 29881 | surgery | 28 | 1.4316 | 3491.4940 |
| 66984 | surgery | 19 | 1.5200 | 2462.6382 |

### Hospitals by median multiple (high → low)

| hospital | n | median |
|---|---|---|
| Mayo Clinic Hospital | 11 | 5.2116 |
| Banner Baywood Medical Center | 15 | 3.4929 |
| Banner - University Medical Center Phoenix | 15 | 3.4645 |
| Banner Desert Medical Center | 14 | 3.4445 |
| Banner Estrella Medical Center | 14 | 3.4445 |
| Banner Ocotillo Medical Center | 14 | 3.4445 |
| Banner Thunderbird Medical Center | 14 | 3.4445 |
| St. Joseph's Hospital and Medical Center | 16 | 3.4165 |
| Dignity Health - Arizona General Hospital Laveen | 14 | 3.2900 |
| Dignity Health - Arizona General Hospital Mesa | 14 | 3.2900 |
| Wickenburg Community Hospital | 15 | 3.2867 |
| Banner Heart Hospital | 8 | 3.2449 |
| Banner Gateway Medical Center | 15 | 3.1557 |
| Chandler Regional Medical Center | 16 | 3.1047 |
| Banner Boswell Medical Center | 13 | 2.8479 |
| Banner Del E. Webb Medical Center | 15 | 2.8479 |
| Mercy Gilbert Medical Center | 16 | 2.5961 |
| HonorHealth Four Peaks Medical Center | 16 | 1.8132 |
| HonorHealth Deer Valley Medical Center | 16 | 1.6562 |
| HonorHealth John C. Lincoln Medical Center | 16 | 1.6562 |
| HonorHealth Scottsdale Osborn Medical Center | 16 | 1.6562 |
| HonorHealth Scottsdale Shea Medical Center | 16 | 1.6562 |
| HonorHealth Scottsdale Thompson Peak Medical Center | 16 | 1.6543 |
| HonorHealth Sonoran Crossing Medical Center | 16 | 1.6543 |
| HonorHealth Tempe Medical Center | 16 | 1.6543 |
| Valleywise Health Medical Center | 16 | 1.4309 |
| Abrazo Central Campus | 16 | 0.9713 |
| Abrazo Arizona Heart Hospital | 16 | 0.9422 |
| Abrazo Arrowhead Campus | 16 | 0.9403 |
| Abrazo Cave Creek Hospital | 16 | 0.9403 |
| Abrazo West Campus | 16 | 0.9403 |

Excluded: Phoenix Children's Hospital (033302), n=16, median 4.7723× (not in any headline).

### Per system

| system | hospitals | pairs | median of pairs | median of hospital medians |
|---|---|---|---|---|
| Mayo Clinic | 1 | 11 | 5.2116 | 5.2116 |
| independent | 1 | 15 | 3.2867 | 3.2867 |
| Banner Health | 10 | 137 | 3.1841 | 3.4445 |
| Dignity Health (CommonSpirit) | 5 | 76 | 3.1037 | 3.2900 |
| HonorHealth | 8 | 128 | 1.6951 | 1.6562 |
| Valleywise Health | 1 | 16 | 1.4309 | 1.4309 |
| Abrazo (Tenet) | 5 | 80 | 0.9713 | 0.9403 |

Alternative group medians (median of the group's per-code medians): imaging 2.8992×, labs 2.9548×, scopes 2.4195×, surgery 1.3516×
Alternative overall (median of hospital medians): 2.8479×


## Table 1 — Medicare in Phoenix by setting (WI = CBSA 38060)

Totals = facility/office payment + doctor (PFS). ASC shown with the rules' WI (Table 3, 1.0741) and with Table 3's pre-floor WI (0.9786); CMS's own CY2026 ASC wage index for Phoenix is 1.0117 (note 1).

| code | office | ASC (rules' WI) | ASC (pre-floor WI) | hospital | ratio hosp÷cheapest (rules' / pre-floor ASC WI) | patient office | patient ASC (rules' / pre-floor) | patient hospital |
|---|---|---|---|---|---|---|---|---|
| 70450 | 103.88 | — | — | 150.42 | 1.4480 / 1.4480 | 20.78 | — / — | 30.09 |
| 72148 | 186.89 | — | — | 322.15 | 1.7237 / 1.7237 | 37.38 | — / — | 64.44 |
| 74177 | 292.31 | — | — | 454.93 | 1.5563 / 1.5563 | 58.46 | — / — | 90.99 |
| 76700 | 111.28 | — | — | 148.48 | 1.3342 / 1.3342 | 22.26 | — / — | 29.70 |
| 77067 | 122.92 | — | — | 122.92 | 1.0000 / 1.0000 | 24.58 | — / — | 24.58 |
| 80048 | 8.46 (CLFS, all settings) | | | | 1.00 | $0 (no lab coinsurance; 20% would be 1.69) | | |
| 80053 | 10.56 (CLFS, all settings) | | | | 1.00 | $0 (no lab coinsurance; 20% would be 2.11) | | |
| 80061 | 13.39 (CLFS, all settings) | | | | 1.00 | $0 (no lab coinsurance; 20% would be 2.68) | | |
| 85025 | 7.77 (CLFS, all settings) | | | | 1.00 | $0 (no lab coinsurance; 20% would be 1.55) | | |
| 43239 | 407.26 | 637.44 | 613.67 | 1088.97 | 2.6739 / 2.6739 | 81.45 | 127.49 / 122.73 | 217.80 |
| 45378 | 368.12 | 690.71 | 666.33 | 1153.65 | 3.1339 / 3.1339 | 73.62 | 138.14 / 133.27 | 230.73 |
| 45380 | 467.10 | 855.27 | 823.91 | 1451.11 | 3.1066 / 3.1066 | 93.42 | 171.05 / 164.78 | 290.23 |
| 47562 | — | 3756.12 | 3611.39 | 7063.92 | 1.8806 / 1.9560 | — | 751.22 / 722.28 | 1412.79 |
| 49505 | — | 2301.42 | 2218.13 | 4313.16 | 1.8741 / 1.9445 | — | 460.28 / 443.63 | 862.63 |
| 29881 | — | 2207.34 | 2128.80 | 3993.03 | 1.8090 / 1.8757 | — | 441.47 / 425.76 | 798.61 |
| 66984 | — | 1755.90 | 1695.94 | 2916.29 | 1.6608 / 1.7196 | — | 351.18 / 339.19 | 583.27 |

Components (full precision) are in `medicare_by_setting.csv`.

Imaging cap: 70450: OPPSCAP lists 03102/00: no; cap bit: no; RVU26D formula OPPS amt TC=103.4940 global=142.3560 (imaging family 88) -> would not bite; 72148: OPPSCAP lists 03102/00: no; cap bit: no; RVU26D formula OPPS amt TC=236.1170 global=303.6553 (imaging family 88) -> would not bite; 74177: OPPSCAP lists 03102/00: no; cap bit: no; RVU26D formula OPPS amt TC=345.2264 global=427.8812 (imaging family 88) -> would not bite; 76700: OPPSCAP lists 03102/00: no; cap bit: no; RVU26D formula OPPS amt TC=103.4563 global=140.3726 (imaging family 88) -> would not bite; 77067: OPPSCAP lists 03102/00: no; cap bit: no; RVU26D formula OPPS amt TC= global= (imaging family 99) -> would not bite

Copay cap: Part A deductible $1,736; bit for: none (largest wage-adjusted copay 1290.22).

## Inputs used

- CF 33.4009 (PPRRVU2026_Oct_nonQPP.csv CONV FACTOR column, asserted on all 16 codes' rows)
- AZ GPCIs (GPCI2026.csv, MAC 03102 loc 00 'ARIZONA'): work 1.0, PE 0.969, MP 0.856
- OPPS / metro WI: CBSA 38060 FY2026 IPPS Table 3 'Wage Index' = 1.0741 (Reclassified WI 1.0741; rural-floor eligible 'Y')
- ASC WI, pre-floor (the checker's reading of CMS's ASC method; CMS's own CY2026 ASC wage index file says 1.0117, note 1): Table 3 'Pre-Frontier/Pre-Rural Floor/Pre-Imputed Floor Wage Index' = 0.9786; FY2025 (CMS-1808 CN Table 3) pre-floor 1.0163 → 5% cap floor 0.9655; cap bites: False
- Hospital WIs (FY2026 Table 2, 'FY 2026 Wage Index With Cap'): distinct values among published hospitals [1.0741]
  - Abrazo Arizona Heart Hospital (ADHS-MED4487): not in Table 2 → CBSA fallback 1.0741
  - Abrazo Cave Creek Hospital (ADHS-MED9481): not in Table 2 → CBSA fallback 1.0741
  - Phoenix Children's Hospital (033302): not in Table 2 → CBSA fallback 1.0741
  - Wickenburg Community Hospital (031300): not in Table 2 → CBSA fallback 1.0741
- 2026 Part A inpatient deductible $1,736 (CMS fact sheet '2026 Medicare Parts A & B Premiums and Deductibles')
- CLFS 2026 Q4 (PUF_CLFS_CY2026_Q4V1.csv): 80048 $8.46 (eff 20260101), 80053 $10.56 (eff 20260101), 80061 $13.39 (eff 20260101), 85025 $7.77 (eff 20260101)
- OPPS Addendum B Oct 2026: 70450 Q3 $106.81, 72148 Q3 $243.77, 74177 Q3 $356.43, 76700 Q3 $106.81, 77067 A , 80048 Q4 , 80053 Q4 , 80061 A , 85025 Q4 , 43239 T $926.63, 45378 T $950.10, 45380 T $1222.56, 47562 J1 $6176.47, 49505 J1 $3657.95, 29881 J1 $3342.87, 66984 J1 $2357.81
- ASC AA Oct 2026: 43239 A2 $497.85, 45378 A2 $510.49, 45380 A2 $656.75, 47562 G2 $3030.97, 49505 A2 $1744.22, 29881 A2 $1644.87, 66984 A2 $1255.73

## Files and sources

| file | sha256 (first 16 hex digits) | source |
|---|---|---|
| raw/rvu/PPRRVU2026_Oct_nonQPP.csv | 4d0d3f19bd954ffc… | https://www.cms.gov/files/zip/rvu26d-updated-08-26-2026.zip (downloaded by src/fetch.py) |
| raw/rvu/GPCI2026.csv | 7850e2987d12e469… | same zip |
| raw/rvu/OPPSCAP_Oct.csv | ba6752c6abeab5ad… | same zip |
| raw/oppsb/508-compliant-version-2026_October_Web_Addendum_B.10.14.26.txt | f99157bd4f60f22b… | https://www.cms.gov/files/zip/October-2026-OPPS-Addendum-B.zip (downloaded by src/fetch.py) |
| raw/asc/508-Version-Oct-2026-ASC-AA.csv | 3317bc21f00a758b… | https://www.cms.gov/files/zip/october-2026-asc-approved-hcpcs-code-payment-rates.zip (downloaded by src/fetch.py) |
| raw/clfs/26clabq4.zip | d6d0de8539519cc5… | https://www.cms.gov/files/zip/26clabq4.zip (downloaded by src/fetch.py) |
| raw/wage/fy2026-ipps-fr-tables-2-3-4a-4b.zip | 863f1cb2c339b1b2… | https://www.cms.gov/files/zip/fy2026-ipps-fr-tables-2-3-4a-4b.zip (downloaded by src/fetch.py; no FY2026 correction-notice tables posted as of 2026-12-25) |
| verify/raw/ipps25/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip | 3619bef84c6e8d93… | https://www.cms.gov/files/zip/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip (downloaded by verify/fetch.py; for the ASC 5% cap check only) |
| raw/deductible/cms-2026-parts-a-b-premiums-deductibles.html | 37c6836f304d04b0… | https://www.cms.gov/newsroom/fact-sheets/2026-medicare-parts-b-premiums-deductibles (downloaded by src/fetch.py) |
| inputs/hospital-prices-summary.csv | af307812d6d6002f… | hospital page summary, frozen 2026-12-25 (inputs/SOURCE.md) |
| inputs/hospitals.csv | 80a00a5619f5aa59… | hospital story, frozen 2026-12-25 (inputs/SOURCE.md) |

## Checks

- NA indicator set exactly on the 090-day codes whose nonfac PE = fac PE (29881, 47562, 49505, 66984).

## Where the rules (RULES.md) were ambiguous or differ from CMS documentation

1. **ASC wage index.** The rules: ASC uses `WI_CBSA` = FY2026 Table 3 for CBSA 38060, i.e. 1.0741 (that value is
   post-rural-floor). CMS pays ASCs on the IPPS *pre-floor, pre-reclassification* wage index (ASC payment policy
   since CY2008; CY2026 OPPS/ASC rule). This checker took that figure from Table 3's "Pre-Frontier and/or Pre-Rural
   Floor..." column: 0.9786. Both computed (`asc_amount_spec`, the rules taken literally, with 1.0741;
   `asc_amount_cms_wi` with 0.9786). The 5% cap on decreases does not bite (FY2025 pre-floor 1.0163 x 0.95 = 0.9655
   < 0.9786). Only the surgery ratios change (ASC is the cheapest setting there).
   **Neither is CMS's own figure.** CMS's CY2026 ASC wage index file (CMS-1834-FC, the wage index CMS pays ASCs with)
   gives CBSA 38060 **1.0117**, and Noridian's ASC fee schedule for Phoenix matches it to the cent; the main pipeline
   uses 1.0117. So 0.9786 is Table 3's pre-floor column, not CMS's ASC wage index, and the "pre-floor" ASC columns
   here (`*_cms_wi` in `medicare_by_setting.csv`) are this checker's reconstruction, not CMS's ASC rates.
2. **OPPS copay column.** Addendum B's "National Unadjusted Copayment" is "." for all 11 separately paid codes here;
   the populated column is "Minimum Unadjusted Copayment" (= 20% of the rate). Used the minimum when the national is
   ".", wage-adjusted with the same 60/40 formula, capped at $1,736. Cap never binds (largest 1,290.22, 47562).
3. **Patient share for labs.** Clinical lab tests on the CLFS carry no Part B coinsurance (SSA 1833(a)(1)(D) /
   1833(b)(3)); patient share is $0, not 20%. The 20% is kept only in `patient_20pct_if_applied`.
4. **77067 is a screening code** (a screening mammogram): no coinsurance and no deductible by law, so the 20% shown
   for it in Table 1 is not what a patient pays. Also, 77067 is imaging family 99 (not subject to the DRA OPPS cap).
5. **Imaging office cap.** None of the 5 imaging codes is listed in OPPSCAP_Oct.csv for 03102/00, so the cap does not
   bite. Independent check with RVU26D.pdf's formula (Work, "OPPS PE", "OPPS MP" columns): the OPPS-based amount is above
   the PFS TC/global for all four capped-family codes, consistent with the file. (The rules' "lesser of" reading matches.)
6. **340B remedy offset.** Addendum B header: "For the subset of providers to which the 340B remedy offset applies,
   adjusted OPPS payment rates can be calculated by applying the ratio 0.9951" (SI J1, Q3, S, T, V...). The rules ignore
   it. Applying it to every OPPS pair moves the overall median from the headline to the value printed above (about +0.5%).
   Which hospitals are exempt (enrolled after 1 Jan 2018) was not determined.
7. **Hospitals without a Table 2 wage index:** Abrazo Arizona Heart and Abrazo Cave Creek (ADHS ids, no CCN),
   Phoenix Children's 033302 (IPPS-excluded children's hospital) and Wickenburg 031300 (critical access hospital).
   Fallback used: CBSA 38060 Table 3 WI. Every Phoenix-CBSA hospital in Table 2 is 1.0741 anyway, so no number moves.
   **But Wickenburg is a CAH:** Medicare pays it ~101% of reasonable cost, not OPPS, so its "multiple" is against an
   OPPS proxy, not what Medicare pays it. Headline without it is printed above.
8. **Hospital WI = 1.0741 everywhere is Arizona's rural floor**, not Phoenix's own wage data (pre-floor 0.9786). Correct
   per CMS (OPPS uses the post-reclass, post-floor IPPS WI).
9. **"Median per system / per group / overall"** is not defined as median of pairs vs median of hospital (or code)
   medians. Headline numbers are medians of pairs; the alternatives are printed above. Python `statistics.median`
   (even n = mean of the two middle values).
10. **Table 1 ratio for scopes** uses the office (PFS non-facility global) as "cheapest available", since the PFS
    non-facility NA indicator is blank for 43239/45378/45380. Scopes are seldom done in an office, as the page says;
    `ratio_hospital_to_asc` is also given.
11. **Not in the rules, so ignored:** the Part B annual deductible, multiple-procedure discounting,
    OQR 2% reduction, Q3 composite packaging when imaging is billed with other services, and the QPP conversion factor.

