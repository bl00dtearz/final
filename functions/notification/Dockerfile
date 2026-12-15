FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./notification
RUN useradd --create-home appuser
USER appuser
EXPOSE 9000
HEALTHCHECK --interval=5s --timeout=3s --retries=10 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:9000/health', timeout=2)"
CMD ["uvicorn", "notification.server:app", "--host", "0.0.0.0", "--port", "9000"]
