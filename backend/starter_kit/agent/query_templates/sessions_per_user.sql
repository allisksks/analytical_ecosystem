-- Среднее число сессий на активного игрока по дням.
-- Длительности сессии в данных нет (нет события конца сессии) - агент не должен её вычислять.
-- Параметры: {days}
-- Колонки: event_date, sessions, users, sessions_per_user
SELECT event_date
     , COUNT(*) AS sessions
     , COUNT(DISTINCT user_id) AS users
     , COUNT(*) * 1.0 / NULLIF(COUNT(DISTINCT user_id), 0) AS sessions_per_user
FROM events
WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day'
  AND event_name = 'session_start'
GROUP BY event_date
ORDER BY event_date
