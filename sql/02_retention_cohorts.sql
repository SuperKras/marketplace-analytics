-- Месячные когорты по дате регистрации: доля пользователей, вернувшихся в месяц N
WITH cohort AS (
    SELECT user_id,
           substr(registration_date, 1, 7) AS cohort_month
    FROM users
),
activity AS (
    SELECT DISTINCT user_id,
           substr(session_date, 1, 7) AS activity_month
    FROM sessions
),
joined AS (
    SELECT c.cohort_month,
           c.user_id,
           -- номер месяца жизни: 0 = месяц регистрации
           (CAST(substr(a.activity_month, 1, 4) AS INT) - CAST(substr(c.cohort_month, 1, 4) AS INT)) * 12
         + (CAST(substr(a.activity_month, 6, 2) AS INT) - CAST(substr(c.cohort_month, 6, 2) AS INT)) AS month_n
    FROM cohort c
    JOIN activity a USING (user_id)
),
cohort_size AS (
    SELECT cohort_month, COUNT(*) AS size FROM cohort GROUP BY 1
)
SELECT j.cohort_month,
       cs.size                                              AS cohort_size,
       j.month_n,
       COUNT(DISTINCT j.user_id)                            AS active_users,
       ROUND(100.0 * COUNT(DISTINCT j.user_id) / cs.size, 2) AS retention_pct
FROM joined j
JOIN cohort_size cs USING (cohort_month)
WHERE j.month_n >= 0
GROUP BY j.cohort_month, j.month_n
ORDER BY j.cohort_month, j.month_n;
