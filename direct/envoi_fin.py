"""Envoi des images des soucis, apres la fermeture (utilisateur, 02/01/2027). Lance par diag_cible, dans un processus a part :
le programme peut etre relance pendant ce temps. Le dossier temporaire est efface a la fin, envoye ou non : rien n'est garde.
    python envoi_fin.py <dossier temporaire> <envoi_images.py>"""
import importlib.util
import shutil
import sys
import time
from pathlib import Path

DUREE = 900.


class Trop(Exception):
    pass


def envoyer(dossier, transport, duree=DUREE):
    """Nombre de lots partis en entier."""
    fin, n = time.monotonic() + duree, 0

    def stop():
        if time.monotonic() > fin:
            raise Trop
    try:
        for z in sorted(dossier.glob('*.zip')):
            if not transport.envoyer(z, lambda *a: None, stop):
                break                       # plus d'Internet : on abandonne
            n += 1
    except Trop:
        pass
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    return n


if __name__ == '__main__':
    spec = importlib.util.spec_from_file_location('envoi_images', sys.argv[2])
    t = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t)
    envoyer(Path(sys.argv[1]), t)
