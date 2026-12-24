# 💧 Detector de Agua por Audio — para Home Assistant

[![Añadir repositorio a mi Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDIAZGZA%2Fha_addon_esp32_antiinundacion)

Un **sensor de inundación acústico**: usa micrófonos **ESP32** (I2S / INMP441) para
**escuchar** y detectar cuándo se ha quedado **un grifo abierto**, una cisterna que no
para o una **fuga** de agua. Cuando el sonido de agua corriendo se mantiene el tiempo
que fijes, el add-on crea un `binary_sensor` en Home Assistant (como un sensor de
humedad/fuga) y, si quieres, te avisa al móvil o por tu Echo.

> Reaprovecha los mismos "oídos" ESP32 del Guardián de Emergencias: un micrófono por
> estancia sirve para las dos cosas a la vez.

> 🧪 **¿Sin hardware todavía?** Este repo incluye un segundo add-on,
> **ESP32 Micrófono Virtual**, que emula un ESP32-S3 + INMP441 y sirve audio
> (agua / ruido / silencio / tono / un archivo tuyo) por la misma URL HTTP. Instálalo,
> apunta el detector a `http://IP-DE-HA:8100/audio/microphones/mic_test` y prueba la
> detección sin comprar nada.

---

## 🧩 Cómo funciona

```
 ESP32 + INMP441  ──(PCM S16LE 16 kHz por HTTP)──►  este add-on  ──►  binary_sensor + aviso
 (ESPHome:                                           (análisis DSP        en Home Assistant
  microphone_http_stream)                             del sonido de agua)
```

El agua corriendo es un **ruido de banda ancha, con energía en agudos y muy estable en
el tiempo**. El add-on mide la **ocupación de banda** (qué parte de 300–7000 Hz lleva
energía), la energía en agudos y la estabilidad, escaladas por el nivel; si superan el
umbral de forma **sostenida**, confirma la detección. Un tono o zumbido (ocupa un pico
estrecho) puntúa ~0 aunque sea fuerte, lo que evita falsos positivos.

---

## 🛠️ Hardware necesario (por estancia)

| Pieza | Modelo | Precio aprox. |
|---|---|---|
| Placa | **ESP32‑S3 con PSRAM** (p.ej. ESP32‑S3‑DevKitC‑1‑N16R8 o N8R2) | 8‑12 € |
| Micro | **INMP441** (I2S MEMS) | 3‑5 € |

Flashea el ESP32 con ESPHome usando el componente oficial
[`microphone_http_stream`](https://esphome.io/components/microphone_http_stream/).
Config de ejemplo en [`guardian-oido-salon.yaml`](https://github.com/DIAZGZA/ha_addon_esp32_antiinundacion)
(micro I2S INMP441 → PCM S16LE mono 16 kHz, con `max_clients: 3` para compartir el micro).

El stream queda en: `http://IP-DEL-ESP32/audio/microphones/mic_salon`

---

## 🚀 Instalación

1. Pulsa el botón de arriba (**Añadir repositorio**) o añade a mano
   `https://github.com/DIAZGZA/ha_addon_esp32_antiinundacion` en
   *Ajustes → Add-ons → Tienda → ⋮ → Repositorios*.
2. Instala **Detector de Agua por Audio**.
3. En **Configuración**, añade tus micrófonos ESP32 (ver abajo) e inicia el add-on.
4. Abre el panel (*Abrir interfaz web*) para ver niveles en vivo y **calibrar**.

---

## ⚙️ Configuración

```yaml
streams:
  - name: "Cocina"
    url: "http://192.168.50.60/audio/microphones/mic_cocina"
  - name: "Baño"
    url: "http://192.168.50.61/audio/microphones/mic_bano"
sustain_seconds: 90        # segundos de agua continua para confirmar
sensitivity: 0.60          # 0..1 — umbral (más alto = menos sensible)
min_level_db: -45          # por debajo de este nivel se ignora (silencio)
notify_service: ""         # p.ej. "notify.movil_diazgza" (vacío = sin push)
echo_announce: false       # avisar hablando por el Echo
echo_service: "notify.alexa_media"
echo_target: ""            # p.ej. "media_player.echo_cocina" (vacío = todos)
echo_message: "Atención, parece que hay agua corriendo en {zona}."
# --- WhatsApp (vía la integración faserf/ha-whatsapp) ---
whatsapp_enabled: false
whatsapp_service: "whatsapp.send_message"   # o "notify.whatsapp"
whatsapp_target: ""        # destinatario o ID de grupo (vacío = por defecto)
whatsapp_account: ""       # opcional, si tienes varias cuentas
log_level: "info"
```

### 📲 WhatsApp con [faserf/ha-whatsapp](https://github.com/faserf/ha-whatsapp)

Si ya usas la integración **faserf/ha-whatsapp** (HACS + su add-on puente), el detector
llama a su servicio de Home Assistant — no hace falta ninguna URL:

```yaml
whatsapp_enabled: true
whatsapp_service: "whatsapp.send_message"   # el servicio que expone la integración
whatsapp_target: "34600112233"               # o el ID de grupo
whatsapp_account: ""                          # solo si tienes multi-cuenta
```

> El ID de un grupo lo obtienes escuchando el evento `whatsapp_message_received` en
> *Herramientas para desarrolladores* y enviando un mensaje al grupo.
> Alternativamente puedes usar cualquier otro servicio de notificación en
> `notify_service` (p.ej. la app de HA).

Por cada estancia se crea **`binary_sensor.agua_<zona>`** (device_class *moisture*),
con atributos `score` y `level_db`. Úsalo en tus automatizaciones como cualquier
sensor de fuga.

---

## 🎚️ Calibrar

Abre el panel y observa la **puntuación** con el grifo **cerrado** y **abierto**:
pon la *sensibilidad* un poco por debajo de la puntuación que ves con el agua abierta.
Los deslizadores del panel ajustan en caliente (no permanente); fija los valores
definitivos en la configuración del add-on.

> ⚠️ Esta primera versión usa análisis de señal (DSP). Ruidos de banda ancha muy
> estables (un extractor potente, lluvia fuerte) pueden parecerse al agua. En una
> próxima versión se añade clasificación con IA (YAMNet) para afinar.

---

## 🔒 Privacidad

El audio **no se graba ni sale de tu red**: se analiza al vuelo y solo se guarda el
resultado (agua sí/no). Usa los micrófonos ESP32 únicamente en tu red local.

---

*Documentación en español. Traducciones (EN/FR/IT/DE/PT) pendientes.*
*Hecho por DIAZGZA · for Home Assistant.*
