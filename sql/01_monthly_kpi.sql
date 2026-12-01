-- Ключевые метрики по месяцам: MAU, покупатели, заказы, выручка, AOV, конверсия в покупку
WITH activity AS (
    SELECT substr(session_date, 1, 7) AS month,
           COUNT(DISTINCT user_id)    AS mau,
           COUNT(*)                   AS sessions
    FROM sessions
    GROUP BY 1
),
sales AS (
    SELECT substr(order_date, 1, 7)                         AS month,
           COUNT(DISTINCT user_id)                          AS buyers,
           COUNT(*)                                         AS orders,
           SUM(CASE WHEN is_returned = 0 THEN amount END)   AS revenue
    FROM orders
    GROUP BY 1
)
SELECT a.month,
       a.mau,
       a.sessions,
       s.buyers,
       s.orders,
       s.revenue,
       ROUND(1.0 * s.revenue / s.orders, 0)            AS aov,
       ROUND(100.0 * s.buyers / a.mau, 2)              AS buyer_conversion_pct,
       ROUND(1.0 * s.revenue / a.mau, 1)               AS arpu
FROM activity a
LEFT JOIN sales s USING (month)
ORDER BY a.month;
