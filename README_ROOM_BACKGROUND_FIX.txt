Q.mp3 / Kuda room background fix

This archive keeps the existing room, Moscow day/evening/night switching, Kuda sprites and bed-only sleep behavior.

Important paths:
  miniapp/index.html
  miniapp/pet/room.png
  miniapp/pet/room-day.jpg
  miniapp/pet/room-evening.jpg

The room is now rendered as a dedicated image layer behind Kuda. The web server also returns the correct JPEG MIME type. Replace the repository contents with this archive and wait for Railway deployment.
