-- Юнит-экономика каналов привлечения: CAC, конверсия в покупателя, ARPU, LTV, ROMI
-- Допущение: валовая маржа маркетплейса = 25% от выручки (без учёта возвратов)
WITH params AS (SELECT 0.25 AS gross_margin),
users_ch AS (
    SELECT channel, COUNT(*) AS users
    FROM users
    GROUP BY 1
),
revenue_ch AS (
    SELECT u.channel,
           COUNT(DISTINCT o.user_id)                         AS buyers,
           COUNT(o.order_id)                                 AS orders,
           SUM(CASE WHEN o.is_returned = 0 THEN o.amount END) AS revenue
    FROM users u
    JOIN orders o USING (user_id)
    GROUP BY 1
),
spend_ch AS (
    SELECT channel, SUM(spend) AS spend
    FROM marketing_spend
    GROUP BY 1
)
SELECT uc.channel,
       uc.users,
       rc.buyers,
       ROUND(100.0 * rc.buyers / uc.users, 1)                        AS user_to_buyer_pct,
       ROUND(1.0 * rc.orders / rc.buyers, 2)                         AS orders_per_buyer,
       ROUND(sc.spend, 0)                                            AS spend,
       ROUND(1.0 * sc.spend / uc.users, 0)                           AS cac,
       ROUND(1.0 * rc.revenue / uc.users, 0)                         AS arpu,
       ROUND(1.0 * rc.revenue * p.gross_margin / uc.users, 0)        AS ltv_margin,
       CASE WHEN sc.spend > 0
            THEN ROUND(100.0 * (rc.revenue * p.gross_margin - sc.spend) / sc.spend, 0)
       END                                                           AS romi_pct
FROM users_ch uc
JOIN revenue_ch rc USING (channel)
JOIN spend_ch   sc USING (channel)
CROSS JOIN params p
ORDER BY romi_pct DESC;
