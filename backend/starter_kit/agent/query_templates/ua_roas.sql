-- Окупаемость закупки по источникам: CPI и ROAS 7-го дня.
-- Берутся только когорты старше 7 дней: у молодых выручка D7 ещё не накоплена и ROAS занижен.
-- Органика исключена: у неё нет расходов, ROAS не определён.
-- Параметры: {cohort_days}
-- Колонки: source, installs, spend_usd, revenue_d7_usd, cpi, roas_d7
SELECT source
     , SUM(installs) AS installs
     , SUM(spend_usd) AS spend_usd
     , SUM(revenue_d7_usd) AS revenue_d7_usd
     , SUM(spend_usd) * 1.0 / NULLIF(SUM(installs), 0) AS cpi
     , SUM(revenue_d7_usd) * 1.0 / NULLIF(SUM(spend_usd), 0) AS roas_d7
FROM mart_ua
WHERE install_date >= CURRENT_DATE - INTERVAL '{cohort_days} day'
  AND install_date <= CURRENT_DATE - INTERVAL '7 day'
  AND source <> 'organic'
GROUP BY source
ORDER BY roas_d7 DESC
