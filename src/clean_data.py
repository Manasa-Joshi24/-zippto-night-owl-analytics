from pathlib import Path
import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/processed")
OUT.mkdir(parents=True,exist_ok=True)

orders = pd.read_csv(RAW/"orders.csv")

raw_count = len(orders)
exact_duplicates = orders.duplicated().sum()

utc_mask = orders["created_at"].str.endswith("Z")

print("Raw rows:", raw_count)
print("Exact duplicates:", exact_duplicates)
print("Raw UTC rows:", utc_mask.sum())

#covert to ist
orders["created_at_ist"] = pd.NaT

orders.loc[utc_mask,"created_at_ist"]=(
    pd.to_datetime(
    orders.loc[utc_mask,"created_at"],utc=True
    )
    .dt.tz_convert("Asia/Kolkata")
    .dt.tz_localize(None)
)

orders.loc[~utc_mask, "created_at_ist"] = (
    pd.to_datetime(orders.loc[~utc_mask, "created_at"])
)
city_map = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram"
}
#map to city map
normalized_city = (
    orders["city"].str.strip().str.lower().map(city_map)
)

print("City records corrected:",
      orders["city"].ne(normalized_city).sum())

orders["city"] = normalized_city

assert orders["city"].notna().all()
assert orders["created_at_ist"].notna().all()

orders = orders.drop(
    columns=["created_at", "source_system"]
).drop_duplicates()

print("Total duplicates removed:", raw_count - len(orders))

assert orders["order_id"].is_unique

#test order 
print("Test orders removed:", orders["is_test"].sum())
orders = orders[~orders["is_test"]].copy()

#copying delivered nzd refund records 
delivered = orders[orders["status"] == "DELIVERED"].copy()
refunds = orders[orders["status"] == "REFUNDED"].copy()

#extracting original p id removing ~R
refunds["parent_order_id"] = (
    refunds["order_id"].str.replace(r"-R$", "", regex=True)
)

assert refunds["parent_order_id"].isin(
    delivered["order_id"]
).all()

refund_totals = (
    refunds.groupby("parent_order_id")["gmv"]
    .sum()
    .mul(-1)
    .rename("refund_amount")
)

delivered = delivered.merge(
    refund_totals,
    left_on="order_id",
    right_index=True,
    how="left",
    validate="one_to_one"
)

delivered["refund_amount"] = (
    delivered["refund_amount"].fillna(0)
)

delivered["net_gmv"] = (
    delivered["gmv"] - delivered["refund_amount"]
)

# Create analytical columns
delivered["hour"] = delivered["created_at_ist"].dt.hour

delivered["is_night"] = delivered["hour"] < 4

delivered["since_launch"] = (
    delivered["created_at_ist"] >= pd.Timestamp("2026-09-28")
)

delivered["on_time"] = (
    delivered["delivered_minutes"]
    <= delivered["promised_minutes"]
)

delivered.to_parquet(
    OUT / "clean_orders.parquet",
    index=False
)

print("Clean delivered orders:", len(delivered))
print("Linked refund records:", len(refunds))
print("Cleaning completed successfully!")