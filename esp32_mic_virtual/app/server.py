#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ESP32 Micrófono Virtual — DIAZGZA
Emula un ESP32-S3 + INMP441: expone los mismos endpoints HTTP que el
componente ESPHome `microphone_http_stream` y sirve audio PCM S16LE
mono 16 kHz en tiempo real. Sirve para probar el Detector de Agua y el
Guardián sin hardware. Fuentes de audio por micro (conmutables en vivo):
agua (ruido de banda ancha), ruido blanco, silencio, tono, o un archivo.
"""

import asyncio
import json
import os
import re
import time
import logging

import numpy as np
import aiohttp
from aiohttp import web

LOG = logging.getLogger("micvirt")

OPTIONS_PATH = "/data/options.json"
UPLOAD_DIR = "/data/uploads"
INGRESS_PORT = 8099
HOST_PORT = 8100          # puerto host mapeado (para mostrar la URL)
RATE = 16000              # igual que el ESP32 por defecto
CHUNK_SECONDS = 0.1

CFG: dict = {}
MICS: dict = {}           # id -> {source, file, decoded(np|None), clients}


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", (name or "").lower()).strip("_")
    return s or "mic"


def resolve_file(f: str):
    """Acepta ruta absoluta o un nombre a buscar en /share y /media."""
    f = (f or "").strip()
    if not f:
        return None
    for cand in (f, os.path.join("/share", f), os.path.join("/media", f),
                 os.path.join("/app/samples", f)):
        if os.path.exists(cand):
            return cand
    return None


def load_options() -> dict:
    try:
        with open(OPTIONS_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("No pude leer %s (%s)", OPTIONS_PATH, exc)
        return {}


# ----------------------------------------------------------------------
#  Decodificación de archivo a PCM S16LE mono 16 kHz (ffmpeg, una vez)
# ----------------------------------------------------------------------
async def decode_file(path: str):
    if not path or not os.path.exists(path):
        LOG.warning("Archivo no encontrado: %s", path)
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-i", path, "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await proc.communicate()
        if proc.returncode != 0 or not out:
            LOG.warning("ffmpeg no pudo decodificar %s", path)
            return None
        return np.frombuffer(out, dtype="<i2").copy()
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Error decodificando %s: %s", path, exc)
        return None


# ----------------------------------------------------------------------
#  Generación de audio sintético
# ----------------------------------------------------------------------
def generate(source: str, n: int, amp: float, phase: float):
    """Devuelve (bytes int16, nueva_fase)."""
    if source == "silence":
        return np.zeros(n, dtype="<i2").tobytes(), phase

    if source == "tone":
        f = 1000.0
        t = np.arange(n)
        x = np.sin(phase + 2 * np.pi * f * t / RATE) * amp
        phase = float((phase + 2 * np.pi * f * n / RATE) % (2 * np.pi))
        return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes(), phase

    # Fuentes basadas en ruido
    w = np.random.uniform(-1.0, 1.0, n)
    if source == "water":
        # Banda 400–7000 Hz => siseo tipo agua corriendo
        W = np.fft.rfft(w)
        freqs = np.fft.rfftfreq(n, d=1.0 / RATE)
        W *= ((freqs >= 400.0) & (freqs <= 7000.0)).astype(float)
        w = np.fft.irfft(W, n)
        mx = float(np.max(np.abs(w))) + 1e-9
        w = w / mx
    x = np.clip(w * amp, -1.0, 1.0)
    return (x * 32767).astype("<i2").tobytes(), phase


# ----------------------------------------------------------------------
#  Endpoints que imitan a ESPHome microphone_http_stream
# ----------------------------------------------------------------------
async def h_meta(request):
    mics = [{
        "id": mid, "sample_rate": RATE, "channels": 1, "format": "S16LE",
        "url": f"/audio/microphones/{mid}", "max_clients": 3,
    } for mid in MICS]
    return web.json_response({"microphones": mics})


async def h_stream(request):
    mic_id = request.match_info["id"]
    if mic_id not in MICS:
        return web.Response(status=404, text="microphone not found")
    m = MICS[mic_id]

    resp = web.StreamResponse(headers={
        "Content-Type": "application/octet-stream",
        "X-Audio-Format": "S16LE",
        "X-Audio-Sample-Rate": str(RATE),
        "X-Audio-Channels": "1",
        "Cache-Control": "no-cache",
    })
    await resp.prepare(request)
    m["clients"] += 1
    LOG.info("[%s] cliente conectado (clientes=%d)", mic_id, m["clients"])

    n = int(RATE * CHUNK_SECONDS)
    phase = 0.0
    idx = 0
    next_t = time.monotonic()
    try:
        while True:
            src = m.get("source", "water")
            amp = float(CFG.get("amplitude", 0.15))
            dec = m.get("decoded")
            if src == "file" and dec is not None and len(dec) > 0:
                end = idx + n
                if end <= len(dec):
                    chunk = dec[idx:end]
                else:
                    chunk = np.concatenate([dec[idx:], dec[:end - len(dec)]])
                idx = end % len(dec)
                data = chunk.astype("<i2").tobytes()
            else:
                data, phase = generate(src if src != "file" else "silence", n, amp, phase)

            await resp.write(data)
            next_t += CHUNK_SECONDS
            dt = next_t - time.monotonic()
            if dt > 0:
                await asyncio.sleep(dt)
            else:
                next_t = time.monotonic()
    except (asyncio.CancelledError, ConnectionResetError, ConnectionError):
        pass
    except Exception as exc:  # noqa: BLE001
        LOG.info("[%s] stream terminado: %s", mic_id, exc)
    finally:
        m["clients"] = max(0, m["clients"] - 1)
        LOG.info("[%s] cliente desconectado (clientes=%d)", mic_id, m["clients"])
    return resp


# ----------------------------------------------------------------------
#  Panel de control (ingress)
# ----------------------------------------------------------------------
async def h_state(request):
    mics = [{
        "id": mid,
        "source": m.get("source", "water"),
        "has_file": m.get("decoded") is not None,
        "file": m.get("file", ""),
        "clients": m.get("clients", 0),
        "url": f"/audio/microphones/{mid}",
    } for mid, m in MICS.items()]
    return web.json_response({"mics": mics, "host_port": HOST_PORT, "rate": RATE})


async def h_set(request):
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False}, status=400)
    mic_id = data.get("mic")
    source = data.get("source")
    if mic_id not in MICS or source not in ("water", "noise", "silence", "tone", "file"):
        return web.json_response({"ok": False, "error": "parámetros"}, status=400)
    if source == "file" and MICS[mic_id].get("decoded") is None:
        return web.json_response({"ok": False, "error": "sin archivo"}, status=400)
    MICS[mic_id]["source"] = source
    LOG.info("[%s] fuente -> %s", mic_id, source)
    return web.json_response({"ok": True})


async def h_upload(request):
    reader = await request.multipart()
    mic_id = None
    saved = None
    async for part in reader:
        if part.name == "mic":
            mic_id = (await part.text()).strip()
        elif part.name == "file":
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            fname = os.path.basename(part.filename or "upload.bin")
            saved = os.path.join(UPLOAD_DIR, f"{slugify(mic_id or 'mic')}_{fname}")
            with open(saved, "wb") as fh:
                while True:
                    buf = await part.read_chunk()
                    if not buf:
                        break
                    fh.write(buf)
    if not mic_id or mic_id not in MICS or not saved:
        return web.json_response({"ok": False, "error": "parámetros"}, status=400)
    dec = await decode_file(saved)
    if dec is None:
        return web.json_response({"ok": False, "error": "no decodificable"}, status=400)
    MICS[mic_id]["decoded"] = dec
    MICS[mic_id]["file"] = saved
    MICS[mic_id]["source"] = "file"
    LOG.info("[%s] archivo cargado (%d muestras, %.1fs)", mic_id, len(dec), len(dec) / RATE)
    return web.json_response({"ok": True, "seconds": round(len(dec) / RATE, 1)})


PANEL_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ESP32 Micrófono Virtual</title>
<style>
 :root{--bg:#0b1220;--card:#15213a;--ink:#e8eefc;--mut:#8aa0c6;--acc:#38bdf8;--ok:#2fbf71}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font-family:system-ui,Segoe UI,Roboto,sans-serif}
 header{padding:18px 20px;border-bottom:1px solid #22304f;display:flex;gap:12px;align-items:center}
 header h1{font-size:18px;margin:0} .sub{color:var(--mut);font-size:13px}
 main{padding:18px;display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(340px,1fr))}
 .card{background:var(--card);border:1px solid #22304f;border-radius:14px;padding:16px}
 .name{font-weight:700;font-size:16px}
 .url{font:12px Consolas,monospace;color:var(--acc);word-break:break-all;margin:6px 0 10px}
 .btns{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
 .btn{padding:8px 12px;border-radius:9px;border:1px solid #2b3c63;background:#0f1b35;
   color:var(--ink);cursor:pointer;font-size:13px}
 .btn.on{background:var(--acc);color:#04121f;border-color:var(--acc);font-weight:700}
 .kv{display:flex;justify-content:space-between;font-size:12px;color:var(--mut);margin:4px 0}
 .kv b{color:var(--ink)} .up{margin-top:10px;font-size:12px;color:var(--mut)}
 input[type=file]{font-size:12px;color:var(--mut)}
 footer{padding:10px 20px;color:var(--mut);font-size:12px;border-top:1px solid #22304f}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3a4b6b;margin-right:6px}
 .dot.live{background:var(--ok)}
</style></head><body>
<header><span style="font-size:26px">🎙️</span>
 <div><h1>ESP32 Micrófono Virtual</h1>
 <div class="sub">Emula un ESP32-S3 + INMP441 · audio PCM 16 kHz por HTTP</div></div></header>
<main id="grid"></main>
<footer>Apunta el <b>Detector de Agua</b> (o el Guardián) a la URL de cada micro.
 La fuente cambia en caliente: prueba <b>Agua</b> y mira saltar la detección; <b>Tono</b>/<b>Silencio</b> para comprobar que NO salta.</footer>
<script>
const base=location.pathname.replace(/\\/$/,'');
const LABELS={water:'💧 Agua',noise:'🌫️ Ruido',silence:'🔇 Silencio',tone:'🎵 Tono',file:'📂 Archivo'};
let HOST=location.hostname, PORT=8100;
async function poll(){
 try{
  const d=await (await fetch(base+'/state')).json(); PORT=d.host_port;
  const g=document.getElementById('grid');
  if(g.dataset.n!=d.mics.length){ g.innerHTML=''; g.dataset.n=d.mics.length; }
  d.mics.forEach((s,i)=>{
   let el=document.getElementById('mic_'+i);
   const url=`http://${HOST}:${PORT}/audio/microphones/${s.id}`;
   if(!el){ el=document.createElement('div'); el.className='card'; el.id='mic_'+i; g.appendChild(el); }
   const srcs=['water','noise','silence','tone','file'];
   el.innerHTML=`<div class="name"><span class="dot ${s.clients>0?'live':''}"></span>${s.id}</div>
     <div class="url">${url}</div>
     <div class="btns">${srcs.map(x=>`<button class="btn ${s.source===x?'on':''}"
        ${x==='file'&&!s.has_file?'disabled title="sube un archivo"':''}
        onclick="setSrc('${s.id}','${x}')">${LABELS[x]}</button>`).join('')}</div>
     <div class="kv"><span>Fuente actual</span><b>${LABELS[s.source]||s.source}</b></div>
     <div class="kv"><span>Clientes conectados</span><b>${s.clients}</b></div>
     <div class="up">Cargar archivo (wav/mp3/…):
       <input type="file" id="f_${s.id}">
       <button class="btn" onclick="up('${s.id}')">Subir</button></div>`;
  });
 }catch(e){}
}
async function setSrc(mic,source){
 await fetch(base+'/set',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({mic,source})}); poll();
}
async function up(mic){
 const inp=document.getElementById('f_'+mic); if(!inp.files.length){alert('Elige un archivo');return;}
 const fd=new FormData(); fd.append('mic',mic); fd.append('file',inp.files[0]);
 const r=await fetch(base+'/upload',{method:'POST',body:fd});
 const j=await r.json(); if(!j.ok){alert('No se pudo cargar: '+(j.error||''));} poll();
}
setInterval(poll,1500); poll();
</script></body></html>"""


async def h_index(request):
    return web.Response(text=PANEL_HTML, content_type="text/html")


# ----------------------------------------------------------------------
#  Arranque
# ----------------------------------------------------------------------
async def main():
    global CFG
    CFG = load_options()
    level = str(CFG.get("log_level", "info")).upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(message)s")

    mics = CFG.get("mics") or [{"id": "mic_test", "source": "water", "file": ""}]
    for mc in mics:
        mid = mc.get("id") or "mic_test"
        MICS[mid] = {"source": mc.get("source", "water"),
                     "file": mc.get("file", ""), "decoded": None, "clients": 0}
    # Archivos indicados en la Configuración del add-on: si hay uno válido,
    # se reproduce automáticamente (la fuente pasa a "file").
    for mid, m in MICS.items():
        f = (m.get("file") or "").strip()
        if not f:
            continue
        path = resolve_file(f)
        if path:
            m["file"] = path
            m["decoded"] = await decode_file(path)
        if m.get("decoded") is not None:
            m["source"] = "file"
            LOG.info("[%s] archivo de configuración cargado: %s", mid, path)
        else:
            LOG.warning("[%s] archivo '%s' no encontrado/decodificable "
                        "(busqué en /share y /media); sigo con '%s'", mid, f, m["source"])

    app = web.Application()
    app.router.add_get("/", h_index)
    app.router.add_get("/state", h_state)
    app.router.add_post("/set", h_set)
    app.router.add_post("/upload", h_upload)
    app.router.add_get("/audio/microphones", h_meta)
    app.router.add_get("/audio/microphones/{id}", h_stream)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", INGRESS_PORT)
    await site.start()
    LOG.info("Servidor en :%d — micros: %s", INGRESS_PORT, ", ".join(MICS))
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
