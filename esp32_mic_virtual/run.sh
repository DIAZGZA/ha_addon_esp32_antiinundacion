#!/usr/bin/with-contenv bashio
# shellcheck shell=bash

bashio::log.info "ESP32 Micrófono Virtual — iniciando…"
exec python3 /app/server.py
