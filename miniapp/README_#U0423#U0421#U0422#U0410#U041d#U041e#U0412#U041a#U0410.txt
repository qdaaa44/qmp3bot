Q.mp3 — исправление YouTube-загрузки (PO Token provider)

ЧТО ИСПРАВЛЯЕТСЯ
YouTube начал чаще требовать PO Token и проверку источника запросов. Патч добавляет
локальный BgUtils PO Token Provider и включает mweb-клиент yt-dlp. Он не использует
cookies Google-аккаунта. Официальный проект предупреждает: PO Token не гарантирует
обход блокировки IP или всех проверок YouTube.

КАК УСТАНОВИТЬ
1. Скачай и распакуй архив.
2. В корне GitHub-репозитория замени ТОЛЬКО bot.py и Dockerfile файлами из архива.
3. Добавь в корень start.sh и замени requirements.txt файлом из архива.
4. Не удаляй и не заменяй папку miniapp/, kuda_web.py, kuda_pet.py, music_analyzer.py,
   mix_enhancer.py, изображения, обложки и остальные файлы проекта.
5. Сделай Commit changes. Railway должен пересобрать Docker image.
6. В Railway проверь, что сервис собирается через Dockerfile, а не через Nixpacks.
7. После успешного деплоя отправь боту 2–3 обычные публичные YouTube-ссылки.

ПЕРЕМЕННЫЕ RAILWAY
BOT_TOKEN, GEMINI_API_KEY и MINIAPP_URL/RAILWAY_PUBLIC_DOMAIN оставь без изменений.
Никакие Google cookies и новые секреты не нужны.

ВАЖНО
- Порт 4416 используется только внутри контейнера и не должен публиковаться наружу.
- Патч сохраняет существующую логику Mini App и Кьюды; изменения bot.py касаются
  только параметров yt-dlp.
- Если Railway сейчас использует не Dockerfile, сначала переключи сборку на Dockerfile.
- Если YouTube продолжит блокировать IP самого Railway, PO Token может оказаться
  недостаточным: тогда потребуется другой исходящий IP/провайдер или другой источник
  аудио. Не добавляй личные Google cookies в публичный GitHub.

Официальные источники:
https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide
https://github.com/Brainicism/bgutil-ytdlp-pot-provider
https://github.com/yt-dlp/yt-dlp/wiki/EJS
