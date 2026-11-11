-- Воронка уровней: доля когорты, начавшая и прошедшая каждый уровень за первые {lifetime} дней.
-- Знаменатель - вся когорта (включая тех, у кого нет событий уровней), а не "игроки с хотя бы одним уровнем".
-- Параметры: {cohort_days}, {lifetime}, {max_level}
-- Колонки: level, users_started, users_completed, installs, started_share, completed_share
WITH cohort AS (
    SELECT user_id, install_date
    FROM users
    WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
      AND install_date <= CURRENT_DATE - INTERVAL '{lifetime} day'
), lv AS (
    SELECT e.user_id
         , CAST(CAST(e.params AS JSON) ->> 'level' AS INT) AS level
         , e.event_name
    FROM events e
    JOIN cohort c ON c.user_id = e.user_id
    WHERE e.event_name IN ('level_start', 'level_complete')
      AND e.event_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
      AND e.event_date >= c.install_date
      AND e.event_date < c.install_date + INTERVAL '{lifetime} day'
)
SELECT level
     , COUNT(DISTINCT CASE WHEN event_name = 'level_start' THEN user_id END) AS users_started
     , COUNT(DISTINCT CASE WHEN event_name = 'level_complete' THEN user_id END) AS users_completed
     , (SELECT COUNT(*) FROM cohort) AS installs
     , COUNT(DISTINCT CASE WHEN event_name = 'level_start' THEN user_id END) * 1.0
       / NULLIF((SELECT COUNT(*) FROM cohort), 0) AS started_share
     , COUNT(DISTINCT CASE WHEN event_name = 'level_complete' THEN user_id END) * 1.0
       / NULLIF((SELECT COUNT(*) FROM cohort), 0) AS completed_share
FROM lv
WHERE level <= {max_level}
GROUP BY level
ORDER BY level
