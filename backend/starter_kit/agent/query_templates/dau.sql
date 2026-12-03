-- DAU по дням из сырых событий. Для разбивок по платформе, стране и источнику дешевле mart_monetisation.
-- Параметры: {days}
-- Колонки: event_date, dau
SELECT event_date, COUNT(DISTINCT user_id) AS dau
FROM events
WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day'
  AND event_name = 'session_start'
GROUP BY event_date
ORDER BY event_date
