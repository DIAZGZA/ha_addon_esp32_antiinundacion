# Changelog

## 0.2.2 — 2026-12-24

- **Detección DSP reescrita** tras probarla contra muestras de grifo de varios
  caudales: ahora usa **ocupación de banda** (fracción de 300-7000 Hz con energía)
  en vez de la planitud espectral, que fallaba con audio con banda limitada.
  La puntuación es ahora **proporcional al caudal** y **rechaza tonos/zumbidos**
  (ocupación baja ⇒ ~0 aunque sean fuertes y estables).
- Valores por defecto recalibrados: `sensitivity` 0.55, `min_level_db` -48.
  (Referencia con las muestras: hilo ~0.36, 5% ~0.44, 25% ~0.75, 50% ~0.89,
  75% ~0.93, 100% ~0.97; tonos y silencio ~0.)
- El panel muestra "Ocupación · agudos".

## 0.2.1 — 2026-12-24

- WhatsApp ahora vía la integración **faserf/ha-whatsapp**: el add-on llama a su
  servicio de HA (`whatsapp.send_message`) con `message` + `target` (+ `account`),
  usando el token de Supervisor. Sustituye al enfoque de gateway HTTP de 0.2.0
  (opciones `whatsapp_service` / `whatsapp_target` / `whatsapp_account`).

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
