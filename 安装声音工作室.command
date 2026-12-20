#!/bin/sh
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
echo "安装 HachiMic 哈基麦 · 给你的 AI 一个声音。"
if ! command -v uv >/dev/null; then
  echo "请先安装 uv，详见 README 或 https://docs.astral.sh/uv/"
  printf '按回车关闭此窗口 '
  read -r answer
  exit 1
fi
./voice doctor || exit 1
echo
echo "随附「预设音色1-哈基米」，装好配音模型就能试用。"
echo "配音依赖 Qwen3-TTS。听写为可选组件，使用前请阅读 README 中的模型许可。"
echo "1  仅安装配音"
echo "2  配音和本地听写"
echo "其他键退出"
printf '请选择 '
read -r choice
case "$choice" in
  1) ./voice install --yes || exit 1 ;;
  2) ./voice install --yes --with-asr || exit 1 ;;
  *) exit 0 ;;
esac
./voice open
