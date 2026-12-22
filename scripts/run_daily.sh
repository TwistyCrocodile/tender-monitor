#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$PROJECT_DIR/logs"
LOG_FILE="$LOG_DIR/daily_$(date +%F).log"

mkdir -p "$LOG_DIR"
cd "$PROJECT_DIR"

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting daily tender collection"
  source "$PROJECT_DIR/.venv/bin/activate"
  python main.py
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Finished daily tender collection"
} >> "$LOG_FILE" 2>&1
