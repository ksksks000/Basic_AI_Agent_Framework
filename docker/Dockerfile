FROM python:3.11-slim

WORKDIR /app

# 从子目录构建，COPY 路径需要相对于 build context（项目根目录）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

COPY . .

RUN useradd -m appuser && \
    mkdir -p logs data/conversations data/chroma_db && \
    chown -R appuser:appuser /app

USER appuser

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

EXPOSE 7860

CMD ["python", "main.py", "--web"]
