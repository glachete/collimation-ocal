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
FRANC = .8              # part du tour au-dela de laquelle on ne cherche pas plus loin
FORCE = 1.              # pente rapportee au bruit local
TOL = 5.                # px : fenetre finale autour du bord
SERRE, TROU = .35, 150  # primaire : part du tour suivie a 2 px, degres de suite admis sans bord
OVALE = .035            # part du rayon : deformation admise du secondaire, mesuree sur chaque image


def _departs(h, r, portee, marge, n):
    """Les n cercles (dx, dy, rayon) les plus francs, a plus de 9 px l'un de l'autre, rayon connu a marge pres.
    h : pentes positives, angles x rayons (P px)."""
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
    z, v, vus = v.argmax(axis=1), v.max(axis=1), []
    for o in np.argsort(-v, kind='stable'):
        if all(np.hypot(a[o] - p[0], b[o] - p[1]) > 9 for p in vus):
            vus.append((float(a[o]), float(b[o]), float(zone[z[o]] * M.P)))
        if len(vus) == n:
            break
    return vus


def _vote(h, r, portee, marge):
    return _departs(h, r, portee, marge, 1)[0]


def _sommets(h, r0, r1):
    """Toutes les pentes possibles entre r0 et r1 : numero d'angle et rayon affine."""
    c = h[:, 1:-1]
    i, j = np.nonzero((c >= h[:, :-2]) & (c > h[:, 2:]) & (c > FORCE))
    g, m, d = h[i, j], h[i, j + 1], h[i, j + 2]
    pos = (j + 1 + np.clip(.5 * (d - g) / np.maximum(2 * m - g - d, 1e-6), -.5, .5)) * M.P
    k = (pos > r0) & (pos < r1)
    return i[k], pos[k]


def _suivre(pts, brut, q, rayon, marge):
    """Cercle que suivent exactement le plus d'angles. Quand le bord du secondaire coupe le reflet du primaire, _ajuster
    fait une moyenne des deux bords et saute de 6 a 9 px sur une image immobile (254/1200, 02/01/2027) ; ici un point a
    plus de 2 px du cercle ne compte plus du tout. ((dx, dy, r), appui, nettete, note) ou None."""
    i, pos = pts
    co, si, q = np.cos(M.T[i]), np.sin(M.T[i]), np.array(q, float)
    for tol in (6., 5., 4., 3., 2.5, 2., 2., 2.):
        u = q[0] * co + q[1] * si
        rac = np.sqrt(np.maximum(q[2] ** 2 - q[0] ** 2 - q[1] ** 2 + u ** 2, 1.))
        e = pos - u - rac
        ok = abs(e) < tol
        if len(np.unique(i[ok])) < SERRE * len(M.T):
            return None
        A = np.c_[co + (co * u - q[0]) / rac, si + (si * u - q[1]) / rac, q[2] / rac][ok]
        w = 1 - (e[ok] / tol) ** 2
        q = q + np.linalg.lstsq(A * w[:, None], e[ok] * w, rcond=None)[0]
        if abs(q[2] / rayon - 1) > 2 * marge:
            return None
    u = q[0] * co + q[1] * si
    e = abs(pos - u - np.sqrt(np.maximum(q[2] ** 2 - q[0] ** 2 - q[1] ** 2 + u ** 2, 1.)))
    vus, pres = np.unique(i[e < 2]), np.unique(i[e < TOL])
    if len(vus) < SERRE * len(M.T) or len(pres) < APPUI * len(M.T):
        return None
    # Un arc trop court ne fixe pas le centre : jamais plus de TROU degres de suite sans bord.
    if np.diff(np.r_[vus, vus[0] + len(M.T)]).max() * 360 / len(M.T) > TROU:
        return None
    bon = e < 2
    return (tuple(map(float, q)), len(pres) / len(M.T), float(np.median(brut[i[bon], np.round(pos[bon] / M.P).astype(int)])),
            len(vus) * (1 - .15 * abs(q[2] / rayon - 1) / marge))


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


def lire(im, centre, rayon, ovale=False, signe=0, portee=LOIN, marge=RAYON, tours=2):
    """(x, y, r), appui, nettete, signe, ovale en sin(2t). ValueError si le bord n'est pas vu pres du cercle connu.
    signe : -1 clair dedans, 1 clair dehors, 0 le mieux suivi des deux. portee : px, deplacement du centre admis."""
    polaire = M.deplier(M.fusion([im]), (centre[0] - .5, centre[1] - .5))      # milieu des pixels de la demi-image
    if rayon * (1 + marge) / M.P + 2 >= polaire.shape[1]:
        raise ValueError('Bord hors champ')
    brut, pente = np.gradient(polaire, axis=1), M.pentes(polaire)
    if not ovale:                       # reflet du primaire : le bord du secondaire peut le couper
        vus = []
        for s in (signe,) if signe else (-1, 1):
            h = np.maximum(s * pente, 0).astype('f')
            pts = _sommets(h, rayon * (1 - marge) - portee - 10, rayon * (1 + marge) + portee + 10)

            def essayer(centres):
                # Deux bords presque aussi bien suivis : celui du rayon connu, sinon l'un puis l'autre d'une image a la suivante.
                lus = [_suivre(pts, s * brut, (a, b, rayon * (1 + f * marge)), rayon, marge)
                       for a, b in centres for f in (0, -.5, .5, -1, 1)]
                return max((v for v in lus if v and abs(v[0][2] / rayon - 1) <= marge and np.hypot(*v[0][:2]) <= portee + 8),
                           key=lambda v: v[3], default=None)
            v = essayer([d[:2] for d in _departs(h, rayon, portee, marge, 8)] + [(0., 0.)])
            if v:                       # encore autour du meilleur : le resultat ne depend plus du depart
                a, b = v[0][:2]
                v = max((v, essayer([(a, b), (a - 5, b), (a + 5, b), (a, b - 5), (a, b + 5)]) or v), key=lambda w: w[3])
                vus.append((v[3], v, s))
        if not vus:
            raise ValueError('Bord non vu pres du cercle connu')
        _, (c, appui, nettete, _), s = max(vus, key=lambda a: a[0])
        xy = centre[0] + c[0], centre[1] + c[1]
        if tours and np.hypot(*c[:2]) > 3:          # relu depuis sa place : le choix ne depend plus du point de depart
            try:
                return lire(im, xy, rayon, False, s, PRES, marge, tours - 1)
            except ValueError:
                pass
        return (*xy, c[2]), appui, nettete, s, 0.
    vus = []
    for loin in dict.fromkeys((min(PRES, portee), portee)):
        for s in (signe,) if signe else (-1, 1):
            h = np.maximum(s * pente, 0).astype('f')
            # Plusieurs departs : le plus franc n'est pas toujours le mieux suivi (254/1200, 02/01/2027 : 7 px d'ecart).
            for depart in _departs(h, rayon, loin, marge, 6) + [(0., 0., rayon)]:
                v = _ajuster(h, s * brut, depart, ovale)
                if v and abs(v[0][2] / rayon - 1) <= marge and np.hypot(*v[0][:2]) <= loin + 8:
                    vus.append((v[1], v, s))
        if vus and max(a[0] for a in vus) >= FRANC:      # a moitie suivi tout pres : voir aussi plus loin avant de conclure
            break
    if not vus:
        raise ValueError('Bord non vu pres du cercle connu')
    # Deux bords voisins presque aussi bien suivis : celui du rayon connu.
    _, (c, appui, nettete, deforme), s = max(vus, key=lambda a: a[0] * (1 - .15 * abs(a[1][0][2] / rayon - 1) / marge))
    return (centre[0] + c[0], centre[1] + c[1], c[2]), appui, nettete, s, deforme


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
    loin = max(np.hypot(x - a, y - b) for a, b in (centre, axe or centre))
    if loin <= PRES:
        raise ValueError('Bord non vu pres du cercle connu')
    try:
        return lire(im, (x, y), rayon, False, -1, PRES, marge)     # coupe par le secondaire : le bord exact
    except ValueError:
        pass
    polaire = M.deplier(M.fusion([im]), (x - .5, y - .5))
    j = int(round(r / M.P))
    if j + 6 >= polaire.shape[1]:
        raise ValueError('Bord hors champ')
    chute = -np.gradient(polaire, axis=1)[:, j - 5:j + 6].min(1)
    return (x, y, r), c[3], float(np.median(np.sort(chute)[-int(max(1, c[3] * len(chute))):])), -1, 0.
