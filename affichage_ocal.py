"""Mesure sur l'image affichee par OcalQt, pendant que utilisateur regle a l'oeil (16/12).

Le centre et l'echelle viennent du cercle vert dessine par OcalQt : le zoom peut changer. Rend en px capteur,
x > 0 a droite, y > 0 en haut :
    disque : reflet du primaire (limite clair / noir) ; noir : bord du secondaire (limite noir / fond).
"""
import cv2
import numpy as np

import bord_connu as BC
import bord_partiel as BP
import tailles

TAILLE = .08        # part du rayon : un cercle qui n'a pas la taille mesuree au capteur est un autre bord. La mise au point sur
#                     le secondaire le grossit deja de 3 a 6 % (series de dix telescopes)
LOIN = .06          # part du rayon : au-dela, le reflet peut etre coupe par le bord du secondaire


def cercle(P, tol=3.):
    x, y = np.array(P, float).T
    A, k = np.c_[x, y, np.ones(len(x))], np.ones(len(x), bool)
    for _ in range(15):
        q = np.linalg.lstsq(A[k], (x**2 + y**2)[k], rcond=None)[0]
        cx, cy = q[0] / 2, q[1] / 2
        r = np.sqrt(max(q[2] + cx**2 + cy**2, 0))
        e = abs(np.hypot(x - cx, y - cy) - r)
        k = e <= max(tol, 2.5 * np.median(e))
    return cx, cy, r, float(k.mean())


def ovale(guide):
    c = getattr(guide, '_contextes_ocal', {}).get('secondaire_tissu')
    return (getattr(c, 'ovale', None) or 0.) * tailles.facteur_seance(guide, 'secondaire')


def rayon_primaire(guide):
    """Rayon du reflet du primaire en px capteur : mesure de la seance, sinon taille apprise. None si inconnu."""
    c = getattr(guide, '_contextes_ocal', {}).get('primaire')
    r = getattr(c, 'rayon_montre', None) or (getattr(c, 'rayon_mesure', None) or 0.) * tailles.facteur_seance(guide, 'primaire')
    return r or (tailles.lire() or {}).get('primaire')


def mesure(im, r_vert, repere=None, guide=None):
    """{'disque': (x, y, rayon, part de bord lue), 'noir': idem}, cle absente si illisible.
    repere : (x, y, px ecran par px capteur) d'une image sans aucun trait (vue_linux), sinon lus sur le cercle vert."""
    h, l = im.shape[:2]
    # marges du cadre et de ses etiquettes, relevees sur une vue de 1870 x 1536
    x0, x1, y0, y1 = (round(v) for v in (.032 * l, .96 * l, .107 * h, .908 * h))
    if repere:
        x0, x1, y0, y1, net = 0, l, 0, h, im
        cx, cy, s = repere
    else:
        b, g, r = (im[..., i].astype(int) for i in range(3))
        zone = np.zeros((h, l), bool)
        zone[y0:y1, x0:x1] = True
        vert = (g > 150) & (g - r > 60) & (g - b > 30) & zone
        y, x = np.nonzero(vert)
        if len(x) < 200:
            return {}
        cx, cy, rv, _ = cercle(np.c_[x, y])
        s = rv / r_vert                                 # px ecran par px capteur
        if not .3 < s < 12:
            return {}
        traits = vert | ((r - b > 90) & (r - g > 40) & zone) | ((r > 180) & (g > 150) & (b < 120) & zone)
        net = cv2.inpaint(im, cv2.dilate(traits.astype('u1'), np.ones((5, 5), 'u1')), 3, cv2.INPAINT_TELEA)
    gris = cv2.GaussianBlur(net.astype('f').mean(2), (0, 0), 1.5)
    D, N, rayons = [], [], 0
    r0, r1 = 300 * tailles.facteur_seance(guide, 'primaire'), 470 * tailles.facteur_seance(guide, 'secondaire')
    for a in np.deg2rad(np.arange(0, 360, 3)):
        rs = np.arange(r0 * s, r1 * s, .5)
        X, Y = cx + rs * np.cos(a), cy + rs * np.sin(a)
        ok = (X > x0) & (X < x1) & (Y > y0) & (Y < y1)
        n = len(ok) if ok.all() else int(ok.argmin())
        if n < 60:
            continue
        rayons += 1
        p = cv2.remap(gris, X[None, :n].astype('f'), Y[None, :n].astype('f'), 1)[0]
        d = np.gradient(p)
        j = d.argmin()
        if d[j] >= -3:
            continue
        D.append((X[j], Y[j]))
        q = d[j + 8:]
        if np.sin(a) >= -.05 and len(q) > 10:       # le haut du secondaire se confond avec son support
            i = q.argmax() + j + 8
            if d[i] > 1.:
                N.append((X[i], Y[i]))
    out = {}
    for nom, P, total in (('disque', D, rayons), ('noir', N, rayons / 2)):
        if len(P) > 12:
            px, py, ray, part = cercle(P)
            part *= min(1., len(P) / max(total, 1))
            if nom == 'noir':
                # Lampe de cote refletee sur la tranche (17/12) : les points suivaient le reflet, 12 px faux et une
                # consigne de vis fausse. Cercle franc exige, sinon la partie lisible du bord, sinon aucun chiffre.
                e = abs(np.hypot(*(np.array(P, float) - (px, py)).T) - ray) / s
                if (e < 2.5).mean() < .8 or abs(ray / s - r_vert) > 8:
                    # À demi-échelle, le trait vert rebouché peut déplacer un
                    # arc partiel de plus de 6 px (capture du 16/12).
                    # Conserver le disque et laisser le capteur vérifier le bord.
                    if s < .85:
                        continue
                    try:
                        (dx, dy, rr), vus, _, _, force = BP.rigide(net, (cx, cy), s, 'secondaire', r_vert, ovale(guide))
                    except ValueError:
                        continue
                    if len(vus) < 26 or force < 3:      # image sombre : cercle a peine marque, 12 px faux (17/12)
                        continue
                    out[nom] = dx, -dy, rr, .6
                    continue
            if part > .5:                           # main ou ombre sur plus de la moitie du bord : pas de chiffre
                out[nom] = (px - cx) / s, (cy - py) / s, ray / s, part
    rouge = rayon_primaire(guide) if guide is not None else None
    if rouge:
        # Autre taille : le bord du secondaire (447 px) passait pour le primaire (374 px), 28/12. Loin du centre : le
        # reflet est coupe, un cercle passe par les deux bords ne vaut rien.
        if 'disque' in out and (abs(out['disque'][2] / rouge - 1) > TAILLE or np.hypot(*out['disque'][:2]) > LOIN * rouge):
            del out['disque']
        if 'disque' not in out:
            loin = BC.disque_loin(gris, cx, cy, s, rouge, TAILLE)
            if loin:
                out['disque'] = loin
        if 'disque' in out:                         # affine : la patte du miroir et une poutre tiraient le cercle de 2 px
            x, y, ray, part = out['disque']
            try:
                (x, y, ray), part, _, _, _ = BC.lire(net, (cx + x * s, cy - y * s), ray * s, False, -1, BC.PRES)
                out['disque'] = (x - cx) / s, (cy - y) / s, ray / s, part
            except ValueError:
                pass                                # coupe ou en partie cache : le cercle precedent reste
    if getattr(guide, '_contextes_ocal', {}).get('secondaire_tissu') is not None:
        try:                                        # bord connu, comme au capteur : le reflet du primaire le touche parfois
            (x, y, ray), appui, _, _, _ = BC.lire(net, (cx, cy), r_vert * s, True, 0, round(BC.PRES * max(s, 1.)))
            if abs(ray / s / r_vert - 1) < .02:
                out['noir'] = (x - cx) / s, (cy - y) / s, ray / s, appui
        except ValueError:
            pass
    return out
