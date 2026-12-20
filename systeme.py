"""Ubuntu (20/12) : le meme programme, deux pieces changees. A importer avant ocalqt et proprietes.

- camera_linux remplace proprietes (pilote DirectShow de Windows) ;
- vue_linux remplace ocalqt : OcalQt n'existe pas sous Linux, notre fenetre « OcalVue » montre l'image et les cercles.
Sous Windows ce module ne fait rien. Jamais essaye avec un vrai OCAL sous Linux."""
import os
import subprocess
import sys

LINUX = sys.platform.startswith('linux')


def montrer_fichier(f):
    """Ouvre le dossier qui contient ce fichier."""
    if LINUX:
        subprocess.Popen(['xdg-open', str(f.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen('explorer /select,"%s"' % f)


def verrou():
    """Une seule Collimation a la fois. Objet a garder jusqu'a la fin, None si elle tourne deja."""
    if LINUX:
        import fcntl
        import donnees
        f = open(donnees.fichier('verrou'), 'w')
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            return None
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    lock = kernel.CreateMutexW(None, False, 'Local\\OCAL_Guidage')
    return None if not lock or ctypes.get_last_error() == 183 else lock


def version():
    """« linux Ubuntu 24.04 wayland » pour le diagnostic."""
    if not LINUX:
        return 'windows %d %d' % (sys.getwindowsversion().major, sys.getwindowsversion().build)
    import platform
    try:
        d = platform.freedesktop_os_release()
    except OSError:
        d = {}
    return 'linux %s %s %s' % (d.get('ID', '?'), d.get('VERSION_ID', '?'), os.environ.get('XDG_SESSION_TYPE', '?'))


if LINUX:
    os.environ.setdefault('QT_QPA_PLATFORM', 'xcb')         # les fenetres d'OpenCV passent par XWayland
    import camera_linux
    sys.modules['proprietes'] = camera_linux
    import vue_linux
    sys.modules['ocalqt'] = vue_linux
    import cv2
    _imshow, _ouvertes = cv2.imshow, set()

    def _montrer(nom, im):
        """Sans la barre d'outils que Qt ajoute par defaut."""
        try:
            visible = nom in _ouvertes and cv2.getWindowProperty(nom, cv2.WND_PROP_VISIBLE) >= 1
        except cv2.error:
            visible = False
        if not visible:
            cv2.namedWindow(nom, cv2.WINDOW_AUTOSIZE | cv2.WINDOW_GUI_NORMAL)
            _ouvertes.add(nom)
        _imshow(nom, im)
    cv2.imshow = _montrer
