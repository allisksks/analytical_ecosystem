# Вариант для Slack (не входит в основной путь)

Чат-бот агента с кнопками и дайджест мониторинга с кнопками. Для него нужно создать Slack-приложение
(права администратора рабочего пространства), поэтому в основной путь развёртывания он не включён: основной путь
работает на почте ([../README.md](../README.md)).

- `agent-slack.workflow.json` — вопросы по `@analytics-agent`, ответ в ветке, уточнения кнопками, «Собрать отчёт в BI»,
  карточка эскалации, обработка кнопок дайджеста;
- `agent-monitoring-slack.workflow.json` — дайджест мониторинга: черновик владельцу в личку и «Опубликовать в канал»;
- `slack-app-manifest.yaml` — манифест приложения (замените `PUBLIC_HOST`).

Переменные окружения n8n для этого варианта: `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`, `ANALYST_CHANNEL`,
`ANALYTICS_CHANNEL`, `AGENT_ALLOWED_CHANNELS`, `MONITORING_OWNER` (их нужно добавить в `docker-compose.n8n.yml`),
а также `NODE_FUNCTION_ALLOW_BUILTIN=crypto`. Проверялось на настоящем n8n 1.80.3 с заглушкой Slack API.
