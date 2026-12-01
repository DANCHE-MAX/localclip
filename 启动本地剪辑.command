#!/bin/bash
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
"$APP_DIR/start.sh"
RESULT=$?
if [ "$RESULT" -ne 0 ]; then
  echo ''
  echo '启动未完成。上方是原因，按回车关闭窗口。'
  read -r
fi
