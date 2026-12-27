# Zippto | Night Owl Intelligence

An end-to-end data analytics project evaluating the
profitability, customer behaviour and sustainability
of Zippto's midnight grocery delivery service.

## Key Findings

- 316,981 cleaned delivered orders.
- Night orders represent 16.89% of post-launch demand.
- Night contribution margin: -₹21.52 per order.
- Day contribution margin: ₹97.17 per order.
- Free delivery increased order frequency by 14.85%.
- Variable contribution per assigned user declined by 30.96%.
- The treatment benefit faded by week eight.

## Features

- Reproducible data cleaning
- Twelve business questions answered using SQL
- City-level unit economics
- Randomized A/B experiment analysis
- Statistical significance and confidence intervals
- Interactive Streamlit dashboard
- Operational drill-down
- Daytime spillover analysis
- Four-week demand forecasting
- Natural-language SQL analytics assistant

## Technology Stack

Python, Pandas, DuckDB, SciPy, Statsmodels,
Plotly, Streamlit and ReportLab.

## Run the Dashboard

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Report

[Download the Business Analysis Report](reports/Zippto_Night_Owl_Report.pdf)

## Reproducibility

Download the official Zippto Night Owl v1.1 dataset
and extract it into data/raw/.

Execute the scripts in this order:

1. src/clean_data.py
2. src/run_analysis.py
3. src/experiment_analysis.py
4. src/prepare_dashboard_data.py
5. src/bonus_analysis.py
6. src/generate_report.py

## AI Transparency

AI assistance was used for implementation guidance,
SQL design, statistical methodology and code generation.
The outputs were executed and validated locally.
See the report for detailed AI judgment and limitations.