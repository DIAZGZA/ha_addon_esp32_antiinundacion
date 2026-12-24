# ESP32 Micrófono Virtual (pruebas)

Emula un **ESP32-S3 + INMP441**: expone los mismos endpoints HTTP que el componente
ESPHome `microphone_http_stream` y sirve audio **PCM S16LE mono 16 kHz** en tiempo real.
Sirve para probar el **Detector de Agua por Audio** y el **Guardián** sin hardware.

## URL (como un ESP32 real)

```
http://IP-DE-HA:8100/audio/microphones/<id>     (p.ej. mic_test)
http://IP-DE-HA:8100/audio/microphones          (metadatos)
```

Pon esa URL en el `stream`/`url` del otro add-on. `8100` es el puerto host mapeado.

## Fuentes de audio (conmutables en vivo desde el panel)

| Fuente | Qué suena | Para qué |
|---|---|---|
| **water** | Ruido de banda ancha 400–7000 Hz (siseo tipo grifo) | Probar que SÍ salta la detección de agua |
| **noise** | Ruido blanco | Igual que agua, más crudo |
| **silence** | Silencio | Comprobar reposo |
| **tone** | Tono de 1 kHz | Comprobar que NO salta (no es ruido ancho) |
| **file** | Un archivo tuyo (wav/mp3/…) | Reproducir una grabación real de agua |

## Opciones

| Opción | Tipo | Por defecto | Descripción |
|---|---|---|---|
| `mics` | lista | `mic_test` | Micros virtuales: `id`, `source`, `file`. |

### Añadir un archivo desde la Configuración del add-on

Pon la ruta (o el nombre) del audio en `file`. Si el archivo existe, **se reproduce
automáticamente** (la fuente pasa a `file`); no hace falta tocar nada más:

```yaml
mics:
  - id: "mic_test"
    source: "water"            # se ignora si hay archivo válido
    file: "agua.mp3"           # buscado en /share y /media, o ruta absoluta
amplitude: 0.15
```

Copia tu audio a `/share` (p.ej. con el add-on *Samba share* o *File editor*) y pon
`file: "agua.mp3"`. También puedes subirlo desde el panel web (botón **Subir**).

**Muestras incluidas** (en `/app/samples`, úsalas por nombre):

| Archivo | Caudal | Nivel aprox. |
|---|---|---|
| `hilo_de_agua.wav` | un hilo abierto | ~−43 dBFS |
| `grifo_5.wav` | 5 % | ~−36 dBFS |
| `grifo_25.wav` | 25 % | ~−27 dBFS |
| `grifo_50.wav` | 50 % | ~−20 dBFS |
| `grifo_75.wav` | 75 % | ~−18 dBFS |
| `grifo_100.wav` | 100 % | ~−15 dBFS |
| `grifo_abierto.wav` | genérico | ~−12 dBFS |

Uso directo de una:

```yaml
mics:
  - id: "mic_test"
    source: "file"
    file: "grifo_100.wav"
```

**Todos los niveles a la vez** (un micro virtual por caudal, ideal para calibrar
dónde salta el Detector de Agua):

```yaml
mics:
  - { id: "grifo_hilo", source: "file", file: "hilo_de_agua.wav" }
  - { id: "grifo_5",    source: "file", file: "grifo_5.wav" }
  - { id: "grifo_25",   source: "file", file: "grifo_25.wav" }
  - { id: "grifo_50",   source: "file", file: "grifo_50.wav" }
  - { id: "grifo_75",   source: "file", file: "grifo_75.wav" }
  - { id: "grifo_100",  source: "file", file: "grifo_100.wav" }
amplitude: 0.15
```
| `amplitude` | float | `0.15` | Volumen 0..1 de las fuentes sintéticas (≈ −16 dBFS). |
| `log_level` | list | `info` | Nivel de log. |

## Notas

- El panel permite cambiar la fuente **en caliente** y **subir un archivo** (se
  decodifica a 16 kHz mono con ffmpeg y se reproduce en bucle).
- Admite varios clientes a la vez (el detector y, p.ej., `ffplay` para escucharlo).
- Para escucharlo desde un PC: `curl --no-buffer http://IP-DE-HA:8100/audio/microphones/mic_test | ffplay -f s16le -ar 16000 -ac 1 -`
