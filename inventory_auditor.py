#!/usr/bin/env python3
"""
SpendOptix.ai Inventory Auditor & Programmatic Verifier
-------------------------------------------------------
Zero-dependency CLI tool for:
1. Auditing raw Discover Inventory CSV exports (walled gardens, duplicates,
   malformed language tags, schema anomalies).
2. Validating audience-split distributions (100% sum check + required dimensions).
3. Verifying live ads.txt / app-ads.txt files for programmatic eligibility & SSPs.
4. Simulating a cleaned planner search query (Task 3).

Usage:
    python inventory_auditor.py --audit raw_inventory.csv
    python inventory_auditor.py --verify whatsapp.com ndtv.in bhaskar.com
    python inventory_auditor.py --search cleaned_inventory.csv --lang Hindi --max-cpm 100
"""

import argparse
import csv
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from difflib import SequenceMatcher

WALLED_GARDENS = {"facebook.com", "instagram.com", "whatsapp.com", "snapchat.com", "tiktok.com"}
GENERIC_LANGUAGE_TAGS = {"multilingual", "all", "regional", "various", "other"}

# Sample audience split from SpendOptix Take-Home (tv9hindi.com, 18M reach)
SAMPLE_AUDIENCE_SPLIT = {
    "property": "tv9hindi.com",
    "reach_m": 18.0,
    "gender": {"Male": 62, "Female": 38},
    "age": {"18-24": 18, "25-34": 26, "35-44": 24, "45-54": 14, "55+": 18},
    "household_income": {
        "Premium (1,00,000+)": 4,
        "Upper-Middle (60,000-99,999)": 12,
        "Middle (30,000-59,999)": 27,
        "Lower-Middle (15,000-29,999)": 33,
        "Value (under 15,000)": 25,
    },
    # Missing: "geography" (state/city split), "reach_metric_definition"
}


def normalize_name(name: str) -> str:
    cleaned = re.sub(r"\.(com|in|net|org)$", "", name.lower().strip())
    cleaned = re.sub(r"\b(app|short|news|official)\b", "", cleaned)
    return re.sub(r"[^a-z0-9]", "", cleaned)


def audit_inventory_csv(csv_path: str) -> dict:
    issues = []
    rows = []

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append({k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in r.items()})

    seen_normalized = {}

    for r in rows:
        row_id = r.get("row", "?")
        prop = r.get("site_or_app", "")
        platform = r.get("platform", "")
        media_type = r.get("media_type", "")
        lang = r.get("language", "")
        reach = float(r.get("reach_m", 0) or 0)
        cpm = float(r.get("floor_cpm_inr", 0) or 0)

        # 1. Walled garden check
        if prop.lower() in WALLED_GARDENS:
            issues.append(f"[CRITICAL] Row {row_id} ({prop}): Walled garden / non-DV360 open programmatic inventory.")

        # 2. Malformed or unusable language strings
        if "+" in lang or re.search(r"[^a-zA-Z,\s]", lang):
            issues.append(f"[MEDIUM]   Row {row_id} ({prop}): Malformed language string -> '{lang}'.")
        if lang.lower() in GENERIC_LANGUAGE_TAGS:
            issues.append(f"[HIGH]     Row {row_id} ({prop}): Unfilterable language tag -> '{lang}'.")

        # 3. Fuzzy duplicate detection
        norm = normalize_name(prop)
        for prev_norm, prev_row in seen_normalized.items():
            similarity = SequenceMatcher(None, norm, prev_norm).ratio()
            if norm and prev_norm and (similarity >= 0.85 or norm in prev_norm or prev_norm in norm):
                if r.get("platform") != prev_row.get("platform") or prop.lower() != prev_row.get("site_or_app", "").lower():
                    # Flag same-platform or suspicious near-duplicate apps
                    if "app" in r.get("environment", "").lower() and "app" in prev_row.get("environment", "").lower():
                        issues.append(
                            f"[HIGH]     Row {row_id} ({prop}) looks like a duplicate of Row {prev_row['row']} "
                            f"({prev_row['site_or_app']}) on App/Mobile."
                        )
        seen_normalized[norm + "_" + row_id] = r

        # 4. Suspicious CTV reach or CPM anomalies
        if platform.upper() == "CTV" and reach > 80:
            issues.append(f"[HIGH]     Row {row_id} ({prop}): CTV reach ({reach}M) exceeds typical India CTV household base; verify individuals vs. devices.")
        if platform.upper() == "CTV" and cpm >= 500:
            issues.append(f"[MEDIUM]   Row {row_id} ({prop}): High CTV floor CPM (INR {cpm}); verify India ad-tier & PMP availability.")
        if "news" in prop.lower() and platform.lower() == "mobile ott" and media_type.lower() == "video":
            issues.append(f"[HIGH]     Row {row_id} ({prop}): Short-news app likely misclassified as Mobile OTT / Video.")

    return {"total_rows": len(rows), "issue_count": len(issues), "issues": issues}


def audit_audience_split(split: dict) -> list:
    findings = []
    for dim in ("gender", "age", "household_income"):
        if dim not in split:
            findings.append(f"[HIGH] Missing required audience dimension: {dim}")
            continue
        total = sum(split[dim].values())
        if total != 100:
            findings.append(f"[HIGH] {split['property']} -> '{dim}' sums to {total}% (expected 100%).")

    if "geography" not in split:
        findings.append(f"[CRITICAL] {split['property']} -> Missing 'geography' (state/city) split; blocks regional planning (e.g. Uttar Pradesh).")
    if "reach_metric_definition" not in split:
        findings.append(f"[MEDIUM]   {split['property']} -> Reach ({split.get('reach_m')}M) lacks metric definition (MAU vs. monthly uniques vs. impressions).")
    return findings


def fetch_ads_txt(domain: str, filename: str = "ads.txt", timeout: int = 8) -> dict:
    url = f"https://{domain}/{filename}"
    req = urllib.request.Request(url, headers={"User-Agent": "SpendOptix-Inventory-Auditor/1.0"})
    result = {"domain": domain, "url": url, "status": None, "direct": 0, "reseller": 0, "top_ssps": []}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            result["status"] = resp.status
            body = resp.read().decode("utf-8", errors="ignore")
            ssps = Counter()
            for line in body.splitlines():
                line = line.split("#")[0].strip()
                if not line or "," not in line:
                    continue
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    ssp_domain = parts[0].lower()
                    rel = parts[2].upper()
                    if rel == "DIRECT":
                        result["direct"] += 1
                    elif rel == "RESELLER":
                        result["reseller"] += 1
                    ssps[ssp_domain] += 1
            result["top_ssps"] = ssps.most_common(6)
    except urllib.error.HTTPError as e:
        result["status"] = f"HTTP {e.code}"
    except Exception as e:
        result["status"] = f"ERROR: {e}"
    return result


def search_cleaned_inventory(csv_path: str, lang: str, max_cpm: float, category: str = "News", mobile_only: bool = True):
    matches = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r["dv360_eligibility"].startswith("Eligible") and r["dv360_eligibility"] != "Needs Language Split":
                continue
            cpm = float(r["floor_cpm_inr"])
            if cpm > max_cpm:
                continue
            if lang.lower() not in r["languages"].lower():
                continue
            if category and category.lower() not in r["category"].lower():
                continue
            if mobile_only and r["channel"] not in ("Mobile App", "Web / mWeb", "Mobile OTT"):
                continue
            matches.append(r)

    # Rank: Verified/Eligible first, then lowest CPM-to-reach efficiency (higher reach, lower CPM)
    matches.sort(key=lambda x: (0 if x["dv360_eligibility"] == "Eligible" else 1, -float(x["reach_m"]), float(x["floor_cpm_inr"])))
    return matches


def main():
    parser = argparse.ArgumentParser(description="SpendOptix Inventory Auditor & Programmatic Verifier")
    parser.add_argument("--audit", help="Path to raw_inventory.csv")
    parser.add_argument("--verify", nargs="+", help="Domains to check for live ads.txt (e.g. whatsapp.com ndtv.in bhaskar.com)")
    parser.add_argument("--search", help="Path to cleaned_inventory.csv to run planner query")
    parser.add_argument("--lang", default="Hindi", help="Target language for --search")
    parser.add_argument("--max-cpm", type=float, default=100.0, help="Max floor CPM (INR) for --search")
    args = parser.parse_args()

    if args.audit:
        print("=== 1. RAW INVENTORY AUDIT ===")
        report = audit_inventory_csv(args.audit)
        print(f"Scanned {report['total_rows']} rows | Found {report['issue_count']} automated flags:\n")
        for item in report["issues"]:
            print(" ", item)
        print("\n=== 2. AUDIENCE SPLIT AUDIT (tv9hindi.com) ===")
        for item in audit_audience_split(SAMPLE_AUDIENCE_SPLIT):
            print(" ", item)

    if args.verify:
        print("\n=== 3. LIVE ADS.TXT VERIFICATION ===")
        for domain in args.verify:
            res = fetch_ads_txt(domain)
            print(json.dumps(res, indent=2))

    if args.search:
        print(f"\n=== 4. PLANNER SEARCH: {args.lang} News | Mobile | Floor <= INR {args.max_cpm:.0f} ===")
        results = search_cleaned_inventory(args.search, args.lang, args.max_cpm)
        for idx, r in enumerate(results, 1):
            print(f"  {idx}. {r['canonical_property']} ({r['channel']}) | Reach: {r['reach_m']}M | Floor: INR {r['floor_cpm_inr']} | Status: {r['dv360_eligibility']}")


if __name__ == "__main__":
    main()
