"""Parser tests on tiny hand-made fixtures: tall CSV, wide CSV, JSON, zip, crosswalk, end to end."""
import csv
import shutil
import zipfile
from pathlib import Path

import pytest

import crosswalk
import download
import extract

FIX = Path(__file__).parent / "fixtures"
PROCS = [
    {"code_type": "CPT", "code": c, "plain_name": c, "setting": "outpatient", "cms_list_source": "t"}
    for c in ("70450", "72148", "77067", "80048", "45378", "45380", "59510")
] + [{"code_type": "MS-DRG", "code": "470", "plain_name": "joint", "setting": "inpatient", "cms_list_source": "t"}]


def run(name):
    stats = {}
    out = [(p["code"], r) for p, r in extract.parse_file(FIX / name, extract.Matcher(PROCS), stats)]
    return out, stats


# ------------------------------------------------------------------ tall CSV
def test_tall_csv_dollar_row_and_metadata():
    rows, stats = run("tall_v3.csv")
    assert stats["file_last_updated"] == "2026-09-01"
    assert stats["file_version"] == "3.0.0"
    assert stats["file_format"] == "csv_tall"
    aetna = [r for c, r in rows if c == "70450" and r["payer_name"] == "Aetna" and r["billing_class"] == "facility"]
    assert len(aetna) == 1
    r = aetna[0]
    assert r["negotiated_dollar"] == "410.25"
    assert r["gross_charge"] == "1200.00" and r["discounted_cash"] == "600.00"
    assert r["min_negotiated"] == "300.10" and r["max_negotiated"] == "900.00"
    assert r["source_locator"] == "line:4"


def test_tall_csv_percentage_only_row():
    rows, _ = run("tall_v3.csv")
    r = [r for c, r in rows if r["payer_name"] == "Cigna"][0]
    assert r["negotiated_dollar"] == ""
    assert r["negotiated_percentage"] == "85.5"
    assert r["median_amount"] == "512.40" and r["p10"] == "400.00" and r["p90"] == "700.00"
    assert r["count"] == "14"
    assert r["methodology"] == "percent of total billed charges"


def test_tall_csv_multi_code_row_matches_both_and_locator_handles_embedded_newline():
    rows, _ = run("tall_v3.csv")
    colo = [(c, r) for c, r in rows if r["payer_name"] == "UnitedHealthcare"]
    assert sorted(c for c, _ in colo) == ["45378", "45380"]
    assert all(r["source_locator"] == "line:6" for _, r in colo)   # record starts on line 6
    assert colo[0][1]["description_in_file"] == "COLONOSCOPY\nWITH BIOPSY"
    # the next record starts on line 8 because the description spans two lines
    prof = [r for c, r in rows if r["billing_class"] == "professional"][0]
    assert prof["source_locator"] == "line:8"
    assert prof["modifiers"] == "26"


def test_tall_csv_drg_leading_zero_algorithm_and_na():
    rows, _ = run("tall_v3.csv")
    r = [r for c, r in rows if c == "470"][0]
    assert r["negotiated_algorithm"] == "DRG base rate x weight"
    assert r["discounted_cash"] == ""          # "N/A" placeholder is written as empty
    assert r["gross_charge"] == "55000"


def test_tall_csv_ignores_unrelated_codes():
    rows, stats = run("tall_v3.csv")
    assert {c for c, _ in rows} == {"70450", "45378", "45380", "470"}
    assert stats["file_records_total"] == 6


# ------------------------------------------------------------------ wide CSV
def test_wide_csv_one_row_per_payer_plan_with_values():
    rows, stats = run("wide_v3.csv")
    assert stats["file_format"] == "csv_wide"
    mri = [r for c, r in rows if c == "72148"]
    assert len(mri) == 2
    aetna = [r for r in mri if r["payer_name"] == "Aetna"][0]
    assert aetna["plan_name"] == "Choice POS II"
    assert aetna["negotiated_dollar"] == "812.34"
    assert aetna["gross_charge"] == "2400.00"
    assert aetna["source_locator"] == "line:4;payer_plan:Aetna|Choice POS II"
    hum = [r for r in mri if r["payer_name"] == "Humana"][0]       # percentage-only
    assert hum["negotiated_dollar"] == "" and hum["negotiated_percentage"] == "62.5"
    assert hum["median_amount"] == "1490.00" and hum["count"] == "22"


def test_wide_csv_row_with_no_payer_values_keeps_gross_and_cash():
    rows, _ = run("wide_v3.csv")
    mammo = [r for c, r in rows if c == "77067"]
    assert len(mammo) == 1
    assert mammo[0].get("payer_name", "") == ""
    assert mammo[0]["gross_charge"] == "450" and mammo[0]["discounted_cash"] == "200"
    assert mammo[0]["source_locator"] == "line:5"


# ------------------------------------------------------------------ JSON
def test_json_dollar_and_percentage_only_rows():
    rows, stats = run("v3.json")
    assert stats["file_format"] == "json"
    assert stats["file_last_updated"] == "2026-07-01"
    assert stats["file_location_names"] == "Json Hospital East; Json Hospital West"
    bmp = [r for c, r in rows if c == "80048"]
    assert len(bmp) == 2
    a, m = bmp
    assert a["negotiated_dollar"] == "12.34"
    assert a["gross_charge"] == "210.0" and a["discounted_cash"] == "105.50"   # literal decimal text kept
    assert a["max_negotiated"] == "168"
    assert a["source_locator"] == "standard_charge_information[0].standard_charges[0].payers_information[0]"
    assert m["negotiated_dollar"] == "" and m["negotiated_percentage"] == "80"
    assert m["median_amount"] == "168.00" and m["count"] == "11"
    assert m["source_locator"].endswith("payers_information[1]")


def test_json_no_payers_row_modifiers_and_duplicate_code_types():
    rows, stats = run("v3.json")
    cs = [r for c, r in rows if c == "59510"]
    assert len(cs) == 1                          # CPT and HCPCS copies of one code give one row
    assert cs[0]["modifiers"] == "22|52"
    assert cs[0]["gross_charge"] == "14000"
    assert cs[0]["source_locator"] == "standard_charge_information[2].standard_charges[0]"
    assert stats["file_records_total"] == 3 and stats["file_payer_entries_total"] == 3


# ------------------------------------------------------------------ zip
def test_zip_extracts_single_member_safely(tmp_path):
    z = tmp_path / "X.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(FIX / "tall_v3.csv", arcname="../../evil/dir/inner_standardcharges.csv")
    out = download.extract_zip(z, tmp_path)
    assert out.parent == tmp_path
    assert out.name == "X__inner_standardcharges.csv"
    assert out.read_bytes() == (FIX / "tall_v3.csv").read_bytes()


def test_zip_with_two_price_files_is_refused(tmp_path):
    z = tmp_path / "Y.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(FIX / "tall_v3.csv", arcname="a.csv")
        zf.write(FIX / "wide_v3.csv", arcname="b.csv")
    with pytest.raises(RuntimeError):
        download.extract_zip(z, tmp_path)


# ------------------------------------------------------------------ crosswalk
def test_crosswalk_proposes_and_never_overwrites(tmp_path):
    p = tmp_path / "xw.csv"
    xw = crosswalk.update(p, {("Aetna", "Medicare Advantage"), ("Some Unknown Co", "Plan Z")})
    assert xw[("Aetna", "Medicare Advantage")]["payer_family"] == "Aetna"
    assert xw[("Aetna", "Medicare Advantage")]["plan_kind"] == "medicare_advantage"
    assert xw[("Some Unknown Co", "Plan Z")]["payer_family"] == "unmapped"
    # a hand edit survives a re-run
    rows = list(csv.DictReader(open(p)))
    for r in rows:
        if r["payer_name"] == "Some Unknown Co":
            r.update(payer_family="Other", plan_kind="other", mapped_by="manual")
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=crosswalk.COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    xw = crosswalk.update(p, {("Some Unknown Co", "Plan Z"), ("Cigna", "Open Access Plus")})
    assert xw[("Some Unknown Co", "Plan Z")]["mapped_by"] == "manual"
    assert xw[("Cigna", "Open Access Plus")]["plan_kind"] == "commercial"


# ------------------------------------------------------------------ end to end
def test_end_to_end_is_deterministic(tmp_path):
    (tmp_path / "raw" / "files").mkdir(parents=True)
    for n in ("tall_v3.csv", "wide_v3.csv", "v3.json"):
        shutil.copy(FIX / n, tmp_path / "raw" / "files" / n)
    with open(tmp_path / "procedures.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(PROCS[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(PROCS)
    hosp = "ccn,name,system,city,hospital_type,mrf_url,mrf_format,status,note\n" \
           "T1,Tall,S,Phoenix,general_acute,u1,csv_tall,ok,\n" \
           "T2,Wide,S,Mesa,general_acute,u2,csv_wide,ok,\n" \
           "T3,Json,S,Tempe,general_acute,u3,json,ok,\n" \
           "T4,Missing,S,Tempe,general_acute,u4,json,ok,\n" \
           "T5,Blocked,S,Tempe,general_acute,,,blocked,no url\n"
    (tmp_path / "hospitals.csv").write_text(hosp)
    man = "ccn,url,local_path,bytes,sha256,downloaded_at,http_last_modified,archive_path,archive_sha256\n" \
          "T1,u1,raw/files/tall_v3.csv,0,x,,,,\nT2,u2,raw/files/wide_v3.csv,0,x,,,,\nT3,u3,raw/files/v3.json,0,x,,,,\n"
    (tmp_path / "raw" / "manifest.csv").write_text(man)
    extract.main(["--root", str(tmp_path)])
    first = (tmp_path / "out" / "prices.csv").read_bytes()
    shutil.rmtree(tmp_path / "out")
    extract.main(["--root", str(tmp_path)])
    assert (tmp_path / "out" / "prices.csv").read_bytes() == first
    q = {r["ccn"]: r for r in csv.DictReader(open(tmp_path / "out" / "quality.csv"))}
    assert set(q) == {"T1", "T2", "T3", "T4"}          # every ok hospital is accounted for
    assert "no downloaded file" in q["T4"]["note"]
    assert q["T1"]["procedures_found"] == "4"
    prices = list(csv.DictReader(open(tmp_path / "out" / "prices.csv")))
    assert all(r["payer_family"] for r in prices if r["payer_name"])
