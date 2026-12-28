FROM node:22-bookworm-slim AS codex-install
ARG CODEX_VERSION=0.114.0
RUN npm install --global --prefix /opt/codex --include=optional "@openai/codex@${CODEX_VERSION}"

FROM node:22-bookworm-slim AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 git ca-certificates bubblewrap \
    && rm -rf /var/lib/apt/lists/*
COPY --from=codex-install /opt/codex/ /opt/codex/
ENV PATH="/opt/codex/bin:${PATH}"
COPY gateway.py check.py /opt/agenthive/
USER node
WORKDIR /workspace
RUN codex --version
