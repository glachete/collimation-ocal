"""Entrée autonome Windows, Ubuntu et Mac. --verifier n'ouvre ni caméra ni réseau."""
import os
from pathlib import Path
import sys
import traceback

import commun                           # noqa: F401  avant tout module du programme

ICI = Path(__file__).resolve().parent


def verifier():
    if sys.version_info < (3, 11) or sys.maxsize < 2**32:
        raise RuntimeError('Python 3.11 ou plus récent en 64 bits requis.')
    import tkinter
    import cv2
    import numpy
    from PIL import ImageTk
    if sys.platform == 'win32':
        import win32api
        import comtypes
        import camera_windows
    if sys.platform == 'darwin':
        import AVFoundation, CoreMedia, certifi
        import camera_mac
    import guidage, ocalvue, mesure_ocal, capture_ocal, panneau_ocal
    if guidage.o is not ocalvue or 'ocalqt' in sys.modules:
        raise RuntimeError('Module de visualisation inattendu.')
    if hasattr(cv2, 'currentUIFramework') and not cv2.currentUIFramework():
        raise RuntimeError('OpenCV sans prise en charge des fenêtres.')
    return guidage


def lancer():
    os.chdir(ICI)
    if '--verifier' in sys.argv:
        verifier()
        print('OCAL Autonome EXP4 OK')
        return
    try:
        g = verifier()
        if '--apercu' in sys.argv:
            import runpy
            runpy.run_module('demo_ocal', run_name='__main__')
        else:
            if sys.platform == 'darwin':
                import camera_mac
                camera_mac.autorisation(120.)       # le Mac demande une fois si le Terminal peut utiliser la camera
            g.main()
    except Exception as exc:
        import tkinter.messagebox as boite
        trace = traceback.format_exc()
        try:
            (ICI/'donnees').mkdir(exist_ok=True)
            (ICI/'donnees'/'demarrage.log').write_text(trace, encoding='utf8')
        except OSError:
            pass
        boite.showerror('OCAL Autonome EXP4', str(exc) + '\n\nRelance Lancer-Autonome.cmd sous Windows installer-linux.sh sous Ubuntu ou Collimation OCAL Mac.command sur Mac.')
        raise


if __name__ == '__main__':
    lancer()
