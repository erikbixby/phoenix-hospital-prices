# Phoenix hospital prices vs Medicare

What Medicare pays in Phoenix in 2026 for 16 outpatient procedures in a doctor's office, a surgery center and a
hospital outpatient department, and what commercial insurers pay each Phoenix-area hospital as a multiple of what
Medicare pays that same hospital.

**The write-up, with an interactive chart: https://erikbixby.com/medicare-prices/**

The short version: commercial insurers typically pay a Phoenix-area hospital 2.1 times what Medicare pays it (the
median over 448 hospital-and-procedure pairs at 30 hospitals). Hospital by hospital, the median runs from 0.94
times at four Abrazo hospitals to 5.2 times at Mayo Clinic Hospital; all five Abrazo hospitals here are below
Medicare.

This folder is a dated snapshot. The commercial rates come from the hospital prices story in the rest of this
repository, frozen as it stood on 2026-12-25 (`inputs/`), so the monthly hospital refresh does not move these
figures. The Medicare rates come from CMS's own 2026 payment files, as of October 2026. The CMS files themselves
are not here; `src/fetch.py` downloads them again from cms.gov.

## What's here

| Path | What it is |
|---|---|
| `RULES.md` | The written rules both builds started from: the inputs, the codes and the payment formulas. The independent checker was written from this file alone. |
| `inputs/` | The three files this story reads from the hospital story (`hospital-prices-summary.csv`, `hospitals.csv`, `procedures.csv`), byte-identical copies of the 2026-12-25 data; `SOURCE.md` gives each one's origin and sha256. |
| `src/fetch.py` | Downloads every CMS file into `raw/` (one request at a time), unpacks the zips by bare file name, and records URL, sha256 and size in `raw/manifest.csv`. Also fetches the reference files the spot check reads. |
| `src/cms.py` | Parsers for the CMS files (each asserts the column layout it expects, so a layout change fails loudly) and the payment formulas. |
| `src/rates.py` | Medicare in Phoenix by setting, every component kept: `out/medicare_by_setting.csv`. Also `out/cms_facts.csv`, the conversion factor and the CMS files' own dates that the page quotes. |
| `src/multiples.py` | Each hospital's commercial median divided by what Medicare pays that hospital: `out/commercial_vs_medicare.csv` (one row per hospital and procedure) and `out/multiples_summary.csv` (medians overall, by group, procedure, hospital and system). |
| `src/spotcheck.py` | The doctor's-fee and surgery-center figures checked against the fee schedules published by Noridian, the contractor that pays Arizona's Medicare claims, and against the data behind CMS's fee schedule look-up tool: `out/spotcheck.csv`, 73 of 73 matching to the cent. |
| `verify/verify.py` | An independent checker, written from `RULES.md` alone without reading `src/`, `out/` or `public/`. It recomputes every Medicare figure and every multiple; its results are `verify/*.csv` and `verify/summary.md`. |
| `verify/fetch.py` | Downloads the one file the checker needs that `src/fetch.py` doesn't (CMS's FY2025 IPPS wage index tables, for a cap check) into `verify/raw/`. Kept apart from `src/` so the checker shares no code with the main pipeline. |
| `tests/` | Hand-worked formula tests, join completeness, determinism, and checks of the committed `out/` and `inputs/` files. |
| `public/build.py` | Builds the page from `out/`: the chart data, the downloads, the filled-in HTML and the share image. It checks the page's sentences against the data and stops if one no longer holds. |

## Run it

Python 3.12. `pip install -r requirements.txt` at the top of the repository.

```bash
cd medicare
python -m pytest tests                    # formula and file tests; the raw-file tests skip until raw/ exists

python -I src/fetch.py                    # the CMS files into raw/ (about 12 MB of downloads)
python -I src/rates.py                    # raw/ -> out/medicare_by_setting.csv, out/cms_facts.csv
python -I src/multiples.py                # raw/ + inputs/ -> out/commercial_vs_medicare.csv, out/multiples_summary.csv
python -I src/spotcheck.py                # -> out/spotcheck.csv
python -I public/build.py --published 2026-12-25   # out/ -> public/medicare-prices/ (the page and its data)

python -I verify/fetch.py                 # the checker's one extra CMS file into verify/raw/
python -I verify/verify.py                # raw/ + verify/raw/ + inputs/ -> verify/*.csv, verify/summary.md
```

`out/` is committed, so `public/build.py` runs without the download (`--published` sets the page's date; without
it the byline says "Preview"). `verify/verify.py` reads the CMS files in `raw/` plus CMS's FY2025 IPPS tables, which
`verify/fetch.py` puts in `verify/raw/`: CMS posts them as a zip inside a zip, and `verify/fetch.py` spells out which
inner zip it opens and where its tables land (`verify/raw/ipps25/cn/`). The "Files and sources" table in
`verify/summary.md` lists each file's URL and the first 16 hex digits of its sha256; `raw/manifest.csv` and
`verify/raw/manifest.csv` keep the full hashes. Treat downloaded files as untrusted data: run Python on them with
`-I`. CMS can replace a file at the same address; the fetch scripts then record the new file's hash, and the figures
may move.

The share image needs Pillow and the Liberation fonts (`fonts-liberation` on Debian/Ubuntu); without them `build.py`
uses the site's default image and builds everything else.

## What the numbers are, and aren't

- **Medicare's rate at a hospital** is the national outpatient (OPPS) rate with 60% of it scaled by the hospital's
  wage index (1.0741 for every Phoenix hospital in 2026); for lab tests, the lab fee schedule; for the screening
  mammogram, the physician fee schedule's technical component, which is what Medicare pays a hospital for it. No
  doctor's fee on either side: the commercial medians are facility rates.
- **The commercial rate** is the hospital story's median commercial rate for the procedure at that hospital.
- **Phoenix Children's and Wickenburg are left out of every median.** Medicare is no benchmark for a children's
  hospital, and Wickenburg is a critical access hospital, which Medicare pays on its own costs rather than the
  outpatient rates used here. Their rows are in `out/commercial_vs_medicare.csv`, marked `pediatric` and
  `critical_access`.
- **Surgery-center rates use CMS's CY2026 surgery-center wage index for Phoenix, 1.0117**, from CMS's own file for
  that rule; Noridian's surgery-center fee schedule for Phoenix matches it to the cent. `RULES.md` said to use the
  hospital wage index tables there, and the independent checker, built from those rules, did (both Table 3's 1.0741
  and its pre-floor 0.9786), so its surgery-center figures differ; its national surgery-center rates times 1.0117
  reproduce the figures here exactly. All 479 hospital-and-procedure multiples agree, and so does every other part of
  every Medicare figure; the checker writes $0 as the lab tests' patient share where `out/medicare_by_setting.csv`
  keeps 20% and a flag.
- **The checker's headline differs only by Wickenburg.** It reports 2.14 times over 463 pairs at 31 hospitals
  because it follows `RULES.md`, which leaves out only Phoenix Children's; without Wickenburg its median is 2.13
  times, the same as `out/multiples_summary.csv` (448 pairs at 30 hospitals), which the page rounds to 2.1.
- **The patient's share** is Medicare's 20% coinsurance; Medicare charges none for lab tests or the screening
  mammogram, and the page shows $0 for those (`out/medicare_by_setting.csv` keeps the 20% figure and says why in
  `coinsurance_waived`).
- These are the fee schedules' rates, not claims: they leave out deductibles, multiple-procedure discounts and
  other adjustments to a particular bill.

## License

- Code: MIT (`LICENSE` at the top of the repository).
- Data (`out/`, `inputs/`, the CSVs in `verify/`, and the page's downloads): Creative Commons Attribution 4.0
  (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). Credit "Erik Bixby, erikbixby.com". The same license
  covers `verify/summary.md`. `LICENSE-DATA` at the top of the repository says the same.
- The Medicare rates are computed from public data published by the Centers for Medicare & Medicaid Services; CMS's
  files are not in this repository and the license above does not cover them. CPT codes and descriptions are
  copyright of the American Medical Association and are not covered either; this folder uses the codes only to
  identify procedures, and names them in plain English rather than with the AMA's descriptions.

By [Erik Bixby](https://erikbixby.com/), who builds automations like this for small businesses.
