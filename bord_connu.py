"""Lecture d'un bord de miroir deja connu : confirme par deux methodes, ou montre par l'utilisateur (26/12).

L'ancien detecteur relisait ce bord avec ses propres exigences et le refusait sur la plupart des telescopes : le
pointage etait redemande sans fin. Ici le cercle connu dit ou regarder ; les pentes sont celles de methodes.py.
Aucune taille de telescope. Longueurs en px du capteur."""
import cv2
import numpy as np

import methodes as M

RAYON = .025            # ecart admis autour du rayon connu
PRES, LOIN = 24, 64     # px : deplacement cherche, d'abord tout pres, puis apres un reglage a l'oeil
APPUI = .5              # part du tour ou le bord doit etre vu
FORCE = 1.              # pente rapportee au bruit local
TOL = 5.                # px : fenetre finale autour du bord
OVALE = .035            # part du rayon : deformation admise du secondaire, mesuree sur chaque image


def _vote(h, r, portee, marge):
    """(dx, dy, rayon) du cercle le plus franc, rayon connu a marge pres. h : pentes positives, angles x rayons (P px)."""
    pas = 4 if portee <= PRES else 8
    zone = np.arange(int(r * (1 - marge) / M.P), int(np.ceil(r * (1 + marge) / M.P)) + 1)
    h = cv2.dilate(h, np.ones((1, 5), 'u1'))[::3]
    t, k = M.T[::3], int(len(h) * .42)
    a, b = np.meshgrid(*[np.arange(-portee, portee + 1, pas)] * 2)
    garde = np.hypot(a, b) <= portee + 1
    a, b = a[garde], b[garde]
    dec = np.round((a[:, None] * np.cos(t) + b[:, None] * np.sin(t)) / M.P).astype(int)
    i = np.clip(zone[None, None] + dec[:, :, None], 0, h.shape[1] - 1)
    v = np.partition(h[np.arange(len(h))[None, :, None], i], k, axis=1)[:, k]
    o, z = np.unravel_index(v.argmax(), v.shape)
    return float(a[o]), float(b[o]), float(zone[z] * M.P)


def _ajuster(h, brut, c, ovale):
    """Cercle (et ovale du secondaire) passe par les sommets de pente autour de c. ((dx, dy, r), appui, nettete, ovale) ou None."""
    t, l = M.T, np.arange(len(h))
    base = [np.cos(t), np.sin(t), np.ones(len(t))] + ([np.sin(2 * t), np.cos(2 * t)] if ovale else [])
    A, q = np.column_stack(base), np.r_[c, np.zeros(len(base) - 3)].astype(float)
    ok = None
    for tol in (14., 14., 10., 7., TOL, TOL):
        u = q[0] * A[:, 0] + q[1] * A[:, 1]
        att = u + np.sqrt(np.maximum(q[2] ** 2 - q[0] ** 2 - q[1] ** 2 + u ** 2, 1.)) + A[:, 3:] @ q[3:]
        n = max(2, int(tol / M.P))
        col = np.round(att / M.P).astype(int)[:, None] + np.arange(-n, n + 1)
        if col.min() < 1 or col.max() >= h.shape[1] - 1:
            return None
        j = col[l, h[l[:, None], col].argmax(axis=1)]
        g, m, d = h[l, j - 1], h[l, j], h[l, j + 1]
        ok = (m > FORCE) & (m >= g) & (m >= d)
        e = (j + np.clip(.5 * (d - g) / np.maximum(2 * m - g - d, 1e-6), -.5, .5)) * M.P - att
        if ok.sum() < 60:
            return None
        p = np.zeros(A.shape[1])
        for _ in range(4):                      # ecarts forts de moins en moins comptes
            w = ok / (1 + ((e - A @ p) / 2.5) ** 2)
            p = np.linalg.lstsq(A * w[:, None], e * w, rcond=None)[0]
        q = q + p
        if np.linalg.norm(q[3:]) > OVALE * q[2]:
            return None
    bon = ok & (abs(e - A @ p) < TOL)
    # Appui partout : un arc d'un seul cote ne fixe pas le centre.
    quarts = [bon[np.arange(k * 30, k * 30 + 60) % len(h)].mean() for k in range(8)]
    if bon.mean() < APPUI or min(quarts) < .15:
        return None
    return tuple(map(float, q[:3])), float(bon.mean()), float(np.median(brut[l, j][bon])), float(q[3]) if ovale else 0.


def lire(im, centre, rayon, ovale=False, signe=0, portee=LOIN, marge=RAYON):
    """(x, y, r), appui, nettete, signe, ovale en sin(2t). ValueError si le bord n'est pas vu pres du cercle connu.
    signe : -1 clair dedans, 1 clair dehors, 0 le mieux suivi des deux. portee : px, deplacement du centre admis."""
    polaire = M.deplier(M.fusion([im]), (centre[0] - .5, centre[1] - .5))      # milieu des pixels de la demi-image
    if rayon * (1 + marge) / M.P + 2 >= polaire.shape[1]:
        raise ValueError('Bord hors champ')
    brut, pente = np.gradient(polaire, axis=1), M.pentes(polaire)
    for loin in dict.fromkeys((min(PRES, portee), portee)):
        vus = []
        for s in (signe,) if signe else (-1, 1):
            h = np.maximum(s * pente, 0).astype('f')
            v = _ajuster(h, s * brut, _vote(h, rayon, loin, marge), ovale)
            if v and abs(v[0][2] / rayon - 1) <= marge and np.hypot(*v[0][:2]) <= loin + 8:
                vus.append((v[1], v, s))
        if vus:
            _, (c, appui, nettete, deforme), s = max(vus, key=lambda a: a[0])
            return (centre[0] + c[0], centre[1] + c[1], c[2]), appui, nettete, s, deforme
    raise ValueError('Bord non vu pres du cercle connu')
