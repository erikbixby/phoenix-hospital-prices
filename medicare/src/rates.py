"""Table 1: what Medicare pays in Phoenix for each code, by setting (office, surgery center, hospital outpatient).

Reads the CMS files under raw/ (see cms.py) and writes out/medicare_by_setting.csv with every component kept.
Run:  python3 -I src/rates.py
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cms  # noqa: E402

OUT = os.path.join(cms.ROOT, "out", "medicare_by_setting.csv")
# Facts the page quotes that no table column carries (the conversion factor, the CMS files' own dates), so the page
# builds from out/ alone, without raw/.
OUT_FACTS = os.path.join(cms.ROOT, "out", "cms_facts.csv")

COLS = [
    "code", "plain_name", "group",
    # office: PFS non-facility global, Arizona, with the OPPS imaging cap where CMS lists one
    "pfs_nonfac_global", "opps_cap_listed", "opps_cap_nonfac", "opps_cap_rvu_amount", "opps_cap_bit",
    "office_total", "office_blank_reason",
    # the doctor's fee at facility rate (no modifier for scopes and surgery; modifier 26 for imaging)
    "prof_modifier", "pfs_fac_prof",
    # surgery center
    "asc_payment_indicator", "asc_rate_national", "asc_wage_index", "asc_amount", "asc_total",
    # hospital outpatient
    "opps_si", "opps_apc", "opps_rate_national", "opps_wage_index", "opps_amount",
    "opps_copay_source", "opps_copay_national", "opps_copay_adjusted", "inpatient_deductible", "opps_copay_capped",
    "opps_copay_cap_bit", "hospital_basis", "hospital_total",
    # labs
    "clfs_rate",
    # patient's 20% (the RULES.md formula) per setting, and where Medicare actually waives coinsurance
    "patient_office", "patient_asc", "patient_hospital", "coinsurance_waived",
    # comparison
    "cheapest_alternative", "cheapest_alternative_total", "ratio_hospital_to_cheapest",
]


def f4(x):
    return "" if x is None else f"{x:.4f}"


def build():
    pfs = cms.load_pfs()
    gpci, loc_name = cms.load_gpci()
    assert loc_name.upper().startswith("ARIZONA"), loc_name
    cap = cms.load_oppscap()
    addb = cms.load_addb()
    asc = cms.load_asc_aa()
    clfs = cms.load_clfs()
    t3 = cms.load_table3()
    asc_wi_tab = cms.load_asc_wi()
    deductible = cms.load_deductible()
    names = cms.load_procedures()

    cf = pfs[("45378", "")]["cf"]
    assert all(abs(r["cf"] - cms.CF_EXPECTED) < 1e-9 for r in pfs.values() if r["cf"]), "CF varies"
    assert abs(cf - cms.CF_EXPECTED) < 1e-9, cf
    wi_opps = t3[cms.PHX_CBSA]["wi"]
    wi_asc = asc_wi_tab[cms.PHX_CBSA]

    def amt(code, mod, setting):
        r = pfs[(code, mod)]
        assert r["status"] == "A", (code, mod, r["status"])
        pe = r["pe_nf"] if setting == "nonfac" else r["pe_f"]
        return cms.pfs_amount(r["work"], pe, r["mp"], gpci, cf)

    def cap_rvu_amount(code, mod):
        """RVU26D.pdf: the OPPS payment amount from the 'PE/MP used for OPPS' columns (0 = concept n/a)."""
        r = pfs[(code, mod)]
        if not r["opps_pe_nf"]:
            return None
        return cms.pfs_amount(r["work"], r["opps_pe_nf"], r["opps_mp"], gpci, cf)

    rows = []
    for code in cms.CODES:
        g = cms.GROUP_OF[code]
        o = {c: None for c in COLS}
        o.update(code=code, plain_name=names[code], group=g, coinsurance_waived="")
        b = addb[code]
        o.update(opps_si=b["si"], opps_apc=b["apc"])

        if g == "labs":
            assert b["si"] in ("Q4", "A"), (code, b["si"])
            rate = clfs[code]
            o.update(clfs_rate=rate, office_total=rate, hospital_total=rate, hospital_basis="CLFS (same in every setting)",
                     office_blank_reason="", coinsurance_waived="clinical lab test: Medicare charges no coinsurance")
            o.update(patient_office=0.2 * rate, patient_hospital=0.2 * rate,
                     cheapest_alternative="office", cheapest_alternative_total=rate, ratio_hospital_to_cheapest=1.0)
            rows.append(o)
            continue

        # ---- office: PFS non-facility global
        base = pfs[(code, "")]
        nf = amt(code, "", "nonfac")
        o["pfs_nonfac_global"] = nf
        if base["nf_na"] == "NA":
            # RULES.md: blank when the PFS says not payable in an office. For 090-day surgeries nonfac PE == fac PE.
            if base["glob"] == "090":
                assert base["pe_nf"] == base["pe_f"], (code, base["pe_nf"], base["pe_f"])
            o["office_total"] = None
            o["office_blank_reason"] = "PFS non-facility NA indicator (not paid in an office)"
        else:
            office = nf
            if g == "imaging":
                listed = [(code, m) for m in ("", "TC") if (code, m) in cap]
                rv = cap_rvu_amount(code, "")
                o["opps_cap_rvu_amount"] = rv
                # the OPPSCAP file lists exactly the codes where the cap bites; the RVU columns must agree
                bites_by_rvu = rv is not None and rv < nf - 0.005
                assert bool(listed) == bites_by_rvu, (code, listed, rv, nf)
                o["opps_cap_listed"] = "Y" if listed else "N"
                if (code, "") in cap:
                    o["opps_cap_nonfac"] = cap[(code, "")][1]
                office = cms.imaging_office(nf, o["opps_cap_nonfac"])
                o["opps_cap_bit"] = "Y" if office < nf else "N"
            o["office_total"] = office
            o["office_blank_reason"] = ""
            o["patient_office"] = 0.2 * office

        # ---- doctor's facility-rate fee
        prof_mod = "26" if g == "imaging" else ""
        o["prof_modifier"] = prof_mod or "(none)"
        o["pfs_fac_prof"] = amt(code, prof_mod, "fac")

        # ---- surgery center
        if g in ("scopes", "surgery"):
            a = asc[code]
            assert a["pi"] in ("A2", "G2"), (code, a["pi"])
            o.update(asc_payment_indicator=a["pi"], asc_rate_national=a["rate"], asc_wage_index=wi_asc)
            o["asc_amount"] = cms.asc_adjust(a["rate"], wi_asc)
            o["asc_total"] = o["asc_amount"] + o["pfs_fac_prof"]
            o["patient_asc"] = 0.2 * o["asc_amount"] + 0.2 * o["pfs_fac_prof"]

        # ---- hospital outpatient
        if b["si"] in cms.OPPS_PAID_SI:
            o.update(opps_rate_national=b["rate"], opps_wage_index=wi_opps)
            o["opps_amount"] = cms.opps_adjust(b["rate"], wi_opps)
            if b["nat_copay"] is not None:
                o["opps_copay_source"], copay = "national unadjusted copayment", b["nat_copay"]
            else:
                # Addendum B prints "." in the national column for these codes; the minimum (20%) column applies.
                o["opps_copay_source"], copay = "minimum unadjusted copayment (national column is '.')", b["min_copay"]
            o["opps_copay_national"] = copay
            o["opps_copay_adjusted"] = cms.opps_adjust(copay, wi_opps)
            o["inpatient_deductible"] = deductible
            o["opps_copay_capped"] = cms.capped_copay(o["opps_copay_adjusted"], deductible)
            o["opps_copay_cap_bit"] = "Y" if o["opps_copay_capped"] < o["opps_copay_adjusted"] else "N"
            o["hospital_total"] = o["opps_amount"] + o["pfs_fac_prof"]
            o["hospital_basis"] = f"OPPS (SI {b['si']}) + PFS facility" + (" mod 26" if prof_mod else "")
            o["patient_hospital"] = o["opps_copay_capped"] + 0.2 * o["pfs_fac_prof"]
        elif b["si"] == "A" and g == "imaging":
            # paid under the PFS in a hospital too: hospital gets the PFS TC, the radiologist the 26
            tc = amt(code, "TC", "nonfac")
            o["hospital_total"] = tc + o["pfs_fac_prof"]
            o["hospital_basis"] = "PFS (OPPS status A): TC + mod 26, same as the office"
            o["patient_hospital"] = 0.2 * o["hospital_total"]
        else:
            raise SystemExit(f"unexpected OPPS status {b['si']} for {code}")

        if code == "77067":
            o["coinsurance_waived"] = "screening mammogram: Medicare charges no coinsurance"

        alts = [(s, o[k]) for s, k in (("office", "office_total"), ("surgery center", "asc_total")) if o[k] is not None]
        s, v = min(alts, key=lambda t: t[1])
        o.update(cheapest_alternative=s, cheapest_alternative_total=v, ratio_hospital_to_cheapest=o["hospital_total"] / v)
        rows.append(o)

    meta = {"cf": cf, "gpci": gpci, "wi_opps_cbsa": wi_opps, "wi_asc_cbsa": wi_asc, "deductible": deductible,
            "table3_prefloor": t3[cms.PHX_CBSA]["prefloor_wi"]}
    return rows, meta


def write(rows, path=OUT):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLS)
        for o in rows:
            w.writerow([f4(o[c]) if isinstance(o[c], float) else ("" if o[c] is None else o[c]) for c in COLS])


def write_facts(meta, path=OUT_FACTS):
    facts = [("conversion factor", f"{meta['cf']:.4f}")]
    facts += [(k, d.isoformat()) for k, d in cms.file_dates().items()]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["fact", "value"])
        w.writerows(facts)


def main():
    rows, meta = build()
    write(rows)
    write_facts(meta)
    print(f"CF {meta['cf']}  AZ GPCI (work, PE, MP) {meta['gpci']}")
    print(f"WI: OPPS CBSA 38060 (Table 3) {meta['wi_opps_cbsa']}  ASC CBSA 38060 (CY2026 ASC wage index file) "
          f"{meta['wi_asc_cbsa']}  [Table 3 pre-floor {meta['table3_prefloor']}]  deductible {meta['deductible']}")
    print(f"{'code':6} {'office':>9} {'ASC':>9} {'hospital':>9} {'ratio':>6}  pt:office    ASC  hospital  cap")
    for o in rows:
        d = lambda k: f"{o[k]:9.2f}" if o[k] is not None else "        -"
        e = lambda k: f"{o[k]:7.2f}" if o[k] is not None else "      -"
        print(f"{o['code']:6} {d('office_total')} {d('asc_total')} {d('hospital_total')} "
              f"{o['ratio_hospital_to_cheapest']:6.2f}  {e('patient_office')} {e('patient_asc')} {e('patient_hospital')}"
              f"  {o['opps_cap_bit'] or ''}")
    print(f"wrote {OUT} and {OUT_FACTS}")


if __name__ == "__main__":
    main()
