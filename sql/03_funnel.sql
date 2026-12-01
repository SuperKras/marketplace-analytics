-- Воронка сессий по устройствам: сколько сессий дошли как минимум до каждого шага
WITH staged AS (
    SELECT s.session_id,
           u.device,
           CASE s.max_stage
               WHEN 'visit'        THEN 1
               WHEN 'product_view' THEN 2
               WHEN 'add_to_cart'  THEN 3
               WHEN 'checkout'     THEN 4
               WHEN 'purchase'     THEN 5
           END AS stage_n
    FROM sessions s
    JOIN users u USING (user_id)
)
SELECT device,
       COUNT(*)                                     AS visit,
       SUM(stage_n >= 2)                            AS product_view,
       SUM(stage_n >= 3)                            AS add_to_cart,
       SUM(stage_n >= 4)                            AS checkout,
       SUM(stage_n >= 5)                            AS purchase,
       ROUND(100.0 * SUM(stage_n >= 5) / COUNT(*), 2) AS session_cr_pct
FROM staged
GROUP BY device
ORDER BY device;
