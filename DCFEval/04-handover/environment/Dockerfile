FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libreoffice-calc nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir openpyxl==3.1.5 XlsxWriter==3.2.9
WORKDIR /app
COPY data/04-handover/ /app/data/
RUN cd /app/data && printf '%s\n' '91435e58c1268d8fbf93c5ecef670592d6b58e8354b9d6f4c1a9e425850ee779  .checksums.sha256' | sha256sum -c - \
    && sha256sum -c .checksums.sha256 && rm .checksums.sha256
