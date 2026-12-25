#!/bin/bash
# Si la fenetre ne s'ouvre plus : cree Diagnostic-OCAL.json / If the window no longer opens
cd "$(dirname "$(readlink -f "$0")")" || exit 1
PY=.venv/bin/python
[ -x $PY ] || PY=python3
$PY -B diagnostic.py
