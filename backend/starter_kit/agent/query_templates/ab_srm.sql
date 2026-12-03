-- Проверка SRM: фактические доли групп эксперимента.
-- Отклонение от плановых 50/50 больше порога - повод не делать вывод и эскалировать аналитику.
-- Параметры: {experiment_key}
-- Колонки: variant, users, share
SELECT variant
     , COUNT(DISTINCT user_id) AS users
     , COUNT(DISTINCT user_id) * 1.0 / SUM(COUNT(DISTINCT user_id)) OVER () AS share
FROM ab_assignments
WHERE experiment_key = '{experiment_key}'
GROUP BY variant
ORDER BY variant
