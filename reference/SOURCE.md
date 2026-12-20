# CMS Hospital General Information, Maricopa County AZ

- Dataset page: https://data.cms.gov/provider-data/dataset/xubh-q36u
- API query used: https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0?conditions[0][property]=state&conditions[0][value]=AZ&conditions[0][operator]==&limit=500
  (108 AZ rows returned; filtered client-side to countyparish = MARICOPA)
- Dataset modified: 2026-10-26 (released 2026-11-12), from the metastore item
- Retrieved: 2026-12-19
- Rows: 53 (Acute Care Hospitals 35, Psychiatric 15, Acute Care - Veterans Administration 1, Critical Access Hospitals 1, Childrens 1)
- Columns kept: facility_id, facility_name, address, citytown, state, zip_code, countyparish, hospital_type, hospital_ownership, emergency_services

# ADHS list of Arizona licensed hospitals required to report discharge data

- Title: "Arizona licensed hospitals required to report discharge data by February 15th & August 15th each year",
  Arizona Department of Health Services, "updated September 01, 2023"
- URL: https://www.azdhs.gov/documents/preparedness/public-health-statistics/health-facility-cost-reporting/hospital/HOSP_fid.pdf
- Retrieved: 2026-12-19 (PDF, 12 pages, sha256 73a68185e36966d9c5981263fb525172d533f7fd840d9d4a08c32a5f598c92a1)
- Used for: the starting list of Maricopa County hospitals (every Maricopa row except satellite emergency
  departments of listed hospitals), and the `ADHS-MEDnnnn` keys in `hospitals.csv`, which are the ADHS facility
  IDs of hospitals that the CMS Hospital General Information dataset above doesn't list for Maricopa.
- Not copied here: the PDF is public on the ADHS site at the URL above.
