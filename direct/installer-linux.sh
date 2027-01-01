#!/bin/bash
# Collimation OCAL, Ubuntu / Debian. Lancer : bash installer-linux.sh
cd "$(dirname "$(readlink -f "$0")")" || exit 1
PY=/usr/bin/python3
[ -x "$PY" ] || PY=python3
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "Python 3.11 ou plus récent est nécessaire / Python 3.11 or later is required."; exit 1
fi
manque=()
"$PY" -c 'import tkinter' 2>/dev/null || manque+=(python3-tk)
"$PY" -c 'import ensurepip' 2>/dev/null || manque+=(python3-venv)
command -v xrandr >/dev/null || manque+=(x11-xserver-utils)
command -v fc-match >/dev/null || manque+=(fontconfig)
command -v xdg-open >/dev/null || manque+=(xdg-utils)
bibs=$(/sbin/ldconfig -p 2>/dev/null)
[[ $bibs == *libSM.so.6* ]] || manque+=(libsm6)
[[ $bibs == *libICE.so.6* ]] || manque+=(libice6)
[[ $bibs == *libGL.so.1* ]] || manque+=(libgl1)
if [ ${#manque[@]} -gt 0 ]; then
    echo "Paquets à installer / Packages to install : ${manque[*]}"
    if ! command -v apt-get >/dev/null; then
        echo "Installe-les avec ton gestionnaire de paquets / Install them with your package manager."; exit 1
    fi
    sudo apt-get install -y "${manque[@]}" || { echo "Échec / Failed. Essaie / Try : sudo apt-get update"; exit 1; }
fi
"$PY" -m venv .venv || exit 1
.venv/bin/python -m pip install --disable-pip-version-check numpy opencv-python pillow || {
    echo "Téléchargement impossible, vérifie Internet / Download failed, check your connection."; exit 1; }
PYTHONPATH=. .venv/bin/python -B -c 'import commun, runpy; runpy.run_module("reprise", run_name="__main__")'
.venv/bin/python -B - <<'FIN'
from pathlib import Path
from PIL import Image
ici = Path.cwd()
Image.open('icones/collimation.ico').save('icones/collimation.png')
d = Path.home() / '.local/share/applications'
d.mkdir(parents=True, exist_ok=True)
(d / 'ocal-autonome-exp4.desktop').write_text(f'''[Desktop Entry]
Type=Application
Name=OCAL Autonome EXP4
Exec=bash "{ici}/lancer-collimation.sh"
Path={ici}
Icon={ici}/icones/collimation.png
Terminal=false
Categories=Science;Astronomy;
''', encoding='utf8')
FIN
chmod +x ./*.sh
echo
echo "Caméras vues / Cameras found :"
.venv/bin/python -B camera_linux.py
echo
echo "Prêt / Ready.  ./lancer-collimation.sh"
