#!/bin/sh
# Creates the SMTP credential from SMTP_* of .env, imports the agent workflows into n8n and activates them.
# Run from the repository root after the stack with deploy/n8n/docker-compose.n8n.yml is up:
#   ./deploy/n8n/setup-n8n.sh
# Idempotent: running it again updates the credential and the workflows in place.
set -eu
ENV_FILE="${ENV_FILE:-.env}"
get() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed 's/^"\(.*\)"$/\1/'; }
DC="docker compose -f docker-compose.yml -f deploy/n8n/docker-compose.n8n.yml --env-file $ENV_FILE"
$DC ps >/dev/null 2>&1 || DC="sudo -n $DC"

SMTP_HOST=$(get SMTP_HOST); SMTP_PORT=$(get SMTP_PORT); SMTP_USER=$(get SMTP_USER); SMTP_PASSWORD=$(get SMTP_PASSWORD)
[ -n "$SMTP_HOST" ] && [ -n "$SMTP_USER" ] && [ -n "$SMTP_PASSWORD" ] || { echo "Set SMTP_HOST, SMTP_PORT, SMTP_USER and SMTP_PASSWORD in $ENV_FILE" >&2; exit 1; }
SMTP_PORT=${SMTP_PORT:-465}
SECURE=true; [ "$SMTP_PORT" = "465" ] || SECURE=false   # 465 = implicit TLS; 587 = STARTTLS

# the credential (n8n encrypts it with N8N_ENCRYPTION_KEY of the running instance)
python3 - "$SMTP_HOST" "$SMTP_PORT" "$SMTP_USER" "$SMTP_PASSWORD" "$SECURE" <<'PY' | $DC exec -T n8n sh -c 'cat > /tmp/smtp-credential.json'
import json, sys
host, port, user, password, secure = sys.argv[1:6]
print(json.dumps([{"id": "SMTP_CREDENTIAL_ID", "name": "SMTP (почта для дайджестов)", "type": "smtp",
                   "data": {"user": user, "password": password, "host": host, "port": int(port), "secure": secure == "true",
                            "disableStarttls": False, "hostName": ""}}]))
PY
$DC exec -T n8n n8n import:credentials --input=/tmp/smtp-credential.json
$DC exec -T n8n rm -f /tmp/smtp-credential.json

for f in agent-monitoring agent-escalations; do
  $DC exec -T n8n sh -c "cat > /tmp/$f.json" < "deploy/n8n/$f.workflow.json"
  python3 - "deploy/n8n/$f.workflow.json" <<'PY' | $DC exec -T n8n sh -c "cat > /tmp/$f.import.json"
import json, sys
print(json.dumps([json.load(open(sys.argv[1], encoding="utf-8"))]))
PY
  $DC exec -T n8n n8n import:workflow --input="/tmp/$f.import.json"
done
$DC exec -T n8n n8n update:workflow --all --active=true
$DC restart n8n
echo "Done: the workflows are imported and active. Open the n8n editor, create the owner account and press Execute workflow to try."
