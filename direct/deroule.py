"""Cercle deroule : l'image est depliee autour d'un centre (rayon x angle), un bord devient une ligne presque droite.

Sert a reperer les bords vite et sans taille prevue ; les mesures fines restent celles des detecteurs habituels.
Essaye le 22/12 sur les balayages reels du 18/12, deformes pour imiter d'autres telescopes (ocal-archives/approches_20261222).
"""
import cv2
import numpy as np


def polaire(im, centre, rmax, angles, rayons):
    """Force des bords, angle en lignes et rayon en colonnes, ramenee a la lumiere moyenne de l'image."""
    p = cv2.warpPolar(im, (rayons, angles), centre, rmax, cv2.WARP_POLAR_LINEAR)
    p = cv2.GaussianBlur(p.max(axis=2).astype('f') if p.ndim == 3 else p.astype('f'), (0, 0), 1.2)
    return np.abs(np.gradient(p, axis=1)) / (p.mean() + 8)


def vote(g, decalages, r0, r1, pas_r, centile=40):
    """Pour chaque decalage du centre et chaque rayon : force depassee par 60 % des angles. Une partie cachee ne pese pas."""
    n = g.shape[0]
    t = np.arange(n) * 2 * np.pi / n
    rayons, lignes = np.arange(r0, r1), np.arange(n)[:, None]
    out = np.empty((len(decalages), len(rayons)), 'f')
    k0 = int(n * centile / 100)
    for i, (a, b) in enumerate(decalages):
        d = ((a * np.cos(t) + b * np.sin(t)) / pas_r)[:, None]
        k = np.clip(np.round(rayons[None] + d).astype(int), 0, g.shape[1] - 1)
        out[i] = np.partition(g[lignes, k], k0, axis=0)[k0]
    return out


def cercles(im, centre, rmin, rmax, portee=64, n=6):
    """[(force, r, x, y)] des cercles francs autour de ce centre, du plus marque au moins marque."""
    pas = 4.
    g = cv2.dilate(polaire(im, centre, rmax, 120, int(rmax / pas)), np.ones((1, 3)))
    offs = [(a, b) for a in range(-portee, portee + 1, 8) for b in range(-portee, portee + 1, 8) if np.hypot(a, b) <= portee + 1]
    r0, r1 = int(rmin / pas), int(rmax / pas) - 2
    if r1 - r0 < 4:
        return []
    v = vote(g, offs, r0, r1, pas)
    m, res = v.max(0), []
    fin = polaire(im, centre, rmax, 360, int(rmax))
    for _ in range(n):
        j = int(m.argmax())
        if m[j] <= 0:
            break
        a, b = offs[int(v[:, j].argmax())]
        r = (j + r0) * pas
        m[max(0, j - 3):j + 4] = 0
        for e, h in ((2, 7), (1, 2)):                      # affiner centre puis rayon
            o = [(a + x * e, b + y * e) for x in range(-3, 4) for y in range(-3, 4)]
            bas = int(max(rmin, r - h))
            w = vote(fin, o, bas, int(min(rmax - 2, r + h + 1)), 1.)
            if not w.size:
                break
            i, k = np.unravel_index(w.argmax(), w.shape)
            (a, b), r, force = o[i], bas + k, float(w[i, k])
        else:
            if not any(abs(r - q[1]) < 5 for q in res):
                res.append((force, float(r), centre[0] + a, centre[1] + b))
    return sorted(res, reverse=True)


def pistes(vus):
    """vus : {focus: cercles} -> pistes du meme bord suivi d'une mise au point a la voisine : [(focus, force, r, x, y)]."""
    out = []
    for f in sorted(vus):
        for force, r, x, y in vus[f]:
            q = [p for p in out if p[-1][0] < f and f - p[-1][0] <= 170 and -4 <= r - p[-1][2] <= .2 * (f - p[-1][0]) + 4
                 and np.hypot(x - p[-1][3], y - p[-1][4]) < 22]
            if q:
                min(q, key=lambda p: abs(p[-1][2] - r)).append((f, force, r, x, y))
            else:
                out.append([(f, force, r, x, y)])
    return out
