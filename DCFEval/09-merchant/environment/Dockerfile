FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libreoffice-calc nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir openpyxl==3.1.5 XlsxWriter==3.2.9
WORKDIR /app
COPY data/09-merchant/ /app/data/
RUN cd /app/data && printf '%s\n' 'bfc4bba3885a6a744d028d5c75d276ba58301ff7a41b027010e8b0184fbedfd2  .checksums.sha256' | sha256sum -c - \
    && sha256sum -c .checksums.sha256 && rm .checksums.sha256
