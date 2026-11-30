-- Сводка платежей за период по отчёту стора: покупки, уникальные платящие, выручка NET.
-- Источник выручки и платящих - payments (MET-09, Q-02): событие покупки теряется (Q-01).
-- Уникальные платящие считаются через COUNT(DISTINCT user_id), а не суммой дневных платящих (Q-08).
-- Параметры: {days}, {platform} (all, ios или android)
-- Колонки: purchases, payers, revenue_usd
SELECT COUNT(*) AS purchases
     , COUNT(DISTINCT user_id) AS payers
     , SUM(revenue_usd) AS revenue_usd
FROM payments
WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day'
  AND ('{platform}' = 'all' OR platform = '{platform}')
