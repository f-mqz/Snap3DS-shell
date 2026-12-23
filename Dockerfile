FROM https://microsoft.com

RUN apt-get update && apt-get install -y xvfb x11vnc novnc websockify && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir flask pillow qrcode

WORKDIR /app
COPY serveur.py /app/serveur.py

CMD ["sh", "-c", "Xvfb :99 -screen 0 1024x768x16 & export DISPLAY=:99 && x11vnc -display :99 -nopw -forever -shared -rfbport 5900 & websockify --web /usr/share/novnc/ 6080 localhost:5900 & python serveur.py"]
