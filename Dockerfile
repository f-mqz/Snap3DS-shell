FROM mcr.microsoft.com/playwright/python:v1.49.0-noble

RUN pip install --no-cache-dir flask pillow qrcode

WORKDIR /app
COPY serveur.py /app/serveur.py

CMD[ "python", "-u", "/app/serveur.py"]
