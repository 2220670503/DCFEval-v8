FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libreoffice-calc nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir openpyxl==3.1.5 XlsxWriter==3.2.9
WORKDIR /app
COPY data/@TASK_ID@/ /app/data/
RUN cd /app/data && printf '%s\n' '@MANIFEST_SHA256@  .checksums.sha256' | sha256sum -c - \
    && sha256sum -c .checksums.sha256 && rm .checksums.sha256
