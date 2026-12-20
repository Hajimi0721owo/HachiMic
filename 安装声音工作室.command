#!/bin/sh
cd "$(dirname "$0")" || exit 1
echo "安装完成后将打开本机工作室。取消不会安装或启动。"
if ./voice setup && ./voice open; then
    exit 0
fi
echo "本次未继续。请看上方提示或 docs/deployment.md，重试会复用已校验的文件。"
printf '按回车关闭此窗口 '
read -r answer
exit 1
