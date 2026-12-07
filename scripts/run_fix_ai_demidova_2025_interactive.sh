#!/usr/bin/env bash
# Интерактивный прогон fix_tasks_with_ai для Демидовой 2025.
#
# ВАЖНО: запускать ТОЛЬКО в своём TTY-терминале Cursor/IDE
# (не через агент и не через pipe) — иначе правки уйдут в [AUTO].
#
# Промпт на расхождении:
#   y — принять правку
#   n — отклонить
#   e — открыть черновик в Cursor (-w) и править вручную
# После файла варианта: ещё раз y/n — записать JSON + SQLite.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ ! -t 0 ]]; then
  echo "ОШИБКА: stdin не TTY."
  echo "Запустите в интерактивном терминале:"
  echo "  cd $ROOT && bash scripts/run_fix_ai_demidova_2025_interactive.sh"
  exit 1
fi

.venv/bin/python - <<'PY'
from scripts.fix_tasks_with_ai import (
    YEARS_ONLY,
    VARIANTS_ONLY,
    PHYSICS_AUTHORS_ONLY,
    INTERACTIVE_CONFIRM,
)

print(f"PHYSICS_AUTHORS_ONLY={PHYSICS_AUTHORS_ONLY}")
print(f"YEARS_ONLY={YEARS_ONLY}")
print(f"VARIANTS_ONLY={VARIANTS_ONLY}")
print(f"INTERACTIVE_CONFIRM={INTERACTIVE_CONFIRM}")
assert YEARS_ONLY == {2025}, "В fix_tasks_with_ai.py: YEARS_ONLY = {2025}"
assert INTERACTIVE_CONFIRM is True, "INTERACTIVE_CONFIRM должен быть True"
assert PHYSICS_AUTHORS_ONLY and "demidova" in PHYSICS_AUTHORS_ONLY
print("Фильтры OK. Старт интерактивного прогона…")
print()
PY

exec .venv/bin/python -u scripts/fix_tasks_with_ai.py
