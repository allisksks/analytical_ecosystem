-- Накопительный рекламный ARPU за первые {lifetime} дней жизни когорты.
-- Параметры: {cohort_days}, {lifetime}
-- Колонки: installs, ad_users, impressions, revenue_usd, arpu
WITH cohort AS (
    SELECT user_id, install_date
    FROM users
    WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
      AND install_date <= CURRENT_DATE - INTERVAL '{lifetime} day'
), rev AS (
    SELECT a.user_id, SUM(a.impressions) AS impressions, SUM(a.revenue_usd) AS revenue_usd
    FROM ad_revenue a
    JOIN cohort c ON c.user_id = a.user_id
    WHERE a.event_date >= c.install_date
      AND a.event_date < c.install_date + INTERVAL '{lifetime} day'
    GROUP BY a.user_id
)
SELECT COUNT(*) AS installs
     , COUNT(r.user_id) AS ad_users
     , COALESCE(SUM(r.impressions), 0) AS impressions
     , COALESCE(SUM(r.revenue_usd), 0) AS revenue_usd
     , COALESCE(SUM(r.revenue_usd), 0) * 1.0 / NULLIF(COUNT(*), 0) AS arpu
FROM cohort c
LEFT JOIN rev r ON r.user_id = c.user_id
