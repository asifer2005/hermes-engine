FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"
COPY pyproject.toml uv.lock ./
COPY hermes_trading ./hermes_trading
COPY state/goal.yaml state/strategy.example.yaml /app/seed/
RUN uv sync --locked
ENV HERMES_TRADING_MODE=paper
ENV HERMES_TRADING_I_ACCEPT_RISK=false
CMD ["sh", "-c", "set -eu; test \"$RAILWAY_VOLUME_MOUNT_PATH\" = /app/state; mkdir -p state/history; cp -n seed/goal.yaml state/; cp -n state/strategy.example.yaml state/strategy.yaml; touch state/trades.jsonl state/hypotheses.jsonl; exec .venv/bin/python -u -m hermes_trading.run"]
