"""Etape 4 : rendre visible le reflet de l'OCAL dans le primaire (tache coloree au milieu du disque sombre).

Manuel p. 21-22 : reticule sur l'araignee, cercle bleu concentrique au reflet de l'OCAL. La pastille du primaire
n'est jamais utilisee (utilisateur, 15/12). Le reflet est tres sombre a cote du fond clair : il lui faut sa propre
pose et sa propre mise au point, cherchees a chaque seance. L'OCAL etant au foyer du primaire, son reflet est vu
comme tres lointain : sa mise au point est du cote du primaire ou au-dela (petites valeurs), jamais du PO.
"""
import cv2
import numpy as np

import tailles

JAUNE, BLEU, VERT, ROUGE = (60, 220, 255), (255, 150, 60), (80, 220, 80), (80, 80, 255)
FOND = 60, 52, 48
ROND = .25                  # 79 images reelles : 19 % au plus sous une bonne lumiere ; 39 % avec la lampe (01/01)


def disque(im, centre):
    """Disque sombre au milieu du primaire : (x, y, rayon) dans l'image, ou None."""
    CHAMP, _, r_max = tailles.champs()      # recherche autour du centre (px capteur)
    x0, y0 = round(centre[0]) - CHAMP, round(centre[1]) - CHAMP
    g = cv2.GaussianBlur(im[y0:y0 + 2*CHAMP, x0:x0 + 2*CHAMP].max(axis=2), (5, 5), 0)
    bas, haut = np.percentile(g, 2), np.percentile(g, 85)
    if haut - bas < 25:
        return None
    m = cv2.morphologyEx((g < (bas + haut) / 2).astype('uint8'), cv2.MORPH_OPEN, np.ones((25, 25), 'uint8'))  # ote les branches
    n, _, st, ce = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    k = 1 + st[1:, cv2.CC_STAT_AREA].argmax()
    r = float(np.sqrt(st[k, cv2.CC_STAT_AREA] / np.pi))
    return (ce[k][0] + x0, ce[k][1] + y0, r) if 20 < r < r_max else None


def trop_sombre(im, centre):
    """Disque non vu : le fond clair est-il lui-meme sombre ? Sinon c'est un eblouissement (31/12 : la nuit, la pose baissait encore)."""
    x0, y0 = round(centre[0]) - tailles.champs()[0], round(centre[1]) - tailles.champs()[0]
    q = 2 * tailles.champs()[0]
    return float(np.percentile(im[y0:y0 + q, x0:x0 + q].max(axis=2), 85)) < 90


def niveau(im, d):
    """Lumiere du disque sombre, sans son bord."""
    x, y, r = d
    q = int(r * .6)
    return float(np.median(im[round(y) - q:round(y) + q, round(x) - q:round(x) + q].max(axis=2)))


def _milieu(c, dans, tache):
    """Milieu de la tache (px), chaque point compte selon sa couleur. L'OCAL compresse la couleur par carres de 8 px qui
    changent a chaque image : une limite franche faisait sauter le reflet immobile (29/12, 170 images : 25 fausses
    alarmes sur 30 minutes, 1 avec cette lecture ; meme milieu a 0,4 px pres)."""
    m = dans.astype('f')
    c = cv2.GaussianBlur(c * m, (0, 0), 4) / np.maximum(cv2.GaussianBlur(m, (0, 0), 4), 1e-3)
    bas, haut = np.percentile(c[dans], (12, 88))
    s = (c - bas) / max(haut - bas, 1e-3)
    p = np.clip((s - .2) / .6, 0, 1) * cv2.dilate(tache.astype('uint8'), np.ones((13, 13), 'uint8')) * dans
    if p.sum() < 1:
        return None
    j, i = np.mgrid[0:c.shape[0], 0:c.shape[1]]
    return float((p * i).sum() / p.sum()), float((p * j).sum() / p.sum())


def reflet(im, d):
    """Tache de l'OCAL dans le disque : (x, y, rayon, nettete) ou None. La couleur la separe du fond noir ;
    le profil median par couronne ignore les poussieres."""
    x, y, r = d
    q = int(r) + 4
    cx, cy = round(x), round(y)
    z = cv2.GaussianBlur(im[cy - q:cy + q, cx - q:cx + q].astype('f'), (0, 0), 1.5)
    c = z[:, :, 0] + z[:, :, 2] - 2 * z[:, :, 1]            # magenta
    j, i = np.mgrid[0:2*q, 0:2*q].astype('f')
    dans = np.hypot(i - (x - cx + q), j - (y - cy + q)) < .86 * r
    bas, haut = np.percentile(c[dans], (12, 88))
    if haut - bas < 4:
        return None
    n, l, st, ce = cv2.connectedComponentsWithStats(((c > (bas + haut) / 2) & dans).astype('uint8'))
    if n < 2:
        return None
    k = 1 + st[1:, cv2.CC_STAT_AREA].argmax()
    u, v = ce[k]
    ray = float(np.sqrt(st[k, cv2.CC_STAT_AREA] / np.pi))
    if not .25 * r < ray < .84 * r:
        return None
    h = np.hypot(i - u, j - v)
    profil = np.array([np.median(c[(h >= a) & (h < a + 2) & dans]) if ((h >= a) & (h < a + 2) & dans).sum() > 8 else np.nan
                       for a in range(0, int(r), 2)])
    nettete = float(np.nanmax(-np.diff(profil)) / (haut - bas))
    u, v = _milieu(c, dans, l == k) or (u, v)
    return float(u + cx - q), float(v + cy - q), ray, nettete


def raideur(im, d, t):
    """Nettete du reflet par la lumiere : plus forte marche de chaque rayon autour de la tache, mediane du tour. La couleur
    ne departage rien (02/01, 21 mises au point sur un vrai OCAL : 0,10 a 0,13 partout, 0,10 a la bonne) ; ici 0,17 contre 0,05."""
    r = d[2]
    q, cx, cy = int(r) + 4, round(t[0]), round(t[1])
    if min(cx, cy) < q or cx + q > im.shape[1] or cy + q > im.shape[0]:
        return 0.
    z = cv2.GaussianBlur(im[cy - q:cy + q, cx - q:cx + q].astype('f').mean(axis=2), (0, 0), 1.5)
    a = np.linspace(0, 2 * np.pi, 90, endpoint=False)[:, None]
    h = np.arange(.45 * r, .86 * r, .5)[None]
    p = cv2.remap(z, (t[0] - cx + q + h * np.cos(a)).astype('f'), (t[1] - cy + q + h * np.sin(a)).astype('f'), cv2.INTER_LINEAR)
    bas, haut = np.percentile(p, (5, 95))
    return float(np.median(np.abs(np.diff(p, axis=1)).max(axis=1)) / max(haut - bas, 8))


def par_la_lumiere(notes):
    """Ces notes (raideur, par focus ; 0 : illisible) ont-elles un vrai sommet ? Sinon la couleur decide, comme avant.
    Une note qui monte encore au dernier focus essaye n'est pas un sommet (relecture de Codex, 02/01)."""
    n = [v for v in notes.values() if v]
    return len(n) >= 3 and max(n) >= max(.02, 1.5 * float(np.median(n))) and not au_bout(notes)


def au_bout(notes):
    """La meilleure note est-elle au premier ou au dernier focus essaye ?"""
    return bool(notes) and max(notes, key=notes.get) in (min(notes), max(notes))


class Lissage:
    """Moyenne des dernieres images, pour l'affichage seulement : moins de grain et de carres de compression.
    Repart de l'image neuve des que le reflet bouge : aucune trainee pendant qu'on tourne une vis."""
    def __init__(self, nombre=16, bouge=2.5):
        self.nombre, self.bouge, self.moyenne, self.n = nombre, bouge, None, 0

    def __call__(self, z):
        if self.moyenne is None or self.moyenne.shape != z.shape or \
                np.abs(cv2.GaussianBlur(z - self.moyenne, (0, 0), 3)).mean() > self.bouge:
            self.moyenne, self.n = z.copy(), 1
        else:
            self.n = min(self.n + 1, self.nombre)
            self.moyenne += (z - self.moyenne) / self.n
        return self.moyenne.copy()


def gros_plan(im, centre, d, rayon_bleu, taille=720, lissage=None):
    """Disque sombre agrandi, contraste pousse, reticule jaune et cercle bleu sur le centre de la seance.
    Le fond clair est efface : il ne sert pas ici. Affichage seul. Pas de cercle sur le reflet lu : essaye puis
    refuse par utilisateur (29/12), les chiffres suffisent."""
    LOUPE = tailles.champs()[1]
    x0, y0 = round(centre[0]) - LOUPE, round(centre[1]) - LOUPE
    z = im[y0:y0 + 2*LOUPE, x0:x0 + 2*LOUPE].astype('f')
    if lissage:
        z = lissage(z)
    # La camera compresse la couleur par carres de 16 px : couleur adoucie dans le disque seul, details gardes dans la lumiere.
    y = cv2.cvtColor(np.clip(z, 0, 255) / 255, cv2.COLOR_BGR2YCrCb)
    j, i = np.mgrid[0:2*LOUPE, 0:2*LOUPE]
    h = np.hypot(i + x0 - d[0], j + y0 - d[1]) if d else np.zeros(y.shape[:2])
    m = (h < .93 * d[2]).astype('f') if d else np.ones(y.shape[:2], 'f')
    poids = np.maximum(cv2.GaussianBlur(m, (0, 0), 9), 1e-3)
    for k in (1, 2):
        y[..., k] = np.where(m > 0, cv2.GaussianBlur(y[..., k] * m, (0, 0), 9) / poids, .5)
    y[..., 0] = cv2.bilateralFilter(y[..., 0], 0, .012, 3)
    z = cv2.cvtColor(y, cv2.COLOR_YCrCb2BGR) * 255
    if d:
        dans = h < .85 * d[2]
        if dans.sum() > 50:
            bas, haut = np.percentile(z[dans], (1, 99), axis=0)
            z = (z - bas) * 215 / np.maximum(haut - bas, 4) + 8
    e = taille / (2 * LOUPE)
    vue = cv2.resize(np.clip(z, 0, 255), (taille, taille), interpolation=cv2.INTER_CUBIC)
    if d:
        v, u = np.mgrid[0:taille, 0:taille]
        bord = np.clip((.91 * d[2] * e - np.hypot(u - (d[0] - x0 + .5) * e, v - (d[1] - y0 + .5) * e)) / 2, 0, 1)[..., None]
        vue = vue * bord + np.array(FOND) * (1 - bord)
    vue = np.clip(vue, 0, 255).astype('uint8')
    c = tuple(round((a - b + .5) * e) for a, b in zip(centre, (x0, y0)))
    cv2.line(vue, (c[0], 0), (c[0], taille), JAUNE, 1, cv2.LINE_AA)
    cv2.line(vue, (0, c[1]), (taille, c[1]), JAUNE, 1, cv2.LINE_AA)
    cv2.circle(vue, c, round(rayon_bleu * e), BLEU, 2, cv2.LINE_AA)
    return vue


def ensemble(im, centre, vert, rouge, taille=720, zoom=1., coin=(0., 0.), rotation=0., bras=4):
    """Vue a la pose du primaire : araignee, reticule, cercles vert et rouge. zoom et coin (px capteur) : partie montree."""
    n = im.shape[0]
    q = max(8, round(n / zoom))
    x0, y0 = (int(np.clip(round(a), 0, n - q)) for a in coin)
    e = taille / q
    vue = cv2.resize(im[y0:y0 + q, x0:x0 + q], (taille, taille), interpolation=cv2.INTER_AREA if e < 1 else cv2.INTER_CUBIC)
    c = tuple(round((a - b) * e) for a, b in zip(centre, (x0, y0)))
    for r, couleur in ((vert, VERT), (rouge, ROUGE)):
        cv2.circle(vue, c, round(r * e), couleur, 1, cv2.LINE_AA)
    q = round(rouge * e)
    for i in range(bras):                       # degres, sens direct ; le premier bras est celui du haut
        a = np.deg2rad(90 + rotation + i * 360 / bras)
        cv2.line(vue, c, (round(c[0] + q * np.cos(a)), round(c[1] - q * np.sin(a))), JAUNE, 1, cv2.LINE_AA)
    return vue


class Vue:
    """Vue de l'araignee, agrandie a la molette autour de la souris (utilisateur, 17/12). L'image reste celle du capteur."""
    ZOOM_MAX = 12.

    def __init__(self, centre, vert, rouge, taille=720):
        self.centre, self.vert, self.rouge, self.taille = centre, vert, rouge, taille
        self.zoom, self.coin, self.im, self.rendu = 1., (0., 0.), None, None
        self.rotation, self.bras = 0., 4      # reticule tourne pour coller a l'araignee (araignee_ocal)

    def poser(self, im):
        self.im, self.rendu = im.copy(), None

    def molette(self, x, y, cran):
        """Un cran vers l'avant agrandit ; le point sous la souris ne bouge pas."""
        if self.im is None or not (0 <= x < self.taille and 0 <= y < self.taille):
            return
        n, avant = self.im.shape[0], self.zoom
        self.zoom = float(np.clip(avant * 1.25 ** cran, 1., self.ZOOM_MAX))
        self.coin = tuple(float(np.clip(c + p / self.taille * n * (1 / avant - 1 / self.zoom), 0, n - n / self.zoom))
                          for c, p in zip(self.coin, (x, y)))
        self.rendu = None

    def souris(self, ev, x, y, drapeaux, _=None):
        if ev == cv2.EVENT_MOUSEWHEEL:
            self.molette(x, y, 1 if drapeaux > 0 else -1)

    def image(self):
        if self.rendu is None:
            self.rendu = ensemble(self.im, self.centre, self.vert, self.rouge, self.taille, self.zoom, self.coin,
                                  self.rotation, self.bras)
        return self.rendu
