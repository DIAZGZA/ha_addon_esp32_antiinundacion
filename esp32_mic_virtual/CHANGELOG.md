# Changelog

## 0.1.0 — 2026-12-24

- Primera versión.
- Emula ESP32-S3 + INMP441: endpoints `/audio/microphones` y
  `/audio/microphones/<id>` compatibles con ESPHome `microphone_http_stream`
  (PCM S16LE mono 16 kHz, headers X-Audio-*).
- Fuentes conmutables en vivo: water (siseo de banda ancha), noise, silence, tone,
  y file (sube un archivo; se decodifica con ffmpeg y se reproduce en bucle).
- Panel ingress con URL por micro, cambio de fuente en caliente, subida de archivo
  y contador de clientes.
