FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      verilator g++ make python3 python3-venv python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install -e .

ENV PATH=/opt/venv/bin:$PATH
ENV CHIPGUARD_DEMO_HOST=0.0.0.0
ENV PORT=10000

COPY . .

RUN useradd -m chipguard && \
    mkdir -p /app/runs && \
    chown -R chipguard:chipguard /app/runs

USER chipguard

EXPOSE 10000

CMD ["python3", "dashboard/server.py"]
