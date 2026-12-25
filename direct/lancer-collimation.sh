#!/bin/bash
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Lance d'abord / First run : bash installer-linux.sh"; exit 1
fi
exec .venv/bin/python -B demarrer.py "$@"
