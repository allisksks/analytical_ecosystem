-- Сравнение групп A/B-теста по монетизации: доля платящих и ARPU от покупок за первые {lifetime} дней.
-- Оба показателя выводятся вместе: рост ARPU при падении доли платящих - типичный исход ценовых тестов.
-- Параметры: {experiment_key}, {lifetime}
-- Колонки: variant, users, payers, paying_share, revenue_usd, arpu
WITH grp AS (
    SELECT a.user_id, a.variant, u.install_date
    FROM ab_assignments a
    JOIN users u ON u.user_id = a.user_id
    WHERE a.experiment_key = '{experiment_key}'
      AND u.install_date <= CURRENT_DATE - INTERVAL '{lifetime} day'
), rev AS (
    SELECT p.user_id, SUM(p.revenue_usd) AS revenue_usd
    FROM payments p
    JOIN grp g ON g.user_id = p.user_id
    WHERE p.event_date >= g.install_date
      AND p.event_date < g.install_date + INTERVAL '{lifetime} day'
    GROUP BY p.user_id
)
SELECT g.variant
     , COUNT(*) AS users
     , COUNT(r.user_id) AS payers
     , COUNT(r.user_id) * 1.0 / NULLIF(COUNT(*), 0) AS paying_share
     , COALESCE(SUM(r.revenue_usd), 0) AS revenue_usd
     , COALESCE(SUM(r.revenue_usd), 0) * 1.0 / NULLIF(COUNT(*), 0) AS arpu
FROM grp g
LEFT JOIN rev r ON r.user_id = g.user_id
GROUP BY g.variant
ORDER BY g.variant
