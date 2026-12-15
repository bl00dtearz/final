FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./payment_worker
RUN useradd --create-home appuser
USER appuser
# -u: unbuffered output, so logs appear immediately in `docker compose logs`
CMD ["python", "-u", "-m", "payment_worker.main"]
