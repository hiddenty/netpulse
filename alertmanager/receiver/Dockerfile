# netpulse alert-receiver: Alertmanager webhook -> JSON Lines file (+ optional Telegram).
# Built by `make up` as netpulse/alert-receiver:<RECEIVER_VERSION in the Makefile>.
# Base image pinned to an exact Python patch release and Debian release.
FROM python:3.14.2-slim-trixie

# No pip packages: receiver.py uses the standard library only.
COPY receiver.py /app/receiver.py

# -u: unbuffered stdout, so each alert line shows in `docker logs` immediately.
# The node runs as the host user (topology `user:`), so the bind-mounted
# data/alerts/ is writable without chmod 777.
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"]
ENTRYPOINT ["python3", "-u", "/app/receiver.py"]
