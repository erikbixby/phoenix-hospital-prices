"""Crosswalk rules for underscore-style payer names (Wickenburg) and their opaque plan codes."""
import pytest
from crosswalk import propose

CASES = [
    (("Aetna", "PPO"), "Aetna", "commercial"),                      # a real 3-letter plan word still counts
    (("AETNA_ADV_PLAN_60054__-IP", "WA"), "Aetna", "medicare_advantage"),
    (("BCBS_ADV_-IP", "X"), "BCBS Arizona", "medicare_advantage"),
    (("AARP_UHC_SUPPLMT_PLAN_36273_-IP", "CA"), "UnitedHealthcare", "other"),   # Medigap, not a negotiated rate
    (("CIGNA_EMI_HEALTH_PLAN_SX110_-SW", "CRS"), "Cigna", "commercial"),        # CRS is a code, not AZ's CRS program
    (("MERITAIN_HEALTH_PLAN_41124_-SW", "DES"), "Rental network / TPA", "commercial"),
    (("MEDICARE_SHADOW_CLAIM_WPS_-IP", "M"), "Medicare (traditional)", "other"),
    (("MEDICARE-I/P", "M"), "Medicare (traditional)", "other"),
    (("UHC_SUREST_PLAN_25463_-_IP", "US"), "UnitedHealthcare", "commercial"),
]


@pytest.mark.parametrize("names,family,kind", CASES)
def test_propose(names, family, kind):
    r = propose(*names)
    assert (r["payer_family"], r["plan_kind"]) == (family, kind)
    assert (r["payer_name"], r["plan_name"]) == names                # raw names kept as written
