FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app:/app/apps/api

COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY apps/api/app /app/apps/api/app
COPY packages /app/packages

RUN useradd --create-home --no-log-init vindex
USER vindex
CMD ["python", "-m", "app.workers.run_worker"]
