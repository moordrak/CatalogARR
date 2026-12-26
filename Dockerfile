FROM python:3.13-alpine
RUN pip install --no-cache-dir pillow
RUN apk add --no-cache tini && adduser -D -H -u 1000 catalogarr && install -d -o catalogarr -g catalogarr /data
WORKDIR /app
COPY refresh.py web.py search.py extras.py programs.py jellyfin.py coming.py covers.py users.py title_requests.py critics.json docker/start.sh ./
COPY web ./web
COPY fonts ./fonts
ENV PYTHONUTF8=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER catalogarr
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/session', timeout=4)"]
ENTRYPOINT ["/sbin/tini", "--", "sh", "/app/start.sh"]
