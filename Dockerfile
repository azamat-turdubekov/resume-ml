# Чтение PDF, Word и сканов. Языковые файлы нужны, чтобы читались сканы на русском, казахском и кыргызском.
FROM ghcr.io/docling-project/docling-serve-cpu:v1.43.0 AS docling
COPY --chmod=644 tessdata/*.traineddata /usr/share/tesseract/tessdata/

# Страница «Создать резюме»
FROM ubuntu:24.04 AS app
# LibreOffice нужен только для старого формата .doc: Docling его не открывает
RUN apt-get update && apt-get install -y --no-install-recommends python3 libreoffice-writer-nogui && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --chmod=644 app.py extract.py tech.py ./
COPY web ./web
RUN chmod -R a+rX web
USER nobody
CMD ["sh", "-c", "exec python3 app.py --host 0.0.0.0 --port $PORT"]
