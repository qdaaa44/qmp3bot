FROM rust:1.85-slim AS trailmix-builder
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch key-lime-paper-v1 https://github.com/djpardis/trailmix.git /trailmix \
    && cd /trailmix \
    && cargo build --release -p trailmix-cli

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DENO_INSTALL=/usr/local \
    BGUTIL_PORT=4416

# FFmpeg for MP3 conversion; Node 22 for the PO-token provider; Deno for yt-dlp EJS.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl ffmpeg git unzip build-essential \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && curl -fsSL https://deno.land/install.sh | sh \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/usr/local/bin:${PATH}"
WORKDIR /app

# Copy the locally built trailmix analyzer (MIT OR Apache-2.0).\nCOPY --from=trailmix-builder /trailmix/target/release/trailmix-cli /usr/local/bin/trailmix-cli\n\n# Install Python dependencies and the yt-dlp PO-token provider plugin.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Build the provider's local HTTP server. It is bound to loopback only.
RUN git clone --depth 1 --branch 2.0.2 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && npm ci \
    && npx tsc

COPY . .
RUN chmod +x /app/start.sh
CMD ["/app/start.sh"]
