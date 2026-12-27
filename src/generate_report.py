"""Generate the Zippto Night Owl submission PDF from the project's verified outputs.

Run from the repository root:
    python src/generate_report.py
Dependencies: pandas, numpy, pyarrow, matplotlib, reportlab
"""
from pathlib import Path
from xml.sax.saxutils import escape
import textwrap
import tempfile

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, LongTable, TableStyle,
    PageBreak, KeepTogether, Preformatted, Image
)

ROOT = Path.cwd()
R = ROOT / "reports"
RAW = ROOT / "data" / "raw"
OUT = R / "Zippto_Night_Owl_Report.pdf"
R.mkdir(exist_ok=True)

required = [
    "answer_table.csv", "unit_economics.csv", "experiment_results.csv",
    "randomisation_checks.csv", "city_balance.csv", "weekly_lift.csv",
    "novelty_test.csv", "treatment_compliance.csv"
]
missing = [str(R / f) for f in required if not (R / f).exists()]
if missing:
    raise FileNotFoundError("Run the analysis scripts first. Missing: " + ", ".join(missing))

answers = pd.read_csv(R / "answer_table.csv")
unit = pd.read_csv(R / "unit_economics.csv")
exp = pd.read_csv(R / "experiment_results.csv")
random = pd.read_csv(R / "randomisation_checks.csv")
balance = pd.read_csv(R / "city_balance.csv")
weekly = pd.read_csv(R / "weekly_lift.csv")
novel = pd.read_csv(R / "novelty_test.csv").iloc[0]
compliance = pd.read_csv(R / "treatment_compliance.csv")
raw = pd.read_csv(RAW / "orders.csv")
clean = pd.read_parquet(ROOT / "data" / "processed" / "clean_orders.parquet")

# Recompute the raw audit and verify the clean output.
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai", "hyderabad": "Hyderabad",
    "hyd": "Hyderabad", "gurugram": "Gurugram", "gurgaon": "Gurugram"
}
city_fixed = raw.city.str.strip().str.lower().map(city_map)
assert city_fixed.notna().all()
unique = raw.drop_duplicates("order_id")
non_test = unique[~unique.is_test]
counts = non_test.status.value_counts()
n_raw = len(raw)
n_unique = len(unique)
exact = int(raw.duplicated().sum())
duplicate_count = n_raw - n_unique
utc = int(raw.created_at.str.endswith("Z").sum())
city_changed = int(raw.city.ne(city_fixed).sum())
test_raw = int(raw.is_test.sum())
test_removed = int(unique.is_test.sum())
refund_count = int(counts.get("REFUNDED", 0))
cancel_count = int(counts.get("CANCELLED", 0))
assert len(clean) == int(counts["DELIVERED"])
assert clean.order_id.is_unique
assert clean.created_at_ist.notna().all()
assert clean.city.nunique() == 4
refund_ids = non_test.loc[non_test.status.eq("REFUNDED"), "order_id"].str.replace(r"-R$", "", regex=True)
assert refund_ids.isin(clean.order_id).all()
stores = pd.read_csv(RAW / "stores.csv")
store_check = clean.merge(stores[["store_id", "city"]], on="store_id", suffixes=("_order", "_store"), validate="many_to_one")
assert len(store_check) == len(clean)
assert store_check.city_order.eq(store_check.city_store).all()
post = clean[clean.since_launch]
night = post[post.is_night]
assert int(unit.orders.sum()) == len(post)
assert len(night) == int(unit.loc[unit.hour_band.eq("Night"), "orders"].sum())
fixed_cost = unit.store_cost.sum()
n_store_nights = int(stores.night_enabled.sum()) * 56
assert abs(fixed_cost - n_store_nights * 2300) < 0.01
night_dates = night.assign(night_date=night.created_at_ist.dt.normalize()).groupby(["store_id", "night_date"]).size()
zero_nights = n_store_nights - len(night_dates)
assert zero_nights >= 0
band = unit.groupby("hour_band").sum(numeric_only=True)
night_cm = band.loc["Night", "contribution_margin"] / band.loc["Night", "orders"]
day_cm = band.loc["Day", "contribution_margin"] / band.loc["Day", "orders"]
night_loss = band.loc["Night", "contribution_margin"]
repeat_night = night.groupby("customer_id").size().ge(2).mean() * 100

questions = [
    "Delivered orders after cleaning (16 weeks)",
    "Net GMV by city since launch, ranked",
    "Night share of post-launch orders",
    "AOV by night and day",
    "On-time delivery by night and day",
    "Fully loaded contribution margin per order",
    "City with most negative night contribution margin",
    "Night customer repeat rate",
    "Refunded GMV as a share of GMV",
    "Duplicate order rows removed",
    "Raw rows with UTC timestamps",
    "Night orders per assigned user and treatment lift"
]

# Presentation helpers.
INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#475569")
ACCENT = colors.HexColor("#4338CA")
TEAL = colors.HexColor("#0F766E")
PALE = colors.HexColor("#EEF2FF")
LINE = colors.HexColor("#DCE3ED")
WHITE = colors.white
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="Hero", fontName="Helvetica-Bold", fontSize=25, leading=28, textColor=INK, spaceAfter=10))
styles.add(ParagraphStyle(name="Section", fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=ACCENT, spaceBefore=7, spaceAfter=11))
styles.add(ParagraphStyle(name="Sub", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=INK, spaceBefore=8, spaceAfter=5))
styles.add(ParagraphStyle(name="BodyX", fontName="Helvetica", fontSize=10, leading=14, textColor=INK, spaceAfter=8))
styles.add(ParagraphStyle(name="SmallX", fontName="Helvetica", fontSize=8.2, leading=11, textColor=MUTED, spaceAfter=6))
styles.add(ParagraphStyle(name="CellX", fontName="Helvetica", fontSize=8.1, leading=10.1, textColor=INK))
styles.add(ParagraphStyle(name="CellHeadX", fontName="Helvetica-Bold", fontSize=8.1, leading=10, textColor=WHITE))
styles.add(ParagraphStyle(name="CodeX", fontName="Courier", fontSize=7.3, leading=9.0, textColor=INK))
W, H = A4
MARGIN = 1.8 * cm
WIDTH = W - 2 * MARGIN
story = []

def para(text, style="BodyX"):
    return Paragraph(text, styles[style])

def txt(value, style="CellX"):
    return para(escape(str(value)).replace("\n", "<br/>"), style)

def add(text, style="BodyX"):
    story.append(para(text, style))

def section(title):
    story.append(Paragraph(escape(title), styles["Section"]))

def sub(title):
    story.append(Paragraph(escape(title), styles["Sub"]))

def fmt(value, decimals=2):
    if pd.isna(value):
        return "N/A"
    return f"{float(value):,.{decimals}f}"

def pval(value):
    return "<0.001" if value < 0.001 else f"{value:.4f}"

def table(rows, widths=None, size=None):
    body = [[txt(cell, "CellHeadX" if i == 0 else "CellX") for cell in row]
            for i, row in enumerate(rows)]
    t = LongTable(body, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), INK),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [WHITE, PALE]),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("LEFTPADDING", (0,0), (-1,-1), 5),
        ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ("TOPPADDING", (0,0), (-1,-1), 6),
        ("BOTTOMPADDING", (0,0), (-1,-1), 6),
        ("LINEBELOW", (0,0), (-1,0), 0.5, LINE)
    ]))
    story.extend([t, Spacer(1, 9)])

def chart(path, width=WIDTH, height=6.3*cm):
    story.extend([Image(str(path), width=width, height=height), Spacer(1, 8)])

def code_block(s, maxlen=83):
    lines = []
    for line in str(s).splitlines():
        lines.extend(textwrap.wrap(line, width=maxlen,
                                   replace_whitespace=False,
                                   drop_whitespace=False) or [""])
    return Preformatted("\n".join(lines), styles["CodeX"])

def question_record(number, title, answer, query):
    label = para("Answer", "Sub")
    qlabel = para("SQL query", "Sub")
    rec = Table([
        [label, code_block(answer, 80)],
        [qlabel, code_block(query, 80)]
    ], colWidths=[1.8*cm, WIDTH-1.8*cm], hAlign="LEFT")
    rec.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (0,-1), PALE),
        ("BOX", (0,0), (-1,-1), .5, LINE),
        ("INNERGRID", (0,0), (-1,-1), .5, LINE),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("TOPPADDING", (0,0), (-1,-1), 7),
        ("BOTTOMPADDING", (0,0), (-1,-1), 7)
    ]))
    story.append(KeepTogether([
        para(f"Q{number}. {escape(title)}", "Sub"), rec, Spacer(1, 9)
    ]))

def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, 1.2*cm, W-MARGIN, 1.2*cm)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(MARGIN, 0.75*cm, "Zippto | Night Owl Intelligence")
    canvas.drawRightString(W-MARGIN, 0.75*cm, f"Page {doc.page}")
    canvas.restoreState()

def metric(name):
    return exp.loc[exp.metric.str.contains(name, regex=False)].iloc[0]

freq = metric("Night orders per assigned user")
conversion = metric("Night conversion")
aov = metric("Night AOV")
variable = metric("Variable margin per assigned user")
loaded = metric("Fully loaded margin")
first_lift = weekly.iloc[0].lift_pct
last_lift = weekly.iloc[-1].lift_pct

# First page: one-page CFO memo.
add("ZIPPTO  /  DATA ANALYTICS CASE STUDY", "SmallX")
add("Night Owl Intelligence", "Hero")
add("CFO decision memo | 27 December 2026", "Sub")
add("Decision: stop the blanket night delivery-fee waiver. Retain night delivery as a selective, time-bound optimization pilot rather than immediately expanding it.")
sub("Three pieces of evidence")
add(f"<b>1. Night delivery loses money on a fully loaded basis.</b> Night contribution is INR {fmt(night_cm)} per order versus INR {fmt(day_cm)} in the day. Post-launch night contribution totals INR {fmt(night_loss,0)} after all scheduled night store costs. Hyderabad is the weakest city.")
add(f"<b>2. Free delivery buys frequency, not sufficiently profitable growth.</b> Orders per assigned user rise {fmt(freq.lift_pct)}% (difference {fmt(freq.difference,4)}, 95% CI {fmt(freq.ci_95_lower,4)} to {fmt(freq.ci_95_upper,4)}). But variable contribution per assigned user falls INR {fmt(abs(variable.difference))} (95% CI {fmt(variable.ci_95_lower)} to {fmt(variable.ci_95_upper)}). Conversion and AOV effects are not statistically significant.")
add(f"<b>3. The lift fades.</b> Week-one treatment lift is {fmt(first_lift)}%, declining to {fmt(last_lift)}% by week eight. The night repeat rate is {fmt(repeat_night)}%, but repeat behaviour among adopters is not evidence that the waiver caused a habit.")
sub("Recommended actions")
add("End the blanket subsidy. Test targeted basket thresholds, smaller incentives and operational changes in cities with comparatively better night economics. Reassess store hours and cost structure in weaker cities. Require positive incremental variable contribution per assigned user, improving fully loaded night margin, and stable service quality before expansion.")
sub("Risks and decision guardrails")
add("Only eight post-launch weeks are observed; long-run retention and seasonal demand remain uncertain. The randomized experiment identifies the effect of fee assignment, not the causal effect of launching night delivery. City differences are descriptive. The supplied cost formula does not explicitly deduct refunds from contribution revenue; refund sensitivity should be monitored.")
add("Scope: delivered, cleaned orders; 00:00–04:00 IST; launch 28 September 2026; post-launch observation through 22 November 2026.", "SmallX")

story.append(PageBreak())

# M1
section("1 | Data quality and analytical scope")
add("The raw file contains mixed timestamp representations, city aliases, duplicate events, test records, cancelled orders and separate negative refund records. Cleaning converts all timestamps to IST and standardizes city before canonical deduplication. Each delivered order remains a single analytical record.")
audit_rows = [
    ["Issue / stage", "Affected records", "Fix and validation"],
    ["Raw order rows", f"{n_raw:,}", "Initial source count"],
    ["Exact duplicates", f"{exact:,}", "Removed as part of canonical deduplication"],
    ["Additional duplicate representations", f"{duplicate_count-exact:,}", "Canonical city and IST timestamp reveal same business event"],
    ["Total duplicates", f"{duplicate_count:,}", f"{n_unique:,} unique order IDs after removal"],
    ["UTC raw rows", f"{utc:,}", "Converted UTC +05:30 to IST before filtering"],
    ["City aliases / formatting", f"{city_changed:,}", f"{raw.city.nunique()} raw labels standardized to 4 cities"],
    ["Test rows", f"{test_raw:,} raw; {test_removed:,} unique", f"Excluded after deduplication; {len(non_test):,} non-test events"],
    ["Cancelled orders", f"{cancel_count:,} unique non-test", "Excluded from delivered-order metrics"],
    ["Refund rows", f"{refund_count:,} unique non-test", "Linked by original order ID; converted to positive refund amount; zero unmatched"],
    ["Missing promo code", f"{raw.promo_code.isna().sum():,} raw", "Legitimate no-promotion records retained"],
    ["Missing delivered duration", f"{raw.delivered_minutes.isna().sum():,} raw", f"{clean.delivered_minutes.isna().sum():,} missing among delivered orders"],
    ["Final delivered orders", f"{len(clean):,}", "Unique IDs; valid IST timestamps; city agrees with store dimension"]
]
table(audit_rows, [4.2*cm, 3.2*cm, WIDTH-7.4*cm])
sub("Record-count reconciliation")
add(f"{n_raw:,} raw rows - {duplicate_count:,} duplicate representations - {test_removed:,} unique test rows - {cancel_count:,} cancelled rows - {refund_count:,} separate refund events = <b>{len(clean):,} delivered orders.</b>")
add("Refund rows are not lost: amounts are attached to the original delivered order, so net GMV and refund-rate calculations reconcile without counting refunds as orders.")
add("After launch there are {:,} delivered orders, including {:,} night orders ({:.2f}%).".format(len(post), len(night), 100*len(night)/len(post)))

story.append(PageBreak())
section("2 | Unit economics")
add("Supplied cost model: net revenue = 22% x (gross GMV - discount) + delivery fee. Contribution = net revenue - rider cost - packaging cost - allocated fixed night-store cost. Rider cost varies by IST hour; packaging is INR 7 per order.")
add(f"Fixed night cost: {stores.night_enabled.sum()} enabled stores x 56 nights x INR 2,300 = <b>INR {fmt(fixed_cost,0)}</b>. The store-night calendar accounts for {n_store_nights:,} store-nights including zero-order store-nights ({zero_nights} observed). The revenue model follows the supplied cost sheet; refunds are separately reflected in net GMV and refund rates.")
cols = ["orders", "gmv", "discounts", "net_revenue", "rider_cost", "packaging_cost", "store_cost", "contribution_margin"]
def econ_row(name, u):
    n = u["orders"]
    return [name, fmt(n,0), *[fmt(u[col]/n,1) for col in cols[1:]]]
econ_head = ["Band / City", "Orders", "GMV", "Disc.", "Revenue", "Rider", "Pack.", "Store", "CM"]
widths = [3.2*cm, 1.6*cm] + [(WIDTH-4.8*cm)/7]*7
sub("Day / night margin bridge (INR per order)")
table([econ_head]+[econ_row(name, band.loc[name]) for name in ["Day","Night"]], widths)
sub("City and hour-band economics (INR per order)")
rows = [econ_head]
for _, u in unit.sort_values(["city","hour_band"]).iterrows():
    rows.append(econ_row(f"{u.city} / {u.hour_band}", u))
table(rows, widths)

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    fig, ax = plt.subplots(figsize=(8.0, 3.15))
    pivot = unit.assign(cm=unit.contribution_margin/unit.orders).pivot(
        index="city", columns="hour_band", values="cm")
    pivot[["Day","Night"]].plot(kind="bar", ax=ax, color=["#14B8A6","#6366F1"], width=.72)
    ax.axhline(0, color="#334155", lw=1)
    ax.set_ylabel("Contribution (INR / order)")
    ax.set_xlabel("")
    ax.set_xticklabels(ax.get_xticklabels(), rotation=0)
    ax.legend(frameon=False)
    ax.spines[["top","right"]].set_visible(False)
    fig.tight_layout()
    path = tmp/"city_margin.png"
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    chart(path, height=6.3*cm)

    story.append(PageBreak())
    section("3 | Answers and reproducible SQL")
    add("The following answer records are generated from the 12 executed SQL queries. Views are defined in sql/analysis.sql; the runner exports the query and its answer.")
    for _, row in answers.sort_values("question").iterrows():
        number = int(row.question)
        question_record(number, questions[number-1], row.answer, row.query)

    story.append(PageBreak())
    section("4 | Randomized experiment readout")
    add("Analysis unit: assigned customer. All 42,000 assigned customers, including zero-night-order users, are retained (intention-to-treat). Conversion uses a two-proportion z-test; frequency and per-user variable margin use Welch comparisons. AOV and fully loaded margin per order use ratios of totals with customer-cluster delta-method uncertainty.")
    sub("Randomisation and pre-treatment balance")
    table([["Check","p-value","Interpretation"]]+[
        [r.check, pval(r.p_value), "No evidence of imbalance at 5%" if r.p_value>=.05 else "Investigate imbalance"]
        for _,r in random.iterrows()
    ], [6.2*cm, 2.0*cm, WIDTH-8.2*cm])
    add("These checks support, but do not prove, successful randomization. Compliance is complete in the observed night orders: the treatment pays no delivery fee and control pays the standard fee.")
    sub("Assignment-group comparison")
    exp_rows = [["Metric","Free","Control","Diff.","95% CI (difference)","p-value"]]
    for _, r in exp.iterrows():
        exp_rows.append([r.metric, fmt(r.free_delivery,3),fmt(r.control,3),fmt(r.difference,3),
                         f"{fmt(r.ci_95_lower,3)} to {fmt(r.ci_95_upper,3)}", pval(r.p_value)])
    table(exp_rows, [5.4*cm,1.7*cm,1.7*cm,1.8*cm,WIDTH-12.5*cm,1.9*cm])
    add("Frequency increases significantly; conversion and basket AOV show no significant differences. The experiment's variable contribution per assigned user falls materially. Fully loaded group margin allocates existing store-night costs by orders and is an accounting comparison, not an incremental treatment cost estimate.")
    sub("Treatment compliance")
    table([["Group","Night orders","Average delivery fee","Fee-free share (%)"]]+[
        [r.experiment_group,fmt(r.orders,0),fmt(r.avg_delivery_fee),fmt(r.free_delivery_pct)]
        for _,r in compliance.iterrows()
    ], [4.2*cm,3.0*cm,4.0*cm,WIDTH-11.2*cm])

    story.append(PageBreak())
    sub("Novelty and persistence")
    fig, ax = plt.subplots(figsize=(8,3.2))
    ax.plot(range(1,len(weekly)+1),weekly.lift_pct,marker="o",color="#4338CA",lw=2.5)
    ax.axhline(0, color="#334155", lw=.9, ls="--")
    ax.set_xticks(range(1,len(weekly)+1))
    ax.set_xlabel("Week since launch")
    ax.set_ylabel("Treatment lift (%)")
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y", alpha=.25)
    fig.tight_layout()
    path = tmp/"novelty.png"
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    chart(path, height=6.4*cm)
    add(f"The treatment lift drops from {fmt(first_lift)}% in week one to {fmt(last_lift)}% in week eight. The customer-level change in treatment effect (last two weeks versus first two weeks) is {fmt(novel.difference,5)} orders per assigned user (95% CI {fmt(novel.ci_95_lower,5)} to {fmt(novel.ci_95_upper,5)}; p {escape(pval(novel.p_value))}). This is consistent with declining novelty, not enduring uplift.")
    add("Threats to interpretation: only eight weeks, possible spillovers or interactions between users, selection into night use, and uncertainty in cost assumptions. Lack of statistical significance does not prove zero effect. Conditional AOV is a ratio-policy outcome, not proof that the same customers change basket size.")

    story.append(PageBreak())
    section("5 | Bonus analyses")
    bonus_req = ["spillover_cohorts.csv","adjusted_spillover.csv","daytime_itt.csv",
                 "forecast_backtest.csv","weekly_forecast.csv","night_forecast.csv","night_demand_actual.csv"]
    if all((R / f).exists() for f in bonus_req):
        cohorts = pd.read_csv(R/"spillover_cohorts.csv")
        adjusted = pd.read_csv(R/"adjusted_spillover.csv").iloc[0]
        itt = pd.read_csv(R/"daytime_itt.csv").iloc[0]
        scores = pd.read_csv(R/"forecast_backtest.csv")
        forecast = pd.read_csv(R/"night_forecast.csv")
        weekly_fc = pd.read_csv(R/"weekly_forecast.csv")
        actual = pd.read_csv(R/"night_demand_actual.csv")
        sub("Daytime behaviour of night customers")
        table([["Cohort","Customers","Pre-launch day orders/user","Post-launch day orders/user","Change"]]+[
            [r.cohort,fmt(r.customers,0),fmt(r.pre_day_orders_per_user,3),fmt(r.post_day_orders_per_user,3),fmt(r.change_in_day_orders,3)]
            for _,r in cohorts.iterrows()
        ], [4.0*cm,2.1*cm,3.4*cm,3.4*cm,WIDTH-12.9*cm])
        add(f"Adjusted association after controlling for baseline day orders and city: {fmt(adjusted.adjusted_association,4)} post-launch day orders per user (95% CI {fmt(adjusted.ci_lower,4)} to {fmt(adjusted.ci_upper,4)}; p {escape(pval(adjusted.p_value))}). Night adoption is observational and this estimate is not causal.")
        add(f"The randomized fee-waiver impact on daytime orders is {fmt(itt.difference,4)} per assigned user (95% CI {fmt(itt.ci_lower,4)} to {fmt(itt.ci_upper,4)}; p {escape(pval(itt.p_value))}). This directly evaluates spillover from assignment, rather than selection into night use.")
        sub("Four-week demand forecast")
        chosen = str(scores.iloc[0].model)
        add(f"Daily demand forecasts use rolling-origin seven-day backtests, comparing seasonal naive, weekday average and Holt-Winters. Lowest-MAE model: <b>{escape(chosen)}</b>. Predictions are from the dataset cutoff, not observed December orders.")
        table([["Model","MAE (orders)","RMSE (orders)"]]+[
            [r.model,fmt(r.mae,2),fmt(r.rmse,2)] for _,r in scores.iterrows()
        ], [8.0*cm,4.1*cm,WIDTH-12.1*cm])
        table([["Forecast week","Expected night orders"]]+[
            [str(r.week)[:10],fmt(r.forecast_orders,0)] for _,r in weekly_fc.iterrows()
        ], [8.0*cm,WIDTH-8.0*cm])
        fig, ax = plt.subplots(figsize=(8,3.15))
        dates = pd.to_datetime(forecast.date)
        ax.plot(pd.to_datetime(actual.date),actual.orders,color="#0F766E",label="Actual")
        ax.plot(dates,forecast.forecast,color="#4338CA",ls="--",label="Forecast")
        ax.fill_between(dates,forecast.lower_band,forecast.upper_band,color="#6366F1",alpha=.17,label="Approx. 90% residual band")
        ax.set_ylabel("Night orders / day")
        ax.spines[["top","right"]].set_visible(False)
        ax.legend(frameon=False,fontsize=8)
        fig.autofmt_xdate()
        fig.tight_layout()
        path = tmp/"forecast.png"
        fig.savefig(path,dpi=180,bbox_inches="tight")
        plt.close(fig)
        chart(path,height=6.5*cm)
        add("Only 56 daily observations are available. The residual bands are exploratory and may not be calibrated for a full four-week horizon. Forecasts assume the operational and fee regime remains comparable.")
    else:
        add("Bonus datasets were not found. Run src/bonus_analysis.py and regenerate this report before submission.")
    sub("Ask the Data")
    add("The accompanying dashboard includes a constrained natural-language-to-SQL chat. It recognizes approved metrics and filters, executes parameterized queries against the analytical dataset and exposes the calculation. It is a deterministic analytics assistant, not an unrestricted generative model.")

    story.append(PageBreak())
    section("6 | AI judgment and reproducibility")
    add("<b>Where AI helped:</b> ChatGPT assisted with data-cleaning strategy, Python and SQL scaffolding, experiment design, statistical interpretation, dashboard code, forecasting and report drafting.")
    add("<b>Verification:</b> I executed the scripts locally, reproduced the delivered-order and duplicate counts, compared SQL answers against independent calculation checkpoints, validated the complete 42,000-user experiment denominator, reconciled all 896 store-nights and checked dashboard KPIs against the SQL outputs.")
    add("<b>One place AI was wrong:</b> The generic relative-lift calculation in the AI-assisted novelty test generated a misleading -565.75% because the control group's change was close to zero. The correct business interpretation is the absolute difference of -0.04439 night orders per assigned user, with a confidence interval of -0.05579 to -0.03299. The relative percentage is excluded from the decision.")
    add("<b>Limits:</b> AI suggestions were not treated as ground truth. The data and supplied cost-sheet definitions determine the metrics. Observational comparisons are not presented as randomized evidence. The candidate should review every output and the wording of this disclosure before submission.")
    sub("Repository and dashboard")
    add("Reproduce in order: src/clean_data.py; src/run_analysis.py; src/experiment_analysis.py; src/prepare_dashboard_data.py; src/bonus_analysis.py; src/generate_report.py. Launch the dashboard with streamlit run app.py. SQL definitions and all 12 answer queries are in sql/analysis.sql.")
    add("The dashboard provides city, week, hour-band and treatment-group filters, city-to-store-to-hour drill-down, contribution bridge, experiment results and forecasts. Experiment panels deliberately retain the entire randomized cohort rather than inheriting operational filters.")
    sub("Sources")
    add("Zippto Night Owl dataset v1.1: orders.csv, customers.csv, experiment_assignment.csv, stores.csv, riders.csv, cost_sheet.json, cost_rider_by_hour.csv, README.md and questions.md. All reported findings are computed from these supplied files and the derived analytical outputs.")

    doc = SimpleDocTemplate(
        str(OUT), pagesize=A4, rightMargin=MARGIN, leftMargin=MARGIN,
        topMargin=1.65*cm, bottomMargin=1.55*cm,
        title="Zippto Night Owl Intelligence", author="Project candidate"
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)

print("Report generated:", OUT)
print("Review the PDF and AI-disclosure text before submission.")
