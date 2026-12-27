import re
import duckdb
from pathlib import Path

con = duckdb.connect()

sql = Path("sql/analysis.sql").read_text(encoding="utf-8")
con.execute(re.split(r"^-- Q\d+\s*$", sql, flags=re.M)[0])

zero_nights = con.execute("""
    SELECT COUNT(*) FROM store_nights
    WHERE order_count = 0
""").fetchone()[0]

assert zero_nights == 0

data = con.execute("""
SELECT
    p.week,
    p.city,
    p.store_id,
    p.hour,
    p.hour_band,
    p.experiment_group,
    DENSE_RANK() OVER (
        ORDER BY p.customer_id
    ) AS customer_key,
    p.gmv,
    p.net_gmv,
    p.refund_amount,
    p.on_time,
    p.net_revenue,
    p.rider_cost,
    p.packaging_cost,
    COALESCE(
        sn.store_cost / NULLIF(sn.order_count, 0),
        0
    ) AS allocated_store_cost,

    p.variable_margin -
        COALESCE(
            sn.store_cost / NULLIF(sn.order_count, 0), 0
        ) AS contribution_margin

FROM post_launch p
LEFT JOIN store_nights sn
    ON p.store_id = sn.store_id
    AND p.is_night
    AND CAST(p.created_at_ist AS DATE) = sn.night_date
""").df()

assert len(data) == 173726

assert abs(
    data["allocated_store_cost"].sum() - 2060800
) < 0.01

Path("data/processed").mkdir(parents=True, exist_ok=True)

data.to_parquet(
    "data/processed/dashboard_data.parquet",
    index=False
)

print("Dashboard records:", len(data))
print("Fixed costs reconciled successfully!")