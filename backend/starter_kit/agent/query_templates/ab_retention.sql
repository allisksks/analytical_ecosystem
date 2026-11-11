-- Сравнение групп A/B-теста по retention дня N.
-- В знаменателе все назначенные в группу, у кого день N уже наступил.
-- Перед выводом агент обязан проверить SRM (доли групп) шаблоном ab_srm.sql.
-- Это описательная сводка: значимость считает модуль экспериментов, агент её не заявляет.
-- Параметры: {experiment_key}, {retention_day}
-- Колонки: variant, users, retained_users, retention
WITH grp AS (
    SELECT a.user_id, a.variant, u.install_date
    FROM ab_assignments a
    JOIN users u ON u.user_id = a.user_id
    WHERE a.experiment_key = '{experiment_key}'
      AND u.install_date <= CURRENT_DATE - INTERVAL '{retention_day} day'
)
SELECT g.variant
     , COUNT(DISTINCT g.user_id) AS users
     , COUNT(DISTINCT CASE WHEN r.day_n = {retention_day} THEN g.user_id END) AS retained_users
     , COUNT(DISTINCT CASE WHEN r.day_n = {retention_day} THEN g.user_id END) * 1.0
       / NULLIF(COUNT(DISTINCT g.user_id), 0) AS retention
FROM grp g
LEFT JOIN mart_retention r ON r.user_id = g.user_id
GROUP BY g.variant
ORDER BY g.variant
