# Changelog

## 0.1.0 — 2026-12-24

- Primera versión.
- Lee micrófonos ESP32 (ESPHome `microphone_http_stream`, PCM S16LE mono 16 kHz).
- Detección DSP de agua corriendo sostenida: planitud espectral + energía > 1 kHz +
  estabilidad temporal, con umbral, sostenimiento e histéresis.
- Crea `binary_sensor.agua_<zona>` (device_class moisture) en Home Assistant.
- Avisos opcionales: notificación push y/o anuncio por Echo/Alexa.
- Panel ingress con niveles en vivo por estancia y calibración de sensibilidad
  en caliente.
