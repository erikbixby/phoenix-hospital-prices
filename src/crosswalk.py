"""payers_crosswalk.csv: map each (payer_name, plan_name) seen in the files to a payer family.

The crosswalk FILE is the source of truth, so a person can review and fix it.
`update()` only ADDS pairs it has not seen before, with a first-guess mapping from
the keyword rules below (mapped_by = "rule:<id>"). Rows already in the file are never
changed, so hand edits survive every re-run; they are marked mapped_by = "manual(<reason>)"
(one pair) or "manual:<label>" (a one-off bulk classification by a person). Pairs that no
rule recognises are written as payer_family = plan_kind = "unmapped".

Columns: payer_name, plan_name, payer_family, plan_kind, mapped_by
plan_kind: commercial | medicare_advantage | medicaid | other | unmapped
"""
from __future__ import annotations

import csv
import os
import re
from pathlib import Path

COLS = ["payer_name", "plan_name", "payer_family", "plan_kind", "mapped_by"]

# (rule id, regex, family). Tried on payer_name first, then on plan_name. First match wins.
# Families are carriers ("same insurer"); what kind of product it is goes in plan_kind.
FAMILY_RULES = [
    ("banner_aetna", r"banner\s*[|/&-]?\s*aetna", "Banner|Aetna"),
    ("coventry", r"\bcoventry\b", "Aetna"),                       # Coventry is an Aetna brand
    ("aetna", r"\baetna\b", "Aetna"),
    ("bcbs", r"blue\s*cross|blue\s*shield|\bbcbs|\banthem\b", "BCBS Arizona"),
    ("cigna", r"\bcigna\b", "Cigna"),
    ("apipa", r"\bapipa\b|arizona\s*physicians\s*ipa", "UnitedHealthcare"),   # UHC Community Plan's AZ Medicaid entity
    ("uhc", r"united\s*health|^\s*united\b|\buhc\b|\boptum\b|\bumr\b", "UnitedHealthcare"),
    ("humana", r"\bhumana\b", "Humana"),
    ("tricare", r"tri\s*care|\btriwest\b", "TRICARE / VA community care"),
    ("mercy_care", r"mercy\s*care", "Mercy Care"),
    ("health_choice", r"health\s*choice", "Health Choice"),
    ("care1st", r"care\s*(1\s*st|first)", "Care1st"),
    ("molina", r"\bmolina\b", "Molina"),
    ("banner_plans", r"^\s*(ahc\s+)?(banner|university)\b|\bb-?ufc\b|family\s*care\s*banner", "Banner Health Plans"),
    ("az_complete", r"arizona\s*complete|az\s*complete|\bazch\b|ambetter|allwell|wellcare|centene|health\s*net", "Centene (AZ Complete Health / Ambetter / Wellcare)"),
    ("magellan", r"\bmagellan\b", "Magellan"),
    ("kaiser", r"\bkaiser\b", "Kaiser"),
    ("wellpoint", r"\bwellpoint\b|amerigroup|elevance", "Elevance (Wellpoint)"),
    ("ahcccs", r"^\s*ahc(c?cs)?\b|medicaid|\brbha\b", "AHCCCS/Medicaid plan"),
    ("medicare_ffs", r"^\s*medicare\s*$|^\s*medicare\s*(part\s*[ab]|fee\s*for\s*service|ffs|-?\s*[io]/p|-?\s*recurring|shadow\s*claim)", "Medicare (traditional)"),
    ("medigap", r"\bsupplement|\bsupplmt\b|\bmedigap\b", "Medicare supplement"),
    ("oscar", r"\boscar\b", "Oscar"),
    ("imperial", r"\bimperial\b", "Imperial Health Plan"),
    ("alignment", r"\balignment\b", "Alignment Health"),
    ("scan", r"^\s*scan\b", "SCAN"),
    ("devoted", r"\bdevoted\b", "Devoted Health"),
    ("meritain", r"\bmeritain\b", "Rental network / TPA"),
    ("rental", r"multiplan|\bphcs\b|first\s*health|\bnhsi\b|healthsmart|employer\s*health\s*network|\bzelis\b|\bcofinity\b|provider\s*network\s*of\s*america|\bhealthcomp\b|arizona\s*medical\s*network", "Rental network / TPA"),
    ("employer_direct", r"^\s*(intel|quiktrip(\s*corporation)?|creighton)\s*$", "Direct employer contract"),
    ("selfpay", r"^\s*self\s*-?\s*pay\s*$", "Self-pay"),
    ("workcomp", r"workers?\s*comp|work\s*comp|\bauto\b|\bliability\b", "Workers' comp / auto"),
]

MA_RE = re.compile(r"medicare|advantage|\badv\b|\bmapd?\b|\bd-?snp\b|\bsnp\b|\bsenior\b|\bdual\b|allwell|wellcare", re.I)
MEDICAID_RE = re.compile(r"ahcccs|\bahccs\b|^\s*ahc\s|medicaid|community\s*plan|\bdes\b|\bddd\b|\bcrs\b|\brbha\b|\bcmdp\b|family\s*care|kidscare", re.I)
OTHER_RE = re.compile(r"supplmt|supplement|medigap|tri\s*care|triwest|workers?\s*comp|\bauto\b|liability|\bveteran|federal\s*prison|^\s*self\s*-?\s*pay", re.I)
COMMERCIAL_RE = re.compile(r"commercial|exchange|marketplace|\bppo\b|\bhmo\b|\bepo\b|\bpos\b|\baca\b|\bifp\b|employer|open\s*access|choice\s*plus", re.I)

# plan_kind to assume when neither name says what kind of product it is
FAMILY_DEFAULT_KIND = {
    "Aetna": "commercial", "Cigna": "commercial", "UnitedHealthcare": "commercial",
    "BCBS Arizona": "commercial", "Oscar": "commercial", "Rental network / TPA": "commercial",
    "Direct employer contract": "commercial", "Banner|Aetna": "commercial",
    "AHCCCS/Medicaid plan": "medicaid", "Medicare (traditional)": "other",
    "TRICARE / VA community care": "other", "Workers' comp / auto": "other", "Self-pay": "other",
    "Devoted Health": "medicare_advantage", "Alignment Health": "medicare_advantage",
    "SCAN": "medicare_advantage", "Medicare supplement": "other",
}


def propose(payer_raw: str, plan_raw: str) -> dict:
    # some files (Wickenburg) write names as AETNA_ADV_PLAN_60054_-IP: underscores defeat \b, so match on spaces
    payer, plan = payer_raw.replace("_", " "), plan_raw.replace("_", " ")
    if "_" in payer_raw and re.fullmatch(r"[A-Z0-9]{1,4}(_\d)?", plan_raw.strip()):
        plan = ""      # an internal plan code (Wickenburg: CRS, DES, X5_1), not words: CRS/DES would read as Medicaid
    text = f"{payer} {plan}"
    family, rule = "unmapped", ""
    for rid, rx, fam in FAMILY_RULES:
        if re.search(rx, payer, re.I):
            family, rule = fam, rid
            break
    if family == "unmapped":
        for rid, rx, fam in FAMILY_RULES:
            if re.search(rx, plan, re.I):
                family, rule = fam, rid + "(plan)"
                break
    if family == "Medicare (traditional)":
        kind = "other"
    elif OTHER_RE.search(text):
        kind = "other"
    elif MA_RE.search(text):
        kind = "medicare_advantage"
    elif MEDICAID_RE.search(text):
        kind = "medicaid"
    elif COMMERCIAL_RE.search(text):
        kind = "commercial"
    else:
        kind = FAMILY_DEFAULT_KIND.get(family, "unmapped")
    if family == "unmapped" and kind != "unmapped":
        family, rule = "other", "other_by_plan"     # carrier unknown, product kind clear
    return {"payer_name": payer_raw, "plan_name": plan_raw, "payer_family": family,
            "plan_kind": kind, "mapped_by": f"rule:{rule}" if rule else "unmapped"}


def load(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["payer_name"], r["plan_name"]): r for r in csv.DictReader(f)}


def update(path: Path, pairs: set) -> dict:
    rows = load(path)
    added = 0
    for payer, plan in pairs:
        if (payer, plan) not in rows:
            rows[(payer, plan)] = propose(payer, plan)
            added += 1
    if added or not path.exists():
        tmp = path.with_suffix(".csv.tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
            w.writeheader()
            for k in sorted(rows, key=lambda k: (k[0].lower(), k[1].lower(), k)):
                w.writerow({c: rows[k].get(c, "") for c in COLS})
        os.replace(tmp, path)
    return rows
