# =============================================================================
# Platinum Digital FTE - Cloud Agent
# Based on python:3.13-slim with Node.js 24 LTS, PM2
# =============================================================================

FROM python:3.13-slim

LABEL maintainer="Platinum Digital FTE"
LABEL description="Cloud deployment agent for Platinum-tier Digital FTE"

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive

# -----------------------------------------------------------------------------
# System dependencies + Node.js 24 LTS
# -----------------------------------------------------------------------------
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        gnupg \
        git \
        ca-certificates \
        build-essential \
    && curl -fsSL https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && npm install -g pm2 \
    && apt-get purge -y --auto-remove gnupg \
    && rm -rf /var/lib/apt/lists/*

# -----------------------------------------------------------------------------
# Working directory
# -----------------------------------------------------------------------------
WORKDIR /app

# -----------------------------------------------------------------------------
# Python dependencies
# -----------------------------------------------------------------------------
COPY requirements.cloud.txt ./
RUN pip install --no-cache-dir \
        google-api-python-client \
        google-auth \
        google-auth-oauthlib \
        google-auth-httplib2 \
        playwright \
        watchdog \
        python-dotenv \
        requests \
        psutil \
    && playwright install --with-deps chromium

# -----------------------------------------------------------------------------
# Copy project source
# -----------------------------------------------------------------------------
COPY ../watchers/          ./watchers/
COPY ../orchestrator.py    ./orchestrator.py
COPY ../cloud_orchestrator.py ./cloud_orchestrator.py
COPY ../gmail_watcher.py   ./gmail_watcher.py
COPY ../linkedin_watcher.py ./linkedin_watcher.py
COPY ../vault_sync.py      ./vault_sync.py
COPY ../health_check.py    ./health_check.py
COPY ../log_rotation.py    ./log_rotation.py
COPY ../skills/            ./skills/
COPY ../mcp-servers/       ./mcp-servers/
COPY ../error_handler.py   ./error_handler.py
COPY ../audit_logger.py    ./audit_logger.py
COPY ../base_watcher.py    ./base_watcher.py
COPY ../log_manager.py     ./log_manager.py

# PM2 ecosystem config
COPY ecosystem.cloud.config.js ./ecosystem.cloud.config.js

# -----------------------------------------------------------------------------
# Node dependencies for MCP servers
# -----------------------------------------------------------------------------
RUN for dir in mcp-servers/*/; do \
        if [ -f "${dir}package.json" ]; then \
            echo "Installing deps in ${dir}" && \
            cd /app/${dir} && npm install --production && cd /app; \
        fi; \
    done

# -----------------------------------------------------------------------------
# No ports exposed - agent communicates via git sync to vault
# -----------------------------------------------------------------------------

# -----------------------------------------------------------------------------
# Runtime
# -----------------------------------------------------------------------------
ENV AGENT_MODE=cloud
ENV NODE_ENV=production

CMD ["pm2-runtime", "start", "ecosystem.cloud.config.js"]
