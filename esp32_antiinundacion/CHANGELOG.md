# Changelog

## 0.2.0 — 2026-12-24

- **Escala de decibelios (dBFS) en el panel** para pruebas: medidor por estancia con
  escala −60…0 dB, marcador del umbral de silencio y lectura numérica en vivo.
- **Notificación por WhatsApp** mediante gateway/proxy configurable (CallMeBot,
  green-api, WPPConnect/Baileys propio…): `whatsapp_url` con plantillas `{phone}` y
  `{message}`, método GET (urlencode) o POST (con `whatsapp_body` JSON opcional).
- Etiquetas más claras en el panel (nivel de sonido vs. probabilidad de agua).

## 0.1.0 — 2026-12-24

- Primera versión.
- Lee micrófonos ESP32 (ESPHome `microphone_http_stream`, PCM S16LE mono 16 kHz).
- Detección DSP de agua corriendo sostenida: planitud espectral + energía > 1 kHz +
  estabilidad temporal, con umbral, sostenimiento e histéresis.
- Crea `binary_sensor.agua_<zona>` (device_class moisture) en Home Assistant.
- Avisos opcionales: notificación push y/o anuncio por Echo/Alexa.
- Panel ingress con niveles en vivo por estancia y calibración de sensibilidad
  en caliente.
