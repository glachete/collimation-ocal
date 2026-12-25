"""Placement en pixels de la zone de travail Windows (hors barre des tâches)."""
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache

SCENE = None            # (largeur, hauteur) de la zone d'image quand la fenetre plein ecran est la


@dataclass(frozen=True)
class Disposition:
    x: int
    y: int
    largeur: int
    hauteur: int

    @property
    def panneau(self):
        return min(620, self.largeur // 3, round(self.hauteur * .71))

    @property
    def droite(self):
        return self.x + self.largeur - self.panneau - 32, self.y + 12

    @property
    def gauche(self):
        return self.x + 12, self.y + 12, self.largeur - self.panneau - 64, self.hauteur - 24

    def ajuster(self, largeur, hauteur, aide=False):
        w = self.gauche[2] - 32 if aide else self.panneau
        k = min(1., w / largeur, (self.hauteur - 104) / hauteur)
        return int(largeur * k), int(hauteur * k)

    def vue(self, nombre=1):
        if SCENE:
            return 0, 0, max(240, min((SCENE[0] - 14 * (nombre - 1)) // nombre, SCENE[1]))
        x, y, w, h = self.gauche
        cote = min(1000 if nombre == 1 else 720, (w - 40) // nombre, h - 84)
        return x + (w - nombre * cote - 40) // 2, y + (h - cote - 84) // 2, cote


@lru_cache(None)
def _ecran_linux():
    """Ecran principal, moins la barre du haut et le dock d'Ubuntu."""
    try:
        t = subprocess.run(['xrandr', '--current'], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r' connected primary (\d+)x(\d+)\+(\d+)\+(\d+)', t) or re.search(r' connected (\d+)x(\d+)\+(\d+)\+(\d+)', t)
        w, h, x, y = map(int, m.groups())
    except (OSError, subprocess.SubprocessError, AttributeError):
        w, h, x, y = 1366, 768, 0, 0
    return Disposition(x + 72, y + 32, w - 72, h - 32 - 40)


@lru_cache(None)
def _ecran_mac():
    """Ecran principal, moins la barre des menus et le Dock. Le Mac compte depuis le bas."""
    try:
        from AppKit import NSScreen
        ecran = NSScreen.screens()[0]
        total, z = ecran.frame(), ecran.visibleFrame()
        return Disposition(int(z.origin.x), int(total.size.height - z.origin.y - z.size.height), int(z.size.width), int(z.size.height) - 28)
    except Exception:
        return Disposition(0, 25, 1280, 700)


def bureau():
    if sys.platform.startswith('linux'):
        return _ecran_linux()
    if sys.platform == 'darwin':
        return _ecran_mac()
    try:
        import win32api
        moniteur = win32api.MonitorFromPoint((0, 0))
        x, y, x1, y1 = win32api.GetMonitorInfo(moniteur)['Work']
        return Disposition(x, y, x1-x, y1-y)
    except (ImportError, OSError, KeyError):
        return Disposition(0, 0, 1280, 720)
