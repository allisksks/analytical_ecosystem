#!/bin/sh
# Regenerates the synthetic demo data up to yesterday and drops the query cache, so that the daily monitoring
# checks (which look at "yesterday") always have fresh data. Run from the repository root, e.g. from cron:
#   15 3 * * * cd ~/analytical_ecosystem && ./deploy/refresh-demo-data.sh >> /tmp/refresh-demo.log 2>&1
set -eu
DC="docker compose"
$DC ps >/dev/null 2>&1 || DC="sudo -n docker compose"
echo "$(date -u +%FT%TZ) refresh demo data"
$DC --profile demo run --rm demo-data
$DC exec -T valkey valkey-cli flushall
echo "$(date -u +%FT%TZ) done"
