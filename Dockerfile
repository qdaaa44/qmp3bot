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

# Install Python dependencies and the yt-dlp PO-token provider plugin.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Build the provider's local HTTP server. It is bound to loopback only.
RUN git clone --depth 1 --branch 2.0.2 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && npm ci \
    && npx tsc

COPY . .
# Pin the MIT-distributed model at build time (never download as part of a user request).
RUN mkdir -p /app/models \
    && curl --fail --location --retry 2 --max-time 60 \
       https://raw.githubusercontent.com/rekordcloud/openkeyscan-analyzer/6a2915f43b3bf2c825ddf508e2a703ffd4df8fb6/checkpoints/openkeyscan2.pt \
       --output /app/models/openkeyscan2.pt \
    && echo '4f73d5082a4977a9fa1f0c441318b07c127b36f0e654ad984a30cbcde206cbe7  /app/models/openkeyscan2.pt' | sha256sum --check \
    && curl --fail --location --retry 2 --max-time 60 \
       https://raw.githubusercontent.com/rekordcloud/openkeyscan-analyzer/6a2915f43b3bf2c825ddf508e2a703ffd4df8fb6/checkpoints/keynet.pt \
       --output /app/models/keynet.pt \
    && echo 'fc92072f1b9b19552ce3b74a9c8ce0cecb97633a12ae524ac0d93c05800e354e  /app/models/keynet.pt' | sha256sum --check \
    && python -c 'from key_analyzer import _load_runtime; runtime = _load_runtime(); assert runtime and len(runtime[1]) == 2'
# Drone v2 (MIT) is the default musical-key detector. Existing models remain the fallback.
RUN curl --fail --location --retry 2 --max-time 60 \
       https://raw.githubusercontent.com/lvndry/drone/2c2481ca37fae2bbded615d2cf881e3774ce95e5/weights/drone-v2.safetensors \
       --output /app/models/drone-v2.safetensors \
    && echo 'f3badc870fd1f8c79fc0cabb4e1819d55e38a3b724ea0158a63d5b781765af97  /app/models/drone-v2.safetensors' | sha256sum --check \
    && python -c 'from drone_key import load_runtime; assert load_runtime()'
RUN chmod +x /app/start.sh
CMD ["/app/start.sh"]

