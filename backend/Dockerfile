FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
COPY requirements ./requirements
ARG PASSAGE_BACKEND_LOCK=intelligence.lock
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --no-deps -r "requirements/${PASSAGE_BACKEND_LOCK}" \
    && python -m pip check
RUN useradd --create-home --uid 10001 passage \
    && install -d -o passage -g passage /var/lib/passage/artifacts
COPY passage ./passage
COPY alembic ./alembic
COPY alembic.ini ./
USER passage
EXPOSE 8000 8001
CMD ["python", "-m", "uvicorn", "passage.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
