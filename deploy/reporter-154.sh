#!/usr/bin/env bash
# docker compose for MMLab Reporter on 192.168.20.154. Code and .env stay on the NAS (needed only to build and to start);
# data and secrets live on this machine's disk, so a reboot brings the app back before the NAS is mounted.
# Containers run as mmlabquanly: uid 1005, used on 192.168.20.245, belongs to someone else here.
# Examples:  deploy/reporter-154.sh up -d --build api worker     deploy/reporter-154.sh ps     deploy/reporter-154.sh logs --tail 50 worker
set -euo pipefail
cd "$(dirname "$0")/.."
exec sudo env REPORTER_UID=1016 REPORTER_GID=1019 \
  REPORTER_DATA=/srv/mmlab-reporter/data REPORTER_SECRETS=/srv/mmlab-reporter/secrets \
  docker compose -f compose.reporter.yaml -p mmlab-reporter "$@"
