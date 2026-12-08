#!/bin/bash
# 启动脚本 - CLI 模式
# 用法: bash scripts/start.sh

set -e

# 获取项目根目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_ROOT"

echo "=========================================="
echo "  AI Agent Framework - CLI Mode"
echo "=========================================="

# 检查 .env 文件
if [ ! -f ".env" ]; then
    echo "[WARNING] .env file not found. Copy from .env.example:"
    echo "  cp .env.example .env"
    echo "  Then edit .env with your API key."
fi

# 检查 Python
if ! command -v python &> /dev/null; then
    echo "[ERROR] Python not found. Please install Python 3.11+"
    exit 1
fi

# 检查依赖
if [ ! -d ".venv" ] && [ ! -d "venv" ]; then
    echo "[INFO] No virtual environment found. Installing dependencies..."
    pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
fi

# 启动 CLI 模式
python main.py
