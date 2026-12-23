FROM https://microsoft.com
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY serveur.py .
EXPOSE 10000
CMD ["python", "serveur.py"]
