#!/bin/bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

HOST="${AGENT_FACTORY_HOST:-0.0.0.0}"
PORT="${AGENT_FACTORY_PORT:-8000}"
APP_MODULE="${AGENT_FACTORY_APP_MODULE:-app.main:app}"
PYTHON_BIN="${AGENT_FACTORY_PYTHON:-}"

choose_python() {
  local candidates=()
  local interpreter

  if [[ -n "$PYTHON_BIN" ]]; then
    candidates+=("$PYTHON_BIN")
  fi
  if [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
    candidates+=("${VIRTUAL_ENV}/bin/python")
  fi
  if command -v python3.12 >/dev/null 2>&1; then
    candidates+=("python3.12")
  fi
  if command -v python3.11 >/dev/null 2>&1; then
    candidates+=("python3.11")
  fi
  if command -v python3 >/dev/null 2>&1; then
    candidates+=("python3")
  fi
  if command -v pyenv >/dev/null 2>&1; then
    if pyenv_interp="$(pyenv which python 2>/dev/null)"; then
      candidates+=("$pyenv_interp")
    fi
    if pyenv_root="$(pyenv root 2>/dev/null)"; then
      for pyenv_python in "$pyenv_root"/versions/*/bin/python; do
        if [[ -x "$pyenv_python" ]]; then
          candidates+=("$pyenv_python")
        fi
      done
    fi
  fi
  candidates+=("python")

  for interpreter in "${candidates[@]}"; do
    if is_supported_python "$interpreter" && interpreter_has_uvicorn "$interpreter"; then
      echo "$interpreter"
      return
    fi
  done

  echo ""
}

is_supported_python() {
  local interpreter="$1"
  "$interpreter" - <<'PY' >/dev/null 2>&1
import sys
raise SystemExit(0 if (sys.version_info.major > 3 or (sys.version_info.major == 3 and sys.version_info.minor >= 11)) else 1)
PY
}

interpreter_has_uvicorn() {
  local interpreter="$1"
  "$interpreter" - <<'PY' >/dev/null 2>&1
import importlib.util
raise SystemExit(0 if importlib.util.find_spec("uvicorn") else 1)
PY
}

ensure_supported_python() {
  local interpreter="$1"
  local version
  version="$($interpreter - <<'PY'
import sys
print(f"{sys.version_info.major}.{sys.version_info.minor}")
PY
)"
  if [[ -z "$version" ]]; then
    echo "Could not determine Python version for interpreter: $interpreter"
    exit 1
  fi

  local major="${version%%.*}"
  local minor="${version##*.}"
  if (( major < 3 || (major == 3 && minor < 11) )); then
    echo "Buildly Prime Agent Factory requires Python 3.11+ for local startup."
    echo "Detected $interpreter ($version)."
    echo "Set AGENT_FACTORY_PYTHON to a compatible interpreter, for example:"
    echo "  AGENT_FACTORY_PYTHON=/Users/greglind/.pyenv/versions/3.11.12/bin/python ./ops/startup.sh start"
    exit 1
  fi
}

start_app() {
  mkdir -p data
  local interpreter
  interpreter="$(choose_python)"
  if [[ -z "$interpreter" ]]; then
    echo "No compatible Python interpreter with uvicorn was found."
    echo "Expected: Python 3.11+ and the 'uvicorn' package installed."
    echo "Set AGENT_FACTORY_PYTHON explicitly, for example:"
    echo "  AGENT_FACTORY_PYTHON=/Users/greglind/.pyenv/versions/3.11.12/bin/python ./ops/startup.sh start"
    exit 1
  fi
  ensure_supported_python "$interpreter"
  exec "$interpreter" -m uvicorn "$APP_MODULE" --host "$HOST" --port "$PORT"
}

print_usage() {
  echo "Usage: ./ops/startup.sh [start|serve|stop|restart|logs|status]"
  echo "start|serve: run the app locally (also used as Docker entrypoint)."
  echo "stop|restart|logs|status: delegate to ./ops/compose.sh for container lifecycle."
}

run_compose_command() {
  local cmd="$1"
  if [[ -x "./ops/compose.sh" ]]; then
    exec ./ops/compose.sh "$cmd"
  fi
  echo "compose helper not found: ./ops/compose.sh"
  exit 1
}

case "${1:-start}" in
  start|serve)
    start_app
    ;;
  stop|restart|logs|status)
    run_compose_command "$1"
    ;;
  help|-h|--help)
    print_usage
    ;;
  *)
    print_usage
    exit 1
    ;;
esac
