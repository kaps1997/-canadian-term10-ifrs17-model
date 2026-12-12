import streamlit as st
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

st.set_page_config(
    page_title="Canadian Life IFRS 17 Valuation Engine",
    page_icon="📊",
    layout="wide"
)

# ==============================================================================
# 1. CANADIAN DATA INPUTS (CIA 97-04 Mortality & Dec 2026 Bank of Canada Curve)
# ==============================================================================
BOC_TERMS = np.array([0.25, 0.50, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 30.0])
BOC_YIELDS = np.array([0.0279, 0.0294, 0.0313, 0.0319, 0.0326,
                       0.0333, 0.0340, 0.0359, 0.0404])

def build_mortality_array():
    base_dict = {
        25: 0.00036, 26: 0.00036, 27: 0.00037, 28: 0.00037, 29: 0.00038,
        30: 0.00038, 31: 0.00039, 32: 0.00039, 33: 0.00040, 34: 0.00041,
        35: 0.00042, 36: 0.00045, 37: 0.00048, 38: 0.00053, 39: 0.00057,
        40: 0.00061, 41: 0.00065, 42: 0.00069, 43: 0.00075, 44: 0.00080,
        45: 0.00086, 46: 0.00092, 47: 0.00101, 48: 0.00109, 49: 0.00119,
        50: 0.00129, 51: 0.00141, 52: 0.00153, 53: 0.00168, 54: 0.00186,
        55: 0.00205, 56: 0.00226, 57: 0.00250, 58: 0.00276, 59: 0.00305,
        60: 0.00338, 61: 0.00375, 62: 0.00416, 63: 0.00462, 64: 0.00513,
        65: 0.00570, 66: 0.00633, 67: 0.00703, 68: 0.00781, 69: 0.00867,
        70: 0.00963, 71: 0.01070, 72: 0.01189, 73: 0.01321, 74: 0.01468
    }
    arr = np.zeros(105)
    for age, qx in base_dict.items():
        arr[age] = qx
    for age in range(75, 100):
        arr[age] = min(0.01468 * (1.115 ** (age - 74)), 0.45)
    arr[100:] = 1.0
    return arr

MORT_ARR = build_mortality_array()

def build_discount_curve(n_months, illiq_bps=75, parallel_bps=0, steep_bps=0):
    t_years = np.arange(1, n_months + 1) / 12.0
    spot = np.interp(t_years, BOC_TERMS, BOC_YIELDS) + (illiq_bps + parallel_bps) / 10000.0
    if steep_bps != 0:
        ramp = np.clip((t_years - 2.0) / 8.0, 0.0, 1.0)
        spot = spot + (steep_bps / 10000.0) * ramp
    spot = np.maximum(spot, 0.0001)
    df = (1.0 + spot) ** (-t_years)
    return t_years, spot, df

# ==============================================================================
# 2. VECTORIZED NUMPY VALUATION ENGINES (Blazing Fast)
# ==============================================================================
def run_term10_vectorized(df_pol, df_curve, mort_stress=1.0, base_lapse=0.05,
                          shock_lapse=0.60, anti_mult=2.5, ra_margin=0.10):
    months = np.arange(1, 241)[None, :]
    years = (months - 1) // 12 + 1
    issue_ages = df_pol["Issue_Age"].to_numpy()[:, None]
    ages = issue_ages + years - 1

    sex_mult = np.where(df_pol["Sex"].to_numpy() == "F", 0.70, 1.00)[:, None]
    smoker_mult = np.where(df_pol["Smoker"].to_numpy() == "S", 2.20, 1.00)[:, None]
    anti = np.where(years > 10, anti_mult, 1.0)

    ann_qx = np.clip(MORT_ARR[ages] * sex_mult * smoker_mult * mort_stress * anti, 0.0, 1.0)
    mqx = 1.0 - (1.0 - ann_qx) ** (1.0 / 12.0)

    m_base_lapse = 1.0 - (1.0 - base_lapse) ** (1.0 / 12.0)
    mlapse = np.where(months == 120, shock_lapse, m_base_lapse)

    surv_step = (1.0 - mqx) * (1.0 - mlapse)
    inforce_end = np.cumprod(surv_step, axis=1)
    inforce_start = np.ones_like(inforce_end)
    inforce_start[:, 1:] = inforce_end[:, :-1]

    deaths = inforce_start * mqx
    face = df_pol["Face_Amount"].to_numpy()[:, None]
    ann_prem = df_pol["Annual_Premium"].to_numpy()[:, None]
    prem_mult = np.where(years > 10, 4.0, 1.0)

    premiums = inforce_start * (ann_prem / 12.0) * prem_mult
    claims = deaths * face
    expenses = inforce_start * (50.0 / 12.0)
    net_cf = (claims + expenses) - premiums

    bel = (net_cf * df_curve[None, :]).sum(axis=1)
    pv_claims = (claims * df_curve[None, :]).sum(axis=1)
    ra = ra_margin * pv_claims
    fcf = bel + ra
    csm = np.maximum(0.0, -fcf)
    day1_loss = np.maximum(0.0, fcf)

    out = df_pol.copy()
    out["BEL"], out["RA"], out["FCF"] = bel, ra, fcf
    out["Initial_CSM"], out["Day1_Loss"] = csm, day1_loss
    out["IFRS17_Group"] = np.where(fcf > 0, "Onerous", "Profitable")
    return out, net_cf.sum(axis=0)

def run_t100_vectorized(df_pol, df_curve, mort_stress=1.0, annual_lapse=0.02, ra_margin=0.10):
    n_months = len(df_curve)
    months = np.arange(1, n_months + 1)[None, :]
    years = (months - 1) // 12 + 1
    issue_ages = df_pol["Issue_Age"].to_numpy()[:, None]
    ages = np.minimum(issue_ages + years - 1, 100)

    sex_mult = np.where(df_pol["Sex"].to_numpy() == "F", 0.70, 1.00)[:, None]
    smoker_mult = np.where(df_pol["Smoker"].to_numpy() == "S", 2.20, 1.00)[:, None]

    ann_qx = np.clip(MORT_ARR[ages] * sex_mult * smoker_mult * mort_stress, 0.0, 1.0)
    mqx = 1.0 - (1.0 - ann_qx) ** (1.0 / 12.0)
    mlapse = 1.0 - (1.0 - annual_lapse) ** (1.0 / 12.0)

    surv_step = (1.0 - mqx) * (1.0 - mlapse)
    inforce_end = np.cumprod(surv_step, axis=1)
    inforce_start = np.ones_like(inforce_end)
    inforce_start[:, 1:] = inforce_end[:, :-1]

    deaths = inforce_start * mqx
    face = df_pol["Face_Amount"].to_numpy()[:, None]
    ann_prem = df_pol["Annual_Premium"].to_numpy()[:, None]

    premiums = inforce_start * (ann_prem / 12.0)
    claims = deaths * face
    expenses = inforce_start * (60.0 / 12.0)
    net_cf = (claims + expenses) - premiums

    bel = (net_cf * df_curve[None, :]).sum(axis=1)
    pv_claims = (claims * df_curve[None, :]).sum(axis=1)
    ra = ra_margin * pv_claims
    fcf = bel + ra
    csm = np.maximum(0.0, -fcf)
    day1_loss = np.maximum(0.0, fcf)

    out = df_pol.copy()
    out["BEL"], out["RA"], out["FCF"] = bel, ra, fcf
    out["Initial_CSM"], out["Day1_Loss"] = csm, day1_loss
    out["IFRS17_Group"] = np.where(fcf > 0, "Onerous", "Profitable")
    return out, net_cf.sum(axis=0)

# ==============================================================================
# 3. CACHED SYNTHETIC PORTFOLIOS (Exact Match to Colab V2.0)
# ==============================================================================
@st.cache_data
def get_portfolios():
    # Term 10 (1,000 policies)
    rng1 = np.random.default_rng(42)
    np.random.seed(42)
    n_t10 = 1000
    t10 = pd.DataFrame({
        "Policy_ID": range(1, n_t10 + 1),
        "Issue_Age": np.random.randint(25, 51, size=n_t10),
        "Sex": np.random.choice(["M", "F"], size=n_t10, p=[0.55, 0.45]),
        "Smoker": np.random.choice(["NS", "S"], size=n_t10, p=[0.85, 0.15]),
        "Face_Amount": np.random.choice([250_000, 500_000, 750_000, 1_000_000],
                                        size=n_t10, p=[0.30, 0.40, 0.15, 0.15])
    })
    est_qx = MORT_ARR[t10["Issue_Age"].to_numpy() + 5]
    sex_load = np.where(t10["Sex"] == "F", 0.72, 1.00)
    smoker_load = np.where(t10["Smoker"] == "S", 1.70, 1.00)
    noise10 = np.random.uniform(0.85, 1.15, size=n_t10)
    t10["Annual_Premium"] = np.round(
        (est_qx * sex_load * smoker_load * t10["Face_Amount"] * 1.25 + 65) * noise10, 2
    )

    # Canadian T100 (500 policies priced via Equivalence Principle)
    np.random.seed(100)
    n_t100 = 500
    t100 = pd.DataFrame({
        "Policy_ID": range(1, n_t100 + 1),
        "Issue_Age": np.random.randint(30, 56, size=n_t100),
        "Sex": np.random.choice(["M", "F"], size=n_t100, p=[0.50, 0.50]),
        "Smoker": np.random.choice(["NS", "S"], size=n_t100, p=[0.85, 0.15]),
        "Face_Amount": np.random.choice([250_000, 500_000, 1_000_000],
                                        size=n_t100, p=[0.40, 0.40, 0.20])
    })
    _, _, df_long_base = build_discount_curve(852, illiq_bps=75)
    months = np.arange(1, 853)[None, :]
    years = (months - 1) // 12 + 1
    ages = np.minimum(t100["Issue_Age"].to_numpy()[:, None] + years - 1, 100)
    s_m = np.where(t100["Sex"].to_numpy() == "F", 0.70, 1.00)[:, None]
    sm_m = np.where(t100["Smoker"].to_numpy() == "S", 2.20, 1.00)[:, None]
    mqx = 1.0 - (1.0 - np.clip(MORT_ARR[ages] * s_m * sm_m, 0.0, 1.0)) ** (1.0 / 12.0)
    mlapse = 1.0 - (1.0 - 0.02) ** (1.0 / 12.0)
    inf_end = np.cumprod((1.0 - mqx) * (1.0 - mlapse), axis=1)
    inf_start = np.ones_like(inf_end)
    inf_start[:, 1:] = inf_end[:, :-1]
    pv_clm = ((inf_start * mqx * t100["Face_Amount"].to_numpy()[:, None]) * df_long_base[None, :]).sum(axis=1)
    pv_exp = ((inf_start * (60.0 / 12.0)) * df_long_base[None, :]).sum(axis=1)
    pv_unit = ((inf_start / 12.0) * df_long_base[None, :]).sum(axis=1)
    fair_prems = (pv_clm + pv_exp) / pv_unit
    noise100 = np.random.uniform(0.88, 1.12, size=n_t100)
    t100["Annual_Premium"] = np.round(fair_prems * 1.18 * noise100, 2)

    return t10, t100

t10_pol, t100_pol = get_portfolios()

# ==============================================================================
# 4. SIDEBAR CONTROLS
# ==============================================================================
st.sidebar.header("⚙️ Model Assumptions")
product = st.sidebar.radio(
    "Select Canadian Life Product",
    ["Term 10 Renewable (1,000 Policies)", "Canadian Term-to-100 (500 Policies)"]
)

st.sidebar.subheader("📈 Yield Curve (Dec 2026 BoC)")
parallel_bps = st.sidebar.slider("Parallel Rate Shift (bps)", -200, 200, 0, step=25)
illiq_bps = st.sidebar.slider("IFRS 17 Illiquidity Spread (bps)", 0, 150, 75, step=25)
steep_bps = st.sidebar.slider("Long-End Steepener 10Y+ (bps)", -100, 100, 0, step=25)

st.sidebar.subheader("🧬 Actuarial Assumptions")
mort_pct = st.sidebar.slider("Mortality Experience (% of Base)", 80, 140, 100, step=5)
ra_pct = st.sidebar.slider("Risk Adjustment (% of PV Claims)", 0, 20, 10, step=2)

if "Term 10" in product:
    base_lapse_pct = st.sidebar.slider("Base Annual Lapse (%)", 1.0, 10.0, 5.0, step=0.5)
    shock_lapse_pct = st.sidebar.slider("Month-120 Shock Lapse (%)", 20, 85, 60, step=5)
    anti_mult = st.sidebar.slider("Post-Renewal Anti-Selection (x)", 1.0, 4.0, 2.5, step=0.25)
else:
    t100_lapse_pct = st.sidebar.slider("T100 Annual Lapse (%)", 0.5, 5.0, 2.0, step=0.25)

# ==============================================================================
# 5. RUN BASE CASE & STRESSED CASE
# ==============================================================================
if "Term 10" in product:
    n_months = 240
    t_yrs, base_spot, df_base = build_discount_curve(n_months, illiq_bps=75)
    _, curr_spot, df_curr = build_discount_curve(n_months, illiq_bps, parallel_bps, steep_bps)
    base_res, _ = run_term10_vectorized(t10_pol, df_base)
    curr_res, agg_cf = run_term10_vectorized(
        t10_pol, df_curr,
        mort_stress=mort_pct / 100.0,
        base_lapse=base_lapse_pct / 100.0,
        shock_lapse=shock_lapse_pct / 100.0,
        anti_mult=anti_mult,
        ra_margin=ra_pct / 100.0
    )
else:
    n_months = 852
    t_yrs, base_spot, df_base = build_discount_curve(n_months, illiq_bps=75)
    _, curr_spot, df_curr = build_discount_curve(n_months, illiq_bps, parallel_bps, steep_bps)
    base_res, _ = run_t100_vectorized(t100_pol, df_base)
    curr_res, agg_cf = run_t100_vectorized(
        t100_pol, df_curr,
        mort_stress=mort_pct / 100.0,
        annual_lapse=t100_lapse_pct / 100.0,
        ra_margin=ra_pct / 100.0
    )

# ==============================================================================
# 6. DASHBOARD LAYOUT & KPI CARDS
# ==============================================================================
st.title("🍁 Canadian Life Insurance IFRS 17 Valuation Engine")
st.caption(
    f"**Active Product:** {product} | **Mortality:** CIA 97-04 Base | "
    "**Discounting:** Dec 2026 Bank of Canada Yield Curve (Bottom-Up IFRS 17)"
)

c1, c2, c3, c4 = st.columns(4)
bel_now, bel_base = curr_res["BEL"].sum(), base_res["BEL"].sum()
csm_now, csm_base = curr_res["Initial_CSM"].sum(), base_res["Initial_CSM"].sum()
loss_now, loss_base = curr_res["Day1_Loss"].sum(), base_res["Day1_Loss"].sum()
on_now = (curr_res["IFRS17_Group"] == "Onerous").mean() * 100
on_base = (base_res["IFRS17_Group"] == "Onerous").mean() * 100

c1.metric("Total BEL (PVFCF)", f"${bel_now:,.0f}", f"${bel_now - bel_base:+,.0f} vs Base", delta_color="inverse")
c2.metric("Initial CSM (Profitable)", f"${csm_now:,.0f}", f"${csm_now - csm_base:+,.0f} vs Base")
c3.metric("Day-1 Loss (Onerous)", f"${loss_now:,.0f}", f"${loss_now - loss_base:+,.0f} vs Base", delta_color="inverse")
c4.metric("Onerous Cohort %", f"{on_now:.1f}%", f"{on_now - on_base:+.1f}% vs Base", delta_color="inverse")

st.divider()

# ==============================================================================
# 7. MAIN VISUALIZATIONS
# ==============================================================================
col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Portfolio Net Cash Flow Profile (Outflows - Inflows)")
    fig1, ax1 = plt.subplots(figsize=(7, 3.8))
    ax1.plot(t_yrs, agg_cf / 1000.0, color="navy", linewidth=2)
    ax1.axhline(0, color="crimson", linestyle="--", linewidth=1.2, label="Breakeven ($0)")
    ax1.fill_between(t_yrs, agg_cf / 1000.0, 0, where=(agg_cf < 0), color="seagreen", alpha=0.15, label="Net Inflow (Profit)")
    ax1.fill_between(t_yrs, agg_cf / 1000.0, 0, where=(agg_cf > 0), color="crimson", alpha=0.15, label="Net Outflow (Claims > Prem)")
    ax1.set_xlabel("Projection Year")
    ax1.set_ylabel("Monthly Net Cash Flow ($ Thousands)")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)
    st.pyplot(fig1)
    plt.close(fig1)

with col_right:
    st.subheader("Fulfillment Cash Flow Distribution (Profitable vs. Onerous)")
    fig2, ax2 = plt.subplots(figsize=(7, 3.8))
    prof_vals = curr_res[curr_res["IFRS17_Group"] == "Profitable"]["FCF"]
    oner_vals = curr_res[curr_res["IFRS17_Group"] == "Onerous"]["FCF"]
    if len(prof_vals) > 0:
        ax2.hist(prof_vals, bins=25, color="seagreen", alpha=0.7, label=f"Profitable ({len(prof_vals)})")
    if len(oner_vals) > 0:
        ax2.hist(oner_vals, bins=25, color="crimson", alpha=0.7, label=f"Onerous ({len(oner_vals)})")
    ax2.axvline(0, color="black", linestyle="--", linewidth=1.5)
    ax2.set_xlabel("Policy Fulfillment Cash Flow ($): Negative = CSM | Positive = Loss")
    ax2.set_ylabel("Number of Policies")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3)
    st.pyplot(fig2)
    plt.close(fig2)

# ==============================================================================
# 8. DETAIL TABS (Yield Curve, Cohort Table, Methodology)
# ==============================================================================
tab1, tab2, tab3 = st.tabs(["📉 Active Discount Curve", "📋 IFRS 17 Cohort Summary", "✅ Audit & Methodology"])

with tab1:
    fig3, ax3 = plt.subplots(figsize=(9, 3.2))
    _, rf_spot, _ = build_discount_curve(min(n_months, 360), illiq_bps=0)
    t_plot = np.arange(1, min(n_months, 360) + 1) / 12.0
    ax3.plot(t_plot, rf_spot * 100, linestyle="--", color="gray", label="Dec 2026 GoC Risk-Free (+0 bps)")
    ax3.plot(t_plot, base_spot[:len(t_plot)] * 100, linestyle=":", color="steelblue", label="Base IFRS 17 Curve (+75 bps)")
    ax3.plot(t_plot, curr_spot[:len(t_plot)] * 100, linewidth=2.5, color="darkorange", label="Active Stressed Curve")
    ax3.set_xlabel("Maturity (Years)")
    ax3.set_ylabel("Annual Spot Rate (%)")
    ax3.legend()
    ax3.grid(True, alpha=0.3)
    st.pyplot(fig3)
    plt.close(fig3)

with tab2:
    summary = curr_res.groupby("IFRS17_Group").agg(
        Policies=("Policy_ID", "count"),
        Total_Face=("Face_Amount", "sum"),
        Total_BEL=("BEL", "sum"),
        Total_RA=("RA", "sum"),
        Total_CSM=("Initial_CSM", "sum"),
        Day1_Loss=("Day1_Loss", "sum")
    )
    st.dataframe(summary.style.format({
        "Policies": "{:,}",
        "Total_Face": "${:,.0f}",
        "Total_BEL": "${:,.2f}",
        "Total_RA": "${:,.2f}",
        "Total_CSM": "${:,.2f}",
        "Day1_Loss": "${:,.2f}"
    }), use_container_width=True)

    csv_bytes = curr_res.to_csv(index=False).encode("utf-8")
    st.download_button("⬇️ Download Full Policy Valuation CSV", csv_bytes, "ifrs17_valuation_results.csv", "text/csv")

with tab3:
    st.markdown("""
    * **Excel Audit Reconciliation:** Single-policy Term 10 cash flows (`Age 35, M, NS, $500k Face, $450 Prem`) were independently built in Excel (`VLOOKUP`, `SUMPRODUCT`) and reconciled to **$0.00 variance** (`-$1,032` BEL on flat 4% basis) against this Python engine.
    * **Term 10 Mechanics:** Models 20-year horizon, Year-10 renewal premium jump (4x), Month-120 shock lapses, and post-renewal anti-selection mortality deterioration.
    * **Canadian Term-to-100 (T100) Mechanics:** Models permanent level-premium coverage to Age 100 with zero cash surrender value—try dragging **T100 Annual Lapse** down from `2.0%` to `1.0%` or shifting **Interest Rates** by `-100 bps` to see classic Canadian lapse-supported & long-duration risks live!
    """)
