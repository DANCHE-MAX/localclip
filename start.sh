#!/bin/bash
set -e
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"
# Prefer this project's own Python; never use the livestream project's environment.
if [ ! -x .venv/bin/python ]; then
  PYTHON_BIN=""
  for candidate in python3.12 python3.13 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3,12))' >/dev/null 2>&1; then
      PYTHON_BIN="$(command -v "$candidate")"
      break
    fi
  done
  if [ -z "$PYTHON_BIN" ] && command -v uv >/dev/null 2>&1; then
    PYTHON_BIN="$(uv python find 3.12 2>/dev/null || true)"
  fi
  if [ -z "$PYTHON_BIN" ]; then
    echo '请先安装 Python 3.12 或更新版本，再双击启动。本工具优先在 Python 3.12 验证。'
    echo 'Python 官方下载：https://www.python.org/downloads/macos/'
    exit 1
  fi
  "$PYTHON_BIN" -m venv .venv
fi
.venv/bin/python -c 'import sys; raise SystemExit(sys.version_info < (3,12))'
if ! .venv/bin/python -c 'import av, imageio_ffmpeg' >/dev/null 2>&1; then
  echo '首次启动：正在为本项目安装视频处理依赖。'
  .venv/bin/python -m pip install -r requirements.txt
fi
if [ "$(uname -s)" = "Darwin" ] && ! .venv/bin/python -c 'import AppKit, Quartz, Vision, ApplicationServices' >/dev/null 2>&1; then
  echo '正在为剪映可视化执行安装本机桌面依赖。'
  .venv/bin/python -m pip install -r requirements-mac.txt
fi
exec .venv/bin/python -m localclip "$@"
