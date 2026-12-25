"""Ubuntu (20/12) et Mac (25/12) : le meme programme, deux pieces changees. A importer avant ocalqt et proprietes.

- camera_linux remplace proprietes (pilote DirectShow de Windows) ;
- vue_linux remplace ocalqt : OcalQt n'existe pas sous Linux, notre fenetre « OcalVue » montre l'image et les cercles.
Sur Mac, camera_mac remplace proprietes, Tk reste dans le fil principal et les boutons sont redessines.
Sous Windows ce module ne fait rien. Jamais essaye avec un vrai OCAL sous Linux ni sur Mac."""
import os
import subprocess
import sys

AUTONOME = True
LINUX, MAC = sys.platform.startswith('linux'), sys.platform == 'darwin'


def montrer_fichier(f):
    """Ouvre le dossier qui contient ce fichier."""
    if LINUX:
        subprocess.Popen(['xdg-open', str(f.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif MAC:
        subprocess.Popen(['open', '-R', str(f)])
    else:
        subprocess.Popen('explorer /select,"%s"' % f)


def verrou():
    """Une seule Collimation a la fois. Objet a garder jusqu'a la fin, None si elle tourne deja."""
    if LINUX or MAC:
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
    if MAC:
        import platform
        return 'mac %s %s' % (platform.mac_ver()[0] or '?', platform.machine() or '?')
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

if MAC:
    import camera_mac
    sys.modules['proprietes'] = camera_mac
    try:                                                    # le Python de python.org n'a pas de certificats a lui
        import certifi
        os.environ.setdefault('SSL_CERT_FILE', certifi.where())
    except ImportError:
        pass


def boutons_dessines(tk):
    """Le Mac ignore la couleur des boutons de Tk : une etiquette cliquable les remplace, meme aspect que sous Windows."""
    class Bouton(tk.Label):
        def __init__(self, parent, command=None, activebackground=None, activeforeground=None, **k):
            self.action, self.menu = command, None
            self.repos, self.dessus = k.get('bg'), activebackground
            super().__init__(parent, **k)
            self.bind('<Enter>', lambda e: self.dessus and super(Bouton, self).configure(bg=self.dessus))
            self.bind('<Leave>', lambda e: self.repos and super(Bouton, self).configure(bg=self.repos))
            self.bind('<ButtonRelease-1>', self.cliquer)

        def cliquer(self, e=None):
            if self.menu is not None:
                self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
            elif self.action and (e is None or 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()):
                self.action()

        invoke = cliquer

        def configure(self, cnf=None, **k):
            if 'command' in k:
                self.action = k.pop('command')
            if 'menu' in k:
                self.menu = k.pop('menu')
            return super().configure(cnf, **k) if cnf or k else None

        config = configure

        def __setitem__(self, cle, valeur):
            self.configure(**{cle: valeur})
    tk.Button = tk.Menubutton = Bouton


if MAC:
    import tkinter
    boutons_dessines(tkinter)
