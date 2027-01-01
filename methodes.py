"""Plusieurs façons indépendantes de trouver les trois bords (porte-oculaire, secondaire, primaire) sur un balayage de mise au point.

Aucune taille de télescope ici. Les garde-fous viennent de l'optique, pas d'un instrument :
- le porte-oculaire est le plus près, donc net au focus le plus haut ; puis le secondaire ; puis le reflet du primaire ;
- vu de l'OCAL, primaire < secondaire < porte-oculaire, à peu près l'un dans l'autre ;
- sens du contraste : le primaire est plus clair que ce qui l'entoure, le secondaire est cerclé de sombre ; le bout du
  porte-oculaire peut être vu clair dedans ou clair dehors, selon que la lumière frotte ou non sur son tube ;
- le filetage de la bague vissée sur l'OCAL n'est pas le porte-oculaire (envois réels du 25/12/2026) ;
- un vrai bord est revu par plusieurs méthodes et à plusieurs mises au point voisines.

Longueurs en pixels du capteur, relatives à l'image fournie. Travail interne à demi-taille (P = 2 px).
"""
import cv2
import numpy as np

P = 2
ANGLES = 240
T = np.arange(ANGLES) * 2 * np.pi / ANGLES
FILETAGE = 1100., 640.                   # px, focus : bague de l'OCAL lui-même, la même sur tous les télescopes reçus (OCAL 2 et 4)
EMPRUNT = 1.75                          # un voisin de même sens autant de fois plus franc prête sa netteté
SEPARATION = 1.47                       # vu de l'OCAL, le secondaire dépasse peu le primaire, le porte-oculaire beaucoup
VU = {'2': .9, '4': 1.05}                # taille vue du primaire / taille calculée avec F et D, par modèle (envois reçus ; OCAL 3 : jamais mesuré)
ECART_DIMENSIONS = .1                    # au-delà, les dimensions saisies sont à vérifier : prévenir, jamais bloquer
MINI = 130.                              # px : sous cette taille on ne voit que le reflet de l'OCAL


# ---------- Préparation ----------

def fusion(images):
    """Images d'une même mise au point, poses différentes -> logarithme de la lumière (base 2), demi-taille.
    Les zones brûlées viennent de la pose courte, les zones sombres de la pose longue."""
    petites = [cv2.resize(im, None, fx=1 / P, fy=1 / P, interpolation=cv2.INTER_AREA) for im in images]
    petites = sorted((a.max(axis=2).astype('f') if a.ndim == 3 else a.astype('f') for a in petites), key=lambda a: float(a.mean()))
    somme = poids = None
    k, avant = 1., None
    for a in petites:
        if avant is not None:
            ok = (avant > 12) & (avant < 215) & (a > 12) & (a < 215)
            if ok.sum() > 2000:
                k *= float(np.median(a[ok] / avant[ok]))
            else:
                k *= max(1., float((a.mean() + 1) / (avant.mean() + 1)))
        w = np.clip(np.minimum(a - 1, 246 - a) / 20, 1e-4, 1)
        somme = w * a / k if somme is None else somme + w * a / k
        poids = w if poids is None else poids + w
        avant = a
    haut = petites[0] >= 246                       # brûlé même sur la plus courte
    r = somme / poids
    r[haut] = max(float(r.max()), 250.)
    return np.log2(r + .6)


def deplier(log, centre, lissage=1.2):
    """Angle en lignes, rayon en colonnes (P px chacune)."""
    rmax = int(min(log.shape[:2]) / 2 * .985)
    p = cv2.warpPolar(log, (rmax, ANGLES), (centre[0] / P, centre[1] / P), rmax, cv2.WARP_POLAR_LINEAR | cv2.WARP_FILL_OUTLIERS)
    n = 8
    q = np.vstack([p[-n:], p, p[:n]])
    return cv2.GaussianBlur(q, (0, 0), sigmaX=lissage, sigmaY=1.)[n:-n]


def pentes(polaire):
    """Pente radiale, ramenée au bruit local : un bord sombre sur sombre compte autant qu'un bord très contrasté."""
    d = np.gradient(polaire, axis=1)
    bruit = cv2.blur(np.abs(d), (61, 9), borderType=cv2.BORDER_REPLICATE)
    return d / (bruit + .012)


def cercle_robuste(x, y, tours=6, tol=5.):
    """Cercle par moindres carrés, en écartant peu à peu les points trop loin. (x, y, r, points gardés) ou None."""
    if len(x) < 8:
        return None
    ok = np.ones(len(x), bool)
    for i in range(tours):
        if ok.sum() < 8:
            return None
        A = np.column_stack((2 * x[ok], 2 * y[ok], np.ones(ok.sum())))
        s, _, rang, _ = np.linalg.lstsq(A, x[ok] ** 2 + y[ok] ** 2, rcond=None)
        r2 = s[2] + s[0] ** 2 + s[1] ** 2
        if rang < 3 or r2 <= 0:
            return None
        e = np.abs(np.hypot(x - s[0], y - s[1]) - np.sqrt(r2))
        ok = e <= max(tol, 2.5 * float(np.median(e[ok])) if i < tours - 1 else tol)
    return float(s[0]), float(s[1]), float(np.sqrt(r2)), ok


def appui(x, y, c, tol=5.):
    """Part du tour (sur 72 secteurs) où un point tombe sur le cercle."""
    d = np.abs(np.hypot(x - c[0], y - c[1]) - c[2]) <= tol
    a = np.floor(np.arctan2(y[d] - c[1], x[d] - c[0]) / (np.pi / 36)).astype(int) % 72
    return len(np.unique(a)) / 72


def _cand(methode, focus, x, y, r, force, signe=0, **plus):
    return dict(methode=methode, focus=int(focus), x=round(float(x), 1), y=round(float(y), 1), r=round(float(r), 1),
                force=round(float(force), 3), signe=int(signe), **plus)


# ---------- Méthodes automatiques ----------

_offs = {}


def _vote(g, centre, methode, focus, signe, n=4, portee=48, cache=.42):
    """Cercles les plus francs autour de ce centre. Une part `cache` du tour peut manquer sans rien changer."""
    pas = 8
    offs = [(a, b) for a in range(-portee, portee + 1, pas) for b in range(-portee, portee + 1, pas) if a * a + b * b <= portee * portee + 1]
    h = cv2.dilate(np.maximum(g, 0).astype('f'), np.ones((1, 5), 'u1'))[::3]
    t, k0 = T[::3], int(len(h) * cache)
    R, L = np.arange(h.shape[1]), np.arange(len(h))[:, None]

    def essai(o, src, tt, kk, rr, ll):
        out = np.empty((len(o), len(rr)), 'f')
        for i, (a, b) in enumerate(o):
            dec = np.round((a * np.cos(tt) + b * np.sin(tt)) / P).astype(int)[:, None]
            k = np.clip(rr[None] + dec, 0, src.shape[1] - 1)
            out[i] = np.partition(src[ll, k], kk, axis=0)[kk]
        return out
    r0 = int(MINI / P)
    v = essai(offs, h, t, k0, R[r0:-8], L)
    m, res = v.max(0), []
    for _ in range(n):
        j = int(m.argmax())
        if m[j] <= .15:
            break
        a, b = offs[int(v[:, j].argmax())]
        fin = np.maximum(g, 0).astype('f')
        fins = [(a + u, b + w) for u in range(-6, 7, 2) for w in range(-6, 7, 2)]
        zone = np.arange(max(r0, j + r0 - 6), min(g.shape[1] - 1, j + r0 + 7))
        w = essai(fins, cv2.dilate(fin, np.ones((1, 3), 'u1')), T, int(ANGLES * cache), zone, np.arange(ANGLES)[:, None])
        i, k = np.unravel_index(w.argmax(), w.shape)
        res.append(_cand(methode, focus, centre[0] + fins[i][0], centre[1] + fins[i][1], zone[k] * P, w[i, k], signe))
        m[max(0, j - 9):j + 10] = 0
    return res


def vote_contraste(pile, f, c):
    """Vote sur le sens du contraste : clair dedans, puis clair dehors."""
    g = pile.pente(f, c)
    return _vote(-g, c, 'vote', f, -1) + _vote(g, c, 'vote', f, 1)


def vote_partiel(pile, f, c):
    """Même vote, mais les deux tiers du tour peuvent être cachés."""
    g = pile.pente(f, c)
    return _vote(-g, c, 'vote_partiel', f, -1, 3, cache=.62) + _vote(g, c, 'vote_partiel', f, 1, 3, cache=.62)


def texture(pile, f, c):
    """Le tube du porte-oculaire est strié ou mat, ce qu'il entoure est lisse : on cherche où la matière change."""
    p = deplier(pile.log(f), c, .6)
    d = p - cv2.blur(p, (11, 1))
    grain = np.log2(cv2.blur(d * d, (13, 9)) + 2e-5)
    g = np.gradient(cv2.GaussianBlur(grain, (0, 0), 2.), axis=1)
    g = g / (cv2.blur(np.abs(g), (61, 9)) + .02)
    return _vote(g, c, 'texture', f, 1, 2) + _vote(-g, c, 'texture', f, -1, 2)


def profondeur(pile, f, c):
    """Chaque bord n'est net qu'à sa distance : on ne garde que ce qui est plus net ici qu'aux autres mises au point."""
    ici = np.abs(np.gradient(pile.polaire(f, c), axis=1))
    autres = [np.abs(np.gradient(pile.polaire(k, c), axis=1)) for k in pile.focus if 60 <= abs(k - f) <= 170]
    if not autres:
        return []
    o = cv2.dilate(np.max(autres, axis=0).astype('f'), np.ones((1, 7), 'u1'))
    s = np.sign(np.gradient(pile.polaire(f, c), axis=1))
    m = np.where(ici > .95 * o, ici / (cv2.blur(ici, (61, 9)) + .012), 0)
    return _vote(-s * m, c, 'profondeur', f, -1, 3) + _vote(s * m, c, 'profondeur', f, 1, 3)


def chemin(pile, f, c, n=3):
    """Le contour fermé le plus franc, suivi d'un angle à l'autre : il peut être ovale ou décentré."""
    res = []
    g0 = pile.pente(f, c)
    for signe in (-1, 1):
        g = np.clip(signe * g0, 0, 6).astype('f')
        g[:, :int(MINI / P)] = 0
        for _ in range(n):
            s = np.vstack([g, g])                     # deux tours : le chemin se referme de lui-même
            cumul, choix = s[0].copy(), np.zeros(s.shape, 'i1')
            for i in range(1, len(s)):
                v = np.stack([np.r_[-9., cumul[:-1]], cumul + .05, np.r_[cumul[1:], -9.]])
                k = v.argmax(0)
                choix[i], cumul = k - 1, np.take_along_axis(v, k[None], 0)[0] + s[i]
            j = int(cumul.argmax())
            tr = np.empty(len(s), int)
            for i in range(len(s) - 1, -1, -1):
                tr[i] = j
                j = int(np.clip(j + int(choix[i, j]), 0, s.shape[1] - 1))
            tr = tr[ANGLES // 2:ANGLES // 2 + ANGLES]
            ang = (np.arange(ANGLES) + ANGLES // 2) % ANGLES
            fort = g[ang, tr] > .8
            x, y = c[0] + tr * P * np.cos(T[ang]), c[1] + tr * P * np.sin(T[ang])
            q = cercle_robuste(x[fort], y[fort], tol=6.) if fort.sum() > 60 else None
            if q and q[2] > MINI:
                bon = np.zeros(ANGLES, bool)
                bon[np.flatnonzero(fort)[q[3]]] = True
                plus = {}
                pts = np.column_stack((x[fort], y[fort])).astype('f')
                if len(pts) >= 40:
                    (ex, ey), axes, ang_e = cv2.fitEllipseAMS(pts)
                    if min(axes) > 0 and max(axes) / min(axes) < 1.5:
                        plus['ovale'] = [round(float(v), 1) for v in (ex, ey, axes[0] / 2, axes[1] / 2, ang_e)]
                res.append(_cand('chemin', f, *q[:3], bon.mean() * float(np.median(g[ang, tr][bon])) if bon.any() else 0, signe,
                                 appui=round(float(bon.mean()), 2), **plus))
            for i, j in zip(ang, tr):
                g[i, max(0, j - 8):j + 9] = 0
    return res


def arcs(pile, f, c, essais=2500, graine=1):
    """Tirage de trois points, on garde le cercle qui en rassemble le plus : un simple arc visible suffit."""
    g0, res, rng = pile.pente(f, c), [], np.random.default_rng(graine + f)
    for signe in (-1, 1):
        g = np.clip(signe * g0, 0, None).astype('f')
        pic = (g > 1.3) & (g == cv2.dilate(g, np.ones((1, 9), 'u1')))
        pic[:, :int(MINI / P)] = False
        i, j = np.nonzero(pic)
        if len(i) < 40:
            continue
        x, y, w = j * P * np.cos(T[i]), j * P * np.sin(T[i]), np.minimum(g[i, j], 5)
        libre = np.ones(len(i), bool)
        for _ in range(3):
            v = np.flatnonzero(libre)
            if len(v) < 40:
                break
            t = v[rng.integers(0, len(v), (essais, 3))]
            ax, ay, bx, by, cx, cy = x[t[:, 0]], y[t[:, 0]], x[t[:, 1]], y[t[:, 1]], x[t[:, 2]], y[t[:, 2]]
            d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
            d[np.abs(d) < 1e-3] = np.nan
            a2, b2, c2 = ax ** 2 + ay ** 2, bx ** 2 + by ** 2, cx ** 2 + cy ** 2
            u = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
            s = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
            r = np.hypot(ax - u, ay - s)
            bon = np.isfinite(r) & (r > MINI) & (r < min(pile.taille) / 2) & (np.hypot(u, s) < 130)
            u, s, r = u[bon], s[bon], r[bon]
            if not len(r):
                break
            pts = v if len(v) <= 1500 else rng.choice(v, 1500, replace=False)
            e = np.abs(np.hypot(x[pts][None] - u[:, None], y[pts][None] - s[:, None]) - r[:, None]) < 5
            k = int(((e * w[pts]).sum(1) / np.sqrt(r)).argmax())
            pres = np.abs(np.hypot(x - u[k], y - s[k]) - r[k]) < 8
            q = cercle_robuste(x[pres], y[pres])
            if q and q[2] > MINI:
                a = appui(x, y, q)
                res.append(_cand('arcs', f, c[0] + q[0], c[1] + q[1], q[2], a * float(np.median(w[pres])), signe, appui=round(a, 2)))
            libre &= ~pres
    return res


def regions(pile, f, c):
    """Niveaux de lumière successifs, comme des courbes de niveau : une limite qui ne bouge pas quand le niveau change est un bord."""
    g = cv2.GaussianBlur(cv2.resize(pile.log(f), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), (0, 0), 1.2)
    k, o = 2 * P, (c[0] / (2 * P), c[1] / (2 * P))
    trouves = []
    for niveau in np.linspace(*np.percentile(g, (3, 99)), 36):
        m = (g > niveau).astype('u1')
        for ct in cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
            if len(ct) < 80 or cv2.contourArea(ct) < np.pi * (MINI / k) ** 2 * .6 or cv2.pointPolygonTest(ct, o, False) < 0:
                continue
            a = ct[:, 0].astype('f')
            bord = (a.min(1) > 2) & (a[:, 0] < g.shape[1] - 3) & (a[:, 1] < g.shape[0] - 3)
            q = cercle_robuste(a[bord, 0] * k, a[bord, 1] * k, tol=8.)
            if q and MINI < q[2] < .49 * min(pile.taille):
                ap = appui(a[bord, 0] * k, a[bord, 1] * k, q, 8.)
                if ap > .45:
                    dedans = m[int(np.clip(q[1] / k, 0, g.shape[0] - 1)), int(np.clip(q[0] / k + q[2] / k - 4, 0, g.shape[1] - 1))]
                    trouves.append((q[2], q[0], q[1], ap, -1 if dedans else 1))
    res, reste = [], sorted(trouves)
    while reste:
        r = reste[0][0]
        groupe = [a for a in reste if a[0] - r < .02 * r]
        reste = reste[len(groupe):]
        if len(groupe) >= 3:
            m = np.median([a[:4] for a in groupe], axis=0)
            res.append(_cand('regions', f, m[1], m[2], m[0], m[3] * np.sqrt(len(groupe)), np.sign(sum(a[4] for a in groupe)), appui=round(float(m[3]), 2)))
    return sorted(res, key=lambda a: -a['force'])[:5]


def hough(pile, f, c):
    """Transformée de Hough récente (ALT) sur l'image au contraste égalisé."""
    g = pile.log(f)
    bas, haut = np.percentile(g, (1, 99.5))
    g = (np.clip((g - bas) / max(haut - bas, .1), 0, 1) * 255).astype('u1')
    g = cv2.GaussianBlur(cv2.createCLAHE(6., (6, 6)).apply(cv2.resize(g, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)), (0, 0), 1.2)
    k = 2 * P
    v = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT_ALT, 1.5, 4, param1=120, param2=.55, minRadius=int(MINI / k), maxRadius=int(min(g.shape) * .49))
    if v is None:
        return []
    v = [a for a in v.reshape(-1, v.shape[-1]) if np.hypot(a[0] * k - c[0], a[1] * k - c[1]) < 130]
    return [_cand('hough', f, a[0] * k, a[1] * k, a[2] * k, 1. - .1 * i) for i, a in enumerate(v[:5])]


METHODES = dict(vote=vote_contraste, vote_partiel=vote_partiel, profondeur=profondeur, texture=texture, chemin=chemin,
                arcs=arcs, regions=regions, hough=hough)


# ---------- Le balayage ----------

class Pile:
    """Images d'un balayage. ajouter() garde seulement la lumière fusionnée : les images d'origine sont sur le disque."""

    def __init__(self):
        self.logs, self.taille, self._p = {}, (3000, 3000), {}

    def ajouter(self, focus, images):
        self.taille = images[0].shape[:2]
        self.logs[int(focus)] = fusion(images)

    @property
    def focus(self):
        return sorted(self.logs)

    def log(self, f):
        return self.logs[f]

    def polaire(self, f, c):
        cle = f, round(c[0]), round(c[1])
        if cle not in self._p:
            self._p[cle] = deplier(self.logs[f], c)
        return self._p[cle]

    def pente(self, f, c):
        return pentes(self.polaire(f, c))

    def depart(self):
        """Centre de recherche : milieu du disque le plus clair près du milieu de l'image, sinon le milieu."""
        h, w = self.taille
        m = w / 2, h / 2
        v = []
        for f in self.focus:
            v += [a for a in regions(self, f, m) if a['signe'] <= 0 and np.hypot(a['x'] - m[0], a['y'] - m[1]) < 200]
        if not v:
            return m
        return float(np.median([a['x'] for a in v])), float(np.median([a['y'] for a in v]))


# ---------- Accord entre méthodes et garde-fous ----------

def nettete(pile, x, y, r, signe):
    """{focus: raideur du bord} le long de ce cercle, en suivant sa légère dérive de taille d'un focus à l'autre."""
    out = {}
    for f in pile.focus:
        d = np.gradient(pile.polaire(f, (x, y)), axis=1)
        d = np.abs(d) if not signe else np.maximum(signe * d, 0)
        j = int(r / P)
        z = d[:, max(0, j - 14):j + 15]
        out[f] = float(np.median(z.max(axis=1))) if z.size else 0.
    return out


def groupes(candidats):
    """Cercles vus par plusieurs méthodes ou à plusieurs mises au point, réunis."""
    ordre, res = sorted(candidats, key=lambda a: a['r']), []
    pris = [False] * len(ordre)
    for n in sorted(range(len(ordre)), key=lambda i: -ordre[i]['force']):
        if pris[n]:
            continue
        a = ordre[n]
        g = [i for i, b in enumerate(ordre) if not pris[i] and abs(b['r'] - a['r']) < .022 * a['r'] + 2 and a['signe'] * b['signe'] >= 0
             and np.hypot(a['x'] - b['x'], a['y'] - b['y']) < 26]
        for i in g:
            pris[i] = True
        v = [ordre[i] for i in g]
        meth, foc = sorted({b['methode'] for b in v}), sorted({b['focus'] for b in v})
        res.append(dict(x=float(np.median([b['x'] for b in v])), y=float(np.median([b['y'] for b in v])), r=float(np.median([b['r'] for b in v])),
                        signe=int(np.sign(sum(b['signe'] for b in v))), methodes=meth, focus=foc, n=len(v), vus=v))
    return res


def primaire_prevu(diametre, focale, modele='4'):
    """Rayon attendu du primaire (px) d'après F et D, à 10 % près : départage deux cercles voisins, n'en refuse aucun."""
    try:
        return float(diametre) / 2 / (float(focale) * 178. / 367. / 1650.) * VU.get(str(modele), 1.)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def filetage(g):
    return g['r'] > FILETAGE[0] and g['net'] > FILETAGE[1]


def avant_lui(G, p, po):
    """Un bord franc entre le primaire et ce « porte-oculaire » : tout ce qui est plus loin que le tube est vu à travers son
    bout, donc la première ouverture autour des miroirs est la bonne ; les cercles suivants sont dans le tube ou sur la bague.
    Presque de la même taille et moins franc, c'est le même bord vu flou."""
    return any(SEPARATION * p['r'] < b['r'] < .93 * po['r'] and not b['halo'] and len(b['methodes']) >= 5 and b['note'] >= 7
               and b['raideur'] > (.15 if b['r'] < .85 * po['r'] else 1.) * po['raideur'] for b in G)


def emprunte(g, G):
    """Netteté prêtée par un voisin : là où ce cercle paraît net, la même méthode voit juste à côté un bord bien plus franc.
    Vu le 26/12 sur un 254/1200 : reflet flou dans le secondaire (rayon 458) pris pour son bord (492)."""
    force = lambda b: max((v['force'] for v in b['vus'] if abs(v['focus'] - g['net']) <= 45), default=0.)
    ici = force(g) or max(v['force'] for v in g['vus'])      # jamais vu à cette mise au point : ce qu'il vaut au mieux ailleurs
    return any(b is not g and b['signe'] * g['signe'] > 0 and abs(b['r'] - g['r']) < 14 * P + .022 * g['r']
               and np.hypot(b['x'] - g['x'], b['y'] - g['y']) < 20 * P and force(b) > EMPRUNT * ici for b in G)


def choisir(pile, candidats, prevu=None, seule=False):
    """Les trois bords les plus crédibles ensemble. prevu : rayon du primaire donné par F et D, simple indice.
    Rend {'po', 'secondaire', 'primaire'} -> dict ou None, plus la liste des groupes notés."""
    G = [g for g in groupes(candidats) if len(g['methodes']) >= 2 or g['n'] >= 3]
    G = sorted(G, key=lambda g: -(len(g['methodes']) + .3 * len(g['focus'])))[:26]
    for g in G:
        n = nettete(pile, g['x'], g['y'], g['r'], g['signe'])
        m = max(n.values()) or 1.
        haut = [(f, v) for f, v in n.items() if v > .8 * m] or [(f, 1.) for f in g['focus']]
        g['net'] = round(float(np.average([f for f, _ in haut], weights=[v for _, v in haut])))
        proches = [b for b in g['vus'] if abs(b['focus'] - g['net']) <= 45]     # la taille change un peu hors du point net
        if len(proches) >= 2:
            g.update({k: float(np.median([b[k] for b in proches])) for k in 'xyr'})
        g['raideur'] = round(m, 3)
        g['note'] = len(g['methodes']) + .3 * min(len(g['focus']), 6) + min(2., 1.5 * np.log2(1 + 8 * m))
    for g in G:                                     # halo : le même bord plus petit et plus franc, vu flou d'ici
        g['halo'] = any(b['signe'] * g['signe'] > 0 and g['r'] / 1.45 < b['r'] < g['r'] * .985 and b['raideur'] > 1.25 * g['raideur']
                        and b['net'] < g['net'] - 40 for b in G)
    if seule:                                       # forces comparables entre elles : une seule méthode
        faux = [g for g in G if emprunte(g, G)]
        G = [g for g in G if not any(g is b for b in faux)]
    meilleur, total = {}, -1e9
    ecart = lambda a, b: float(np.hypot(a['x'] - b['x'], a['y'] - b['y']))
    vide = [None]
    for po in G + vide:
        for s in G + vide:
            for p in G + vide:
                t = [g for g in (po, s, p) if g]
                if not t:
                    continue
                if any(g['halo'] for g in t):
                    continue
                if po and (filetage(po) or max((g['r'] for g in (s, p) if g), default=0) > .9 * po['r']):
                    continue
                if p and p['signe'] > 0 or s and s['signe'] < 0:
                    continue
                if s and p and not p['r'] * 1.015 < s['r'] < 2.2 * p['r']:
                    continue
                note = sum(g['note'] for g in t)
                if p and s:                                       # un « secondaire » bien plus grand que le primaire est le porte-oculaire
                    note -= 40 * max(0., np.log(s['r'] / p['r'] / SEPARATION))
                    note -= 0 if po else 3
                if p and po:
                    note -= 40 * max(0., np.log(SEPARATION * p['r'] / po['r'])) + (15 if avant_lui(G, p, po) else 0)
                for a, b in ((p, s), (s, po), (p, po)):           # ordre des distances
                    if a and b:
                        note += np.clip((b['net'] - a['net']) / 60, -4, 1)
                        note -= max(0., ecart(a, b) - 25) / 12
                if p:                                             # un disque plus franc à l'intérieur : c'est lui, le primaire
                    dedans = max((b['raideur'] for b in G if b['signe'] < 0 and b['r'] < .95 * p['r']), default=0.)
                    note -= 8 * max(0., np.log2(max(dedans, 1e-6) / max(p['raideur'], 1e-9)) - 1)
                    if s and s['raideur'] < .1 * p['raideur']:    # trop peu marqué : mieux vaut « non vu » qu'un mauvais bord
                        note -= 12
                else:
                    note -= 12
                if p and prevu:
                    note -= min(3., 6 * abs(np.log(p['r'] / prevu)))
                if note > total:
                    meilleur, total = dict(po=po, secondaire=s, primaire=p), note
    for g in G:
        g.pop('vus')
    return meilleur, G


def analyser(pile, dire=lambda nom, part: None, stop=lambda: None, prevu=None, methodes=METHODES):
    """Toutes les méthodes automatiques. dire(nom, part) suit l'avancement."""
    c = pile.depart()
    tous, k, total = [], 0, len(methodes) * len(pile.focus)
    erreurs = []
    for nom, m in methodes.items():
        for f in pile.focus:
            stop()
            dire(nom, k / total)
            k += 1
            try:
                tous += m(pile, f, c)
            except (ArithmeticError, ValueError, TypeError, cv2.error, LookupError) as exc:
                erreurs.append('%s f%d %s' % (nom, f, exc))
    par_methode = {}
    for nom in methodes:                             # chaque méthode jugée seule, puis toutes ensemble
        seuls = [a for a in tous if a['methode'] == nom]
        par_methode[nom] = choisir_seule(pile, seuls)
    t, G = choisir(pile, tous, prevu)
    return dict(centre=[round(v, 1) for v in c], candidats=tous, par_methode=par_methode, retenu=t, groupes=G, erreurs=erreurs[:20])


def choisir_seule(pile, candidats):
    """Avis d'une seule méthode : mêmes garde-fous, sans accord avec les autres."""
    t, _ = choisir(pile, [dict(a, methode=a['methode'] + str(a['focus'])) for a in candidats], seule=True)
    return {k: v and [round(v['x'], 1), round(v['y'], 1), round(v['r'], 1), v['net']] for k, v in t.items()}
