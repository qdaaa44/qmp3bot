# Q.mp3 Telegram bot

Telegram bot that downloads audio from YouTube as MP3 and analyzes BPM/key of uploaded audio.

## Run locally

1. Install Python 3.12+ and FFmpeg.
2. Install dependencies: `pip install -r requirements.txt`
3. Set `BOT_TOKEN` from BotFather as an environment variable.
4. Start: `python bot.py`

## Analysis engine

`music_analyzer.py` is a separate analysis module. It combines beat tracking, onset autocorrelation and tempogram-based tempo estimates, and uses multiple chroma representations/key profiles for musical-key estimation. It reports uncertainty when methods disagree; no audio algorithm can guarantee 100% accuracy for every recording.

## Docker deployment

The Dockerfile installs FFmpeg and dependencies. Set `BOT_TOKEN` in the hosting provider's environment variables and deploy as a continuously running worker.

Use only audio you own or are authorized to download.
