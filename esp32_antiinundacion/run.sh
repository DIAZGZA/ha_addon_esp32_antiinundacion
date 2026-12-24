#!/usr/bin/with-contenv bashio
# shellcheck shell=bash

bashio::log.info "Detector de Agua por Audio — iniciando…"
NUM=$(bashio::config 'streams | length' 2>/dev/null || echo "?")
bashio::log.info "Micrófonos ESP32 configurados: ${NUM}"

exec python3 /app/server.py
