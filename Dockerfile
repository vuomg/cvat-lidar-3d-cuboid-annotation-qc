FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cuboidqc ./cuboidqc
COPY scripts ./scripts
COPY configs ./configs
COPY tests ./tests
COPY extension/test ./extension/test
COPY extension/lib.js ./extension/lib.js

# Trong container phai nghe 0.0.0.0 de cong duoc publish; docker-compose chi publish ra 127.0.0.1 cua may host.
# Token luu o volume /state de giu nguyen giua cac lan chay.
EXPOSE 8766
ENTRYPOINT ["python", "scripts/run_server.py", "--host", "0.0.0.0", "--token-file", "/state/.qc_token"]
