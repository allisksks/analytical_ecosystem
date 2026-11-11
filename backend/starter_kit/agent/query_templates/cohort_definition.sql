-- Когорта установок: один игрок = одна строка с датой установки и атрибутами.
-- Основа для всех когортных шаблонов (retention, ARPU, воронки).
-- Параметры: {cohort_days} - глубина окна установок в днях, {maturity_days} - сколько дней когорта должна дозреть.
-- Колонки: user_id, install_date, install_ts, platform, country, source, app_version
SELECT user_id, install_date, install_ts, platform, country, source, app_version
FROM users
WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
  AND install_date <= CURRENT_DATE - INTERVAL '{maturity_days} day'
