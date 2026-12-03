FROM python:3.11-slim-bookworm AS verifier
WORKDIR /src/verification
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl zstd make libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY infra/install-lean.sh /tmp/install-lean.sh
COPY verification/lean-toolchain ./
RUN /tmp/install-lean.sh lean-toolchain /opt/lean
ENV PATH="/opt/lean/bin:${PATH}"
COPY verification/ ./
RUN lake --wfail build

FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
COPY backend/requirements ./requirements
ARG PASSAGE_BACKEND_LOCK=intelligence.lock
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 util-linux \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --no-deps -r "requirements/${PASSAGE_BACKEND_LOCK}" \
    && python -m pip check
RUN useradd --create-home --uid 10001 passage \
    && install -d -o passage -g passage /var/lib/passage/artifacts
COPY backend/passage ./passage
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY --from=verifier /src/verification/.lake/build/bin/passage_verify /usr/local/bin/passage_verify
USER passage
EXPOSE 8000 8001
CMD ["python", "-m", "uvicorn", "passage.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
