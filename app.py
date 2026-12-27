import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from src.ask_data import ask_data

st.set_page_config(
    page_title="Zippto | Night Owl Intelligence",
    page_icon="🌙",
    layout="wide"
)

st.markdown("""
<style>
[data-testid="stMetric"] {
    background: rgba(99, 102, 241, 0.08);
    border: 1px solid rgba(99, 102, 241, 0.25);
    border-radius: 12px;
    padding: 18px;
}

[data-testid="stMetricValue"] {
    font-weight: 700;
    font-size: 28px;
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
}
</style>
""", unsafe_allow_html=True)

COLORS = {
    "Night": "#6366F1",
    "Day": "#14B8A6"
}

@st.cache_data
def load_data():
    df = pd.read_parquet(
        "data/processed/dashboard_data.parquet"
    )
    df["week"] = pd.to_datetime(df["week"]).dt.strftime(
        "%Y-%m-%d"
    )
    return df

df = load_data()

st.title("🌙 Zippto | Night Owl Intelligence")
st.caption(
    "Executive analytics • 28 September – 22 November 2026"
)

# Sidebar filters
st.sidebar.header("Dashboard Filters")

cities = st.sidebar.multiselect(
    "City",
    sorted(df["city"].unique()),
    default=sorted(df["city"].unique())
)

bands = st.sidebar.multiselect(
    "Hour band",
    ["Day", "Night"],
    default=["Day", "Night"]
)

weeks = st.sidebar.multiselect(
    "Week starting",
    sorted(df["week"].unique()),
    default=sorted(df["week"].unique())
)

groups = st.sidebar.multiselect(
    "Experiment group",
    sorted(df["experiment_group"].dropna().unique()),
    default=sorted(
        df["experiment_group"].dropna().unique()
    )
)

filtered = df[
    df["city"].isin(cities)
    & df["hour_band"].isin(bands)
    & df["week"].isin(weeks)
    & df["experiment_group"].isin(groups)
].copy()

if filtered.empty:
    st.warning("No orders match the selected filters.")
    st.stop()

def summary(data, columns):

    result = data.groupby(columns, as_index=False).agg(
        orders=("customer_key", "size"),
        gmv=("gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        margin=("contribution_margin", "sum"),
        on_time=("on_time", "mean")
    )

    result["aov"] = result["gmv"] / result["orders"]
    result["margin_per_order"] = (
        result["margin"] / result["orders"]
    )
    result["on_time_pct"] = result["on_time"] * 100

    return result


# Executive KPIs
# Executive KPIs
orders = len(filtered)

repeat_rate = (
    filtered.groupby("customer_key")
    .size()
    .ge(2)
    .mean() * 100
)

row1 = st.columns(4)

row1[0].metric("Delivered Orders", f"{orders:,}")
row1[1].metric("Gross GMV", f"₹{filtered['gmv'].sum():,.0f}")
row1[2].metric("Net GMV", f"₹{filtered['net_gmv'].sum():,.0f}")
row1[3].metric("Average Order Value", f"₹{filtered['gmv'].mean():,.2f}")

row2 = st.columns(4)

row2[0].metric(
    "Contribution / Order",
    f"₹{filtered['contribution_margin'].mean():,.2f}"
)

row2[1].metric("Repeat Rate", f"{repeat_rate:.2f}%")

row2[2].metric(
    "On-Time Delivery",
    f"{filtered['on_time'].mean() * 100:.2f}%"
)

row2[3].metric(
    "Refund Rate",
    f"{filtered['refund_amount'].sum() / filtered['gmv'].sum() * 100:.2f}%"
)

st.caption("Repeat rate is calculated among customers within the selected filters.")

overview, economics, experiment, drilldown, bonus, ask = st.tabs([
    "Executive Overview",
    "Unit Economics",
    "A/B Experiment",
    "Operational Drill-down",
    "Behaviour & Forecast",
    "Ask Zippto"
])

with overview:

    weekly = summary(filtered, ["week", "hour_band"])

    left, right = st.columns(2)

    with left:
        fig = px.line(
            weekly,
            x="week",
            y="orders",
            color="hour_band",
            markers=True,
            color_discrete_map=COLORS,
            title="Weekly Order Volume"
        )
        st.plotly_chart(fig, use_container_width=True)

    with right:
        fig = px.line(
            weekly,
            x="week",
            y="margin_per_order",
            color="hour_band",
            markers=True,
            color_discrete_map=COLORS,
            title="Weekly Contribution per Order"
        )
        fig.add_hline(y=0, line_dash="dash")
        st.plotly_chart(fig, use_container_width=True)

    cities_summary = summary(
        filtered, ["city", "hour_band"]
    )

    fig = px.bar(
        cities_summary,
        x="city",
        y="margin_per_order",
        color="hour_band",
        barmode="group",
        color_discrete_map=COLORS,
        title="Contribution Margin per Order by City"
    )

    fig.add_hline(y=0, line_dash="dash")

    st.plotly_chart(fig, use_container_width=True)


with economics:

    st.subheader("Contribution Margin Bridge")

    revenue = filtered["net_revenue"].mean()
    rider = filtered["rider_cost"].mean()
    packaging = filtered["packaging_cost"].mean()
    store = filtered["allocated_store_cost"].mean()

    fig = go.Figure(go.Waterfall(
        x=[
            "Net Revenue",
            "Rider Cost",
            "Packaging",
            "Store Cost",
            "Contribution"
        ],
        measure=[
            "relative",
            "relative",
            "relative",
            "relative",
            "total"
        ],
        y=[
            revenue,
            -rider,
            -packaging,
            -store,
            0
        ],
        increasing={"marker": {"color": "#14B8A6"}},
        decreasing={"marker": {"color": "#EF4444"}},
        totals={"marker": {"color": "#6366F1"}}
    ))

    fig.update_layout(yaxis_title="INR per order")

    st.plotly_chart(fig, use_container_width=True)

    st.subheader("City-Level Economics")

    econ = summary(filtered, ["city", "hour_band"])

    st.dataframe(
        econ.round(2),
        use_container_width=True,
        hide_index=True
    )

    st.caption(
        "Store costs are allocated across each store-night's "
        "orders. All 896 store-nights incurred costs; none had "
        "zero orders."
    )


with experiment:

    st.subheader("Randomised Free-Delivery Experiment")

    st.info(
        "This experiment view uses all 42,000 assigned customers "
        "and is independent of the dashboard filters."
    )

    a, b, c = st.columns(3)

    a.metric("Frequency Lift", "+14.85%")
    b.metric("Variable Margin Change", "−30.96%")
    c.metric("Final Week Lift", "−0.03%")

    lift = pd.read_csv("reports/weekly_lift.csv")

    fig = px.line(
        lift,
        x="week",
        y="lift_pct",
        markers=True,
        title="Weekly Treatment Lift — Novelty Effect"
    )

    fig.add_hline(y=0, line_dash="dash")

    st.plotly_chart(fig, use_container_width=True)

    results = pd.read_csv(
        "reports/experiment_results.csv"
    )

    results["p_value"] = results["p_value"].apply(
        lambda x: "<0.001" if x < 0.001 else f"{x:.4f}"
    )

    st.dataframe(
        results.round(4),
        use_container_width=True,
        hide_index=True
    )

    st.subheader("Randomisation Checks")

    st.dataframe(
        pd.read_csv("reports/randomisation_checks.csv"),
        use_container_width=True,
        hide_index=True
    )

    st.warning(
        "The frequency benefit fades over time, while the "
        "free-delivery group generates significantly lower "
        "variable contribution margin per assigned customer."
    )


with drilldown:

    st.subheader("City → Store → Hour")

    selected_city = st.selectbox(
        "Drill down into city",
        sorted(filtered["city"].unique())
    )

    city_data = filtered[
        filtered["city"] == selected_city
    ]

    store_options = ["All stores"] + sorted(
        city_data["store_id"].unique()
    )

    selected_store = st.selectbox(
        "Drill down into store",
        store_options
    )

    if selected_store != "All stores":
        city_data = city_data[
            city_data["store_id"] == selected_store
        ]

    store_summary = summary(
        city_data, ["store_id", "hour_band"]
    )

    st.dataframe(
        store_summary.round(2),
        use_container_width=True,
        hide_index=True
    )

    hourly = summary(city_data, ["hour"])

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            hourly,
            x="hour",
            y="orders",
            title="Orders by Hour (IST)"
        )

        st.plotly_chart(fig, use_container_width=True)

    with right:
        fig = px.bar(
            hourly,
            x="hour",
            y="margin_per_order",
            title="Contribution per Order by Hour"
        )

        fig.add_hline(y=0, line_dash="dash")

        st.plotly_chart(fig, use_container_width=True)

    st.download_button(
        "Download selected store summary",
        store_summary.to_csv(index=False),
        file_name="store_summary.csv",
        mime="text/csv"
    )
with bonus:

    st.subheader("Daytime Spillover")

    cohorts = pd.read_csv(
        "reports/spillover_cohorts.csv"
    )

    fig = px.bar(
        cohorts,
        x="cohort",
        y=[
            "pre_day_orders_per_user",
            "post_day_orders_per_user"
        ],
        barmode="group",
        title="Daytime Orders Before and After Launch"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.dataframe(
        cohorts.round(4),
        hide_index=True,
        use_container_width=True
    )

    st.subheader("Randomised Impact on Daytime Demand")

    st.dataframe(
        pd.read_csv("reports/daytime_itt.csv").round(5),
        hide_index=True,
        use_container_width=True
    )

    st.caption(
        "Night adoption is observational; the randomized "
        "fee-waiver comparison offers stronger causal evidence."
    )

    st.divider()

    st.subheader("Four-Week Night Demand Forecast")

    actual = pd.read_csv("reports/night_demand_actual.csv")
    forecast = pd.read_csv("reports/night_forecast.csv")

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=actual["date"],
        y=actual["orders"],
        name="Actual demand",
        line=dict(color="#14B8A6")
    ))

    fig.add_trace(go.Scatter(
        x=forecast["date"],
        y=forecast["lower_band"],
        line=dict(width=0),
        showlegend=False
    ))

    fig.add_trace(go.Scatter(
        x=forecast["date"],
        y=forecast["upper_band"],
        fill="tonexty",
        fillcolor="rgba(99,102,241,0.2)",
        line=dict(width=0),
        name="Approximate 90% uncertainty band"
    ))

    fig.add_trace(go.Scatter(
        x=forecast["date"],
        y=forecast["forecast"],
        name="Forecast",
        line=dict(color="#6366F1", dash="dash")
    ))

    st.plotly_chart(fig, use_container_width=True)

    st.caption(
        "Exploratory forecast based on eight weeks of "
        "post-launch demand. Uncertainty bands are empirical."
    )

    st.dataframe(
        pd.read_csv("reports/weekly_forecast.csv").round(0),
        hide_index=True,
        use_container_width=True
    )

    st.subheader("Forecast Model Validation")

    st.dataframe(
        pd.read_csv("reports/forecast_backtest.csv").round(3),
        hide_index=True,
        use_container_width=True
    )

with ask:

    st.subheader("Ask Zippto")

    st.caption(
        "Natural-language analytics with transparent, "
        "validated SQL calculations."
    )

    st.markdown("""
    **Try asking:**
    - Which city has the worst night margin?
    - Compare night and day AOV.
    - What is the repeat rate in Bengaluru at night?
    - What is the refund rate in Mumbai in week 4?
    - What is the experiment lift?
    - What is the four-week forecast?
    """)

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    question = st.chat_input(
        "Ask a question about Zippto..."
    )

    if question:

        message, result, query = ask_data(question, df)

        st.session_state.chat_history.append({
            "question": question,
            "message": message,
            "result": result,
            "query": query
        })

    for item in st.session_state.chat_history:

        with st.chat_message("user"):
            st.write(item["question"])

        with st.chat_message("assistant"):
            st.write(item["message"])

            if item["result"] is not None:
                st.dataframe(
                    item["result"],
                    hide_index=True,
                    use_container_width=True
                )

            if item["query"]:
                with st.expander("View calculation"):
                    st.code(item["query"], language="sql")