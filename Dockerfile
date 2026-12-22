# Чтение PDF, Word и сканов. Языковые файлы нужны, чтобы читались сканы на русском, казахском и кыргызском.
FROM ghcr.io/docling-project/docling-serve-cpu:v1.43.0 AS docling
COPY --chmod=644 tessdata/*.traineddata /usr/share/tesseract/tessdata/

# Страница «Создать резюме»
FROM python:3.13-slim AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --chmod=644 app.py extract.py ./
COPY web ./web
RUN chmod -R a+rX web
USER nobody
CMD ["sh", "-c", "exec python app.py --host 0.0.0.0 --port $PORT"]
