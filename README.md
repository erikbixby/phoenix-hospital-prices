# Phoenix hospital prices

What 32 Phoenix-area hospitals charge for the same 19 procedures, taken from the price files each hospital must
publish under the federal hospital price transparency rule (45 CFR 180).

**The write-up, with interactive charts: https://erikbixby.com/hospital-prices/**

The short version: what insurers pay for the same head CT runs from $109 at one hospital to $1,740 at another, and
whether paying cash beats insurance depends almost entirely on which hospital system you walk into.

This repository is the whole pipeline: the hospital list, the downloader, the extractor, an independent verifier
written without reading the extractor, the analysis, and the page builder. The raw price files (about 24 GB, one of
them 21.5 GB on its own) are not here; `src/download.py` fetches them again from the hospitals' own URLs.

## What's here

| Path | What it is |
|---|---|
| `hospitals.csv` | Every Maricopa County hospital considered, one row each, with the URL of its price file, a `status` (`ok`, `dead_link` or `excluded`) and a `note` explaining every non-ok row. |
| `procedures.csv` | The procedure codes, all from CMS's list of 70 shoppable services (CMS-1717-F2, Table 3). The page shows 19 of them; childbirth is shown by diagnosis groups MS-DRG 807 and 788 rather than the global obstetric codes CPT 59400 and 59510, which several hospitals price identically. |
| `payers_crosswalk.csv` | Every (payer, plan) name seen in the files, mapped to a carrier and a plan kind (commercial / Medicare Advantage / Medicaid / other). `mapped_by` says where each mapping came from: `rule:<id>` is a keyword rule in `src/crosswalk.py`; `manual...` is a hand edit or a one-off bulk classification by a person, with the reason in the label; `unmapped` means nothing matched, and those plans are left out of the commercial figures. The one bulk edit, `manual:mayo-commercial` (818 pairs), covers the third-party administrators, employer plans and out-of-state carriers that Mayo lists on its own contracts (payer ids `[9116…]`) and no keyword rule recognised: they were classed commercial, family "Other commercial (TPA / out-of-state)", except names marking Medicare, Medicaid, VA, Medicare supplement, travel or casualty cover, Humana or Health Net. The page gives Mayo's head-CT median with and without them (`analysis/mayo_planmix.csv`). |
| `reference/` | The CMS Hospital General Information rows for Maricopa County used to key hospitals by CCN, with provenance. `SOURCE.md` also cites the Arizona Department of Health Services hospital list that the hospital list started from and that supplies the `ADHS-MEDnnnn` keys of hospitals CMS doesn't list for Maricopa. |
| `src/download.py` | Downloader: standard library only, one file at a time, resumable with HTTP Range, hashes every file. |
| `src/extract.py` | Streaming extractor for the three CMS v2/v3 layouts (tall CSV, wide CSV, JSON). Copies every value as text; computes nothing. |
| `src/crosswalk.py` | Adds newly seen payer names to the crosswalk with a proposed mapping. |
| `tests/` | Parser tests on small hand-made fixtures, plus zip safety and end-to-end determinism. |
| `out/prices.csv` | The full extract: one row per hospital, procedure and payer/plan entry, each with a `source_locator` pointing to the line in the hospital's own file. |
| `out/quality.csv` | One row per hospital file: its date, format, how many of the 19 procedures it covers, and how often rates come as dollars, percentages or formulas. |
| `verify/verify.py` | Independent re-extraction, written from the CMS templates without reading `src/` or `tests/`. Its result is in `verify/report.md`: 63,488 of 63,488 rows identical. |
| `verify/verify_analysis.py` | Independent re-computation of the page's figures from `out/prices.csv`. |
| `spotcheck/` | 32 figures looked up one at a time in the raw files: 20 across the hospitals and 12 at Mayo, each set drawn at random plus the rows behind the page's sharpest claims (`REPORT.md`). |
| `analysis/first_look.py` | The analysis: filters to facility, commercial, no-modifier rows, applies the placeholder and implausible-price rules, writes one row per hospital and procedure. |
| `public/build.py` | Builds the page from the analysis: chart data, downloads, the filled-in HTML, and the share image. It also checks the page's qualitative claims against the data and stops if one no longer holds. |
| `medicare/` | A second story built on this data: what Medicare pays in Phoenix by setting, and each hospital's commercial rate as a multiple of Medicare's (https://erikbixby.com/medicare-prices/). Its own pipeline, independent checker, tests and README. It reads a frozen 2026-12-25 copy of this story's figures, so the monthly refresh doesn't change it. |

## Run it

Python 3.12. `pip install -r requirements.txt`.

```bash
python -m pytest tests                    # parser tests

python -I src/download.py                 # every status=ok file into raw/ (about 24 GB; resumable)
python -I src/extract.py                  # raw/ -> out/prices.csv and out/quality.csv
python -I verify/verify.py                # independent check of out/prices.csv -> verify/report.md
python analysis/first_look.py             # out/ -> analysis/hospital_procedure_summary.csv, implausible.csv
python -I public/build.py                 # analysis/ -> public/hospital-prices/ (the page and its data)
```

`out/` and `analysis/` are committed, so `public/build.py` runs without the download. The same raw files give
byte-identical outputs. One caveat: `out/prices.csv` was built from files saved under older names (its
`source_file` reads e.g. `raw/files/ADHS-MED0219.csv`), while a fresh download names each file by its CCN, so a
rebuild from a new download differs in the `source_file` names only. Treat the downloaded files as untrusted data:
run Python on them with `-I`. The 21.5 GB Mayo file needs a steady connection; `download.py` resumes where it
stopped, and `tools/fetch_ranged.sh` fetches a file in ranged pieces when a server drops long transfers.

The share image (`public/og-hospital-prices.png`) is drawn with the Liberation fonts from
`/usr/share/fonts/truetype/liberation` (Debian/Ubuntu package `fonts-liberation`); without them, or without Pillow,
`build.py` skips the image and builds everything else.

Of the 34 price files downloaded (the `ok` rows in `hospitals.csv`), the verifier reads all 34 but compares 33,
because Abrazo Scottsdale's has no rows for these procedures (no insurer rates and no CPT or MS-DRG codes at all),
and the page shows 32, because Abrazo Surprise's file is a copy of Abrazo Arrowhead's price list.

## What the numbers are, and aren't

- **Commercial rate** is the median, across a hospital's commercial plans, of the dollar rate the file gives for the
  procedure (facility charges, no modifiers). Rates given only as a percentage or a formula are left out, not
  estimated, and so are per-diem rates, which price a day rather than a procedure. Plans that can't be identified
  as commercial are left out, like Medicare, Medicaid and Medicare Advantage. A hospital's median depends on which
  plans it lists; the page says where that matters.
- **Cash price** is the file's discounted cash price; **list price** is the gross charge.
- **Placeholders and implausible values** are set aside by rule: negotiated rates of $1.00 or less; list prices
  under 5% of the other hospitals' that the hospital's own contracts contradict (a negotiated rate on the same line
  more than 3 times the list price); and negotiated rates under 5% of the other hospitals' typical commercial rate.
  The rules are spelled out at the top of `analysis/first_look.py`, and every row set aside is listed in
  `analysis/implausible.csv`. Abrazo Surprise publishes Abrazo Arrowhead's price list, so it is left out of
  comparisons between hospitals.
- The files are the hospitals' own statements of their rates, dated 2026-01-01 to 2026-10-29. They are not claims
  data, and what a patient finally pays also depends on deductibles and coinsurance.

## License

- Code: MIT (`LICENSE`).
- Data (`out/`, `analysis/`, the CSVs at the top level, the CSVs in `verify/` and `spotcheck/`, and the page's
  downloads): Creative Commons Attribution 4.0 (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/;
  `LICENSE-DATA`). Credit "Erik Bixby, erikbixby.com". The written reports and logs in `verify/` and `spotcheck/`
  are under the same license.
- The underlying price files belong to the hospitals that published them; `spotcheck/mayo-raw-lines.txt` quotes
  lines from Mayo Clinic's own published file. `reference/` is public data from CMS (Hospital General Information)
  and is not covered by the data license.

By [Erik Bixby](https://erikbixby.com/), who builds automations like this for small businesses.
