CREATE MATERIALIZED VIEW studio_daily_summary AS
WITH daily AS (
    SELECT studio_id,
           (visited_at AT TIME ZONE 'UTC')::date AS visit_day,
           count(*) AS visits,
           sum(amount) AS revenue_rub
    FROM visits
    GROUP BY 1, 2
)
SELECT studio_id, visit_day, visits, revenue_rub,
       sum(revenue_rub) OVER (
           PARTITION BY studio_id
           ORDER BY visit_day
           RANGE BETWEEN INTERVAL '6 days' PRECEDING AND CURRENT ROW
       ) AS revenue_7d_rub
FROM daily;
