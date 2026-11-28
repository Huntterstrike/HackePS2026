FROM python:3.13-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY backend ./backend
COPY ai/vehicle360 ./ai/vehicle360
# Mapa de calor de la banda (rules.with_wear_map): solo código puro de ai/tyres, sin PaddleOCR.
COPY ai/tyres ./ai/tyres
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]

FROM api AS worker
RUN pip install --no-cache-dir -r ai/vehicle360/requirements.txt
RUN python -m ai.vehicle360.fetch_models --models /models \
    && python -m ai.vehicle360.fetch_models --models /models --detector colcar
ENV WALKAROUND_MODELS=/models
ENTRYPOINT ["python", "-m", "backend.tools.walkaround_worker"]
CMD []
