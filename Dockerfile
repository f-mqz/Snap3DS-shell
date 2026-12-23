FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y libatomic1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install chromium --with-deps
COPY serveur.py .
EXPOSE 10000
CMD ["python", "serveur.py"]
