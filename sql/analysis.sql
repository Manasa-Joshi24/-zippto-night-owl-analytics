CREATE OR REPLACE VIEW clean_orders AS
SELECT *
FROM read_parquet('data/processed/clean_orders.parquet');

CREATE OR REPLACE VIEW cost_parameters AS
SELECT *
FROM read_json_auto('data/raw/cost_sheet.json');

CREATE OR REPLACE VIEW assignments AS
SELECT *
FROM read_csv_auto('data/raw/experiment_assignment.csv');

CREATE OR REPLACE VIEW economics AS
SELECT
    o.*,
    CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    DATE_TRUNC('week', o.created_at_ist) AS week,
    a.experiment_group,
    c.rider_cost_per_order AS rider_cost,
    p.packaging_cost_per_order AS packaging_cost,

    p.gross_margin_on_goods * (o.gmv - o.discount)
        + o.delivery_fee AS net_revenue,

    p.gross_margin_on_goods * (o.gmv - o.discount)
        + o.delivery_fee
        - c.rider_cost_per_order
        - p.packaging_cost_per_order AS variable_margin

FROM clean_orders o
JOIN read_csv_auto('data/raw/cost_rider_by_hour.csv') c
    ON o.hour = c.hour
LEFT JOIN assignments a
    ON o.customer_id = a.customer_id
CROSS JOIN cost_parameters p;

CREATE OR REPLACE VIEW post_launch AS
SELECT *
FROM economics
WHERE since_launch;

-- Complete store-night cost calendar,
-- including nights with zero orders.

CREATE OR REPLACE VIEW store_nights AS
SELECT
    s.store_id,
    s.city,
    CAST(d.night_date AS DATE) AS night_date,
    p.night_store_cost_per_store_per_night_inr AS store_cost,
    COUNT(o.order_id) AS order_count
FROM read_csv_auto('data/raw/stores.csv') s
CROSS JOIN generate_series(
    TIMESTAMP '2026-09-28',
    TIMESTAMP '2026-11-22',
    INTERVAL '1 day'
) d(night_date)
CROSS JOIN cost_parameters p
LEFT JOIN post_launch o
    ON s.store_id = o.store_id
    AND o.is_night
    AND CAST(o.created_at_ist AS DATE) = CAST(d.night_date AS DATE)
WHERE s.night_enabled
GROUP BY ALL;

CREATE OR REPLACE VIEW city_band_economics AS
WITH fixed_costs AS (
    SELECT city, SUM(store_cost) AS fixed_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    o.city,
    o.hour_band,
    COUNT(*) AS orders,
    SUM(o.gmv) AS gmv,
    SUM(o.discount) AS discounts,
    SUM(o.net_revenue) AS net_revenue,
    SUM(o.rider_cost) AS rider_cost,
    SUM(o.packaging_cost) AS packaging_cost,
    CASE WHEN o.hour_band = 'Night'
        THEN COALESCE(f.fixed_cost, 0)
        ELSE 0
    END AS store_cost,
    SUM(o.variable_margin) -
        CASE WHEN o.hour_band = 'Night'
            THEN COALESCE(f.fixed_cost, 0)
            ELSE 0
        END AS contribution_margin
FROM post_launch o
LEFT JOIN fixed_costs f ON o.city = f.city
GROUP BY o.city, o.hour_band, f.fixed_cost;

-- Q1
SELECT COUNT(*) AS delivered_orders
FROM clean_orders;

-- Q2
SELECT city, ROUND(SUM(net_gmv), 2) AS net_gmv
FROM post_launch
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3
SELECT ROUND(
    100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*),
    4
) AS night_order_share_pct
FROM post_launch;

-- Q4
SELECT hour_band, ROUND(AVG(gmv), 2) AS aov
FROM post_launch
GROUP BY hour_band;

-- Q5
SELECT hour_band,
    ROUND(100.0 * AVG(CAST(on_time AS INTEGER)), 2)
        AS on_time_pct
FROM post_launch
GROUP BY hour_band;

-- Q6
SELECT hour_band,
    ROUND(
        SUM(contribution_margin) / SUM(orders), 2
    ) AS margin_per_order
FROM city_band_economics
GROUP BY hour_band;

-- Q7
SELECT city,
    ROUND(contribution_margin / orders, 2)
        AS margin_per_night_order
FROM city_band_economics
WHERE hour_band = 'Night'
ORDER BY margin_per_night_order
LIMIT 1;

-- Q8
WITH customer_orders AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM post_launch
    WHERE is_night
    GROUP BY customer_id
)
SELECT ROUND(
    100.0 * COUNT(*) FILTER (WHERE night_orders >= 2)
    / COUNT(*), 2
) AS night_repeat_rate_pct
FROM customer_orders;

-- Q9
SELECT hour_band,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4)
        AS refund_rate_pct
FROM post_launch
GROUP BY hour_band;

-- Q10
SELECT COUNT(*) - COUNT(DISTINCT order_id)
    AS duplicates_removed
FROM read_csv_auto('data/raw/orders.csv', all_varchar=true);

-- Q11
SELECT COUNT(*) AS raw_utc_rows
FROM read_csv_auto('data/raw/orders.csv', all_varchar=true)
WHERE created_at LIKE '%Z';

-- Q12
WITH user_orders AS (
    SELECT
        a.customer_id,
        a.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM assignments a
    LEFT JOIN post_launch o
        ON a.customer_id = o.customer_id
        AND o.is_night
    GROUP BY a.customer_id, a.experiment_group
),
group_results AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS orders_per_user
    FROM user_orders
    GROUP BY experiment_group
)
SELECT *,
    CASE WHEN experiment_group = 'free_delivery'
        THEN ROUND(
            100.0 * (orders_per_user /
                (SELECT orders_per_user FROM group_results
                 WHERE experiment_group = 'control') - 1),
            4
        )
    END AS lift_pct
FROM group_results;