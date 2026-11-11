-- Retention дня N по когортам установок.
-- День 0 - день установки. Считается точное совпадение дня (вернулся ровно в день N), а не "вернулся к дню N".
-- Когорты моложе N дней исключены: у них день N ещё не наступил.
-- Параметры: {cohort_days}, {retention_day}
-- Колонки: install_date, installs, retained_users, retention
SELECT install_date
     , COUNT(DISTINCT user_id) AS installs
     , COUNT(DISTINCT CASE WHEN day_n = {retention_day} THEN user_id END) AS retained_users
     , COUNT(DISTINCT CASE WHEN day_n = {retention_day} THEN user_id END) * 1.0
       / NULLIF(COUNT(DISTINCT user_id), 0) AS retention
FROM mart_retention
WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
  AND install_date <= CURRENT_DATE - INTERVAL '{retention_day} day'
GROUP BY install_date
ORDER BY install_date
