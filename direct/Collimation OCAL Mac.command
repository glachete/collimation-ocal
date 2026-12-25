#!/bin/bash
# Collimation OCAL, Mac. Dans le Terminal : bash, espace, glisser ce fichier, Entrée.
cd "$(dirname "$0")" || exit 1
if [ ! -f demarrer.py ]; then
  echo "Extrais d'abord tout le dossier ZIP. / Extract the whole ZIP folder first."
  exit 1
fi
bon() { "$1" -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 11) or tkinter.TkVersion < 8.6)' >/dev/null 2>&1; }
PY=""
for p in $(ls -d /Library/Frameworks/Python.framework/Versions/3.*/bin/python3 2>/dev/null | sort -t. -k3 -n -r) \
         /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if [ -x "$p" ] && bon "$p"; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  echo
  echo "Il manque Python. Installe-le depuis https://www.python.org/downloads/macos/ puis relance."
  echo "Python is missing. Install it from https://www.python.org/downloads/macos/ then run this again."
  exit 1
fi
ENV="$PWD/.venv-mac"
MODULES='import cv2, numpy, PIL, certifi, AVFoundation, CoreMedia'
if ! "$ENV/bin/python" -c "$MODULES" >/dev/null 2>&1; then
  echo
  echo "Il manque des éléments (numpy, opencv-python, pillow, certifi, pyobjc). Ils restent dans ce dossier."
  echo "Some components are missing (numpy, opencv-python, pillow, certifi, pyobjc). They stay in this folder."
  printf "Les installer maintenant ? / Install them now? (o/y = oui/yes, n = non/no) "
  read -r r
  case "$r" in [oOyY]*) ;; *) exit 1 ;; esac
  "$PY" -m venv "$ENV" &&
  "$ENV/bin/python" -m pip install --disable-pip-version-check --only-binary=:all: \
    numpy 'opencv-python>=4.10,<5' pillow certifi pyobjc-framework-AVFoundation pyobjc-framework-CoreMedia || exit 1
  if ! "$ENV/bin/python" -c "$MODULES"; then
    echo "L'installation n'a pas marché : envoie une photo de cette fenêtre. / Installation failed: please send a picture of this window."
    exit 1
  fi
fi
exec "$ENV/bin/python" -B -X utf8 demarrer.py "$@"
