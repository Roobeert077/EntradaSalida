FROM python:3.12-slim

# Tesseract (OCR con español) y zbar (códigos de barras)
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa libzbar0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

# Datos persistentes (etiquetas aprendidas, sesión de Microsoft, Excel local de pruebas)
ENV PLANTILLAS_FILE=/data/plantillas.json \
    GRAPH_TOKEN_CACHE=/data/token_cache.json \
    LOCAL_EXCEL_FILE=/data/entradas_salidas.xlsx \
    PYTHONUNBUFFERED=1
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/config')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
