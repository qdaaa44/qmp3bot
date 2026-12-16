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

# Pinned community ONNX export of Deezer S-KEY. Verify bytes before using it.
ENV SKEY_ONNX_PATH=/opt/skey.onnx
RUN mkdir -p /opt \
    && curl -fL --retry 3 "https://huggingface.co/aaatmy/skey-onnx/resolve/main/skey.onnx" -o /opt/skey.onnx \
    && echo "50bac66d5b02868afad07a0b159f08495cc3f5d8492654587e828ed4686412b1  /opt/skey.onnx" | sha256sum -c -

# Build the provider's local HTTP server. It is bound to loopback only.
RUN git clone --depth 1 --branch 2.0.2 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && npm ci \
    && npx tsc

COPY . .
RUN chmod +x /app/start.sh
CMD ["/app/start.sh"]
