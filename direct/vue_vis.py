"""Test des vis en direct (utilisateur, 17/12) : l'image de la camera, la lettre de la vis a tourner, l'axe du mouvement ;
a la fin, trois lettres et trois axes qui se croisent au centre. Reperes : px capteur, x a droite, y en HAUT."""
import cv2
import numpy as np
from PIL import Image, ImageDraw

import tailles
from langue import tr
from panneau_ocal import HAUT, CARTE, BLANC, police

TAILLE = 1000
COULEURS = ((60, 150, 255), (255, 80, 80), (60, 220, 130))       # A bleue, B rouge, C verte, comme dans le tutoriel (31/12) ; en RVB
TRIANGLE = (90, -30, -150)          # A en haut, B en bas a droite, C en bas a gauche (OCAL toujours monte pareil)


def champ(miroir):
    """Demi-cote montre (px capteur)."""
    return min(700, round(480 * tailles.facteur('secondaire'))) if miroir == 'secondaire' else tailles.champs()[1]


def angles(axes):
    """Secteurs successifs entre droites non orientées, sur un demi-tour."""
    if len(axes) != 3:
        return []
    azimuts = sorted((float(np.degrees(np.arctan2(y, x))) % 180, n)
                     for n, (x, y) in axes.items())
    return [(n + '–' + m, b-a) for (a,n), (b,m) in
            zip(azimuts, azimuts[1:] + [(azimuts[0][0]+180, azimuts[0][1])])]


def bilan(axes):
    return '    ·    '.join(('%s  %.1f°' % (n, v)).replace('.', ',') for n,v in angles(axes))


def cercle(P):
    """Cercle le plus partage par les points, puis moindres carres : (x, y, r, part) ; un reflet ne le deplace pas."""
    P = np.asarray(P, float)
    tirage, mieux = np.random.default_rng(0), None
    for _ in range(150):
        a, b, c = P[tirage.choice(len(P), 3, replace=False)]
        M = 2 * np.array([b - a, c - a])
        if abs(np.linalg.det(M)) < 2e4:
            continue
        o = np.linalg.solve(M, [b @ b - a @ a, c @ c - a @ a])
        m = abs(np.hypot(*(P - o).T) - np.hypot(*(a - o))) < 2
        if mieux is None or m.sum() > mieux.sum():
            mieux = m
    if mieux is None or mieux.sum() < 12:
        return None
    x, y = P[mieux].T
    q = np.linalg.lstsq(np.c_[x, y, np.ones(len(x))], x**2 + y**2, rcond=None)[0]
    return q[0] / 2, q[1] / 2, float(np.sqrt(q[2] + (q[0]**2 + q[1]**2) / 4)), float(mieux.mean())


def disque_clair(im, centre):
    """Bord du reflet du primaire : (x, y, rayon) dans l'image, ou None."""
    a = np.deg2rad(np.arange(0, 360, 3))[:, None]
    q = tailles.facteur('primaire')
    r = np.arange(260. * q, 520. * q)
    p = cv2.remap(cv2.GaussianBlur(im.max(axis=2), (0, 0), 1.5), (centre[0] + r * np.cos(a)).astype('f'),
                  (centre[1] + r * np.sin(a)).astype('f'), cv2.INTER_LINEAR).astype('f')
    d = np.gradient(p, axis=1)
    j = d.argmin(axis=1)
    ok = d[np.arange(len(j)), j] < -3
    if ok.sum() < 60:
        return None
    c = cercle(np.c_[centre[0] + r[j] * np.cos(a[:, 0]), centre[1] + r[j] * np.sin(a[:, 0])][ok])
    return c[:3] if c and c[3] * ok.mean() > .5 and 330 * q < c[2] < 410 * q else None


def fond(im, centre, miroir, d=None):
    """Partie utile de l'image, agrandie ; le contraste est pousse pour le reflet de l'OCAL, tres sombre."""
    q = champ(miroir)
    x0, y0 = round(centre[0]) - q, round(centre[1]) - q
    z = im[max(0, y0):y0 + 2*q, max(0, x0):x0 + 2*q]
    if miroir == 'primaire' and d:
        j, i = np.mgrid[0:z.shape[0], 0:z.shape[1]]
        dans = np.hypot(i + x0 - d[0], j + y0 - d[1]) < .85 * d[2]
        if dans.sum() > 50:
            bas, haut = np.percentile(z[dans], (1, 99), axis=0)
            z = np.clip((z.astype('f') - bas) * 235 / np.maximum(haut - bas, 4), 0, 255).astype('uint8')
    return cv2.resize(z, (TAILLE, TAILLE), interpolation=cv2.INTER_CUBIC)


def dessiner(im, centre, miroir, noms, axes, actif=None, avant=None, tache=None, d=None, pas=None, message='', roles=None):
    """Image BGR. axes : {vis: deplacement mesure ou direction} ; actif : vis a tourner ; avant : position de depart ;
    tache : (x, y, rayon) suivi en direct, dans l'image ; roles : {vis: +1 serrer / -1 desserrer}, vis tournees ensemble."""
    e = TAILLE / (2 * champ(miroir))
    pil = Image.fromarray(cv2.cvtColor(fond(im, centre, miroir, d), cv2.COLOR_BGR2RGB)).convert('RGBA')
    couche = Image.new('RGBA', pil.size)
    g = ImageDraw.Draw(couche)
    m = TAILLE / 2
    portee = m * .68

    def ecran(v):
        return m + v[0] * e, m - v[1] * e

    def ligne(a, b, couleur, w):
        g.line([a, b], fill=(0, 0, 0, 150), width=w + 6)
        g.line([a, b], fill=(*couleur, 255), width=w)

    def pastille(x, y, t, couleur, plein, r=30):
        g.ellipse([x - r, y - r, x + r, y + r], fill=(*(couleur if plein else CARTE), 245), outline=(*couleur, 255), width=3)
        g.text((x, y), t, font=police(round(r * .6)), fill=BLANC if plein else couleur, anchor='mm')

    def axe(u, couleur):
        a, b = (m - u[0] * portee, m + u[1] * portee), (m + u[0] * portee, m - u[1] * portee)
        ligne(a, b, couleur, 4)
        p, v = np.array(b), np.array([u[0], -u[1]])      # pointe : sens du mouvement, vis en horaire
        base = p - 26 * v
        perp = np.array([-v[1], v[0]]) * 13
        g.polygon([tuple(p), tuple(base + perp), tuple(base - perp)], fill=(*couleur, 255))
        return m + u[0] * (portee + 48), m - u[1] * (portee + 48)

    vert, rouge = (tailles.REFERENCE[c] * tailles.facteur(c) for c in ('secondaire', 'primaire'))
    for r in ((vert, rouge) if miroir == 'secondaire' else ()):
        g.ellipse([m - r * e, m - r * e, m + r * e, m + r * e], outline=((75, 227, 122) if r == vert else (255, 90, 90)) + (150,), width=2)
    retour = actif in axes and avant is not None        # la vis revient : seul le point de depart compte, pas le centre
    for k, nom in enumerate(noms):
        couleur = COULEURS[k]
        if retour:
            if nom == actif and not roles:
                pastille(70, 70, nom, couleur, True, 46)
        elif nom in axes:
            u = np.asarray(axes[nom], float)
            x, y = axe(u / np.linalg.norm(u), couleur)
            pastille(x, y, nom, couleur, True)
            if pas and nom in pas:
                g.text((x, y + (48 if y < m else -48)), '%.0f px' % pas[nom], font=police(10, True), fill=couleur, anchor='mm',
                       stroke_width=3, stroke_fill=HAUT)
        elif nom == actif:
            t = np.deg2rad(TRIANGLE[k])
            if avant is not None and tache is not None:
                dep = np.array([tache[0] - centre[0], centre[1] - tache[1]]) - avant
                if np.hypot(*dep) >= 3:                     # l'axe apparait des que l'image bouge
                    axe(dep / np.hypot(*dep), couleur)
                    g.text((m, TAILLE - 96), tr('Vis %s : %.0f px' % (nom, np.hypot(*dep))), font=police(15, True), fill=couleur,
                           anchor='mm', stroke_width=4, stroke_fill=HAUT)
            if not roles:
                pastille(m + .42 * m * np.cos(t), m - .42 * m * np.sin(t), nom, couleur, True, 46)
    for i, (nom, r) in enumerate((roles or {}).items()):         # a lire de haut en bas : desserrer d'abord
        couleur = COULEURS[noms.index(nom)]
        pastille(62, 130 + 88 * i, nom, couleur, True, 36)
        g.text((112, 130 + 88 * i), tr('serre' if r > 0 else 'desserre'), font=police(16, True), fill=couleur, anchor='lm',
               stroke_width=4, stroke_fill=HAUT)
    if retour:
        x, y = ecran(avant)
        r = tache[2] * e if tache is not None else 60
        g.ellipse([x - r, y - r, x + r, y + r], outline=(0, 0, 0, 160), width=12)
        g.ellipse([x - r, y - r, x + r, y + r], outline=(75, 227, 122, 255), width=6)
        g.ellipse([x - 16, y - 16, x + 16, y + 16], outline=(75, 227, 122, 255), width=6)
        g.text((x, y + (46 if y < m else -46)), tr('DÉPART'), font=police(15, True), fill=(75, 227, 122), anchor='mm', stroke_width=4, stroke_fill=HAUT)
    elif avant is not None:
        x, y = ecran(avant)
        g.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(*BLANC, 255), width=3)
    if tache is not None:
        x, y = ecran((tache[0] - centre[0], centre[1] - tache[1]))
        if avant is not None:
            ligne(ecran(avant), (x, y), BLANC, 3)
        r = tache[2] * e
        g.ellipse([x - r, y - r, x + r, y + r], outline=(*BLANC, 220), width=2)
        g.ellipse([x - 8, y - 8, x + 8, y + 8], fill=(*BLANC, 255))
    if not retour:
        g.ellipse([m - 5, m - 5, m + 5, m + 5], fill=(255, 220, 60, 255))
    if len(axes) == 3:
        g.rounded_rectangle([85, 16, TAILLE-85, 74], 22, fill=(*HAUT, 236))
        g.text((m, 45), tr(bilan(axes)), font=police(14, True), fill=BLANC, anchor='mm')
    if message:
        g.rounded_rectangle([20, TAILLE - 66, TAILLE - 20, TAILLE - 16], 24, fill=(*HAUT, 225))
        g.text((TAILLE / 2, TAILLE - 41), tr(message), font=police(11), fill=BLANC, anchor='mm')
    return cv2.cvtColor(np.array(Image.alpha_composite(pil, couche).convert('RGB')), cv2.COLOR_RGB2BGR)
