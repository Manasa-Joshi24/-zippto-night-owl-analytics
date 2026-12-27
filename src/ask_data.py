import re
import duckdb
import pandas as pd


def ask_data(question, data):

    q = question.lower()

    # Forecast questions
    if "forecast" in q or "prediction" in q:
        return (
            "Four-week night demand forecast:",
            pd.read_csv("reports/weekly_forecast.csv"),
            "Source: validated forecast model"
        )

    # Experiment questions requiring all assigned users
    if any(word in q for word in [
        "lift", "conversion", "assigned user"
    ]):
        return (
            "Results from the complete randomized experiment:",
            pd.read_csv("reports/experiment_results.csv"),
            "Source: intention-to-treat experiment analysis"
        )

    conditions = []
    params = []

    # City filters
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        if city.lower() in q:
            conditions.append("city = ?")
            params.append(city)
            break

    # Hour filters
    compare_bands = "night" in q and "day" in q
    night_share = "night" in q and "share" in q

    if not compare_bands and not night_share:
        if "night" in q:
            conditions.append("hour_band = ?")
            params.append("Night")
        elif "day" in q:
            conditions.append("hour_band = ?")
            params.append("Day")

    # Experiment group filters
    free = "free delivery" in q or "free-delivery" in q
    control = "control" in q

    if free and not control:
        conditions.append("experiment_group = ?")
        params.append("free_delivery")

    elif control and not free:
        conditions.append("experiment_group = ?")
        params.append("control")

    # Week filter
    match = re.search(r"week\s+([1-8])\b", q)

    if match:
        weeks = sorted(data["week"].unique())
        week = weeks[int(match.group(1)) - 1]
        conditions.append("week = ?")
        params.append(week)

    # Groupings
    group = None

    if any(x in q for x in [
        "by city", "which city", "each city"
    ]):
        group = "city"

    elif compare_bands:
        group = "hour_band"

    elif free and control:
        group = "experiment_group"

    elif "by week" in q or "weekly" in q:
        group = "week"

    # Approved metric expressions
    if "margin" in q or "profit" in q:
        metric = "AVG(contribution_margin)"
        label = "margin_per_order_inr"

    elif "aov" in q or "average order value" in q:
        metric = "AVG(gmv)"
        label = "aov_inr"

    elif "refund" in q:
        metric = "100.0 * SUM(refund_amount) / NULLIF(SUM(gmv), 0)"
        label = "refund_rate_pct"

    elif "on-time" in q or "on time" in q:
        metric = "100.0 * AVG(CAST(on_time AS INTEGER))"
        label = "on_time_pct"

    elif night_share:
        metric = """
            100.0 * COUNT(*) FILTER (
                WHERE hour_band = 'Night'
            ) / NULLIF(COUNT(*), 0)
        """
        label = "night_order_share_pct"

    elif "net gmv" in q:
        metric = "SUM(net_gmv)"
        label = "net_gmv_inr"

    elif "gmv" in q:
        metric = "SUM(gmv)"
        label = "gross_gmv_inr"

    elif "repeat" in q:
        metric = None
        label = "repeat_rate_pct"

    elif "order" in q:
        metric = "COUNT(*)"
        label = "orders"

    else:
        return (
            "I can answer questions about orders, GMV, "
            "AOV, margin, repeat rate, refunds, on-time "
            "delivery, experiment lift and forecasts.",
            None,
            None
        )

    where = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    dimension = f"{group}, " if group else ""
    group_clause = f"GROUP BY {group}" if group else ""

    if "repeat" in q:

        query = f"""
        WITH customer_orders AS (
            SELECT {dimension}
                customer_key,
                COUNT(*) AS orders
            FROM dashboard
            {where}
            GROUP BY {dimension} customer_key
        )
        SELECT {dimension}
            ROUND(
                100.0 * AVG(
                    CASE WHEN orders >= 2
                    THEN 1.0 ELSE 0.0 END
                ), 2
            ) AS {label}
        FROM customer_orders
        {group_clause}
        """

    else:

        query = f"""
        SELECT {dimension}
            ROUND({metric}, 2) AS {label}
        FROM dashboard
        {where}
        {group_clause}
        """

    if group:
        direction = (
            "ASC"
            if any(x in q for x in [
                "worst", "lowest", "most negative"
            ])
            else "DESC"
        )
        query += f" ORDER BY {label} {direction}"

    con = duckdb.connect()
    con.register("dashboard", data)

    result = con.execute(query, params).df()

    con.close()

    return (
        "Calculated from cleaned post-launch orders.",
        result,
        query.strip() + f"\n-- Parameters: {params}"
    )