FROM node:22-bookworm-slim
ARG CODEX_VERSION=0.114.0
RUN apt-get update && apt-get install -y --no-install-recommends python3 git ca-certificates bubblewrap && rm -rf /var/lib/apt/lists/* && npm install -g @openai/codex@${CODEX_VERSION} && npm cache clean --force
COPY gateway.py check.py /opt/agenthive/
USER node
WORKDIR /workspace
