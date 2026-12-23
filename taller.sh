#!/usr/bin/env bash
# Arranca el taller y abre la página en el navegador. Para pararlo: Ctrl+C en esta terminal.
cd "$(dirname "$0")/taller" && exec python3 taller.py "$@"
