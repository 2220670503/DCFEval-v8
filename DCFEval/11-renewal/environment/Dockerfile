FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libreoffice-calc nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir openpyxl==3.1.5 XlsxWriter==3.2.9
WORKDIR /app
COPY data/11-renewal/ /app/data/
RUN cd /app/data && printf '%s\n' '05ed825b1ad378723dec68c3614237e47ad3d67d582012ce33c77de86b580350  .checksums.sha256' | sha256sum -c - \
    && sha256sum -c .checksums.sha256 && rm .checksums.sha256
