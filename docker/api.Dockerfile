FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY pacmed ./pacmed
COPY sql ./sql
COPY alembic.ini ./
COPY alembic ./alembic

RUN python -m pip install --no-cache-dir -U pip && \
    python -m pip install --no-cache-dir .

EXPOSE 8000

CMD ["uvicorn", "pacmed.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

