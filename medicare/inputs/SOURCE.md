# Inputs from the hospital prices story (frozen 2026-12-25)

The Medicare comparison is a dated snapshot. It divides each hospital's commercial rate by Medicare's, and the
commercial side comes from the Phoenix hospital prices story. That story is refreshed monthly; this one is not. So
the three files it reads from the hospital story are frozen here as byte-identical copies of the 2026-12-25 hospital
data, the data on https://erikbixby.com/hospital-prices/ on that date. A later hospital refresh does not change these
files or any figure computed from them.

| file | where it came from | sha256 |
|---|---|---|
| `hospital-prices-summary.csv` | the hospital page's summary download, https://erikbixby.com/hospital-prices/data/hospital-prices-summary.csv, as published on 2026-12-25 | `e3f96739492a5cc021dd9021005a0db0b12c3aa4ce815c576b0c54f84c64bbaa` |
| `hospitals.csv` | the hospital story's hospital list (`hospitals.csv` at the top of https://github.com/erikbixby/phoenix-hospital-prices), as of 2026-12-25 | `80a00a5619f5aa59e1f2e95d992fd544750d6139a3e4069f5fa93755326766bd` |
| `procedures.csv` | the hospital story's procedure list (`procedures.csv` at the top of the same repository), as of 2026-12-25 | `d5762d0ad32890ee100fd062c2fe756ef8c3b743368776fafcca7de8bd86e26a` |

Check them with `sha256sum *.csv` in this folder. The same data is licensed CC BY 4.0, like the hospital story's.
