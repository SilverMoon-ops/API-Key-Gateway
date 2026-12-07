FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY migrations ./migrations

RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
# One worker per container: instances are the unit of scaling, so
# `docker compose up --scale api=N` is exactly "N instances".
CMD ["uvicorn", "app.asgi:app", "--host", "0.0.0.0", "--port", "8000"]
