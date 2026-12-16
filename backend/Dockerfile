FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e .
ENV DATABASE_URL=sqlite:////app/data/docflow.db \
    BLOB_DIR=/app/data/blobs \
    PRICING_PATH=/app/config/pricing.yaml
CMD ["uvicorn", "docflow.main:app", "--host", "0.0.0.0", "--port", "8000"]
