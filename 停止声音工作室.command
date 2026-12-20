#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ./voice stop; then
  echo "HachiMic 已停止。"
else
  printf '按回车关闭此窗口 '
  read -r answer
fi
