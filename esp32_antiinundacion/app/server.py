#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Detector de Agua por Audio — DIAZGZA
Lee el PCM crudo (S16LE mono) que publican los micrófonos ESP32
(componente ESPHome `microphone_http_stream`), analiza el sonido y
detecta agua corriendo de forma sostenida (grifo abierto, cisterna,
fuga). Al confirmarse, crea un binary_sensor (device_class moisture)
en Home Assistant y, opcionalmente, avisa por notificación y/o Echo.
"""

import asyncio
import json
import math
import os
import re
import time
import logging
import urllib.parse

import numpy as np
import aiohttp
from aiohttp import web

LOG = logging.getLogger("agua")

OPTIONS_PATH = "/data/options.json"
SUPERVISOR_API = "http://supervisor/core/api"
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
INGRESS_PORT = 8099

# --- Parámetros de análisis ---
DEFAULT_RATE = 16000
FRAME_SECONDS = 0.5          # ventana de análisis
HISTORY_FRAMES = 8           # ~4 s para medir estabilidad
RELEASE_SECONDS = 8.0        # histéresis: tiempo bajo umbral para "soltar"
RECONNECT_BACKOFF = 5.0

# Estado compartido con el panel: por estancia
STATE: dict = {}
CFG: dict = {}


# ----------------------------------------------------------------------
#  Utilidades
# ----------------------------------------------------------------------
def slugify(name: str) -> str:
    s = name.strip().lower()
    s = (s.replace("á", "a").replace("é", "e").replace("í", "i")
           .replace("ó", "o").replace("ú", "u").replace("ñ", "n"))
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "zona"


def load_options() -> dict:
    try:
        with open(OPTIONS_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("No se pudo leer %s (%s); uso valores por defecto", OPTIONS_PATH, exc)
        return {}


# ----------------------------------------------------------------------
#  Análisis DSP de una ventana de audio
# ----------------------------------------------------------------------
def analyse_frame(samples: np.ndarray, rate: int) -> dict:
    """Devuelve nivel (dBFS), planitud espectral, energía de agudos."""
    if samples.size == 0:
        return {"db": -120.0, "flatness": 0.0, "highband": 0.0}

    x = samples.astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(x * x)) + 1e-12)
    db = 20.0 * math.log10(rms + 1e-12)

    # Espectro con ventana de Hann
    win = np.hanning(x.size)
    spec = np.abs(np.fft.rfft(x * win))
    psd = spec * spec
    psd = psd[1:]  # fuera DC
    if psd.size == 0 or float(np.sum(psd)) <= 0.0:
        return {"db": db, "flatness": 0.0, "highband": 0.0}

    # Planitud espectral (0..1): ruido de banda ancha -> alta
    geo = math.exp(float(np.mean(np.log(psd + 1e-12))))
    arith = float(np.mean(psd)) + 1e-12
    flatness = max(0.0, min(1.0, geo / arith))

    # Energía por encima de 1 kHz (el siseo del agua llega a agudos)
    freqs = np.fft.rfftfreq(x.size, d=1.0 / rate)[1:]
    total = float(np.sum(psd))
    high = float(np.sum(psd[freqs >= 1000.0]))
    highband = max(0.0, min(1.0, high / (total + 1e-12)))

    return {"db": db, "flatness": flatness, "highband": highband}


def water_score(feat: dict, db_std: float, min_level_db: float) -> float:
    """Combina las características en una puntuación 0..1 de 'agua corriendo'."""
    if feat["db"] < min_level_db:
        return 0.0
    # Rampas suaves
    f_flat = max(0.0, min(1.0, (feat["flatness"] - 0.20) / (0.60 - 0.20)))
    f_high = max(0.0, min(1.0, (feat["highband"] - 0.15) / (0.50 - 0.15)))
    f_steady = 1.0 - max(0.0, min(1.0, db_std / 6.0))   # poca variación -> estable
    return 0.45 * f_flat + 0.35 * f_high + 0.20 * f_steady


# ----------------------------------------------------------------------
#  Integración con Home Assistant (vía token de Supervisor)
# ----------------------------------------------------------------------
async def ha_set_sensor(session, name: str, on: bool, attrs: dict):
    if not SUPERVISOR_TOKEN:
        return
    entity = f"binary_sensor.agua_{slugify(name)}"
    body = {
        "state": "on" if on else "off",
        "attributes": {
            "friendly_name": f"Agua: {name}",
            "device_class": "moisture",
            "icon": "mdi:water-alert" if on else "mdi:water-check",
            **attrs,
        },
    }
    try:
        async with session.post(
            f"{SUPERVISOR_API}/states/{entity}",
            headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
            json=body,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status >= 400:
                LOG.warning("HA states %s -> %s", entity, resp.status)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("No pude escribir %s: %s", entity, exc)


async def ha_call_service(session, domain: str, service: str, data: dict):
    if not SUPERVISOR_TOKEN:
        return
    try:
        async with session.post(
            f"{SUPERVISOR_API}/services/{domain}/{service}",
            headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
            json=data,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status >= 400:
                LOG.warning("HA service %s.%s -> %s", domain, service, resp.status)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Fallo al llamar %s.%s: %s", domain, service, exc)


async def send_whatsapp(session, text: str):
    """Envía por un gateway/proxy de WhatsApp configurable.
    whatsapp_url admite plantillas {phone} y {message}. GET (urlencode) o
    POST (con whatsapp_body como plantilla JSON, o JSON {phone,message})."""
    if not CFG.get("whatsapp_enabled"):
        return
    url = (CFG.get("whatsapp_url") or "").strip()
    if not url:
        LOG.warning("WhatsApp activado pero falta 'whatsapp_url'")
        return
    phone = (CFG.get("whatsapp_phone") or "").strip()
    method = (CFG.get("whatsapp_method") or "GET").upper()
    try:
        if method == "POST":
            body_tpl = (CFG.get("whatsapp_body") or "").strip()
            target = url.replace("{phone}", phone).replace("{message}", text)
            if body_tpl:
                esc_msg = json.dumps(text)[1:-1]      # escapado JSON, sin comillas
                esc_phone = json.dumps(phone)[1:-1]
                data = body_tpl.replace("{phone}", esc_phone).replace("{message}", esc_msg)
                async with session.post(target, data=data.encode("utf-8"),
                                        headers={"Content-Type": "application/json"},
                                        timeout=aiohttp.ClientTimeout(total=15)) as r:
                    if r.status >= 400:
                        LOG.warning("WhatsApp POST -> %s", r.status)
            else:
                async with session.post(target, json={"phone": phone, "message": text},
                                        timeout=aiohttp.ClientTimeout(total=15)) as r:
                    if r.status >= 400:
                        LOG.warning("WhatsApp POST -> %s", r.status)
        else:  # GET
            target = (url.replace("{phone}", urllib.parse.quote(phone))
                         .replace("{message}", urllib.parse.quote(text)))
            async with session.get(target, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status >= 400:
                    LOG.warning("WhatsApp GET -> %s", r.status)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Fallo al enviar WhatsApp: %s", exc)


async def notify_detection(session, name: str):
    zona = name
    msg = f"Posible grifo abierto / agua corriendo en {zona}."
    await send_whatsapp(session, f"💧 {msg}")
    notify_service = CFG.get("notify_service") or ""
    if notify_service:
        domain, _, service = notify_service.partition(".")
        if domain and service:
            await ha_call_service(session, domain, service,
                                  {"title": "💧 Detector de agua", "message": msg})

    if CFG.get("echo_announce"):
        template = CFG.get("echo_message") or "Atención, parece que hay agua corriendo en {zona}."
        spoken = template.replace("{zona}", zona)
        svc = CFG.get("echo_service") or "notify.alexa_media"
        domain, _, service = svc.partition(".")
        data = {"message": spoken, "data": {"type": "announce"}}
        target = CFG.get("echo_target") or ""
        if target:
            data["target"] = target
        else:
            data["data"]["method"] = "all"
        if domain and service:
            await ha_call_service(session, domain, service, data)


# ----------------------------------------------------------------------
#  Escucha de un stream ESP32
# ----------------------------------------------------------------------
async def listen_stream(session, stream: dict):
    name = stream.get("name") or "Zona"
    url = stream.get("url") or ""
    st = STATE[name]

    if not url or "IP-DEL-ESP32" in url:
        st["status"] = "sin configurar"
        LOG.warning("[%s] URL sin configurar: %s", name, url)
        return

    while True:
        try:
            st["status"] = "conectando"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=None,
                                                                       sock_connect=10,
                                                                       sock_read=15)) as resp:
                if resp.status != 200:
                    st["status"] = f"HTTP {resp.status}"
                    raise RuntimeError(f"HTTP {resp.status}")
                rate = int(resp.headers.get("X-Audio-Sample-Rate", DEFAULT_RATE) or DEFAULT_RATE)
                st["status"] = "escuchando"
                st["rate"] = rate
                LOG.info("[%s] conectado (%d Hz)", name, rate)
                await consume(session, resp, name, rate)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            st["status"] = "reconectando"
            st["connected"] = False
            LOG.warning("[%s] desconectado (%s); reintento en %.0fs", name, exc, RECONNECT_BACKOFF)
            await asyncio.sleep(RECONNECT_BACKOFF)


async def consume(session, resp, name: str, rate: int):
    st = STATE[name]
    st["connected"] = True
    frame_bytes = int(rate * FRAME_SECONDS) * 2  # int16 => 2 bytes
    buf = bytearray()
    db_hist: list = []

    async for chunk in resp.content.iter_chunked(4096):
        if not chunk:
            continue
        buf.extend(chunk)
        while len(buf) >= frame_bytes:
            raw = bytes(buf[:frame_bytes])
            del buf[:frame_bytes]
            samples = np.frombuffer(raw, dtype="<i2")
            feat = analyse_frame(samples, rate)

            db_hist.append(feat["db"])
            if len(db_hist) > HISTORY_FRAMES:
                db_hist.pop(0)
            db_std = float(np.std(db_hist)) if len(db_hist) >= 3 else 0.0

            score = water_score(feat, db_std, float(CFG.get("min_level_db", -45)))
            st.update({
                "db": round(feat["db"], 1),
                "flatness": round(feat["flatness"], 3),
                "highband": round(feat["highband"], 3),
                "db_std": round(db_std, 2),
                "score": round(score, 3),
            })

            await evaluate(session, name, score)


async def evaluate(session, name: str, score: float):
    """Aplica umbral + sostenimiento + histéresis y dispara la alerta."""
    st = STATE[name]
    now = time.monotonic()
    sensitivity = float(CFG.get("sensitivity", 0.60))
    sustain = float(CFG.get("sustain_seconds", 90))

    above = score >= sensitivity
    if above:
        st["last_above"] = now
        if st.get("rising_since") is None:
            st["rising_since"] = now
        st["elapsed"] = now - st["rising_since"]
        if not st["detected"] and st["elapsed"] >= sustain:
            st["detected"] = True
            st["detected_at"] = time.time()
            LOG.warning("[%s] AGUA CONFIRMADA (score=%.2f, %.0fs)", name, score, st["elapsed"])
            await ha_set_sensor(session, name, True,
                                {"score": st["score"], "level_db": st["db"]})
            await notify_detection(session, name)
    else:
        st["rising_since"] = None
        st["elapsed"] = 0.0
        # Soltar con histéresis
        if st["detected"] and (now - st.get("last_above", 0)) >= RELEASE_SECONDS:
            st["detected"] = False
            LOG.info("[%s] agua cesó", name)
            await ha_set_sensor(session, name, False,
                                {"score": st["score"], "level_db": st["db"]})


# ----------------------------------------------------------------------
#  Panel web (ingress)
# ----------------------------------------------------------------------
PANEL_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Detector de Agua por Audio</title>
<style>
 :root{--bg:#0b1220;--card:#15213a;--ink:#e8eefc;--mut:#8aa0c6;--ok:#2fbf71;--warn:#ff5d5d;--acc:#38bdf8}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font-family:system-ui,Segoe UI,Roboto,sans-serif}
 header{padding:18px 20px;border-bottom:1px solid #22304f;display:flex;align-items:center;gap:12px}
 header h1{font-size:18px;margin:0} header .sub{color:var(--mut);font-size:13px}
 main{padding:18px;display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(300px,1fr))}
 .card{background:var(--card);border:1px solid #22304f;border-radius:14px;padding:16px}
 .row{display:flex;justify-content:space-between;align-items:center;margin:6px 0}
 .name{font-weight:600;font-size:16px} .status{font-size:12px;color:var(--mut)}
 .badge{padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700}
 .b-ok{background:rgba(47,191,113,.15);color:var(--ok)}
 .b-warn{background:rgba(255,93,93,.18);color:var(--warn)}
 .meter{height:10px;background:#0c1730;border-radius:6px;overflow:hidden;margin-top:4px}
 .meter>i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--warn))}
 .lbl{font-size:11px;color:var(--mut);margin:10px 0 2px}
 .dbscale{display:flex;justify-content:space-between;font-size:10px;color:var(--mut)}
 .dbmeter{position:relative;height:16px;background:#0c1730;border-radius:6px;overflow:hidden;margin-top:2px}
 .dbmeter>i{display:block;height:100%;background:linear-gradient(90deg,#2fbf71,#e3c93b 70%,#ff5d5d)}
 .dbmeter>u{position:absolute;top:-2px;bottom:-2px;width:2px;background:#fff;opacity:.75}
 .kv{display:flex;justify-content:space-between;font-size:12px;color:var(--mut);margin:3px 0}
 .kv b{color:var(--ink);font-variant-numeric:tabular-nums}
 .tune{padding:0 18px 18px} .tune label{font-size:13px;color:var(--mut)}
 .tune input[type=range]{width:100%}
 footer{padding:10px 20px;color:var(--mut);font-size:12px;border-top:1px solid #22304f}
</style></head><body>
<header><span style="font-size:26px">💧</span>
 <div><h1>Detector de Agua por Audio</h1>
 <div class="sub">Sensor de inundación acústico · micrófonos ESP32</div></div></header>
<main id="grid"></main>
<div class="tune card" style="margin:0 18px 18px">
  <div class="row"><span class="name">Calibración en vivo</span>
    <span class="status">(no permanente · fija los valores en la config del add-on)</span></div>
  <label>Sensibilidad (umbral): <b id="sv">–</b></label>
  <input id="sens" type="range" min="0" max="1" step="0.01">
  <label>Sostenimiento: <b id="ssv">–</b> s</label>
  <input id="sus" type="range" min="5" max="600" step="5">
</div>
<footer>El agua corriendo es ruido de banda ancha y estable. Ajusta la sensibilidad
 observando la puntuación con el grifo abierto y cerrado.</footer>
<script>
const base=location.pathname.replace(/\\/$/,'');
function pct(v){return Math.max(0,Math.min(100,Math.round(v*100)))}
function dbPct(db){return Math.max(0,Math.min(100,(db+60)/60*100))}  // -60..0 dBFS -> 0..100%
async function poll(){
 try{
  const r=await fetch(base+'/status'); const d=await r.json();
  const g=document.getElementById('grid'); g.innerHTML='';
  d.streams.forEach(s=>{
   const det=s.detected;
   const el=document.createElement('div'); el.className='card';
   el.innerHTML=`<div class="row"><span class="name">${s.name}</span>
     <span class="badge ${det?'b-warn':'b-ok'}">${det?'💧 AGUA':'seco'}</span></div>
     <div class="status">${s.status}</div>
     <div class="lbl">🔊 Nivel de sonido (dBFS) — para pruebas</div>
     <div class="dbscale"><span>-60</span><span>-45</span><span>-30</span><span>-15</span><span>0</span></div>
     <div class="dbmeter"><i style="width:${dbPct(s.db)}%"></i>
       <u style="left:${dbPct(s.min_level_db)}%" title="umbral de silencio"></u></div>
     <div class="kv"><span>Nivel actual</span><b>${s.db} dBFS</b></div>
     <div class="lbl">💧 Probabilidad de agua</div>
     <div class="meter"><i style="width:${pct(s.score)}%"></i></div>
     <div class="kv"><span>Puntuación</span><b>${pct(s.score)}%</b></div>
     <div class="kv"><span>Planitud · agudos</span><b>${s.flatness} · ${s.highband}</b></div>
     <div class="kv"><span>Estabilidad (σ dB)</span><b>${s.db_std}</b></div>
     <div class="kv"><span>Sostenido</span><b>${Math.round(s.elapsed)}s</b></div>`;
   g.appendChild(el);
  });
  document.getElementById('sv').textContent=d.sensitivity;
  document.getElementById('ssv').textContent=d.sustain_seconds;
  if(!window._init){ window._init=true;
    const se=document.getElementById('sens'), su=document.getElementById('sus');
    se.value=d.sensitivity; su.value=d.sustain_seconds;
    se.oninput=()=>send({sensitivity:parseFloat(se.value)});
    su.oninput=()=>send({sustain_seconds:parseInt(su.value)});
  }
 }catch(e){}
}
async function send(p){ try{ await fetch(base+'/tune',{method:'POST',
  headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});}catch(e){} }
setInterval(poll,1000); poll();
</script></body></html>"""


async def h_index(request):
    return web.Response(text=PANEL_HTML, content_type="text/html")


async def h_status(request):
    streams = []
    for name, st in STATE.items():
        streams.append({
            "name": name,
            "status": st.get("status", "—"),
            "connected": st.get("connected", False),
            "db": st.get("db", -120.0),
            "flatness": st.get("flatness", 0.0),
            "highband": st.get("highband", 0.0),
            "db_std": st.get("db_std", 0.0),
            "score": st.get("score", 0.0),
            "detected": st.get("detected", False),
            "elapsed": st.get("elapsed", 0.0),
            "min_level_db": int(CFG.get("min_level_db", -45)),
        })
    return web.json_response({
        "streams": streams,
        "sensitivity": round(float(CFG.get("sensitivity", 0.60)), 2),
        "sustain_seconds": int(CFG.get("sustain_seconds", 90)),
    })


async def h_tune(request):
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False}, status=400)
    if "sensitivity" in data:
        CFG["sensitivity"] = max(0.0, min(1.0, float(data["sensitivity"])))
    if "sustain_seconds" in data:
        CFG["sustain_seconds"] = max(5, int(data["sustain_seconds"]))
    return web.json_response({"ok": True,
                              "sensitivity": CFG["sensitivity"],
                              "sustain_seconds": CFG["sustain_seconds"]})


# ----------------------------------------------------------------------
#  Arranque
# ----------------------------------------------------------------------
async def main():
    global CFG
    CFG = load_options()
    level = str(CFG.get("log_level", "info")).upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(message)s")

    streams = CFG.get("streams") or []
    if not streams:
        LOG.warning("No hay micrófonos ESP32 configurados en 'streams'.")
    for s in streams:
        name = s.get("name") or "Zona"
        STATE[name] = {"status": "—", "connected": False, "detected": False,
                       "score": 0.0, "db": -120.0, "flatness": 0.0,
                       "highband": 0.0, "db_std": 0.0, "elapsed": 0.0,
                       "rising_since": None, "last_above": 0.0}

    app = web.Application()
    app.router.add_get("/", h_index)
    app.router.add_get("/status", h_status)
    app.router.add_post("/tune", h_tune)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", INGRESS_PORT)
    await site.start()
    LOG.info("Panel en el puerto %d (ingress)", INGRESS_PORT)

    connector = aiohttp.TCPConnector(limit=0)
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [asyncio.create_task(listen_stream(session, s)) for s in streams]
        if not tasks:
            # Sin streams: mantener el panel vivo igualmente
            while True:
                await asyncio.sleep(3600)
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
