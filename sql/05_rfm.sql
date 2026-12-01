-- RFM-сегментация покупателей на дату 2026-01-01
-- R — дней с последней покупки, F — число заказов, M — сумма покупок.
-- Баллы 1–3 по терцилям (NTILE), затем — бизнес-сегменты.
WITH base AS (
    SELECT user_id,
           CAST(julianday('2026-01-01') - julianday(MAX(order_date)) AS INT) AS recency_days,
           COUNT(*)                                                           AS frequency,
           SUM(amount)                                                        AS monetary
    FROM orders
    WHERE is_returned = 0
    GROUP BY user_id
),
scored AS (
    SELECT *,
           4 - NTILE(3) OVER (ORDER BY recency_days) AS r,   -- недавние = 3
           CASE WHEN frequency >= 3 THEN 3
                WHEN frequency = 2 THEN 2
                ELSE 1 END                          AS f,     -- у F много одинаковых значений → пороги
           NTILE(3) OVER (ORDER BY monetary)        AS m
    FROM base
)
SELECT *,
       CASE
           WHEN r = 3 AND f >= 2 AND m = 3 THEN 'Чемпионы'
           WHEN r >= 2 AND f >= 2          THEN 'Лояльные'
           WHEN r = 3 AND f = 1            THEN 'Новички'
           WHEN r = 2 AND f = 1            THEN 'Под угрозой ухода'
           WHEN r = 1 AND (f >= 2 OR m = 3) THEN 'Ценные, но ушедшие'
           ELSE 'Спящие'
       END AS segment
FROM scored;
