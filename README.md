# Canadian Term 10 Cash Flow & IFRS 17 Valuation Engine

https://canadian-ifrs17-engine.streamlit.app/

An end-to-end actuarial cash flow projection and IFRS 17 General Measurement Model (GMM) valuation engine for a 1,000-policy synthetic Canadian Term 10 Renewable life insurance portfolio, built in **Python** and audited against a formula-driven **Excel** benchmark.

## Project Highlights
* **Canadian Product Mechanics:** Models 20-year (240-month) cash flows using **CIA 97-04** mortality rates, Year-10 renewal premium jumps (4x), Month-120 shock lapses (60%), and post-renewal anti-selection (2.5x).
* **Excel-to-Python Reconciliation:** Independently built a single-policy Excel model (`VLOOKUP`, `IF`, `SUMPRODUCT`) producing **-$1,032** BEL, and verified exact reconciliation against the Python engine before scaling to 1,000 policies.
* **IFRS 17 Cohorting & GMM:** Separates **698 Profitable** policies (**$462,819.92** Initial CSM) from **302 Onerous** policies (**$434,205.25** immediate Day-1 loss), demonstrating IFRS 17's prohibition on offsetting onerous losses against profitable cohorts.

## Sensitivity Stress Test Results (1,000 Policies)
| Scenario | Total BEL | Total CSM | Day-1 Loss | Onerous Policies |
| :--- | ---: | ---: | ---: | ---: |
| **1. Base Case (4% Disc)** | -$638,175.49 | $462,819.92 | $434,205.25 | 302 |
| **2. Interest Rates -100 bps (3%)** | -$592,502.68 | $456,156.46 | $534,806.46 | 333 |
| **3. Interest Rates +100 bps (5%)** | -$672,419.55 | $470,481.39 | $353,923.34 | 269 |
| **4. Mortality Stress (+15%)** | +$267,766.17 | $130,568.40 | $1,096,575.55 | 611 |
| **5. High Shock Lapse (75% & 3.0x)** | -$373,434.84 | $293,382.63 | $454,227.08 | 385 |

**Key Insights:**
* **Positive Liability Duration:** A `-100 bps` yield drop worsens Total BEL and increases Day-1 losses by 23% ($434k to $535k) because distant renewal-period death claims have longer duration than early premiums.
* **Catastrophic Mortality Sensitivity:** A `+15%` mortality shock flips Total BEL positive (+$268k), erodes 72% of CSM, and more than doubles onerous policy count (302 to 611).

## Year 1 IFRS 17 CSM Roll-Forward (Profitable Cohort)
Simulates a Year 1 actual claims experience variance (`-15%`) alongside a permanent future mortality assumption unlocking (`+5%` for Years 2–20):

| Roll-Forward Line Item | Amount |
| :--- | ---: |
| **Opening CSM (t=0)** | **$462,819.92** |
| + Interest Accretion (4.0% locked-in) | +$18,512.80 |
| +/- Future Mortality Unlock (+5% Yr 2+) | -$162,237.73 |
| - CSM Release (10.1% Coverage Units) | -$32,247.62 |
| **Closing CSM (t=12)** | **$286,847.36** |

* **Year 1 P&L Impact:** `+$32,247.62` (CSM Earned) `-$26,926.76` (Yr 1 Claims Experience Variance) = **`+$5,320.86` Net Insurance Service Result**.

## Files in This Repository
* `Term10_IFRS17_Audit_Model.xlsx` — Single-policy 240-month Excel benchmark (`Projection` & `Mortality` tabs + Net Cash Flow chart).
* `Term10_IFRS17_Portfolio_Engine.ipynb` — Python Colab notebook covering single-policy reconciliation, 1,000-policy valuation, stress testing, and Year 1 CSM roll-forward.

* ## SQL Actuarial Data Warehouse & Experience Study (`Actuarial_SQL_Data_Warehouse.ipynb`)
Built a 4-table relational SQLite database (`raw_policies`, `clean_policies`, `ifrs17_valuation`, `experience_history`) linked directly to the 1,500-policy IFRS 17 portfolio to mirror a real-world insurer data pipeline:
* **Pre-Valuation Data Audit (`GROUP BY`, `HAVING`, `IS NULL`):** Flagged 4 duplicate Policy IDs, 6 missing smoker codes, and 3 corrupted age/face-amount records before valuation.
* **Actual-to-Expected (A/E) Experience Studies (`INNER JOIN`, `CASE WHEN`):** Verified Term 10 renewal shock lapses (**59.8% actual vs. 60.0% expected** in Year 10) and isolated underpriced Term 10 Smokers (**125.8% A/E mortality; 92.9% onerous**, driving 78% of Term 10 Day-1 losses).
* **IFRS 17 Annual Cohorting & Risk Concentration (CTEs & Window Functions):** Used `WITH`, `SUM() OVER (PARTITION BY)`, and `ROW_NUMBER()` to report annual issue-year cohorts (2021–2025) and identify that the top 5 Term 10 older-smoker policies (0.5% of the block) drive **13.1% ($51.4k)** of total Term 10 Day-1 losses.
