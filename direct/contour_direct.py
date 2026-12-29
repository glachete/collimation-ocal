"""Bord reel du secondaire suivi point par point, pour l'ovale orange de la fenetre (utilisateur, 27/12).

Affichage seulement : aucune consigne de vis, aucune validation ne vient d'ici. Le bord suivi est le cote interieur de la
bande claire, juste avant le biseau : sombre vers clair en s'eloignant du centre. Vu de l'OCAL il est ovale meme bien
regle ; un cercle force sautait d'un cote a l'autre du biseau (deux testeurs, 8 a 10 px). Etude : banc27/forme.py.
Ce qui n'est pas lu n'est pas dessine. Aucune taille de telescope. Longueurs en px de l'image fournie."""
import threading
import time

import numpy as np

import bord_connu as BC
import methodes as M

PORTEE = 18             # pas de 2 px : distance cherchee de part et d'autre du bord attendu
NET = 1.                # pente rapportee au bruit local : en dessous, le bord n'est pas lu
RESTE = 2.              # px : ecart moyen admis entre les points et l'ovale (22 lectures propres sur 36)
STABLE, TRIE = 1.5, .7  # px : deplacement admis du centre quand un secteur manque ; plus strict si des points ont ete ecartes :
#                         reflet de lampe 0,3 a 0,6, lecture a cheval sur le biseau 0,9 a 1,3
ENTIER, PARTIEL = .75, .4       # part du tour : pour mesurer l'ovale, puis pour seulement le suivre
PERIME = .7             # s : un trace plus vieux que l'image n'est plus montre
ACCORD = 3.             # px : deux lectures de suite doivent dire la meme chose, sinon l'ovale sautait (utilisateur, 28/12)
PAUSE = .12             # s entre deux calculs
SERIE = 5               # lectures entieres avant de figer le rayon du cercle vert


def _attendu(c, t=M.T):
    """Distance au centre de l'image, dans chaque direction, du cercle c = (dx, dy, r)."""
    u = c[0] * np.cos(t) + c[1] * np.sin(t)
    return u + np.sqrt(np.maximum(c[2] ** 2 - c[0] ** 2 - c[1] ** 2 + u ** 2, 1.))


def chemin(pente, c):
    """Bord continu et ferme le plus net pres du cercle c : (distance, lu) dans les 240 directions."""
    n, l = len(M.T), np.arange(len(M.T))
    col = np.round(_attendu(c) / M.P).astype(int)[:, None] + np.arange(-PORTEE, PORTEE + 1)
    col = np.clip(col, 1, pente.shape[1] - 2)
    v, k = np.minimum(pente[l[:, None], col], 4.), col.shape[1]
    cout, venu = v[0].copy(), np.zeros((3 * n, k), int)
    bord = np.full(1, -1e9)
    for i in range(1, 3 * n):                   # trois tours : celui du milieu ne depend plus du depart
        choix = np.stack((cout, np.r_[bord, cout[:-1]] - .6, np.r_[cout[1:], bord] - .6))
        q = choix.argmax(0)
        venu[i] = np.array((0, -1, 1))[q]
        cout = choix[q, np.arange(k)] + v[i % n]
    j, suite = int(cout.argmax()), np.empty(3 * n, int)
    for i in range(3 * n - 1, -1, -1):
        suite[i] = j
        j += venu[i, j]
    j = col[l, suite[n:2 * n]]
    pres = np.clip(j[:, None] + np.arange(-2, 3), 1, pente.shape[1] - 2)       # pente plafonnee : le chemin peut longer le sommet
    j = pres[l, pente[l[:, None], pres].argmax(1)]
    a, m, b = (pente[l, j + d] for d in (-1, 0, 1))
    creux = 2 * m - a - b
    fin = np.clip(.5 * (b - a) / np.where(abs(creux) < 1e-6, 1e-6, creux), -.5, .5)
    return (j + fin) * M.P, m > NET


def ovale(rho, lu, forme=None):
    """((dx, dy, r), forme, ecarts) : ovale passe par les points lus. forme donnee : seule sa place est cherchee."""
    x, y, w = rho * np.cos(M.T), rho * np.sin(M.T), lu.astype(float)
    q, p, e = np.array([0., 0., np.median(rho[lu])]), None, None
    for _ in range(6):
        a = np.arctan2(y - q[1], x - q[0])
        e = np.hypot(x - q[0], y - q[1]) - q[2]
        A, H = np.column_stack((np.cos(a), np.sin(a), np.ones(len(a)))), np.column_stack((np.cos(2 * a), np.sin(2 * a)))
        if forme is None:
            A = np.hstack((A, H))
        else:
            e = e - H @ forme
        poids = w
        for _ in range(4):                      # points loin de l'ovale de moins en moins comptes
            p = np.linalg.lstsq(A * poids[:, None], e * poids, rcond=None)[0]
            poids = w / (1 + ((e - A @ p) / 3) ** 2)
        q = q + p[:3]
        e = e - A @ p
    return q, (p[3:] if forme is None else forme), e


def tracer(q, forme, t=M.T):
    """Points de l'ovale, par rapport au centre de l'image."""
    r = q[2] + forme[0] * np.cos(2 * t) + forme[1] * np.sin(2 * t)
    return np.c_[q[0] + r * np.cos(t), q[1] + r * np.sin(t)]


def morceaux(points, garde):
    """Suites de points lus ; un trou reste un trou."""
    if garde.all():
        return [np.vstack((points, points[:1]))]
    i = int(np.argmin(garde))
    points, garde = np.roll(points, -i, 0), np.roll(garde, -i)
    d = np.flatnonzero(np.diff(np.r_[0, garde.astype(int), 0]))
    return [points[a:b] for a, b in zip(d[::2], d[1::2]) if b - a >= 4]


def lire(im, centre, rayon, avant=None, forme=None):
    """dict(q, forme, entier, morceaux) ou None. avant : dernier cercle lu ; forme : dernier ovale lu en entier."""
    demi = int(np.ceil((rayon * 1.12 + BC.LOIN + 2 * M.P * PORTEE) / .98))
    x0, y0 = int(centre[0]) - demi, int(centre[1]) - demi
    if min(x0, y0) < 0 or x0 + 2 * demi > im.shape[1] or y0 + 2 * demi > im.shape[0]:
        return None
    coupe = im[y0:y0 + 2 * demi, x0:x0 + 2 * demi]
    pente = np.maximum(M.pentes(M.deplier(M.fusion([coupe]), (centre[0] - x0 - .5, centre[1] - y0 - .5))), 0).astype('f')
    departs = [avant] if avant is not None else []
    for loin in (BC.PRES, BC.LOIN):
        if not departs:
            departs.append(BC._vote(pente, rayon, loin, BC.RAYON))
        r = _juger(*chemin(pente, departs.pop()), forme)
        if r:
            return r
    return None


def _trier(rho, lu, forme, mini):
    """Ovale, sans les points d'un reflet ou d'une main : ils s'ecartent du reste du bord. None si le bord manque."""
    for _ in range(4):
        if lu.mean() < mini:
            return None
        q, f, e = ovale(rho, lu, forme)
        garde = lu & (abs(e) < 2 * RESTE)
        if (garde == lu).all():
            break
        lu = garde
    return (q, f, e, lu) if lu.mean() >= mini and np.sqrt(np.mean(e[lu] ** 2)) <= RESTE else None


def _juger(rho, lu, forme):
    r = _trier(rho, lu, None, ENTIER)
    if r:
        q, f, e, bon = r
        pas = len(lu) // 8
        sans = (ovale(rho, bon & (np.arange(len(lu)) // pas != k))[0] for k in range(8))
        limite = STABLE if (lu & ~bon).mean() < .05 else TRIE
        if all(np.hypot(*(s[:2] - q[:2])) <= limite for s in sans):
            return _rendre(q, f, e, rho, bon, True)
    r = _trier(rho, lu, forme, PARTIEL) if forme is not None else None
    if r is None or (r[3].reshape(4, -1).mean(1) > .3).sum() < 3:
        return None
    return _rendre(*r[:3], rho, r[3], False)


def _rendre(q, forme, e, rho, lu, entier):
    a = np.arctan2(rho * np.sin(M.T) - q[1], rho * np.cos(M.T) - q[0])
    return dict(q=q, forme=forme, entier=entier, morceaux=morceaux(tracer(q, forme, a), lu & (abs(e) < 2 * RESTE)))


class Suivi:
    """Calcule a cote, sans retenir ni la fenetre ni le guidage. La fenetre donne ses images et prend le dernier trace."""

    def __init__(self):
        self.verrou, self.occupe = threading.Lock(), False
        self.oublier()

    def oublier(self):
        self.cle = self.resultat = self.avant = self.forme = self.vert = self.lu = None
        self.rayons, self.numero, self.libre = [], None, 0.

    def demander(self, im, numero, pris, centre, rayon):
        """pris : heure de l'image. Rend (morceaux, rayon du cercle vert) du dernier trace encore valable, sinon ((), None)."""
        with self.verrou:
            cle = tuple(centre), float(rayon)
            if cle != self.cle:                 # autre reference : rien de l'ancien trace ne vaut
                self.oublier()
                self.cle = cle
            if numero != self.numero and not self.occupe and time.monotonic() >= self.libre:
                self.numero, self.occupe = numero, True
                threading.Thread(target=self._calculer, args=(im, pris, cle, self.avant, self.forme), daemon=True).start()
            r = self.resultat
            return (r[1] if r and time.monotonic() - r[0] < PERIME else ()), self.vert      # l'heure, pas l'image : elle peut etre figee

    def _calculer(self, im, pris, cle, avant, forme):
        r = None
        try:
            r = lire(im, *cle, avant, forme)
        except (ArithmeticError, ValueError, IndexError, np.linalg.LinAlgError):
            pass                                # image illisible : aucun trace, jamais un ancien
        with self.verrou:
            self.occupe, self.libre = False, time.monotonic() + PAUSE
            if cle != self.cle:
                return
            avant, self.lu = self.lu, r['q'] if r else None
            self.avant = self.lu
            # lecture manquee ou en desaccord : le dernier trace sur reste, PERIME au plus, sans clignoter
            if r is None or avant is None or np.abs(r['q'] - avant).max() > ACCORD:
                return
            self.resultat = pris, r['morceaux']
            if r['entier']:
                self.forme = r['forme']
                if self.vert is None:           # rayon moyen de l'ovale, puis il ne bouge plus
                    self.rayons.append(float(r['q'][2]))
                    if len(self.rayons) >= SERIE:
                        self.vert = float(np.median(self.rayons))
