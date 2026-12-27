import re
import duckdb
import pandas as pd
import numpy as np

from pathlib import Path
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest

Path("reports").mkdir(exist_ok=True)

con = duckdb.connect()

sql = Path("sql/analysis.sql").read_text(encoding="utf-8")
setup = re.split(r"^-- Q\d+\s*$", sql, flags=re.M)[0]
con.execute(setup)

# One row per randomly assigned customer
users = con.execute("""
SELECT
    a.customer_id,
    a.experiment_group,
    c.city,

    COUNT(o.order_id) FILTER (
        WHERE NOT o.since_launch
    ) AS pre_orders,

    COUNT(o.order_id) FILTER (
        WHERE o.since_launch AND o.is_night
    ) AS night_orders,

    SUM(CASE WHEN o.since_launch AND o.is_night
        THEN o.gmv ELSE 0 END) AS night_gmv,

    SUM(CASE WHEN o.since_launch AND o.is_night
        THEN o.variable_margin ELSE 0 END)
        AS night_variable_margin,

    SUM(CASE WHEN o.since_launch AND o.is_night
        THEN o.variable_margin -
            COALESCE(
                sn.store_cost / NULLIF(sn.order_count, 0), 0
            )
        ELSE 0 END) AS night_full_margin,

    COUNT(o.order_id) FILTER (
        WHERE o.is_night
        AND o.created_at_ist >= '2026-09-28'
        AND o.created_at_ist < '2026-10-12'
    ) AS early_orders,

    COUNT(o.order_id) FILTER (
        WHERE o.is_night
        AND o.created_at_ist >= '2026-11-09'
        AND o.created_at_ist < '2026-11-23'
    ) AS late_orders

FROM assignments a

LEFT JOIN read_csv_auto('data/raw/customers.csv') c
    ON a.customer_id = c.customer_id

LEFT JOIN economics o
    ON a.customer_id = o.customer_id

LEFT JOIN store_nights sn
    ON o.store_id = sn.store_id
    AND o.is_night
    AND CAST(o.created_at_ist AS DATE) = sn.night_date

GROUP BY a.customer_id, a.experiment_group, c.city
""").df()

assert len(users) == 42000
assert users["customer_id"].is_unique
assert users["night_orders"].sum() == 29343

users["converted"] = (users["night_orders"] > 0).astype(int)

users["late_minus_early"] = (
    users["late_orders"] - users["early_orders"]
)

free = users[users["experiment_group"] == "free_delivery"]
control = users[users["experiment_group"] == "control"]

# -----------------------------------------
# 1. Randomisation checks
# -----------------------------------------

print("\nRANDOMISATION CHECK")

srm = stats.chisquare([len(free), len(control)])

print("Free delivery users:", len(free))
print("Control users:", len(control))
print("Sample ratio mismatch p-value:", srm.pvalue)

city_balance = pd.crosstab(
    users["city"], users["experiment_group"]
)

city_test = stats.chi2_contingency(city_balance)

print("\nCity balance:")
print(city_balance)
print("City balance p-value:", city_test.pvalue)

pre_test = stats.ttest_ind(
    free["pre_orders"],
    control["pre_orders"],
    equal_var=False
)

print("\nPre-launch orders per user:")
print("Free:", free["pre_orders"].mean())
print("Control:", control["pre_orders"].mean())
print("Pre-launch balance p-value:", pre_test.pvalue)

city_balance.to_csv("reports/city_balance.csv")

randomisation = pd.DataFrame([
    {
        "check": "Sample ratio mismatch",
        "p_value": srm.pvalue
    },
    {
        "check": "City balance",
        "p_value": city_test.pvalue
    },
    {
        "check": "Pre-launch frequency",
        "p_value": pre_test.pvalue
    }
])

randomisation.to_csv(
    "reports/randomisation_checks.csv", index=False
)

# -----------------------------------------
# 2. Statistical comparison functions
# -----------------------------------------

def result_row(metric, f, c, diff, low, high, p):

    return {
        "metric": metric,
        "free_delivery": f,
        "control": c,
        "difference": diff,
        "lift_pct": (f / c - 1) * 100 if c > 0 else np.nan,
        "ci_95_lower": low,
        "ci_95_upper": high,
        "p_value": p,
        "significant": p < 0.05
    }


def compare_mean(metric, column):

    x = free[column].to_numpy(dtype=float)
    y = control[column].to_numpy(dtype=float)

    f, c = x.mean(), y.mean()
    diff = f - c

    vx = x.var(ddof=1) / len(x)
    vy = y.var(ddof=1) / len(y)

    se = np.sqrt(vx + vy)

    df = (vx + vy)**2 / (
        vx**2 / (len(x) - 1)
        + vy**2 / (len(y) - 1)
    )

    critical = stats.t.ppf(0.975, df)

    p = stats.ttest_ind(
        x, y, equal_var=False
    ).pvalue

    return result_row(
        metric, f, c, diff,
        diff - critical * se,
        diff + critical * se,
        p
    )


def compare_ratio(metric, numerator, denominator):
    # Ratio-of-totals with customer as independent unit

    def estimate(group):

        x = group[numerator].to_numpy(dtype=float)
        n = group[denominator].to_numpy(dtype=float)

        ratio = x.sum() / n.sum()

        influence = (x - ratio * n) / n.mean()

        variance = influence.var(ddof=1) / len(group)

        return ratio, variance

    f, vf = estimate(free)
    c, vc = estimate(control)

    diff = f - c
    se = np.sqrt(vf + vc)

    p = 2 * stats.norm.sf(abs(diff / se))

    return result_row(
        metric, f, c, diff,
        diff - 1.96 * se,
        diff + 1.96 * se,
        p
    )


# -----------------------------------------
# 3. Conversion
# -----------------------------------------

pf = free["converted"].mean()
pc = control["converted"].mean()

_, conversion_p = proportions_ztest(
    [free["converted"].sum(), control["converted"].sum()],
    [len(free), len(control)]
)

conversion_se = np.sqrt(
    pf * (1 - pf) / len(free)
    + pc * (1 - pc) / len(control)
)

conversion_diff = pf - pc

results = [
    result_row(
        "Night conversion (%)",
        pf * 100,
        pc * 100,
        conversion_diff * 100,
        (conversion_diff - 1.96 * conversion_se) * 100,
        (conversion_diff + 1.96 * conversion_se) * 100,
        conversion_p
    ),

    compare_mean(
        "Night orders per assigned user",
        "night_orders"
    ),

    compare_ratio(
        "Night AOV (INR)",
        "night_gmv",
        "night_orders"
    ),

    compare_mean(
        "Variable margin per assigned user (INR)",
        "night_variable_margin"
    ),

    compare_ratio(
        "Fully loaded margin per night order (INR)",
        "night_full_margin",
        "night_orders"
    )
]

results = pd.DataFrame(results)

print("\nEXPERIMENT RESULTS")
print(results.round(5).to_string(index=False))

results.to_csv(
    "reports/experiment_results.csv", index=False
)

# -----------------------------------------
# 4. Novelty effect
# -----------------------------------------

weekly = con.execute("""
SELECT
    week,
    experiment_group,
    COUNT(*) AS night_orders,
    COUNT(DISTINCT customer_id) AS night_buyers
FROM post_launch
WHERE is_night
GROUP BY week, experiment_group
ORDER BY week, experiment_group
""").df()

group_sizes = users.groupby(
    "experiment_group"
).size()

weekly["assigned_users"] = (
    weekly["experiment_group"].map(group_sizes)
)

weekly["orders_per_user"] = (
    weekly["night_orders"] / weekly["assigned_users"]
)

weekly["conversion_pct"] = (
    100 * weekly["night_buyers"] / weekly["assigned_users"]
)

weekly.to_csv("reports/weekly_experiment.csv", index=False)

lift = weekly.pivot(
    index="week",
    columns="experiment_group",
    values="orders_per_user"
)

lift["lift_pct"] = (
    lift["free_delivery"] / lift["control"] - 1
) * 100

print("\nWEEKLY EXPERIMENT LIFT")
print(lift.round(4))

lift.to_csv("reports/weekly_lift.csv")

novelty = compare_mean(
    "Change in treatment effect: last vs first 2 weeks",
    "late_minus_early"
)

print("\nNOVELTY EFFECT TEST")
print(pd.DataFrame([novelty]).round(5).to_string(index=False))

pd.DataFrame([novelty]).to_csv(
    "reports/novelty_test.csv", index=False
)

# -----------------------------------------
# 5. Treatment compliance
# -----------------------------------------

compliance = con.execute("""
SELECT
    experiment_group,
    COUNT(*) AS orders,
    AVG(delivery_fee) AS avg_delivery_fee,
    100.0 * COUNT(*) FILTER (
        WHERE delivery_fee = 0
    ) / COUNT(*) AS free_delivery_pct
FROM post_launch
WHERE is_night
GROUP BY experiment_group
""").df()

print("\nTREATMENT COMPLIANCE")
print(compliance.to_string(index=False))

compliance.to_csv(
    "reports/treatment_compliance.csv", index=False
)

print("\nExperiment analysis completed successfully!")