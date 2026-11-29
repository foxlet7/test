FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN useradd --create-home --uid 1000 app

COPY . .
RUN pip install --upgrade pip && pip install ".[test]" && chown -R app:app /app
USER app

EXPOSE 8000
