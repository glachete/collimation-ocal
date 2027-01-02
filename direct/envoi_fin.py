"""Envoi des images des soucis au fur et a mesure (utilisateur, 02/01/2027). Lance par diag_cible au premier souci, dans un
processus a part : il ne ralentit pas la seance et finit le reste apres la fermeture, pendant qu'on peut relancer le programme.
L'entree standard reste ouverte tant que le programme vit : sa fin, meme brutale, se voit ici. Le dossier temporaire est efface
a la fin, envoye ou non : rien n'est garde.
    python envoi_fin.py <dossier temporaire> <envoi_images.py>"""
import importlib.util
import os
import shutil
import sys
import threading
import time
from pathlib import Path

DUREE = 900.                    # secondes, apres la fermeture
REPRISE = 30.                   # coupure d'Internet pendant la seance : nouvel essai


class Fini(Exception):
    pass


def envoyer(dossier, transport, ferme, duree=DUREE, reprise=REPRISE, pas=1.):
    """Nombre de lots partis en entier. ferme : Event, leve quand le programme est ferme."""
    n, limite = 0, None

    def stop():
        nonlocal limite
        os.utime(dossier)                       # dossier vivant : voir diag_cible.purger
        if ferme.is_set() and limite is None:
            limite = time.monotonic() + duree
        if (dossier / 'annule').exists() or limite is not None and time.monotonic() > limite:
            raise Fini                          # accord retire, ou trop long
    try:
        while True:
            stop()
            fin = ferme.is_set()                # lu avant la liste : un lot ecrit juste avant la fermeture est vu
            lots = sorted(dossier.glob('*.zip'))
            if not lots:
                if fin:
                    break
                time.sleep(pas)
            elif transport.envoyer(lots[0], lambda *a: None, stop):     # reprend ou il en etait
                n += 1
                lots[0].unlink()
            elif fin:
                break                           # plus d'Internet : on abandonne
            else:
                ferme.wait(reprise)
    except Fini:
        pass
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    return n


def guetter(ferme):
    try:
        while os.read(0, 1):
            pass
    except OSError:
        pass
    ferme.set()


if __name__ == '__main__':
    spec = importlib.util.spec_from_file_location('envoi_images', sys.argv[2])
    t = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t)
    ferme = threading.Event()
    threading.Thread(target=guetter, args=(ferme,), daemon=True).start()
    envoyer(Path(sys.argv[1]), t, ferme)
