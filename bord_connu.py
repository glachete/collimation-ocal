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


def _cercle(P, tol):
    x, y = np.array(P, float).T
    A, k = np.c_[x, y, np.ones(len(x))], np.ones(len(x), bool)
    for _ in range(15):
        q = np.linalg.lstsq(A[k], (x**2 + y**2)[k], rcond=None)[0]
        cx, cy = q[0] / 2, q[1] / 2
        r = np.sqrt(max(q[2] + cx**2 + cy**2, 0))
        e = abs(np.hypot(x - cx, y - cy) - r)
        k = e <= max(tol, 2.5 * np.median(e))
    return cx, cy, r, float(k.mean())


def disque_loin(gris, cx, cy, s, rayon, marge_rayon):
    """(x, y, rayon, part lue) du reflet du primaire, ou qu'il soit dans la vue, meme coupe par le bord du secondaire.
    28/12 : parti a 138 px du centre, il etait cherche seulement autour du centre et le bord du secondaire prenait sa place.
    Chaque point du bord clair designe le centre a un rayon connu de la ; le vrai centre est celui que designent le plus de points."""
    k = min(1., 240. / (rayon * s))                  # le calcul ne depend pas de la taille de la vue
    g = cv2.GaussianBlur(cv2.resize(gris, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), (0, 0), 1.5)
    r, gx, gy = rayon * s * k, cv2.Sobel(g, cv2.CV_32F, 1, 0, scale=.125), cv2.Sobel(g, cv2.CV_32F, 0, 1, scale=.125)
    force = np.hypot(gx, gy)
    y, x = np.nonzero(force > max(1.5, .12 * float(np.percentile(force, 99.8))))
    if len(x) < 100:
        return None
    u, v = gx[y, x] / force[y, x], gy[y, x] / force[y, x]       # vers le clair
    votes = np.zeros((g.shape[0] // 4 + 1, g.shape[1] // 4 + 1), 'f')
    for f in (.97, 1., 1.03, 1.06):       # la mise au point sur le secondaire grossit le primaire
        a, b = np.round((x + u * r * f) / 4).astype(int), np.round((y + v * r * f) / 4).astype(int)
        bon = (a >= 0) & (b >= 0) & (a < votes.shape[1]) & (b < votes.shape[0])
        np.add.at(votes, (b[bon], a[bon]), 1.)
    votes = cv2.GaussianBlur(votes, (0, 0), 1.2)
    b, a = np.unravel_index(votes.argmax(), votes.shape)
    px, py = 4. * a, 4. * b
    t = np.deg2rad(np.arange(0, 360, 3))
    q = r
    for marge in (.1, .06, .05):
        rs = np.arange(q * (1 - marge), q * (1 + marge), .5)
        X, Y = px + rs * np.cos(t)[:, None], py + rs * np.sin(t)[:, None]
        d = np.gradient(cv2.remap(g, X.astype('f'), Y.astype('f'), 1, borderMode=cv2.BORDER_REPLICATE), axis=1)
        j = d.argmin(1)
        lu = (d[np.arange(len(t)), j] < -.7) & (j > 0) & (j < len(rs) - 1)
        P = np.c_[X[np.arange(len(t)), j], Y[np.arange(len(t)), j]]
        P, tl = P[(lu)], t[lu]
        if len(P) < 40:
            return None
        px, py, q, _ = _cercle(P, 2.)
    e = abs(np.hypot(P[:, 0] - px, P[:, 1] - py) - q) < 2.5
    # un tiers du tour au moins, et de deux cotes opposes : un arc seul ne fixe pas le centre
    quarts = {int(v // (np.pi / 3)) for v in tl[e]}
    if e.sum() < 44 or not any((c + 3) % 6 in quarts for c in quarts) or abs(q / r - 1) > marge_rayon:
        return None
    return (px / k - cx) / s, (cy - py / k) / s, q / k / s, float(e.sum()) / len(t)


def primaire_loin(im, centre, rayon, marge=RAYON, axe=None):
    """Comme lire, pour un reflet du primaire parti loin de sa place connue. Jamais tout pres : la, c'est une main qui
    cache le bord, et lire a raison de refuser. axe : centre du porte-oculaire ; loin de lui, le bord du secondaire coupe
    le reflet, qui reste lu a sa nouvelle place (29/12 : lu une image, perdu la suivante)."""
    c = disque_loin(im.astype('f').mean(2), *centre, 1., rayon, marge)
    if c is None:
        raise ValueError('Bord non vu pres du cercle connu')
    x, y, r = centre[0] + c[0], centre[1] - c[1], c[2]
    if max(np.hypot(x - a, y - b) for a, b in (centre, axe or centre)) <= PRES:
        raise ValueError('Bord non vu pres du cercle connu')
    polaire = M.deplier(M.fusion([im]), (x - .5, y - .5))
    j = int(round(r / M.P))
    if j + 6 >= polaire.shape[1]:
        raise ValueError('Bord hors champ')
    chute = -np.gradient(polaire, axis=1)[:, j - 5:j + 6].min(1)
    return (x, y, r), c[3], float(np.median(np.sort(chute)[-int(max(1, c[3] * len(chute))):])), -1, 0.
