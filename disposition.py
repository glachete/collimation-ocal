"""Placement en pixels de la zone de travail Windows (hors barre des tâches)."""
from dataclasses import dataclass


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
        x, y, w, h = self.gauche
        cote = min(1000 if nombre == 1 else 720, (w - 40) // nombre, h - 84)
        return x + (w - nombre * cote - 40) // 2, y + (h - cote - 84) // 2, cote


def bureau():
    try:
        import win32api
        moniteur = win32api.MonitorFromPoint((0, 0))
        x, y, x1, y1 = win32api.GetMonitorInfo(moniteur)['Work']
        return Disposition(x, y, x1-x, y1-y)
    except (ImportError, OSError, KeyError):
        return Disposition(0, 0, 1280, 720)
