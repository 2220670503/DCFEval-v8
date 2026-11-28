FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libreoffice-calc nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir openpyxl==3.1.5 XlsxWriter==3.2.9
WORKDIR /app
COPY data/14-renewal/ /app/data/
RUN cd /app/data && printf '%s\n' 'd21a6eeae58b59abf709bd59c99f7baadb2938ff3bee2349017c0307068394ca  .checksums.sha256' | sha256sum -c - \
    && sha256sum -c .checksums.sha256 && rm .checksums.sha256
