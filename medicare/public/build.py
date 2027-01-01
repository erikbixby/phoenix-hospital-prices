"""Build the Medicare page: out/*.csv -> public/medicare-prices/index.html + data/*.csv downloads.

Every number on the page comes from the build outputs (out/medicare_by_setting.csv, out/commercial_vs_medicare.csv,
out/multiples_summary.csv, out/spotcheck.csv, and out/cms_facts.csv for the conversion factor and the CMS files' own
dates) and the procedure names in inputs/procedures.csv; it never reads raw/. Prints every placeholder -> value.
Run src/rates.py, src/multiples.py and src/spotcheck.py first.

Run:  python3 -I public/build.py [--published YYYY-MM-DD]
Without --published the byline says "Preview" and the JSON-LD has no datePublished.
"""
import csv
import datetime
import html
import json
import os
import re
import shutil
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
import cms  # noqa: E402

OUT = os.path.join(ROOT, "out")
DEST = os.path.join(HERE, "medicare-prices")
URL = "https://erikbixby.com/medicare-prices/"
GROUP_LABEL = {"imaging": "Imaging", "labs": "Lab tests", "scopes": "Scopes", "surgery": "Surgery"}
GROUP_COLOR = {"imaging": "--sys-1", "labs": "--sys-2", "scopes": "--sys-3", "surgery": "--sys-4"}
ABBR = {"Dignity Health (CommonSpirit)": "Dignity Health", "Abrazo (Tenet)": "Abrazo"}


def read(name):
    return list(csv.DictReader(open(os.path.join(OUT, name), newline="", encoding="utf-8")))


def num(s):
    return None if s in ("", None) else float(s)


def x1(v):
    """A multiple for prose: one decimal ("2.1"); two below 1, so 0.97 doesn't read as 1.0."""
    return f"{v:.2f}" if v < 1 else f"{v:.1f}"


def xchart(v):
    return (f"{v:.2f}×" if v < 1 else f"{v:.1f}×") if v < 10 else f"{v:.0f}×"


WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}

# Short names for running prose (the tables use procedures.csv's plain names).
PROSE = {"70450": "a head CT", "72148": "a lower-spine MRI", "74177": "an abdomen-and-pelvis CT",
         "76700": "an abdominal ultrasound", "77067": "a screening mammogram", "43239": "an upper GI endoscopy with biopsy",
         "45378": "a diagnostic colonoscopy", "45380": "a colonoscopy with biopsy", "47562": "gallbladder removal",
         "49505": "a hernia repair", "29881": "knee arthroscopy", "66984": "cataract surgery"}


def usd(v):
    return f"${v:,.0f}"


def esc(s):
    return html.escape(s, quote=True)


def kb(path):
    n = os.path.getsize(path)
    return f"{n / 1024:.0f} KB" if n >= 1024 else f"{n} bytes"


def say_list(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def lower_first(s):
    return s[0].lower() + s[1:] if s and not s[:2].isupper() else s


def cms_dates():
    """Dates the CMS files carry in their own headers or names, as src/rates.py recorded them in out/cms_facts.csv."""
    facts = {r["fact"]: r["value"] for r in read("cms_facts.csv")}
    d_all = {k: datetime.date.fromisoformat(facts[k]) for k in ("PFS RVU26D released", "OPPS Addendum B", "ASC addenda")}
    ds = sorted(d_all.values())
    return ds[0], ds[-1], d_all


def longdate(d):
    return d.strftime("%B ") + str(d.day) + d.strftime(", %Y")



def make_og(hosp, overall_x, n_h, path):
    """1200x630 share card: the headline and one strip of hospital medians (log scale) against Medicare (1x)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    import math
    fonts = "/usr/share/fonts/truetype/liberation/"
    try:
        serif = ImageFont.truetype(fonts + "LiberationSerif-Bold.ttf", 58)
        sans = ImageFont.truetype(fonts + "LiberationSans-Regular.ttf", 28)
        sans_b = ImageFont.truetype(fonts + "LiberationSans-Bold.ttf", 28)
        small = ImageFont.truetype(fonts + "LiberationSans-Regular.ttf", 22)
    except OSError:
        return False
    W, H = 1200, 630
    bg, ink, muted, rule, accent, warm = "#f6f1e7", "#1c211f", "#5d6661", "#d9d1c0", "#1f5c50", "#c2562b"
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    x0 = 72
    d.text((x0, 64), "Erik Bixby", font=sans_b, fill=ink)
    d.text((x0, 112), f"Insurers pay Phoenix hospitals", font=serif, fill=ink)
    d.text((x0, 178), f"{overall_x} times what Medicare pays.", font=serif, fill=ink)
    vals = sorted(float(h["median_multiple"]) for h in hosp)
    lo, hi = min(vals + [1.0]), max(vals)
    a, b = math.log(lo / 1.25), math.log(hi * 1.15)
    L, R, Y, rad = x0 + 12, W - x0 - 12, 470, 9
    X = lambda v: L + (math.log(v) - a) / (b - a) * (R - L)
    d.text((x0, 270), f"Median commercial rate as a multiple of Medicare, each of {n_h} hospitals:", font=sans, fill=muted)
    d.text((x0, 306), f"{x1(vals[0])}\u00d7 to {x1(vals[-1])}\u00d7", font=sans_b, fill=muted)
    d.line([(L, Y + rad + 4), (R, Y + rad + 4)], fill=rule, width=2)
    mx = X(1.0)
    for yy in range(Y - 100, Y + rad + 4, 12):
        d.line([(mx, yy), (mx, yy + 6)], fill=warm, width=3)
    d.text((mx + 8, Y - 104), "Medicare", font=small, fill=warm)
    for v in [1, 2, 3, 5]:
        if lo / 1.25 < v < hi * 1.15:
            d.line([(X(v), Y + rad + 4), (X(v), Y + rad + 12)], fill=rule, width=2)
            lab = f"{v}\u00d7"
            w = d.textlength(lab, font=small)
            d.text((X(v) - w / 2, Y + rad + 16), lab, font=small, fill=muted)
    lanes = []
    for v in vals:
        cx = X(v)
        k = 0
        while k < len(lanes) and cx - lanes[k] < 2 * rad + 1:
            k += 1
        if k == len(lanes):
            lanes.append(cx)
        else:
            lanes[k] = cx
        cy = Y - k * (2 * rad + 2)
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=accent, outline=bg, width=2)
    d.text((x0, 560), "erikbixby.com/medicare-prices", font=small, fill=muted)
    im.save(path, optimize=True)
    return True

def main():
    published = None
    if "--published" in sys.argv:
        published = datetime.date.fromisoformat(sys.argv[sys.argv.index("--published") + 1])

    t1 = {r["code"]: r for r in read("medicare_by_setting.csv")}
    pairs = read("commercial_vs_medicare.csv")
    summ = read("multiples_summary.csv")
    spot = read("spotcheck.csv")
    for r in pairs:
        for k in ("commercial_median", "medicare_amount", "multiple"):
            r[k] = float(r[k])
    S = {(s["level"], s["key"]): s for s in summ}
    for s in summ:
        for k in ("median_multiple", "min_multiple", "max_multiple"):
            s[k] = float(s[k])
        s["n_pairs"], s["n_below_1"] = int(s["n_pairs"]), int(s["n_below_1"])
    inc = [r for r in pairs if not r["excluded"]]
    ped = [r for r in pairs if r["excluded"] == "pediatric"]
    hosp = sorted([s for s in summ if s["level"] == "hospital"], key=lambda s: int(s["rank"]))
    system_of = {r["hospital"]: r["system"] for r in pairs}

    V = {}
    ov = S[("overall", "all")]
    V["OVERALL_X"] = x1(ov["median_multiple"])
    V["N_PAIRS"] = str(ov["n_pairs"])
    V["N_HOSPITALS"] = str(len(hosp))
    V["N_CODES"] = str(len(cms.CODES))

    # ---- finding 1: groups
    g = {k: S[("group", k)] for k in cms.GROUPS}
    code_meds = {c: S[("code", c)]["median_multiple"] for c in cms.CODES if ("code", c) in S}
    img = [code_meds[c] for c in cms.GROUPS["imaging"]]
    sur = [code_meds[c] for c in cms.GROUPS["surgery"]]
    assert g["surgery"]["median_multiple"] == min(v["median_multiple"] for v in g.values())
    assert g["imaging"]["median_multiple"] > g["scopes"]["median_multiple"]
    V["GROUP_SENTENCE"] = (
        f"Imaging runs {x1(g['imaging']['median_multiple'])} times Medicare (from {x1(min(img))} to {x1(max(img))} "
        f"times, scan by scan), routine blood tests {x1(g['labs']['median_multiple'])} times and scopes "
        f"{x1(g['scopes']['median_multiple'])} times. Surgeries run lowest, at {x1(g['surgery']['median_multiple'])} "
        f"times ({x1(min(sur))} to {x1(max(sur))}).")

    # ---- finding 1: hospital spread (ties grouped at the displayed precision)
    lo_v, hi_v = hosp[0]["median_multiple"], hosp[-1]["median_multiple"]
    lo_h = [s["key"] for s in hosp if x1(s["median_multiple"]) == x1(lo_v)]
    hi_h = [s["key"] for s in hosp if x1(s["median_multiple"]) == x1(hi_v)]

    def who(names):
        systems = {system_of[n] for n in names}
        if len(names) > 1 and len(systems) == 1:
            return f"{WORDS.get(len(names), len(names))} {ABBR.get(next(iter(systems)), next(iter(systems)))} hospitals"
        return say_list(names)
    V["HOSP_SPREAD_SENTENCE"] = (
        f"Hospital by hospital, the median multiple runs from {x1(lo_v)} times at {who(lo_h)} to {x1(hi_v)} times at "
        f"{who(hi_h)}.")
    below_h = [s for s in hosp if s["median_multiple"] < 1.0]
    below_sys = {system_of[s["key"]] for s in below_h}
    n_below = ov["n_below_1"]
    below_by_group = {k: g[k]["n_below_1"] for k in cms.GROUPS}
    plural = {"surgery": "surgeries", "labs": "lab tests", "imaging": "scans", "scopes": "scopes"}
    bits = [f"{below_by_group[k]} {plural[k]}" for k in sorted(cms.GROUPS, key=lambda k: -below_by_group[k])
            if below_by_group[k]]
    s_below = (f"{n_below} of the {ov['n_pairs']} pairs fall below Medicare ({say_list(bits)})")
    if below_h and len(below_sys) == 1:
        sysname = next(iter(below_sys))
        n_sys_h = len({r["hospital"] for r in inc if r["system"] == sysname})
        n_sys_below_pairs = sum(1 for r in inc if r["system"] == sysname and r["multiple"] < 1.0)
        short = ABBR.get(sysname, sysname)
        allword = (f"All {WORDS.get(n_sys_h, n_sys_h)}" if len(below_h) == n_sys_h
                   else f"{len(below_h)} of the {n_sys_h}")
        sys_labs = [r["multiple"] for r in inc if r["system"] == sysname and r["group"] == "labs"]
        assert sys_labs and all(m < 1.0 for m in sys_labs)
        lab_pct = round(statistics.mean(sys_labs) * 100)
        assert all(abs(m * 100 - lab_pct) < 1 for m in sys_labs), sys_labs
        s_below += (f", {n_sys_below_pairs} of them at {short} hospitals. {allword} {short} hospitals here have a "
                    f"median below Medicare; their commercial rate for every lab test is about {lab_pct}% of "
                    f"Medicare’s.")
    else:
        s_below += "."
    V["BELOW_SENTENCE"] = s_below
    top = hosp[-1]
    if top["key"].startswith("Mayo"):
        V["MAYO_SENTENCE"] = ("Mayo Clinic Hospital’s figures are mostly a share of its list price, as the hospital "
                              "page explains, so read its multiples with that in mind.")
        V["HOSPITAL_CAVEAT_SENTENCE"] = ("Mayo Clinic’s rates are mostly a percentage of its list price, and Abrazo’s "
                                         "commercial figures are the same at every Abrazo hospital.")
    else:
        V["MAYO_SENTENCE"] = ""
        V["HOSPITAL_CAVEAT_SENTENCE"] = ""
    # sanity for the Abrazo half of that caveat
    abz = {}
    for r in inc:
        if r["system"].startswith("Abrazo"):
            abz.setdefault(r["code"], set()).add(r["commercial_median"])
    abz_same = all(len(v) == 1 for v in abz.values())
    if not abz_same:
        V["HOSPITAL_CAVEAT_SENTENCE"] = V["HOSPITAL_CAVEAT_SENTENCE"].replace(
            ", and Abrazo’s commercial figures are the same at every Abrazo hospital", "")

    # ---- finding 2: settings
    proc = [r for r in t1.values() if r["group"] in ("imaging", "scopes", "surgery") and r["code"] != "77067"]
    proc.sort(key=lambda r: -float(r["ratio_hospital_to_cheapest"]))
    top3 = proc[:3]
    names = cms.load_procedures()
    assert len({r["cheapest_alternative"] for r in top3}) == 1
    alt_word = "doctor’s office" if top3[0]["cheapest_alternative"] == "office" else "surgery center"
    parts = [f"{PROSE[r['code']]} ({x1(float(r['ratio_hospital_to_cheapest']))} times)" for r in top3]
    sg = [float(t1[c]["ratio_hospital_to_cheapest"]) for c in cms.GROUPS["surgery"]]
    ig = [float(t1[c]["ratio_hospital_to_cheapest"]) for c in cms.GROUPS["imaging"] if c != "77067"]
    assert all(t1[c]["cheapest_alternative"] == "surgery center" for c in cms.GROUPS["surgery"])
    assert all(t1[c]["cheapest_alternative"] == "office" for c in cms.GROUPS["imaging"])
    V["SETTING_SENTENCE"] = (
        f"In Phoenix, the widest gaps against the {alt_word} rate are for {say_list(parts)}. Surgeries cost Medicare {x1(min(sg))} to "
        f"{x1(max(sg))} times as much in a hospital as in a surgery center, and scans {x1(min(ig))} to "
        f"{x1(max(ig))} times as much as in an office.")
    c0 = top3[0]
    alt = "office" if c0["cheapest_alternative"] == "office" else "asc"
    pt_alt, pt_h = float(c0[f"patient_{alt}"]), float(c0["patient_hospital"])
    V["PATIENT_SENTENCE"] = (
        f"The patient’s share follows: for {PROSE[c0['code']]}, the 20% comes to about {usd(pt_alt)} in "
        f"{'a doctor’s office' if alt == 'office' else 'a surgery center'} and {usd(pt_h)} in a hospital outpatient "
        f"department.")
    V["LEDE"] = (
        f"For the same outpatient procedure, commercial insurers typically pay a Phoenix-area hospital {V['OVERALL_X']} "
        f"times what Medicare pays it, from less than Medicare at some hospitals to {x1(hi_v)} times at another.")
    V["HEADLINE"] = f"Insurers pay Phoenix hospitals {V['OVERALL_X']} times what Medicare pays"
    V["META_DESCRIPTION"] = (
        f"Medicare's 2026 Phoenix rates by setting, and commercial insurers' rates at {V['N_HOSPITALS']} Phoenix-area "
        f"hospitals as a multiple of Medicare: a median of {V['OVERALL_X']} times, {x1(g['imaging']['median_multiple'])} "
        f"for imaging and {x1(g['surgery']['median_multiple'])} for surgery. Interactive chart and the data.")
    V["OG_DESCRIPTION"] = V["META_DESCRIPTION"]
    og_path = os.path.join(HERE, "og-medicare-prices.png")
    if make_og(hosp, V["OVERALL_X"], V["N_HOSPITALS"], og_path):
        V["OG_IMAGE"] = "https://erikbixby.com/og-medicare-prices.png"
        V["OG_IMAGE_ALT"] = (f"Insurers pay Phoenix hospitals {V['OVERALL_X']} times what Medicare pays: each hospital's "
                             f"median multiple on one line, against Medicare.")
    else:
        V["OG_IMAGE"] = "https://erikbixby.com/og.png"
        V["OG_IMAGE_ALT"] = "Erik Bixby: veteran-owned, Phoenix, Arizona."

    # ---- byline dates
    d_lo, d_hi, d_all = cms_dates()
    V["CMS_FILES_DATED"] = f"{longdate(d_lo)} to {longdate(d_hi)}"
    V["PUBLISHED_LINE"] = f"Published {longdate(published)}" if published else "Preview: not yet published"

    # ---- hospital table
    rows = []
    for s in hosp:
        rows.append(f'            <tr><th scope="row">{esc(s["key"])}</th><td>{esc(ABBR.get(system_of[s["key"]], system_of[s["key"]]))}</td>'
                    f'<td class="num hi">{xchart(s["median_multiple"])}</td><td class="num">{xchart(s["min_multiple"])}</td>'
                    f'<td class="num">{xchart(s["max_multiple"])}</td><td class="num">{s["n_pairs"]}</td>'
                    f'<td class="num">{s["n_below_1"]}</td></tr>')
    V["HOSPITAL_ROWS_HTML"] = "\n".join(rows)

    # ---- Table 1 rows
    def cell(total, pt, waived):
        if total in ("", None):
            return '<td class="num">–</td>'
        p = "$0" if waived else usd(float(pt))
        return f'<td class="num">{usd(float(total))}<span class="pt">you pay {p}</span></td>'
    srows = []
    for grp in ("imaging", "scopes", "surgery", "labs"):
        srows.append(f'          <tr><th scope="rowgroup" colspan="5" class="grp">{GROUP_LABEL[grp]}</th></tr>')
        if grp == "labs":
            labs = [t1[c] for c in cms.GROUPS["labs"]]
            txt = "; ".join(f"{esc(names[r['code']])} {usd(float(r['clfs_rate']))}" for r in labs)
            srows.append(f'          <tr><th scope="row">Four routine blood tests</th><td colspan="4">Same in every '
                         f'setting (the lab fee schedule): {txt}. Medicare charges no coinsurance for lab tests.</td></tr>')
            continue
        for c in cms.GROUPS[grp]:
            r = t1[c]
            waived = bool(r["coinsurance_waived"])
            srows.append(f'          <tr><th scope="row">{esc(names[c])}</th>'
                         + cell(r["office_total"], r["patient_office"], waived)
                         + cell(r["asc_total"], r["patient_asc"], waived)
                         + cell(r["hospital_total"], r["patient_hospital"], waived)
                         + f'<td class="num hi">{xchart(float(r["ratio_hospital_to_cheapest"]))}</td></tr>')
    V["SETTING_ROWS_HTML"] = "\n".join(srows)
    capbit = [c for c in cms.GROUPS["imaging"] if t1[c]["opps_cap_bit"] == "Y"]
    copbit = [c for c in cms.CODES if t1[c]["opps_copay_cap_bit"] == "Y"]
    V["SETTING_NOTES"] = (
        "The screening mammogram is paid on the doctors’ fee schedule in a hospital too, so the hospital figure equals "
        "the office’s; Medicare charges no coinsurance for it. "
        + ("Medicare caps an office scan at the hospital rate; for these scans the cap doesn’t bite. " if not capbit else
           f"Medicare’s cap on office scans at the hospital rate applies to {len(capbit)} of these scans. ")
        + ("No hospital copay here reaches the inpatient-deductible cap. " if not copbit else "")
        + "“Hospital ÷ cheapest” compares the hospital with the cheaper of the office and the surgery center.")

    # ---- caveats
    V["PCH_MAX_X"] = x1(max(r["multiple"] for r in ped)) if ped else ""
    wick = [r for r in pairs if r["excluded"] == "critical_access"]
    if wick:
        wname = wick[0]["hospital"]
        V["WICKENBURG_TITLE"] = f"{esc(wname.replace(' Community Hospital', ''))} is left out of the findings too."
        V["WICKENBURG_SENTENCE"] = (f"It’s a critical access hospital, which Medicare pays on its own costs rather than "
                                    f"the outpatient rates used here, so a multiple of those rates wouldn’t say what "
                                    f"Medicare actually pays it. Its rows are in the download, marked “critical_access”.")
    else:
        V["WICKENBURG_TITLE"], V["WICKENBURG_SENTENCE"] = "", ""

    # ---- method
    rt = list(csv.DictReader(open(os.path.join(OUT, "medicare_by_setting.csv"), encoding="utf-8")))
    V["CF"] = f"${float(next(r['value'] for r in read('cms_facts.csv') if r['fact'] == 'conversion factor')):.4f}"
    wis = {r["wage_index"] for r in inc if r["wage_index"]}
    assert len(wis) == 1, wis
    V["WI_HOSPITAL"] = next(iter(wis))[:6]
    V["WI_ASC"] = next(r["asc_wage_index"] for r in rt if r["asc_wage_index"])[:6]
    V["DEDUCTIBLE"] = usd(float(next(r["inpatient_deductible"] for r in rt if r["inpatient_deductible"])))
    V["SPOT_N"] = str(len(spot))
    V["SPOT_N_MATCH"] = str(sum(1 for s in spot if s["match"] == "Y"))

    # ---- downloads
    os.makedirs(os.path.join(DEST, "data"), exist_ok=True)
    f_mult = os.path.join(DEST, "data", "commercial-vs-medicare.csv")
    f_set = os.path.join(DEST, "data", "medicare-by-setting.csv")
    shutil.copyfile(os.path.join(OUT, "commercial_vs_medicare.csv"), f_mult)
    shutil.copyfile(os.path.join(OUT, "medicare_by_setting.csv"), f_set)
    V["MULT_KB"], V["MULT_ROWS"] = kb(f_mult), str(len(pairs))
    V["SETTING_KB"], V["SETTING_ROWS"] = kb(f_set), str(len(rt))

    # ---- chart data
    ms = [r["multiple"] for r in inc]
    lo_t, hi_t = 0.5, 1.0
    while lo_t > min(ms):
        lo_t /= 2
    while hi_t < max(ms):
        hi_t *= 2
    ticks = []
    t = lo_t
    while t <= hi_t + 1e-9:
        ticks.append(t if t < 1 else int(t))
        t *= 2
    chart = {"domain": [lo_t * 0.9, hi_t * 1.1], "ticks": ticks,
             "groups": [{"key": k, "label": GROUP_LABEL[k], "color": GROUP_COLOR[k]} for k in cms.GROUPS],
             "hospitals": []}
    for s in hosp:
        chart["hospitals"].append({
            "name": s["key"], "system": ABBR.get(system_of[s["key"]], system_of[s["key"]]),
            "median": round(s["median_multiple"], 4),
            "pairs": [{"code": r["code"], "name": names[r["code"]], "group": r["group"], "m": round(r["multiple"], 4),
                       "com": round(r["commercial_median"], 2), "med": round(r["medicare_amount"], 2)}
                      for r in inc if r["hospital"] == s["key"]]})
    V["CHART_DATA_JSON"] = json.dumps(chart, ensure_ascii=False, separators=(",", ":"))

    # ---- JSON-LD
    article = {"@type": "Article", "@id": URL + "#article", "headline": V["HEADLINE"],
               "description": V["META_DESCRIPTION"], "url": URL, "mainEntityOfPage": URL, "image": V["OG_IMAGE"],
               "inLanguage": "en-US",
               "author": {"@type": "Person", "@id": "https://erikbixby.com/#erik", "name": "Erik Bixby",
                          "url": "https://erikbixby.com/"},
               "publisher": {"@id": "https://erikbixby.com/#business", "@type": "ProfessionalService",
                             "name": "Erik Bixby", "url": "https://erikbixby.com/"},
               "isPartOf": {"@id": "https://erikbixby.com/#site"}, "about": {"@id": URL + "#dataset"}}
    if published:
        article["datePublished"] = f"{published.isoformat()}T00:00:00-07:00"
        article["dateModified"] = f"{published.isoformat()}T00:00:00-07:00"
    dataset = {"@type": "Dataset", "@id": URL + "#dataset",
               "name": "Medicare 2026 Phoenix rates by setting, and Phoenix hospitals' commercial rates as a multiple of Medicare",
               "description": (f"Medicare's calendar-year 2026 payment for {V['N_CODES']} outpatient procedures in "
                               f"Phoenix, Arizona, in a doctor's office, a surgery center and a hospital outpatient "
                               f"department, with the patient's share; and each of {V['N_HOSPITALS']} Phoenix-area "
                               f"hospitals' median commercial rate divided by Medicare's rate at that hospital. Built "
                               f"from CMS payment files and the hospitals' price transparency files."),
               "url": URL,
               "creator": {"@type": "Person", "@id": "https://erikbixby.com/#erik", "name": "Erik Bixby",
                           "url": "https://erikbixby.com/"},
               "temporalCoverage": "2026-01-01/2026-12-31", "dateModified": d_hi.isoformat(),
               "spatialCoverage": {"@type": "Place", "name": "Maricopa County, Arizona"},
               "keywords": ["Medicare", "hospital prices", "price transparency", "Phoenix", "Arizona",
                            "percent of Medicare", "site-neutral payment"],
               "isAccessibleForFree": True, "license": "https://creativecommons.org/licenses/by/4.0/",
               "distribution": [
                   {"@type": "DataDownload", "encodingFormat": "text/csv",
                    "name": "Commercial vs Medicare: one row per hospital and procedure",
                    "contentUrl": URL + "data/commercial-vs-medicare.csv"},
                   {"@type": "DataDownload", "encodingFormat": "text/csv",
                    "name": "Medicare by setting: one row per procedure", "contentUrl": URL + "data/medicare-by-setting.csv"}]}
    V["JSONLD_HTML"] = json.dumps({"@context": "https://schema.org", "@graph": [article, dataset]}, indent=1,
                                  ensure_ascii=False).replace("</", "<\\/")

    # ---- fill
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    js = open(os.path.join(HERE, "charts.js"), encoding="utf-8").read()
    used = set(re.findall(r"\{\{([A-Z0-9_]+)\}\}", tpl))
    missing, unused = used - set(V), set(V) - used
    assert not missing, f"placeholders with no value: {sorted(missing)}"
    assert not unused, f"values with no placeholder: {sorted(unused)}"
    out = tpl
    for k in sorted(V, key=len, reverse=True):
        val = V[k]
        if k not in ("JSONLD_HTML", "CHART_DATA_JSON") and not k.endswith("_HTML"):
            val = val if k in ("WICKENBURG_TITLE", "WICKENBURG_SENTENCE") else esc(val).replace("&#x27;", "’")
        out = out.replace("{{" + k + "}}", val)
    out = out.replace("/*CHARTS*/", js)
    assert "{{" not in out, "unfilled placeholder"
    os.makedirs(DEST, exist_ok=True)
    with open(os.path.join(DEST, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(out)

    for k in sorted(V):
        v = V[k]
        if k.endswith("_HTML") or k == "CHART_DATA_JSON":
            v = f"<{len(v)} chars>"
        print(f"{k:26} -> {v}")
    print("CMS file dates:", {k: d.isoformat() for k, d in d_all.items()})
    print(f"wrote {os.path.join(DEST, 'index.html')} ({os.path.getsize(os.path.join(DEST, 'index.html'))} bytes)")


if __name__ == "__main__":
    main()
