# Used by both the `sim` and `worker` services (different commands). Build context: repo root.
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY pyproject.toml ./
COPY worker ./worker
COPY api ./api
COPY db ./db
RUN pip install -e ".[dev]"
COPY tests ./tests
CMD ["python", "-m", "worker.run"]
