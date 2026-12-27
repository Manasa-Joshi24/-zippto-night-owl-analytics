import re
import duckdb
import pandas as pd
import numpy as np

from pathlib import Path
from scipy import stats
import statsmodels.formula.api as smf
from statsmodels.tsa.holtwinters import ExponentialSmoothing

Path("reports").mkdir(exist_ok=True)

con = duckdb.connect()

sql = Path("sql/analysis.sql").read_text(encoding="utf-8")

con.execute(
    re.split(r"^-- Q\d+\s*$", sql, flags=re.M)[0]
)

# =========================================
# BONUS 1: DAYTIME SPILLOVER
# =========================================

users = con.execute("""
SELECT
    a.customer_id,
    a.experiment_group,
    c.city,

    COUNT(o.order_id) FILTER (
        WHERE NOT o.since_launch AND NOT o.is_night
    ) AS pre_day_orders,

    COUNT(o.order_id) FILTER (
        WHERE o.since_launch AND NOT o.is_night
    ) AS post_day_orders,

    COUNT(o.order_id) FILTER (
        WHERE o.since_launch AND o.is_night
    ) AS night_orders

FROM assignments a

LEFT JOIN read_csv_auto('data/raw/customers.csv') c
    ON a.customer_id = c.customer_id

LEFT JOIN economics o
    ON a.customer_id = o.customer_id

GROUP BY a.customer_id, a.experiment_group, c.city
""").df()

users["night_adopter"] = (
    users["night_orders"] > 0
).astype(int)

users["cohort"] = np.where(
    users["night_adopter"] == 1,
    "Night customers",
    "Non-night customers"
)

users["day_orders_change"] = (
    users["post_day_orders"] - users["pre_day_orders"]
)

cohorts = users.groupby("cohort").agg(
    customers=("customer_id", "count"),
    pre_day_orders_per_user=("pre_day_orders", "mean"),
    post_day_orders_per_user=("post_day_orders", "mean"),
    change_in_day_orders=("day_orders_change", "mean")
).reset_index()

print("\nDAYTIME CUSTOMER BEHAVIOUR")
print(cohorts.round(4).to_string(index=False))

cohorts.to_csv("reports/spillover_cohorts.csv", index=False)

# Adjust for pre-launch behaviour and city
model = smf.ols(
    "post_day_orders ~ night_adopter + pre_day_orders + C(city)",
    data=users
).fit(cov_type="HC3")

confidence = model.conf_int().loc["night_adopter"]

adjusted = pd.DataFrame([{
    "adjusted_association": model.params["night_adopter"],
    "ci_lower": confidence.iloc[0],
    "ci_upper": confidence.iloc[1],
    "p_value": model.pvalues["night_adopter"]
}])

print("\nADJUSTED ASSOCIATION")
print(adjusted.to_string(index=False))

adjusted.to_csv(
    "reports/adjusted_spillover.csv", index=False
)

# Experimental impact on daytime orders
free = users.loc[
    users["experiment_group"] == "free_delivery",
    "post_day_orders"
]

control = users.loc[
    users["experiment_group"] == "control",
    "post_day_orders"
]

difference = free.mean() - control.mean()

se = np.sqrt(
    free.var(ddof=1) / len(free)
    + control.var(ddof=1) / len(control)
)

test = stats.ttest_ind(free, control, equal_var=False)

itt = pd.DataFrame([{
    "free_delivery": free.mean(),
    "control": control.mean(),
    "difference": difference,
    "ci_lower": difference - 1.96 * se,
    "ci_upper": difference + 1.96 * se,
    "p_value": test.pvalue
}])

print("\nEXPERIMENTAL DAYTIME SPILLOVER")
print(itt.round(5).to_string(index=False))

itt.to_csv("reports/daytime_itt.csv", index=False)

# =========================================
# BONUS 2: FOUR-WEEK DEMAND FORECAST
# =========================================

daily = con.execute("""
SELECT
    CAST(created_at_ist AS DATE) AS date,
    COUNT(*) AS orders
FROM post_launch
WHERE is_night
GROUP BY date
ORDER BY date
""").df()

daily["date"] = pd.to_datetime(daily["date"])

series = (
    daily.set_index("date")["orders"]
    .asfreq("D", fill_value=0)
)

daily.to_csv("reports/night_demand_actual.csv", index=False)


def forecast_days(model_name, history, horizon):

    future = pd.date_range(
        history.index[-1] + pd.Timedelta(days=1),
        periods=horizon,
        freq="D"
    )

    if model_name == "Seasonal Naive":

        prediction = np.resize(
            history.iloc[-7:].to_numpy(),
            horizon
        )

    elif model_name == "Weekday Average":

        recent = history.iloc[-28:]

        weekday_means = recent.groupby(
            recent.index.dayofweek
        ).mean()

        prediction = np.array([
            weekday_means.loc[d.dayofweek]
            for d in future
        ])

    else:

        fitted = ExponentialSmoothing(
            history,
            trend="add",
            damped_trend=True,
            seasonal="add",
            seasonal_periods=7,
            initialization_method="estimated"
        ).fit(optimized=True)

        prediction = fitted.forecast(horizon).to_numpy()

    return np.maximum(prediction, 0)


models = [
    "Seasonal Naive",
    "Weekday Average",
    "Holt-Winters"
]

scores = []
residuals = {}

# Rolling-origin backtesting
for name in models:

    errors = []

    for cutoff in range(28, len(series) - 6, 7):

        train = series.iloc[:cutoff]
        actual = series.iloc[cutoff:cutoff + 7].to_numpy()

        prediction = forecast_days(name, train, 7)

        errors.extend(actual - prediction)

    errors = np.array(errors)
    residuals[name] = errors

    scores.append({
        "model": name,
        "mae": np.mean(np.abs(errors)),
        "rmse": np.sqrt(np.mean(errors ** 2))
    })

scores = pd.DataFrame(scores).sort_values("mae")

print("\nFORECAST MODEL BACKTEST")
print(scores.round(3).to_string(index=False))

scores.to_csv("reports/forecast_backtest.csv", index=False)

best_model = scores.iloc[0]["model"]

prediction = forecast_days(best_model, series, 28)

future_dates = pd.date_range(
    series.index[-1] + pd.Timedelta(days=1),
    periods=28,
    freq="D"
)

# Approximate empirical uncertainty bands
lower_error, upper_error = np.quantile(
    residuals[best_model], [0.05, 0.95]
)

forecast = pd.DataFrame({
    "date": future_dates,
    "forecast": prediction,
    "lower_band": np.maximum(0, prediction + lower_error),
    "upper_band": np.maximum(0, prediction + upper_error),
    "model": best_model
})

forecast.to_csv("reports/night_forecast.csv", index=False)

forecast["week"] = (
    forecast["date"]
    .dt.to_period("W-SUN")
    .dt.start_time
)

weekly = forecast.groupby("week").agg(
    forecast_orders=("forecast", "sum")
).reset_index()

print("\nBEST FORECAST MODEL:", best_model)

print("\nFOUR-WEEK FORECAST")
print(weekly.round(0).to_string(index=False))

weekly.to_csv("reports/weekly_forecast.csv", index=False)

print("\nBonus analysis completed successfully!")