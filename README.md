# SpendOptix.ai — Inventory Data Quality & Product Audit

**Candidate:** Sujal Sharma | **Role:** Junior Product Manager

## Task 1: Data Audit & Top 5 Issues Ranked by Planner Impact

### Top 5 Issues (Ranked)

| Rank | Issue | Affected Rows / Split | Why It Hurts Planner Trust or Campaign Delivery |
| --- | --- | --- | --- |
| **1** | **Unbuyable / Walled Garden Inventory Listed as Programmatic** | `facebook.com` (3), `whatsapp.com` (4), `Netflix` (5) | A planner builds a DV360 curated deal plan only to fail at activation. WhatsApp Web doesn't serve display ads at all; Facebook is a Meta walled garden; Netflix's India ad-tier & DV360 PMP access at ₹650 CPM is unverified. Instant credibility killer. |
| **2** | **Wrong & Unusable Language Tags** | `bhaskar.com` (6: Marathi), `Zee News` (8: Punjabi), `ndtv.in` (10: English), `dailyhunt.in` (14: Multilingual) | Breaks core regional targeting. A Hindi campaign filter misses Dainik Bhaskar Web, NDTV India, Zee News, and Dailyhunt—or worse, serves Marathi/English creatives to Hindi readers, burning budget. |
| **3** | **Missing Geography Split & Broken Audience Math** | `tv9hindi.com` audience split | Household income sums to **101%** (`4 + 12 + 27 + 33 + 25`). Worse, there is **no state/city split** (blocking Uttar Pradesh or regional planning) and no definition of `18M reach` (MAU vs. monthly uniques vs. impressions). |
| **4** | **Duplicate Entities & Misclassified Formats** | `Way2News` (12) vs. `Way2News Short News App` (13); `Roblox` (15) | Row 13 duplicates Row 12 from another supply feed and mislabels a short-news app as `Mobile OTT / Video`. Planners double-count reach or buy display under a video line item. Roblox is miscategorized as standard App Display at ₹60 CPM despite being immersive youth gaming (COPPA/DPDP risk). |
| **5** | **Brand Safety & "Premium" Positioning Mismatch** | `sarkariresult.com` (16), `JioHotstar CTV` (2) | `sarkariresult.com` is an exam-alert aggregator (high MFA/ad-density risk), clashing with SpendOptix's "premium curated" promise. Meanwhile, JioHotstar's `130.4M` CTV reach likely conflates devices/co-viewers with India's CTV household base, inflating forecasts. |

**Additional Schema Hygiene Issues Fixed in `cleaned_inventory.csv`:**

* Redundant `platform` vs. `environment` columns (e.g., `CTV` / `CTV`, `App` / `App`) merged into a single standardized `channel` field.
* Malformed language string in Row 13 (`"Telugu, Tamil, + Hindi"`).
* Inconsistent naming across properties (`bhaskar.com` vs. `Dainik Bhaskar`; `ndtv.com` / `ndtv.in` / `NDTV`) and missing canonical identifiers (`domain` / `app_bundle_id`) needed for automated `ads.txt` / `app-ads.txt` checks.

**Cleaning Assumptions (`cleaned_inventory.csv`):**

* **No silent deletions:** Walled gardens and duplicates are retained in the audit file with an explicit `dv360_eligibility` status (`Eligible`, `Remove - Walled Garden`, `Remove - Duplicate`, `Hold - Verify`) so engineering/ops can trace feed errors back to their upstream source.
* **Canonical brand grouping:** Unified naming under `canonical_property` while keeping distinct channels (`Web / mWeb`, `Mobile App`, `CTV`, `Mobile OTT`) as separate rows.
* **Reach & CPM preserved:** Numeric values were not invented or altered; suspicious figures (e.g., JioHotstar CTV reach, Netflix CPM) are flagged for supply-partner verification.

---

## Task 2: Public Source Verification (3 Rows)

Verified live via `python inventory_auditor.py --verify whatsapp.com ndtv.in bhaskar.com`:

| Row | Property | Public Source Check | Programmatic in DV360? | What the Console Row Gets Wrong |
| --- | --- | --- | --- | --- |
| **4** | `whatsapp.com` | `https://whatsapp.com/ads.txt` → **HTTP 404** (0 `DIRECT` / 0 `RESELLER` lines); Meta site & web client inspection | **No.** Meta walled garden; WhatsApp Web serves zero display ads. | Lists phantom display inventory with `45M` reach and `₹150` floor CPM. Likely scraped from web-traffic estimators without ad-monetization validation. |
| **10** | `ndtv.in` | `https://ndtv.in/ads.txt` → **HTTP 200** (**249 `DIRECT` / 648 `RESELLER`** lines); Top SSPs: `pubmatic.com` (82), `rubiconproject.com` (73), `google.com` (54), `appnexus.com` (43), `openx.com` (42), `onetag.com` (32) | **Yes.** Sold programmatically via Google Ad Manager and major open-web SSPs accessible in DV360. | **Language is wrong:** tagged `English`, when `ndtv.in` is NDTV's dedicated **Hindi** news portal (`ndtv.com` is English). |
| **6** | `bhaskar.com` | `https://bhaskar.com/ads.txt` → **HTTP 200** (**238 `DIRECT` / 689 `RESELLER`** lines); Top SSPs: `pubmatic.com` (86), `rubiconproject.com` (77), `appnexus.com` (61), `google.com` (50), `openx.com` (45), `lijit.com` (39) | **Yes.** Active programmatic display monetization through major SSPs compatible with DV360 deals. | **Language is wrong:** tagged `Marathi`, when `bhaskar.com` is Dainik Bhaskar's flagship **Hindi** site (their Marathi property is `divyamarathi.bhaskar.com`). Also inconsistent naming vs. Row 7 (`Dainik Bhaskar`). |

---

## Task 3: PM Spec — Planner Query Experience (Half Page)

**Planner Query:** *"Hindi news, mobile, Uttar Pradesh, women 25–34, floor under ₹100"*

### 1. What the Planner Should See (and in What Order)

First, **hard-filter** out ineligible rows (walled gardens, CTV/desktop-only, non-news, floor > ₹100, and unverified/MFA holdouts like `sarkariresult.com`). From the cleaned sample, eligible candidates are ranked by a **Composite Relevance Score** rather than raw total reach:

$$\text{Rank Score} = \frac{\text{Target Audience Reach (UP} \times \text{Women 25–34)} \times \text{Affinity Index}}{\text{Floor CPM}}$$

1. **Dainik Bhaskar (Mobile App & mWeb — ₹60 floor):** Strongest Hindi heartland (UP) news footprint and highest verified Hindi reach at the lowest floor.
2. **NDTV India (`ndtv.in` mWeb — ₹60 floor; NDTV App — ₹80 floor):** High brand safety and verified Hindi news audience, with transparent mWeb vs. App split.
3. **Zee News (Mobile App — ₹60 floor):** Relevant Hindi news reach, shown with a subtle `"Verify Language/Bundle"` badge until upstream metadata is locked.
4. **Dailyhunt (mWeb/App — ₹60 floor) & Way2News (App — ₹60 floor):** Shown below dedicated Hindi publishers with a **partial-match warning** (*"Multi-language app — Hindi-only reach estimated"*), so planners don't mistake total app reach for UP Hindi reach.

Each result card should display **Estimated Target Reach (UP, F 25–34)** alongside Total Reach, **Floor CPM (₹)**, **Verified Programmatic Badge** (backed by `ads.txt`/`app-ads.txt` + active DV360 Deal ID), and **Channel** (`App` vs. `mWeb`).

### 2. Data Model Additions the Console Needs

To answer this query accurately instead of guessing, the inventory schema needs five additions:

* **Canonical IDs & Verification State:** `domain` / `app_bundle_id`, `dv360_deal_id`, `ads_txt_verified_at`, and `brand_safety_tier` (`Premium`, `Standard`, `Excluded`) to block walled gardens and MFA sites automatically.
* **Content Taxonomy (`IAB Content Category`):** Explicitly separate `News` from `Entertainment`, `Gaming`, and `Jobs/Alerts` (currently missing from the schema).
* **Language-Level & Device-Level Breakdown:** Split `Web / mWeb` into Desktop vs. Mobile Web (currently lumped together), and store reach per language for multi-language apps (`Dailyhunt`, `Way2News`, `NDTV App`).
* **State/City Geo Split + Cross-Tabulated Audience Splits:** Add `state_distribution` (e.g., UP %) and joint demographic estimates (`Gender × Age` or at minimum validated marginals that strictly sum to `100%` with a documented `reach_metric_definition` like 30-day unique users).
* **Inventory Availability & Bid-Floor Metadata:** Monthly available impressions for the filtered slice (UP + Hindi + Mobile) so planners know whether a ₹100 floor actually has enough scale to pace.

---

## Bonus Tool & AI Disclosure

* **Bonus Script (`inventory_auditor.py`):** A zero-dependency Python CLI tool that audits raw CSV exports (flags walled gardens, fuzzy duplicates, malformed/generic language tags, and CTV anomalies), validates audience-split math (catches `tv9hindi.com`'s 101% sum and missing geo dimension), crawls live `ads.txt` files for `DIRECT`/`RESELLER` SSP breakdowns, and simulates the Task 3 planner search on `cleaned_inventory.csv`.
* **Where I used AI:** Used Gemini to structure the audit framework, draft the Python verification script (`inventory_auditor.py`), and tighten the 2-page PM write-up. All data-cleaning decisions, prioritization logic, and live `ads.txt` verifications were reviewed and executed manually.
