import re
import duckdb
import pandas as pd
from pathlib import Path

Path("reports").mkdir(exist_ok=True)

con = duckdb.connect()

sql = Path("sql/analysis.sql").read_text(encoding="utf-8")

parts = re.split(r"^-- Q(\d+)\s*$", sql, flags=re.MULTILINE)

# Execute setup queries
con.execute(parts[0])

answers = []

for i in range(1, len(parts), 2):
    number = parts[i]
    query = parts[i + 1].strip()

    result = con.execute(query).df()

    print(f"\nQUESTION {number}")
    print(result.to_string(index=False))

    answers.append({
        "question": number,
        "answer": result.to_string(index=False),
        "query": query
    })

pd.DataFrame(answers).to_csv(
    "reports/answer_table.csv",
    index=False
)

economics = con.execute("""
    SELECT *,
        contribution_margin / orders AS margin_per_order
    FROM city_band_economics
    ORDER BY city, hour_band
""").df()

economics.to_csv("reports/unit_economics.csv", index=False)

print("\nSTORE-NIGHT VALIDATION")
print(con.execute("""
    SELECT
        COUNT(*) AS store_nights,
        SUM(store_cost) AS total_fixed_cost,
        COUNT(*) FILTER (WHERE order_count = 0) AS zero_order_nights
    FROM store_nights
""").df().to_string(index=False))

print("\nAnalysis completed successfully!")