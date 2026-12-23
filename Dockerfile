FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir flask pillow qrcode playwright && playwright install --with-deps chromium
WORKDIR /app
COPY serveur.py /app/serveur.py
CMD ["python", "-u", "/app/serveur.py"]
