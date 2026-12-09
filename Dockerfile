FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt 'psycopg[binary]==3.2.13'
COPY app.py llm.py knowledge.py import_medlineplus.py index.html kb.json ./
CMD ["sh","-c","uvicorn app:app --host 0.0.0.0 --port ${PORT:-8100} --no-access-log"]
