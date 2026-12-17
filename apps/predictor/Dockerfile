# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="aiops-predictor" \
      org.opencontainers.image.description="Live MongoDB retention-lag predictor (Random Forest + three-layer verdict)"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    MODEL_PATH=/app/model/warning_model.joblib

WORKDIR /app

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser

COPY requirements.txt .
COPY wheels/ /wheels/
RUN pip install --no-index --find-links=/wheels -r requirements.txt && rm -rf /wheels

COPY --chown=10001:10001 model/ ./model/
COPY --chown=10001:10001 src/ ./

USER 10001

CMD ["python", "predictor.py"]
