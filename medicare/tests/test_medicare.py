"""Formula unit tests on hand-worked examples, join completeness, and determinism.

Run from the story folder:  python3 -I -m pytest -q tests
Tests marked needs_raw read the CMS files in raw/ (src/fetch.py downloads them) and are skipped without them; the
rest check the formulas and the committed out/ and inputs/ files on their own.
"""
import csv
import filecmp
import hashlib
import os
import re
import statistics
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import cms  # noqa: E402
import multiples  # noqa: E402
import rates  # noqa: E402

AZ = (1.000, 0.969, 0.856)
CF = 33.4009

needs_raw = pytest.mark.skipif(not os.path.isdir(cms.RAW),
                               reason="needs the CMS files in raw/ (run python3 -I src/fetch.py first)")


# ---------------------------------------------------------------- formulas, worked by hand
def test_pfs_diagnostic_colonoscopy_office_arizona():
    # 45378 RVUs: work 3.18, non-facility PE 7.73, MP 0.41
    # 3.18*1.000 + 7.73*0.969 + 0.41*0.856 = 3.18 + 7.49037 + 0.35096 = 11.02133;  x 33.4009 = 368.1223
    assert cms.pfs_amount(3.18, 7.73, 0.41, AZ, CF) == pytest.approx(368.1223, abs=1e-4)


def test_pfs_mammogram_tc():
    # 77067-TC: work 0, PE 2.72, MP 0.01 -> (2.63568 + 0.00856) x 33.4009 = 88.3200
    assert cms.pfs_amount(0.0, 2.72, 0.01, AZ, CF) == pytest.approx(88.3200, abs=1e-4)


def test_opps_wage_adjustment():
    # 45378 APC 5311 national 950.10 at WI 1.0741: 0.6*1.0741 + 0.4 = 1.04446;  950.10 x 1.04446 = 992.3414
    assert cms.opps_adjust(950.10, 1.0741) == pytest.approx(992.3414, abs=1e-4)
    assert cms.opps_adjust(100.0, 1.0) == pytest.approx(100.0)


def test_asc_wage_adjustment_matches_noridian():
    # 45378 ASC national 510.49 at the CY2026 ASC WI 1.0117: 0.5*1.0117 + 0.5 = 1.00585 -> 513.4764.
    # Noridian's Oct 2026 ASC fee schedule for CBSA 38060 prints 513.48.
    assert cms.asc_adjust(510.49, 1.0117) == pytest.approx(513.4764, abs=1e-4)


@needs_raw
def test_imaging_cap_case():
    # 70473 global, Arizona: PFS non-facility 234.37; OPPSCAP lists 220.46 for 03102/00 -> office pays 220.46
    pfs = cms.load_pfs()
    cap = cms.load_oppscap()
    r = pfs[("70473", "")]
    nf = cms.pfs_amount(r["work"], r["pe_nf"], r["mp"], AZ, CF)
    assert nf == pytest.approx(234.37, abs=0.005)
    assert cap[("70473", "")][1] == 220.46
    assert cms.imaging_office(nf, cap[("70473", "")][1]) == 220.46
    # and where the file lists nothing, the PFS amount stands (70450: no cap)
    assert ("70450", "") not in cap
    assert cms.imaging_office(103.88, None) == 103.88


def test_copay_cap_case():
    # a national copay of 1,800 at WI 1.0741 adjusts to 1,880.03, over the 2026 deductible of 1,736 -> 1,736
    adj = cms.opps_adjust(1800.0, 1.0741)
    assert adj == pytest.approx(1880.028, abs=1e-3)
    assert cms.capped_copay(adj, 1736.0) == 1736.0
    assert cms.capped_copay(198.47, 1736.0) == 198.47


@needs_raw
def test_inputs_are_what_the_rules_say():
    pfs = cms.load_pfs()
    assert pfs[("45378", "")]["cf"] == CF
    assert cms.load_gpci()[0] == AZ
    assert cms.load_deductible() == 1736.0
    assert cms.load_table3()["38060"]["wi"] == 1.0741
    assert cms.load_asc_wi()["38060"] == 1.0117


# ---------------------------------------------------------------- Table 1 sanity against the file
@needs_raw
def test_table1_rows():
    rows, meta = rates.build()
    by = {o["code"]: o for o in rows}
    assert set(by) == set(cms.CODES)
    assert by["45378"]["office_total"] == pytest.approx(368.1223, abs=1e-4)
    # hospital = OPPS (992.3414) + PFS facility fee (3.18 + 1.34*0.969 + 0.41*0.856 = 4.82942; x CF = 161.3070)
    assert by["45378"]["pfs_fac_prof"] == pytest.approx(161.3070, abs=1e-4)
    assert by["45378"]["hospital_total"] == pytest.approx(992.3414 + 161.3070, abs=2e-4)
    for c in ("47562", "49505", "29881", "66984"):
        assert by[c]["office_total"] is None
    for c in cms.GROUPS["imaging"]:
        assert by[c]["opps_cap_bit"] == "N"
    assert by["77067"]["hospital_total"] == pytest.approx(by["77067"]["office_total"], abs=1e-9)


# ---------------------------------------------------------------- join completeness
@needs_raw
def test_every_published_hospital_and_pair_is_joined():
    rows = multiples.build()
    summary = list(csv.DictReader(open(cms.P["summary"], newline="", encoding="utf-8")))
    want = {(r["hospital"], r["code"]) for r in summary
            if r["code_type"] == "CPT" and r["code"] in cms.GROUP_OF and r["commercial_median"]}
    got = {(o["hospital"], o["code"]) for o in rows}
    assert got == want
    hospitals = {r["name"] for r in csv.DictReader(open(cms.P["hospitals"], newline="", encoding="utf-8"))}
    assert {r["hospital"] for r in summary} <= hospitals
    ped = [o for o in rows if o["ccn"] == "033302"]
    assert ped and all(o["excluded"] == "pediatric" for o in ped)
    cah = [o for o in rows if o["hospital_type"] == "critical_access"]
    assert cah and all(o["excluded"] == "critical_access" for o in cah)
    assert all(not o["excluded"] for o in rows if o["ccn"] != "033302" and o["hospital_type"] != "critical_access")


@needs_raw
def test_multiple_definition():
    rows = multiples.build()
    for o in rows:
        assert o["multiple"] == pytest.approx(o["commercial_median"] / o["medicare_amount"])
    lab = next(o for o in rows if o["code"] == "80053")
    assert lab["medicare_amount"] == 10.56


# ---------------------------------------------------------------- determinism
@needs_raw
def test_byte_identical_outputs(tmp_path):
    r1, meta1 = rates.build()
    r2, meta2 = rates.build()
    rates.write(r1, tmp_path / "a.csv")
    rates.write(r2, tmp_path / "b.csv")
    assert filecmp.cmp(tmp_path / "a.csv", tmp_path / "b.csv", shallow=False)
    rates.write_facts(meta1, tmp_path / "f1.csv")
    rates.write_facts(meta2, tmp_path / "f2.csv")
    assert filecmp.cmp(tmp_path / "f1.csv", tmp_path / "f2.csv", shallow=False)
    m1 = multiples.build()
    m2 = multiples.build()
    multiples.write(m1, multiples.summarize(m1), tmp_path / "c.csv", tmp_path / "cs.csv")
    multiples.write(m2, multiples.summarize(m2), tmp_path / "d.csv", tmp_path / "ds.csv")
    assert filecmp.cmp(tmp_path / "c.csv", tmp_path / "d.csv", shallow=False)
    assert filecmp.cmp(tmp_path / "cs.csv", tmp_path / "ds.csv", shallow=False)
    # and identical to what's on disk in out/, if the build has been run
    if os.path.exists(rates.OUT):
        assert filecmp.cmp(tmp_path / "a.csv", rates.OUT, shallow=False)
    if os.path.exists(rates.OUT_FACTS):
        assert filecmp.cmp(tmp_path / "f1.csv", rates.OUT_FACTS, shallow=False)
    if os.path.exists(multiples.OUT):
        assert filecmp.cmp(tmp_path / "c.csv", multiples.OUT, shallow=False)


# ---------------------------------------------------------------- the committed files, without raw/
def test_inputs_match_source_md():
    # inputs/ holds the hospital story's files frozen on 2026-12-25; SOURCE.md records each one's sha256
    text = open(os.path.join(cms.INPUTS, "SOURCE.md"), encoding="utf-8").read()
    for name in ("hospital-prices-summary.csv", "hospitals.csv", "procedures.csv"):
        want = re.search(r"`" + re.escape(name) + r"`.*?`([0-9a-f]{64})`", text).group(1)
        got = hashlib.sha256(open(os.path.join(cms.INPUTS, name), "rb").read()).hexdigest()
        assert got == want, name


def test_out_pairs_agree_with_inputs_and_summary():
    out = os.path.join(cms.ROOT, "out")
    pairs = list(csv.DictReader(open(os.path.join(out, "commercial_vs_medicare.csv"), newline="", encoding="utf-8")))
    summary = {(r["hospital"], r["code"]): float(r["commercial_median"])
               for r in csv.DictReader(open(cms.P["summary"], newline="", encoding="utf-8"))
               if r["code_type"] == "CPT" and r["code"] in cms.GROUP_OF and r["commercial_median"]}
    assert {(r["hospital"], r["code"]) for r in pairs} == set(summary)
    for r in pairs:
        assert float(r["commercial_median"]) == pytest.approx(summary[(r["hospital"], r["code"])], abs=5e-5)
        m = float(r["commercial_median"]) / float(r["medicare_amount"])
        assert float(r["multiple"]) == pytest.approx(m, rel=1e-3)
        assert r["below_medicare"] == ("Y" if float(r["multiple"]) < 1.0 else "N")
    inc = [float(r["multiple"]) for r in pairs if not r["excluded"]]
    summ = {(r["level"], r["key"]): r
            for r in csv.DictReader(open(os.path.join(out, "multiples_summary.csv"), newline="", encoding="utf-8"))}
    ov = summ[("overall", "all")]
    assert int(ov["n_pairs"]) == len(inc)
    assert int(ov["n_below_1"]) == sum(1 for m in inc if m < 1.0)
    assert float(ov["median_multiple"]) == pytest.approx(statistics.median(inc), abs=1e-4)
