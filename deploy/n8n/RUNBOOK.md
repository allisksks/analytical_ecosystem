# Развёртывание за один присест: Slack + n8n + мониторинг на ВМ

Порядок продуман так, чтобы не упираться в «курицу и яйцо» (Slack проверяет адрес, когда n8n уже должен отвечать).
Время: 40–60 минут. Секреты вписываются только в `.env` на ВМ и в окружение n8n — в чат и репозиторий их не отправляем.

Что понадобится: консоль Яндекс Облака, SSH к ВМ (`ssh addesyatnikova@51.250.64.25`), права владельца рабочего
пространства Slack, учётка админа платформы (с двухфакторной авторизацией).

## Этап 0. Подготовка на ВМ (3 мин)

```bash
ssh addesyatnikova@51.250.64.25
cd ~/analytical_ecosystem
git pull
sudo docker compose ps          # все контейнеры healthy
df -h /                         # свободно больше 5 ГБ
```

## Этап 1. Сеть (3 мин)

Консоль Яндекс Облака → Виртуальные машины → `gamesight-demo` → Сеть → группа безопасности → добавить **входящие**
правила TCP **80** и **443** (источник `0.0.0.0/0`). Порт 80 нужен для выпуска сертификата, 443 — для Slack и n8n.

Адрес: `PUBLIC_HOST=51-250-64-25.sslip.io` (IP через дефисы; домен покупать не нужно). Платформа будет на
`https://51-250-64-25.sslip.io`, n8n — на `https://n8n.51-250-64-25.sslip.io`.

## Этап 2. Slack-приложение (10 мин)

1. https://api.slack.com/apps → **Create New App → From an app manifest** → выберите рабочее пространство.
2. Вставьте содержимое [slack-app-manifest.yaml](slack-app-manifest.yaml), заменив `PUBLIC_HOST` на
   `51-250-64-25.sslip.io` (две строки `request_url`). Slack может написать, что адрес пока не проверен, — это нормально,
   n8n ещё не запущен; создавайте приложение.
3. **Install to Workspace** → разрешить.
4. Скопируйте и сохраните в блокнот (не в чат): **Bot User OAuth Token** (`xoxb-…`, раздел OAuth & Permissions) и
   **Signing Secret** (раздел Basic Information).
5. В Slack создайте (или выберите) каналы: канал аналитики (куда публикуются дайджесты и где задают вопросы) и канал
   для эскалаций (можно тот же). В каждом: `/invite @analytics-agent`.
6. Соберите идентификаторы: канал → название канала → внизу **Channel ID** (`C…`); свой профиль → ⋯ → **Copy member ID**
   (`U…`) — это владелец дайджеста, черновик придёт ему в личку.

## Этап 3. Сервисный токен платформы (5 мин)

1. Узнайте id проекта (на ВМ):
   ```bash
   sudo docker compose exec -T postgres psql -U platform -d platform -tAc "select id, name from projects"
   ```
   Нужен id проекта **Iron Shells**.
2. Войдите в платформу админом (с кодом 2FA) → **Администрирование → Токены → Создать**: имя `slack-agent`, проект
   Iron Shells, срок 365 дней, права: `kb:ask`, `semantic:view`, `dashboards:view`, `dashboards:edit_own`.
   Токен показывается один раз — сохраните в блокнот.

## Этап 4. Секреты и запуск (10 мин)

На ВМ откройте `.env` (`nano .env`) и допишите (значения — ваши):

```bash
PUBLIC_HOST=51-250-64-25.sslip.io
N8N_ENCRYPTION_KEY=<любая длинная случайная строка, например результат: openssl rand -hex 24>
PLATFORM_AGENT_TOKEN=<токен из этапа 3>
AGENT_PROJECT_ID=<id проекта из этапа 3>
SLACK_BOT_TOKEN=xoxb-...
SLACK_SIGNING_SECRET=...
ANALYST_CHANNEL=C...            # канал для карточек эскалаций
ANALYTICS_CHANNEL=C...          # канал, куда публикуется одобренный дайджест
AGENT_ALLOWED_CHANNELS=C...     # где агент отвечает на упоминание (через запятую; пусто = везде)
MONITORING_OWNER=U...           # кому в личку приходит черновик дайджеста
```

И два параметра для работы по HTTPS (замените существующие строки):

```bash
PUBLIC_URL=https://51-250-64-25.sslip.io
COOKIE_SECURE=true
```

Запуск (платформа + n8n + Caddy с HTTPS):

```bash
sudo docker compose -f docker-compose.yml -f deploy/n8n/docker-compose.n8n.yml --env-file .env up -d
sudo docker compose ps
```

Проверка: через минуту откройте `https://51-250-64-25.sslip.io` (платформа, замок в адресной строке) и
`https://n8n.51-250-64-25.sslip.io` (n8n). Если сертификат не выдан, смотрите `sudo docker compose logs caddy` —
почти всегда это закрытые порты 80/443 (этап 1).

После перехода на HTTPS заходите в платформу только по `https://…` (по `http://IP:8080` вход с защищённой cookie не
сработает).

## Этап 5. n8n (7 мин)

1. Откройте `https://n8n.51-250-64-25.sslip.io`, создайте владельца n8n (свой e-mail и пароль).
2. Workflows → **Add workflow → ⋯ → Import from File**, по очереди:
   `deploy/n8n/agent-slack.workflow.json` и `deploy/n8n/agent-monitoring.workflow.json`
   (скачайте из репозитория на ноутбук). Учётные данные в узлах не нужны: ключи читаются из окружения.
3. В каждом workflow включите переключатель **Active** (справа вверху).

## Этап 6. Связать Slack с n8n (5 мин)

В настройках Slack-приложения:
- **Event Subscriptions** → Request URL (`https://n8n.51-250-64-25.sslip.io/webhook/agent-slack-events`) →
  **Retry**, должно стать **Verified** → Save Changes.
- **Interactivity & Shortcuts** → Request URL (`…/webhook/agent-slack-actions`) → Save Changes.
- Если Slack просит, нажмите **Reinstall to Workspace**.

## Этап 7. Проверка (10 мин)

1. В канале аналитики: `@analytics-agent какой у нас retention?` → в ветке придут кнопки D1/D7/D30 и периоды → нажмите
   D7 и «30 дней» → ответ с графиком-ссылкой и кнопкой **«Собрать отчёт в BI»**.
2. `@analytics-agent Значит, сундуки повышают retention?` → в канале эскалаций появится карточка.
3. n8n → workflow мониторинга → **Execute workflow** → в личку придёт черновик дайджеста → кнопка
   **«Опубликовать в канал»** отправляет его в канал аналитики.
4. Платформа → раздел «Мониторинг»: вкладки «UA-когорты», «Платежи и данные», «Матчмейкинг».

## Этап 8. Демо-данные по ночам (3 мин)

Демо-данные генерируются на дату запуска; через день «вчера» в них пусто, и проверки мониторинга справедливо краснеют
(«данные не пришли»). Чтобы демо жило, обновляйте их ночью:

```bash
chmod +x deploy/refresh-demo-data.sh
( crontab -l 2>/dev/null; echo "15 3 * * * cd ~/analytical_ecosystem && ./deploy/refresh-demo-data.sh >> /tmp/refresh-demo.log 2>&1" ) | crontab -
```

## Этап 9. После записи видео (5 мин)

- Смените пароли демо-пользователей и пароль админа; пароль `demo-pass-2026` лежит в публичном репозитории.
- В группе безопасности закройте порт 8080: снаружи всё идёт через Caddy на 443.
- Ключи Slack и токен платформы храните только в `.env`; при утечке — перевыпустить (Slack: Regenerate; платформа:
  удалить токен и создать новый).

## Если что-то не так

| Симптом | Причина и что делать |
|---|---|
| Slack: «Your URL didn't respond» | n8n не запущен, workflow не Active или порты 80/443 закрыты; после исправления — Retry |
| В n8n запрос от Slack завершается ошибкой, Slack пишет 403 | неверный `SLACK_SIGNING_SECRET` в `.env` (после правки: `docker compose … up -d n8n`) |
| Бот не отвечает в канале | бота нет в канале (`/invite @analytics-agent`) или канал не в `AGENT_ALLOWED_CHANNELS` |
| «Платформа сейчас недоступна» в ветке | токен платформы истёк/неверный (`PLATFORM_AGENT_TOKEN`) или не те права; 401/403 видно в n8n → Executions |
| Кнопка «Собрать отчёт в BI» отвечает ошибкой | у токена нет `dashboards:view` / `dashboards:edit_own` |
| Мониторинг весь красный, «данные не пришли» | демо-данные устарели: `./deploy/refresh-demo-data.sh` (этап 8) |
| Диск заполнен | `sudo docker system df`, `sudo docker builder prune -af`; логи ClickHouse ограничены конфигом `deploy/clickhouse/system-logs.xml` |
