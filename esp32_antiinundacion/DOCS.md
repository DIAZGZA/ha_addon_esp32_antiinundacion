# Detector de Agua por Audio

Sensor de inundación **acústico** para Home Assistant: escucha los micrófonos ESP32
(I2S/INMP441 vía ESPHome `microphone_http_stream`) y detecta agua corriendo sostenida
(grifo abierto, cisterna, fuga).

## Opciones

| Opción | Tipo | Por defecto | Descripción |
|---|---|---|---|
| `streams` | lista | — | Micrófonos ESP32: `name` (estancia) + `url` del stream. |
| `sustain_seconds` | int | `90` | Segundos de agua continua para confirmar la alerta. |
| `sensitivity` | float | `0.60` | Umbral 0..1. Más alto = menos sensible (menos falsos positivos). |
| `min_level_db` | int | `-45` | Nivel mínimo (dBFS); por debajo se considera silencio. |
| `notify_service` | str | `""` | Servicio de notificación, p.ej. `notify.movil`. Vacío = sin push. |
| `echo_announce` | bool | `false` | Avisar hablando por el Echo/Alexa. |
| `echo_service` | str | `notify.alexa_media` | Servicio de anuncio. |
| `echo_target` | str | `""` | Entidad del Echo. Vacío = todos. |
| `echo_message` | str | … | Mensaje hablado; `{zona}` se sustituye por la estancia. |
| `whatsapp_enabled` | bool | `false` | Enviar aviso por WhatsApp (integración HA). |
| `whatsapp_service` | str | `whatsapp.send_message` | Servicio de HA a llamar (faserf/ha-whatsapp; o `notify.whatsapp`). |
| `whatsapp_target` | str | `""` | Destinatario o ID de grupo. Vacío = por defecto. |
| `whatsapp_account` | str | `""` | Opcional, si tienes varias cuentas. |
| `log_level` | list | `info` | Nivel de log. |

### WhatsApp (faserf/ha-whatsapp)

Usa la integración [faserf/ha-whatsapp](https://github.com/faserf/ha-whatsapp) (HACS).
El add-on llama a su servicio de HA (`whatsapp.send_message`) con `message` + `target`
(+ `account` si hay varias cuentas), vía el token de Supervisor. No requiere URL.

### Escala de decibelios (panel)

El panel muestra un medidor de nivel **dBFS** (−60…0) por estancia, con marcador del
umbral de silencio (`min_level_db`), útil para comprobar que el micro capta y calibrar.

## Entidades que crea

Por cada `stream` → `binary_sensor.agua_<zona>` con `device_class: moisture`
(estado `on` = agua detectada) y atributos `score`, `level_db`.

> Los estados se publican vía la API de Home Assistant (token de Supervisor). Si
> reinicias HA, el add-on los vuelve a publicar en cuanto detecta de nuevo.

## URL del micrófono (ESPHome)

Con el componente `microphone_http_stream`, el audio está en:
`http://IP-DEL-ESP32/audio/microphones/<stream_id>` (PCM S16LE mono 16 kHz).

Pon `max_clients: 3` en el ESP32 para que varios add-ons compartan el mismo micrófono.

## Notas

- Primera versión con análisis DSP (planitud espectral + energía de agudos +
  estabilidad). La IA (YAMNet) llegará en una versión posterior.
- El panel permite calibrar la sensibilidad en caliente observando la puntuación.
