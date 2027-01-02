"""Etape 4 : lire les branches de l'araignee pour y poser le reticule (demande de utilisateur, 29/12).

Manuel p. 21-22 : le reticule doit suivre l'araignee. Le reticule tourne seul autour du centre valide, qui ne bouge
jamais ; seule la vue change. Aucune taille de telescope ici : tout est rapporte au disque sombre et au primaire.
"""
from collections import namedtuple

import cv2
import numpy as np

Branche = namedtuple('Branche', 'angle ecart pente points')     # degres (0 a droite, 90 en haut), px au centre, degres, nombre
Araignee = namedtuple('Araignee', 'branches nombre rotation centre pires')


def _polaire(im, centre, rayons, n):
    a = np.arange(n) * 2 * np.pi / n
    x = (centre[0] + np.outer(rayons, np.cos(a))).astype('f')
    y = (centre[1] - np.outer(rayons, np.sin(a))).astype('f')
    return cv2.remap(im, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def branches(im, centre, r_int, r_ext):
    """Traits sombres et fins qui vont du disque au bord du primaire, en passant pres du centre."""
    r0, r1 = 1.12 * r_int, .94 * r_ext
    if r1 - r0 < 40:
        return []
    q = int(r_ext) + 4
    x0, y0 = max(0, round(centre[0]) - q), max(0, round(centre[1]) - q)
    g = cv2.GaussianBlur(im[y0:y0 + 2*q, x0:x0 + 2*q].astype('f').max(axis=2), (0, 0), 1.2)
    c = centre[0] - x0, centre[1] - y0
    l = max(9, round(.05 * r_ext)) | 1                          # plus large qu'une branche, plus fin qu'une ombre
    trait = cv2.morphologyEx(g, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (l, l))) - g
    fond = cv2.blur(g, (4*l + 1, 4*l + 1))
    trait = trait / np.maximum(fond, 12)                        # contraste relatif : le fond n'est pas uniforme
    rayons, n = np.arange(r0, r1, 1.), 1440
    p = _polaire(trait, c, rayons, n)
    bruit = np.median(p, axis=1, keepdims=True)
    larg = 2 * round(1.2 * n / 360) + 1                         # une branche peut passer un peu a cote du centre
    v = cv2.dilate(np.hstack((p[:, -larg:], p, p[:, :larg])), np.ones((1, larg), 'uint8'))[:, larg:-larg]
    present = (v > np.maximum(3 * bruit, .035)).mean(axis=0)
    trouvees = []
    libre = present.copy()
    for _ in range(8):
        k = int(libre.argmax())
        if libre[k] < .55:
            break
        plat = [(k + i) % n for i in range(-larg, larg + 1) if libre[(k + i) % n] >= libre[k] - .03]
        k = plat[len(plat) // 2]
        b = _suivre(trait, c, rayons, np.deg2rad(k * 360 / n), max(7., .028 * r_ext))
        for i in range(-12 * n // 360, 12 * n // 360 + 1):
            libre[(k + i) % n] = 0
        if b:
            trouvees.append(b)
    return sorted(trouvees)


def _suivre(trait, c, rayons, a, demi):
    """Droite passant au mieux par le trait : position en travers, tous les pixels du rayon."""
    u, v = np.array([np.cos(a), -np.sin(a)]), np.array([-np.sin(a), -np.cos(a)])        # le long, en travers (sens direct)
    t = np.arange(-demi, demi + .5, .5)
    x = c[0] + np.outer(rayons, np.full(len(t), u[0])) + t * v[0]
    y = c[1] + np.outer(rayons, np.full(len(t), u[1])) + t * v[1]
    z = cv2.remap(trait.astype('f'), x.astype('f'), y.astype('f'), cv2.INTER_LINEAR)
    z = cv2.blur(z, (1, 9))
    fort = z.max(axis=1)
    m = np.clip(z - .5 * fort[:, None], 0, None)
    pos = (m * t).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-6)
    ok = fort > max(.03, .4 * np.median(fort))
    for seuil in (4., 2., 1.2):
        if ok.sum() < .4 * len(rayons):
            return None
        d = np.polyfit(rayons[ok], pos[ok], 1)
        reste = np.abs(pos - np.polyval(d, rayons))
        ok = (reste < seuil) & (fort > max(.03, .4 * np.median(fort)))
    if ok.sum() < .4 * len(rayons):
        return None
    pente, ecart = np.polyfit(rayons[ok], pos[ok], 1)
    return Branche(float(np.rad2deg(a + np.arctan(pente)) % 360), float(ecart), float(np.rad2deg(np.arctan(pente))), int(ok.sum()))


def mesurer(im, centre, r_int, r_ext):
    """Araignee lue sur l'image, ou None si elle n'est pas reconnue : 3 ou 4 branches regulieres."""
    bs = branches(im, centre, r_int, r_ext)
    if len(bs) not in (3, 4):
        return None
    n = len(bs)
    pas = 360 / n
    a = np.array([b.angle for b in bs])
    base = 90.                                                  # branche du haut (manuel p. 15)
    phase = np.exp(1j * np.deg2rad((a - base) * n)).mean()
    if abs(phase) < .9:
        return None
    rotation = float(np.rad2deg(np.angle(phase)) / n)           # reticule tourne d'autant, au plus une demi-branche
    # point commun aux droites : ecart du croisement des branches au centre (droite, haut)
    r = np.deg2rad(a)
    M = np.c_[-np.sin(r), np.cos(r)]
    croise = np.linalg.lstsq(M, np.array([b.ecart for b in bs]), rcond=None)[0]
    # distance de chaque branche a son bras du reticule, au plus loin entre le disque et le bord
    pires = []
    for b in bs:
        k = round((b.angle - base - rotation) / pas)
        d = np.deg2rad(b.angle - (base + rotation + k * pas))
        pires.append(max((b.ecart + rr * np.sin(d) for rr in (r_int, r_ext)), key=abs))
    return Araignee(bs, n, rotation, tuple(map(float, croise)), tuple(map(float, pires)))


def juger(images, centre, r_prim, disque):
    """(araignee, ecart) sur plusieurs images : celle du milieu. Il en faut deux lisibles, d'accord a 2 px. Sinon None.
    ecart : distance du croisement des branches au centre, au plus grand de droite et haut, comme pour les bords."""
    lues = []
    for im in images:
        d = disque(im, centre)
        a = mesurer(im, centre, d[2], r_prim) if d else None
        if a:
            lues.append((max(map(abs, a.centre)), a))
    if len(lues) < 2:
        return None
    lues.sort(key=lambda v: v[0])
    if np.ptp([a.centre for _, a in lues], axis=0).max() > 2:       # sur chaque axe, avec son sens (Codex, 02/01)
        return None
    ecart, a = lues[len(lues) // 2]
    return a, ecart
