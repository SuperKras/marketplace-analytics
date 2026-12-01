-- Данные A/B-теста нового чекаута (06.10.2025 – 16.11.2025)
-- Единица анализа — пользователь. Учитываем только сессии/заказы
-- после попадания в тест и до его окончания.
WITH ab AS (
    SELECT user_id, ab_group, assigned_at FROM ab_test
),
sess AS (
    SELECT ab.user_id,
           COUNT(*)                         AS sessions,
           SUM(s.max_stage IN ('checkout', 'purchase')) AS checkout_sessions
    FROM ab
    JOIN sessions s
      ON s.user_id = ab.user_id
     AND s.session_date BETWEEN ab.assigned_at AND '2025-11-16'
    GROUP BY ab.user_id
),
ord AS (
    SELECT ab.user_id,
           COUNT(*)      AS orders,
           SUM(o.amount) AS revenue
    FROM ab
    JOIN orders o
      ON o.user_id = ab.user_id
     AND o.order_date BETWEEN ab.assigned_at AND '2025-11-16'
    GROUP BY ab.user_id
),
pre AS (  -- выручка до теста — ковариата для CUPED
    SELECT ab.user_id, SUM(o.amount) AS pre_revenue
    FROM ab
    JOIN orders o
      ON o.user_id = ab.user_id
     AND o.order_date < ab.assigned_at
    GROUP BY ab.user_id
)
SELECT ab.user_id,
       ab.ab_group,
       u.device,
       u.channel,
       COALESCE(sess.sessions, 0)          AS sessions,
       COALESCE(sess.checkout_sessions, 0) AS checkout_sessions,
       COALESCE(ord.orders, 0)             AS orders,
       COALESCE(ord.revenue, 0)            AS revenue,
       CASE WHEN ord.orders > 0 THEN 1 ELSE 0 END AS converted,
       COALESCE(pre.pre_revenue, 0)        AS pre_revenue
FROM ab
JOIN users u USING (user_id)
LEFT JOIN sess USING (user_id)
LEFT JOIN ord  USING (user_id)
LEFT JOIN pre  USING (user_id);
