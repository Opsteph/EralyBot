FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt tzdata
COPY . .
ENV DATABASE_PATH=/data/eraly.sqlite3
CMD ["python", "bot.py"]
