#!/bin/zsh
# 双击我就能启动账本服务
cd "$(dirname "$0")"

# 先看看是否已经在运行
if curl -s -m 1 http://127.0.0.1:8787/api/summary > /dev/null 2>&1; then
    echo "服务已经在跑了，不用重复启动。"
    echo "看板地址：http://localhost:8787"
    open "http://localhost:8787"
    exit 0
fi

echo "正在启动账本服务..."
python3 server.py
