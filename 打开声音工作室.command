#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! ./voice open; then
  echo "请先按 README 安装 HachiMic，或将错误信息交给协助安装的 AI。"
  printf '按回车关闭此窗口 '
  read -r answer
fi
