FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app:/app/apps/api
COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY alembic.ini /app/alembic.ini
COPY apps/api/app /app/apps/api/app
COPY apps/api/migrations /app/apps/api/migrations
COPY packages /app/packages
RUN useradd --create-home --no-log-init vindex
USER vindex
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--app-dir","apps/api","--host","0.0.0.0","--port","8000"]
