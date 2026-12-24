# Changelog

## 0.1.3 — 2026-12-24

- Muestras de **varios caudales** incluidas (para calibrar el umbral de detección):
  `hilo_de_agua.wav` (~−43 dBFS), `grifo_5.wav` (~−36), `grifo_25.wav` (~−27),
  `grifo_50.wav` (~−20), `grifo_75.wav` (~−18) y `grifo_100.wav` (~−15). A más caudal,
  más nivel, más ancho de banda y más turbulencia/borboteo.

## 0.1.2 — 2026-12-24

- Incluye un audio de muestra **`grifo_abierto.wav`** (15 s, 16 kHz) que suena como un
  grifo abierto. Va dentro del add-on: basta con `file: "grifo_abierto.wav"` en la
  configuración (se busca también en `/app/samples`).

## 0.1.1 — 2026-12-24

- Añadir un archivo **desde la Configuración del add-on**: si pones `file` en un micro,
  ahora se reproduce automáticamente (la fuente pasa a `file`, ya no hace falta tocar
  nada más). Acepta ruta absoluta o un nombre buscado en `/share` y `/media`.

## 0.1.0 — 2026-12-24

- Primera versión.
- Emula ESP32-S3 + INMP441: endpoints `/audio/microphones` y
  `/audio/microphones/<id>` compatibles con ESPHome `microphone_http_stream`
  (PCM S16LE mono 16 kHz, headers X-Audio-*).
- Fuentes conmutables en vivo: water (siseo de banda ancha), noise, silence, tone,
  y file (sube un archivo; se decodifica con ffmpeg y se reproduce en bucle).
- Panel ingress con URL por micro, cambio de fuente en caliente, subida de archivo
  y contador de clientes.
