FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

# Dependencies first, so that changing the code does not reinstall them.
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd --system --uid 10001 --no-create-home app

COPY app ./app
COPY migrations ./migrations

USER app
EXPOSE 8000

# Checked every 2 s while starting (the default is 5 s): the web container waits for this.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=2s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

# X-Forwarded-For is only believed from the addresses in FORWARDED_ALLOW_IPS
# (uvicorn reads that variable; default 127.0.0.1). Compose sets it to the web container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "2"]
