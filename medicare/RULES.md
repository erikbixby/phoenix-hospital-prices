# The rules this story was built from

These are the written rules both builds started from: the main pipeline (`src/`) and the independent checker
(`verify/verify.py`), which was written from this text alone, without reading `src/`, `out/`, `public/` or `tests/`.
They are reproduced as written before either build, with file locations changed to this folder's layout and the
download notes reworded to match `src/fetch.py`.

Where the published figures depart from these rules, and why, is in `README.md` ("What the numbers are, and aren't")
and in the notes at the end of `verify/summary.md`. In short: surgery centers use CMS's own CY2026 surgery-center wage
index (1.0117) rather than Table 3's; Wickenburg, a critical access hospital, is left out of the medians alongside
Phoenix Children's; and the page shows a $0 patient share where Medicare charges no coinsurance (lab tests, the
screening mammogram).

## Inputs

CMS files, downloaded into `raw/` by `src/fetch.py`, which records each one's URL, sha256 and date in
`raw/manifest.csv`:
- `raw/rvu/`: PFS RVU26D (Oct 2026 release): `PPRRVU2026_Oct_nonQPP.csv`, `GPCI2026.csv`, `OPPSCAP_Oct.csv`.
  Source: https://www.cms.gov/files/zip/rvu26d-updated-08-26-2026.zip
- `raw/oppsb/`: OPPS Addendum B Oct 2026 (`508-compliant-version-2026_October_Web_Addendum_B.10.14.26.txt`,
  tab-separated). Source: https://www.cms.gov/files/zip/October-2026-OPPS-Addendum-B.zip
- `raw/asc/`: ASC Addenda Oct 2026 (`508-Version-Oct-2026-ASC-AA.csv`, `-BB.csv`).
  Source: https://www.cms.gov/files/zip/october-2026-asc-approved-hcpcs-code-payment-rates.zip
- **CLFS 2026** (Clinical Laboratory Fee Schedule, latest 2026 quarter), from
  https://www.cms.gov/medicare/payment/fee-schedules/clinical-laboratory-fee-schedule-clfs/files
- **CY2026 OPPS wage index by hospital (CCN)**: the FY2026 IPPS wage index each hospital gets after
  reclassification, as CMS applies it in the CY2026 OPPS (IPPS FY2026 final rule "Table 2", or the CY2026 OPPS
  final-rule wage index file). And the **CBSA 38060 (Phoenix-Mesa-Chandler) wage index** (FY2026 Table 3) for the
  metro-level setting table and for ASC rates. Record which table each number came from.
- **2026 Part A inpatient deductible** (the per-service cap on an OPPS copay), from a CMS source; cite it.

Commercial prices: **`inputs/hospital-prices-summary.csv`**, exactly what the hospital prices page published on
2026-12-25 (`commercial_median` per hospital and code; `inputs/SOURCE.md`). Join to CCNs via `inputs/hospitals.csv`
(match on hospital name; every published hospital must match, fail loudly otherwise).

## Codes

The 16 outpatient CPT codes in `inputs/procedures.csv` (drop 59400, 59510 and the MS-DRGs; inpatient is out of
scope). Plain names from that file. Groups: imaging (70450, 72148, 74177, 76700, 77067), labs (80048, 80053, 80061,
85025), scopes (43239, 45378, 45380), surgery (47562, 49505, 29881, 66984).

## The rules

The checker builds from this section alone, so it must be exact.

Arizona PFS locality: MAC 03102, locality 00. Conversion factor **33.4009** (the non-QP value in the nonQPP file;
take it from the file's CONV FACTOR column and assert it).
- **PFS amount** for a code/modifier and site: `(work_RVU×work_GPCI + PE_RVU×PE_GPCI + MP_RVU×MP_GPCI) × CF`, PE = the
  non-facility or facility PE RVU. Round only at display (keep full precision; display whole dollars).
- **Imaging office cap:** for the non-facility global and TC amounts of imaging codes, apply the OPPS cap: if
  `OPPSCAP_Oct.csv` lists the code for locality 03102/00, the non-facility amount for the technical part is the lesser
  of the PFS amount and the cap (follow the file's own documentation in `RVU26D.pdf`). Report whether it bit.
- **OPPS amount** at a hospital with wage index WI: `rate × (0.60×WI + 0.40)`; copay likewise from Addendum B's
  national unadjusted copayment, then capped at the 2026 inpatient deductible. Only for status indicators that pay
  separately (T, J1, S, V, and Q3 when billed alone). Status A = paid under PFS (77067): the hospital gets the PFS TC.
  Status Q4/A labs = paid on the CLFS.
- **ASC amount:** `rate × (0.50×WI_CBSA + 0.50)`, rate from Addendum AA (surgery/scopes). No ASC figure for imaging or
  labs (BB rates are only payable alongside a surgery; leave blank).
- **Lab amount:** the 2026 CLFS rate (same in every setting).

### Table 1: Medicare in Phoenix by setting (metro level, WI = CBSA 38060)

Per code: **office** = PFS non-facility global (blank when the PFS non-facility indicator says not payable in an
office, i.e. NA, or nonfac = fac for 090-day surgeries; use the NA indicator, assert); **surgery center** = ASC amount
+ PFS facility amount; **hospital outpatient** = OPPS amount + PFS facility amount of the professional part (scopes and
surgeries: the code with no modifier at facility rate; imaging: modifier 26). Patient's 20% for each column: 20% of the
PFS part + the OPPS copay (hospital) or 20% of the ASC amount (ASC). Ratio = hospital ÷ the cheapest available setting.
Labs: one row, CLFS, "same in every setting". 77067: hospital = office (PFS); say so.

### Table 2: commercial as a multiple of Medicare, hospital by hospital

For each published hospital × code with a `commercial_median`: **multiple = commercial_median ÷ Medicare facility
amount at that hospital**: OPPS amount with *that hospital's* WI (imaging, scopes, surgery), PFS TC non-facility for
77067, CLFS for labs. No doctor's fee on either side (the commercial medians are facility fees).
**Exclude Phoenix Children's Hospital (CCN 033302)**: compute it, keep it in the CSV with `excluded=pediatric`, but
leave it out of every headline number and chart. Outputs: the multiple per pair; median multiple overall, per code,
per group, per hospital, per system; the hospital order by median multiple; count of pairs below 1.0×.
