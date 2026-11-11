-- Воронка туториала: доля когорты, дошедшая до шага K или дальше.
-- "Дошёл до шага или дальше" устойчивее подсчёта каждого шага отдельно: потерянное событие
-- одного шага не делает воронку немонотонной.
-- Параметры: {cohort_days}
-- Колонки: step, users, installs, share
WITH cohort AS (
    SELECT user_id
    FROM users
    WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
      AND install_date <= CURRENT_DATE - INTERVAL '1 day'
), reached AS (
    SELECT e.user_id, MAX(CAST(CAST(e.params AS JSON) ->> 'step' AS INT)) AS max_step
    FROM events e
    JOIN cohort c ON c.user_id = e.user_id
    WHERE e.event_name = 'tutorial_step'
      AND e.event_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
    GROUP BY e.user_id
), steps AS (
    SELECT DISTINCT CAST(CAST(params AS JSON) ->> 'step' AS INT) AS step
    FROM events
    WHERE event_name = 'tutorial_step'
      AND event_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
)
SELECT s.step
     , COUNT(DISTINCT r.user_id) AS users
     , (SELECT COUNT(*) FROM cohort) AS installs
     , COUNT(DISTINCT r.user_id) * 1.0 / NULLIF((SELECT COUNT(*) FROM cohort), 0) AS share
FROM steps s
LEFT JOIN reached r ON r.max_step >= s.step
GROUP BY s.step
ORDER BY s.step
