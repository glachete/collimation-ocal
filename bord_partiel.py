"""Bord d'un miroir dont une partie est cachee (main) ou perturbee (image du primaire toute proche).

Idee de utilisateur (16/12) : le bord est un cercle rigide, la partie visible suffit. Le rayon est connu par la mesure
complete faite juste avant le geste ; on cherche le centre que partagent le plus de points visibles.
partiel() sert pendant le geste. entier() remplace les detecteurs habituels quand ils refusent une image ou le bord
est pourtant visible presque partout : rayon de nouveau libre. Angles vers la droite, y vers le bas.
"""
import cv2
import numpy as np

TOL = 2.0              # ecart admis entre un point et le cercle (px capteur)
SAUT = 6.               # deplacement admis entre deux images pendant un geste (px)
VISIBLE = {'secondaire': 22, 'primaire': 26}   # secteurs sur 37 et sur 72 ; a 21 le secondaire peut etre faux de 10 px
ERREUR_MAX = .6        # incertitude interne admise sur le centre (px)


def _profils(im, centre, s, degres, r):
    """Profil radial median par secteur de 5 degres."""
    x, y = centre
    marge = int(np.ceil(r[-1]*s))+2
    if min(x, y, im.shape[1]-x, im.shape[0]-y) < marge:
        raise ValueError('Bord hors champ')
    a = np.deg2rad(np.asarray(degres)[:, None]+np.arange(-2.5, 2.5, .25)).reshape(-1, 1)
    p = cv2.remap(im, (x+np.cos(a)*r*s).astype('f'), (y+np.sin(a)*r*s).astype('f'), cv2.INTER_LINEAR)
    p = np.median(p.astype('f').mean(axis=2).reshape(len(degres), 20, -1), axis=1)
    return cv2.GaussianBlur(p, (13, 1), 2)


def _sommets(g, seuil):
    """Maxima locaux de g au-dessus du seuil : secteur, indice et position affinee."""
    m = np.zeros_like(g, bool)
    m[:, 1:-1] = (g[:, 1:-1] >= g[:, :-2]) & (g[:, 1:-1] > g[:, 2:]) & (g[:, 1:-1] > seuil)
    i, j = np.nonzero(m)
    a, b, c = g[i, j-1], g[i, j], g[i, j+1]
    return i, j, np.clip(.5*(c-a)/np.maximum(2*b-a-c, 1e-6), -.5, .5)


def points_secondaire(im, centre, s, rayon):
    """Tous les bords exterieurs possibles du biseau (montee puis descente), sur le demi-cercle bas."""
    t = np.deg2rad(np.arange(37)*5.)
    r = rayon+np.arange(-42., 42.5, .5)
    p = _profils(im, centre, s, np.arange(37)*5., r)
    d = np.gradient(p, axis=1)
    i, j, f = _sommets(-d, .04)
    avant = np.array([d[a, max(0, b-24):max(1, b-2)].max() for a, b in zip(i, j)]) if len(i) else np.zeros(0)
    ok = (avant > .125) & (j > 8) & (j < len(r)-3)
    i, j, f = i[ok], j[ok], f[ok]
    # meme harmonie que contour_tissu : 2 px mesures sur le XX14g
    return t[i], r[j]+.5*f+2.*np.sin(2*t[i]), i, p.max(axis=1), avant[ok]


def points_primaire(im, centre, s, rayon):
    """Passage clair vers sombre autour de l'image du primaire, jusqu'a 60 px de decalage."""
    t = np.deg2rad(np.arange(72)*5.)
    r = rayon+np.arange(-64., 64.5, .5)
    p = _profils(im, centre, s, np.arange(72)*5., r)
    d = -np.gradient(p, axis=1)
    i, j, f = _sommets(d, 2.)
    contraste = p[i, np.maximum(j-16, 0)]-p[i, np.minimum(j+16, len(r)-1)]
    ok = contraste > 22
    i, j, f, contraste = i[ok], j[ok], f[ok], contraste[ok]
    return t[i], r[j]+.5*f, i, p.max(axis=1), contraste


def consensus(t, pos, secteur, rayon, proche=None, libre=False):
    """Centre du cercle de rayon connu partage par le plus de secteurs. Rend (dx, dy, r), masque, erreur."""
    if len(np.unique(secteur)) < 8:
        raise ValueError('Trop peu de bord visible')
    u = np.column_stack((np.cos(t), np.sin(t)))
    e = pos-rayon
    a, b = np.triu_indices(len(t), 1)
    det = np.sin(t[b]-t[a])
    ok = abs(det) > .35
    a, b, det = a[ok], b[ok], det[ok]
    pas = max(1, len(a)//1500)                   # reparti sur tout le bord, et toujours le meme tirage
    a, b, det = a[::pas], b[::pas], det[::pas]
    c = np.column_stack((e[a]*u[b, 1]-e[b]*u[a, 1], e[b]*u[a, 0]-e[a]*u[b, 0]))/det[:, None]
    c = c[np.hypot(*c.T) < 60] if proche is None else c[np.hypot(*(c-proche).T) < SAUT]
    if not len(c):
        raise ValueError('Aucun cercle plausible')

    def exact(q):                               # distance vraie au cercle decentre (21 px de decalage : 0,6 px)
        v = u@np.atleast_2d(q).T
        n = (np.atleast_2d(q)**2).sum(axis=1)
        return pos[:, None]-(v+np.sqrt(np.maximum(rayon**2-n+v**2, 0)))

    voix = np.maximum(0, 1-(exact(c)/TOL)**2).sum(axis=0)
    q = c[voix.argmax()]
    r = rayon
    for _ in range(12):
        v = u@q
        racine = np.sqrt(np.maximum(r**2-q@q+v**2, 1.))
        res = pos-(v+racine)
        m = abs(res) < TOL
        if len(np.unique(secteur[m])) < 8:
            raise ValueError('Trop peu de bord visible')
        J = u[m]+(u[m]*v[m, None]-q)/racine[m, None]
        if libre:
            J = np.column_stack((J, r/racine[m]))
        pas = np.linalg.lstsq(J, res[m], rcond=None)[0]
        q = q+pas[:2]
        if libre:
            r = r+pas[2]
        if abs(pas).max() < 1e-3:
            break
    if np.linalg.cond(J) > 60:
        raise ValueError('Partie visible trop courte')
    erreur = np.sqrt(np.diag(np.linalg.inv(J.T@J)))*max(.25, float(np.sqrt(np.mean(res[m]**2))))
    return np.array([q[0], q[1], r]), m, erreur


def _points(im, centre, s, cible, rayon):
    return (points_secondaire if cible == 'secondaire' else points_primaire)(im, centre, s, rayon)


def partiel(im, centre, s, cible, rayon, proche=None):
    """(dx, dy, r) si assez de bord est visible (VISIBLE), sinon ValueError. Le rayon reste celui d'avant."""
    t, pos, secteur, _, _ = _points(im, centre, s, cible, rayon)
    c, m, erreur = consensus(t, pos, secteur, rayon, proche)
    if len(np.unique(secteur[m])) < VISIBLE[cible] or max(erreur[:2]) > ERREUR_MAX:
        raise ValueError('Trop peu de bord visible')
    return c


def rigide(im, centre, s, cible, rayon):
    """Comme entier(), mais au rayon deja mesure dans la seance. Lampe de cote refletee sur la tranche (17/12) : a rayon
    libre le centre variait de 3 a 7 px d'une image a l'autre, a rayon connu de 0,5 px."""
    t, pos, secteur, haut, force = _points(im, centre, s, cible, rayon)
    c, m, erreur = consensus(t, pos, secteur, rayon)
    vus = np.unique(secteur[m])
    if len(vus) < VISIBLE[cible] or max(erreur[:2]) > ERREUR_MAX:
        raise ValueError('Trop peu de bord visible')
    return c, vus, float(np.median(haut[vus])), erreur, float(np.median(force[m]))


def bord_net(t, pos, secteur, force):
    """Secondaire bien eclaire mais vu un peu ovale (miroir tourne ou penche, 16/12 : residu 1,6 px, que le
    detecteur habituel refuse a 1,5). Le trait le plus marque de chaque secteur, cercle a rayon libre.
    None si le bord n'est pas net. Precision de 2 a 3 px sur le centre : assez pour guider, et des que le miroir
    est redresse le detecteur habituel reprend la main."""
    if not len(t):
        return None
    i = np.array([np.nonzero(secteur == k)[0][force[secteur == k].argmax()] for k in np.unique(secteur)])
    t, pos, sec, force = t[i], pos[i], secteur[i], force[i]
    if len(i) < 33 or np.median(force) < 5:
        return None
    # Bord franc partout mais secondaire loin du centre (16/12 : 22 px a gauche) : vu plus ovale, donc plus de marge.
    bande, rms_max = (9., 4.5) if np.percentile(force, 10) >= 10 else (5., 2.2)
    A = np.column_stack((np.cos(t), np.sin(t), np.ones(len(t))))
    m = np.ones(len(t), bool)
    for _ in range(12):
        c = np.linalg.lstsq(A[m], pos[m], rcond=None)[0]
        res = pos-A@c
        suivant = abs(res) < bande
        if suivant.sum() < 31 or np.array_equal(m, suivant):
            break
        m = suivant
    rms = float(np.sqrt(np.mean(res[m]**2)))
    if suivant.sum() < 31 or rms > rms_max:
        return None
    return c, sec[m], np.sqrt(np.diag(np.linalg.inv(A[m].T@A[m])))*rms, float(np.median(force[m]))


def entier(im, centre, s, cible, rayon):
    """Bord presque complet, rayon libre. Rend (dx, dy, r), secteurs retenus, niveau median, erreur, force."""
    t, pos, secteur, haut, force = _points(im, centre, s, cible, rayon)
    if cible == 'secondaire':
        net = bord_net(t, pos, secteur, force)
        if net is not None and abs(net[0][2]-rayon) <= 16:
            c, vus, erreur, f = net
            return c, vus, float(np.median(haut[vus])), erreur, f
    c, m, erreur = consensus(t, pos, secteur, rayon)
    c, m, erreur = consensus(t, pos, secteur, rayon, c[:2], libre=True)
    vus = np.unique(secteur[m])
    if cible == 'secondaire':
        tiers = min((vus < 9).sum(), (vus > 27).sum(), ((vus >= 14) & (vus < 23)).sum())
        # Image floue ou trop sombre (16/12) : des points au hasard donnent un faux cercle, jamais avec 27 secteurs
        # et moins de 0,5 px d'incertitude a la fois. Les vrais bords remplissent toujours les deux.
        if len(vus) < 27 or tiers < 4 or max(erreur[:2]) > .5:
            raise ValueError('Arc du secondaire incomplet')
    elif len(vus) < 62:
        raise ValueError('Bord du primaire incomplet')
    if max(erreur[:2]) > .75 or abs(c[2]-rayon) > 12:
        raise ValueError('Bord trop incertain')
    return c, vus, float(np.median(haut[vus])), erreur, float(np.median(force[m]))


def premier(im, centre, s, rayon_secondaire):
    """Premiere recherche du primaire quand un meuble, sous une lumiere de cote, cache un bout du bord
    (guirlandes du 16/12 : 30 degres caches, quatre images d'accord a 0,2 px). Rayon inconnu : le cercle net partage
    par le plus de secteurs. Canal le plus clair, car une lumiere jaune laisse le bleu vide.
    Rend (dx, dy, r), secteurs, niveau, erreur, nettete (pente / contraste, comme le detecteur habituel)."""
    m = im.max(axis=2)
    im = cv2.merge([m, m, m])
    milieu = .855*rayon_secondaire
    t, pos, secteur, haut, contraste = points_primaire(im, centre, s, milieu)
    meilleur = None
    for rayon in np.arange(.79*rayon_secondaire, .92*rayon_secondaire, 3.):
        try:
            c, k, _ = consensus(t, pos, secteur, rayon)
            c, k, erreur = consensus(t, pos, secteur, rayon, c[:2], libre=True)
        except (ValueError, np.linalg.LinAlgError):
            continue
        vus = np.unique(secteur[k])
        if meilleur is None or len(vus) > len(meilleur[1]):
            meilleur = c, vus, k, erreur
    if meilleur is None or len(meilleur[1]) < 60 or max(meilleur[3][:2]) > .5:
        raise ValueError('Bord du primaire incomplet')
    c, vus, k, erreur = meilleur
    if not .79*rayon_secondaire < c[2] < .92*rayon_secondaire or np.hypot(*c[:2]) > 40:
        raise ValueError('Bord du primaire hors plage')
    a = t[k][:, None]
    r = pos[k][:, None]+np.array([-1., 1.])
    p = cv2.remap(m.astype('f'), (centre[0]+np.cos(a)*r*s).astype('f'), (centre[1]+np.sin(a)*r*s).astype('f'), cv2.INTER_LINEAR)
    return c, vus, float(np.median(haut[vus])), erreur, float(np.median((p[:, 0]-p[:, 1])/2/contraste[k]))
