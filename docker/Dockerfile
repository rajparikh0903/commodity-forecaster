# Build from the project folder:  docker build -f docker/Dockerfile -t commodity-api .
FROM python:3.14-slim
WORKDIR /app

COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

COPY common.py commodities.py .
COPY api/ api/
COPY configs/ configs/
COPY evaluation/results.json evaluation/

# the database is not baked into the image; mount its folder here
ENV COMMODITY_DB=/app/data/duckdb/commodities.duckdb
# the app user has no home folder, so downloads go to /tmp
ENV HF_HOME=/tmp/huggingface
RUN useradd --no-create-home app
USER app

EXPOSE 8000
# hosts such as Render choose the port through PORT
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
