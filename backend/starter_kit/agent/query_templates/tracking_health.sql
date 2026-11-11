-- Сверка события покупки с отчётом стора по платформе и версии: доля покупок, дошедших до аналитики.
-- Заметно меньше 1 - событие теряется, выручку по событиям считать нельзя (см. data_quirks.md).
-- Параметры: {days}
-- Колонки: platform, app_version, store_purchases, tracked_purchases, tracked_share
WITH store AS (
    SELECT platform, app_version, COUNT(*) AS store_purchases
    FROM payments
    WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day'
    GROUP BY platform, app_version
), tracked AS (
    SELECT platform, app_version, COUNT(*) AS tracked_purchases
    FROM events
    WHERE event_name = 'iap_purchase'
      AND event_date >= CURRENT_DATE - INTERVAL '{days} day'
    GROUP BY platform, app_version
)
SELECT s.platform
     , s.app_version
     , s.store_purchases
     , COALESCE(t.tracked_purchases, 0) AS tracked_purchases
     , COALESCE(t.tracked_purchases, 0) * 1.0 / NULLIF(s.store_purchases, 0) AS tracked_share
FROM store s
LEFT JOIN tracked t ON t.platform = s.platform AND t.app_version = s.app_version
ORDER BY s.platform, s.app_version
