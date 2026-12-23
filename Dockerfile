FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium
COPY . .
RUN mkdir -p /app/autopilot/data /app/seo_engine/data
ENV DASHBOARD_HOST=0.0.0.0 DASHBOARD_PORT=8000 AUTOSTART=true
EXPOSE 8000
CMD ["python", "run_headless.py"]
