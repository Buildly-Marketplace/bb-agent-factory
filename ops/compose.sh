#!/bin/bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

compose() {
  docker compose "$@"
}

case "${1:-status}" in
  start)
    compose up --build -d
    ;;
  stop)
    compose down
    ;;
  restart)
    compose down
    compose up --build -d
    ;;
  logs)
    compose logs -f app
    ;;
  status)
    compose ps
    ;;
  *)
    echo "Usage: ./ops/compose.sh {start|stop|restart|logs|status}"
    exit 1
    ;;
esac
