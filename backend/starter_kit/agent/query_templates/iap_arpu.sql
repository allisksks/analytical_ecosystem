-- Накопительный ARPU от покупок за первые {lifetime} дней жизни когорты.
-- Выручка - NET (после комиссии стора), источник - payments (отчёт стора), а не событие iap_purchase.
-- В знаменателе вся когорта, включая неплативших.
-- Параметры: {cohort_days}, {lifetime}
-- Колонки: installs, payers, revenue_usd, arpu, paying_share
WITH cohort AS (
    SELECT user_id, install_date
    FROM users
    WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
      AND install_date <= CURRENT_DATE - INTERVAL '{lifetime} day'
), rev AS (
    SELECT p.user_id, SUM(p.revenue_usd) AS revenue_usd
    FROM payments p
    JOIN cohort c ON c.user_id = p.user_id
    WHERE p.event_date >= c.install_date
      AND p.event_date < c.install_date + INTERVAL '{lifetime} day'
    GROUP BY p.user_id
)
SELECT COUNT(*) AS installs
     , COUNT(r.user_id) AS payers
     , COALESCE(SUM(r.revenue_usd), 0) AS revenue_usd
     , COALESCE(SUM(r.revenue_usd), 0) * 1.0 / NULLIF(COUNT(*), 0) AS arpu
     , COUNT(r.user_id) * 1.0 / NULLIF(COUNT(*), 0) AS paying_share
FROM cohort c
LEFT JOIN rev r ON r.user_id = c.user_id
