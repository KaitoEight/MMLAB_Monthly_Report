#!/usr/bin/env bash
# docker compose cho MMLab Reporter trên 192.168.28.17.
# Máy này cùng mạng với 192.168.28.16 (máy phục vụ mmlab.uit.edu.vn) nên không vướng tường lửa.
# Tài khoản mmlab thuộc nhóm docker nên không cần sudo. Dữ liệu và secrets nằm ở /home/mmlab/reporter-data.
# Ví dụ:  deploy/reporter-2817.sh up -d --build api worker     deploy/reporter-2817.sh ps     deploy/reporter-2817.sh logs --tail 50 worker
set -euo pipefail
cd "$(dirname "$0")/.."
export REPORTER_UID=1001 REPORTER_GID=1001
# ~/.docker/config.json của máy này dùng credsStore của desktop; trong phiên SSH không có nên docker không kéo nổi
# image công khai. Dùng thư mục cấu hình docker riêng, trống, để không phải đăng nhập và không đụng cấu hình sẵn có.
export DOCKER_CONFIG=/home/mmlab/reporter-data/dockercfg
export REPORTER_DATA=/home/mmlab/reporter-data/data REPORTER_SECRETS=/home/mmlab/reporter-data/secrets
exec docker compose -f compose.reporter.yaml -p mmlab-reporter "$@"
