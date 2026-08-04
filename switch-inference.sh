#!/usr/bin/env bash
#
# Switch which decision service owns host port 8000.
#
#   ./switch-inference.sh rule   -> demo_microservice on :8000
#   ./switch-inference.sh model  -> ai_microservice on :8000
#   ./switch-inference.sh status -> current container status
#

set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

BUILD=""
if [[ "${2:-}" == "--build" ]]; then
  BUILD="--build"
fi

case "${1:-}" in
  rule|demo)
    docker compose -f "$ROOT_DIR/ai_microservice/docker-compose.yml" down >/dev/null 2>&1 || true
    docker compose -f "$ROOT_DIR/demo_microservice/docker-compose.yml" up -d $BUILD
    echo "Inference mode: RULE — cartflip_demo_microservice active on :8000"
    ;;
  model|ai)
    docker compose -f "$ROOT_DIR/demo_microservice/docker-compose.yml" down >/dev/null 2>&1 || true
    docker compose -f "$ROOT_DIR/ai_microservice/docker-compose.yml" up -d $BUILD
    echo "Inference mode: MODEL — cartflip_ai_microservice active on :8000"
    ;;
  status)
    docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
    ;;
  *)
    echo "usage: $0 rule|model|status [--build]" >&2
    exit 1
    ;;
esac
