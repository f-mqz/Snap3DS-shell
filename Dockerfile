FROM python:3.11-slim
RUN pip install --no-cache-dir flask pillow qrcode playwright && playwright install --with-deps chromium
WORKDIR /app
COPY serveur.py /app/serveur.py
CMD ["python", "-u", "/app/serveur.py"]
