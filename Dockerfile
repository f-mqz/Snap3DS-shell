FROM mcr.microsoft.com/playwright/python:v1.49.0-noble

RUN apt-get update && apt-get install -y xvfb x11vnc novnc websockify nginx && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir flask pillow qrcode

WORKDIR /app
COPY serveur.py /app/serveur.py

RUN printf 'server {\n listen 10000;\n location / { proxy_pass http://127.0.0.1:5000; }\n location /vnc/ { proxy_pass http://127.0.0.1:6080/; proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade"; }\n}\n' > /etc/nginx/sites-available/default

EXPOSE 10000
CMD ["sh", "-c", "Xvfb :99 -screen 0 1024x768x16 & export DISPLAY=:99 && x11vnc -display :99 -nopw -forever -shared -rfbport 5900 & websockify --web /usr/share/novnc/ 6080 localhost:5900 & nginx -g 'daemon off;' & PORT=5000 python -u /app/serveur.py"]
