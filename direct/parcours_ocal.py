"""Indicateurs OCAL 4.0, §3.21 à 3.24. Données en px, droite et haut positifs."""
from collections import deque
import numpy as np

import ocal_modele


class Stabilite:
    """Une perte ou un mouvement invalide immédiatement la série."""
    def __init__(self, nombre, duree, dispersion=1.):
        self.nombre, self.duree, self.dispersion = nombre, duree, dispersion
        self.vues = deque()
        self.debut = None

    def ajouter(self, instant, valeurs):
        if valeurs is None or not np.isfinite(valeurs).all():
            self.vues.clear()
            self.debut = None
            return False
        if self.vues and instant - self.vues[-1][0] > ocal_modele.patience(1.5, 2):
            self.vues.clear()
            self.debut = None
        # Garder toute la durée, même si les images arrivent très vite.
        while len(self.vues) >= max(2, self.nombre) and self.vues[1][0] <= instant - self.duree:
            self.vues.popleft()
        self.vues.append((instant, valeurs))
        if np.max(np.ptp([v for _, v in self.vues], axis=0)) > self.dispersion:
            self.vues.clear()
            self.vues.append((instant, valeurs))
            self.debut = None
        if self.debut is None:
            self.debut = instant
        return len(self.vues) >= self.nombre and instant - self.debut >= self.duree


    def immobile(self, precision=.3):
        """Faux si les valeurs glissent toujours du même côté : la main tourne encore, lentement (Codex, 27/12).
        Le glissement est jugé au tremblement de lecture constaté."""
        if len(self.vues) < 3:
            return False
        t = np.array([i for i, _ in self.vues], float)
        v = np.array([x for _, x in self.vues], float)
        droite = np.polyfit(t - t.mean(), v, 1)
        bruit = (v - np.outer(t - t.mean(), droite[0]) - droite[1]).std(axis=0)
        return bool((np.abs(droite[0]) * (t[-1] - t[0]) <= precision + 2 * bruit).all())


def tremblement(points):
    """Saut typique d'une image a l'autre (px), sans compter un deplacement regulier : la vis qui tourne n'y change rien.
    0 tant qu'il n'y a pas assez d'images. Guirlandes du 16/12 : 4 a 8 px."""
    p = np.asarray(points, float)
    if len(p) < 12:
        return 0.
    return float(np.median(np.hypot(*(p[2:]-2*p[1:-1]+p[:-2]).T)))


# Limite sur les images brutes. L'OCAL 4.1 s'ouvre au hasard avec un rendu voile (noir a 36 au lieu de 10, aucun curseur
# n'y change rien) : le reflet immobile y saute de 1,2 a 4 px (mesure du 29/12, telescope intact). position() moyenne
# les images au repos. Avec 2,5 et 12 images, ce reflet immobile donnait l'alarme a chaque fois en moins d'une minute ;
# avec 5 et 20 images, rarement, et un vrai tremblement (2,5 px sur chaque axe) est toujours vu.
BRUIT_REFLET = 5.
IMAGES_REFLET = 20
SAUTS_REFLET = (2, 3.), (5, 1.8)        # (images de suite, ecart en px) : la vis a tourne


def position(points):
    """Place du reflet (px) : moyenne de toutes les images prises depuis le dernier mouvement, 20 au plus.
    Au repos le chiffre ne saute plus (0,2 px d'une image a l'autre) ; une vis tournee est lue en 1 a 3 s."""
    p = np.asarray(points, float)
    while len(p) > 2 and any(len(p) > n and np.hypot(*(p[-n:].mean(axis=0) - p[:-n].mean(axis=0))) > saut
                             for n, saut in SAUTS_REFLET):
        p = p[1:]
    return tuple(p.mean(axis=0))


def px(v):
    """1.25 -> « 1,2 », 5.0 -> « 5 »."""
    return ('%.1f' % abs(v)).replace('.0', '').replace('.', ',')


def par_vis(disque, bord):
    """Ecart (px) que chaque vis du secondaire corrige : jamais par axe (utilisateur, 19/12)."""
    return {'A': abs(disque[1]), 'support': abs(disque[0]), 'B': abs(bord[0]), 'C': abs(bord[0])}


def sens_hauteur(hb):
    """Ou doit aller le secondaire (29/12). Haut de l'image = ouverture du tube (manuel OCAL fig. 10). Monter = vers l'ouverture du tube. Jamais de sens pour la vis centrale."""
    return 'descends' if hb > 0 else 'monte'


def conseil_hauteur(bord, limite):
    """Manuel p. 20 : la hauteur vient apres B, C, la rotation et A, puis on les refait. None si elle est bonne."""
    if bord is None or not np.isfinite(bord[1]) or abs(bord[1]) <= limite:
        return None
    return ('%s le secondaire avec la vis centrale, en tenant le support. Puis refais B et C, la rotation et A.'
            % sens_hauteur(bord[1]).capitalize())


def bilan_hauteur(hb, limite, fin=1.):
    """Phrase de fin : de combien le secondaire reste a monter ou a descendre (utilisateur, 19/12 et 31/12). Vide si elle n'a pas ete mesuree."""
    if hb is None or not np.isfinite(hb):
        return ''
    if abs(hb) <= fin:                  # bonne : dit quand meme, sans sens (utilisateur, 02/01)
        return ' Hauteur du secondaire : %s px, dans la tolérance.' % px(hb)
    return ' Hauteur du secondaire : %s px %s, %s.' % (px(hb), 'à descendre' if hb > 0 else 'à monter',
                                                      'dans la tolérance' if abs(hb) <= limite else 'hors tolérance (max %s px)' % px(limite))


def etapes(disque, bord, marges, reflet=None, confirme=False, stable=True, vis=None, laisses=()):
    """Ecarts et tolerances donnes par vis. vis : {'1': px, ...} du primaire si ses directions sont connues."""
    s1, s2, _ = stable if isinstance(stable, tuple) else (stable,)*3

    def ligne(titre, valeurs, limite, pret=True, texte='%s px'):
        if valeurs is None or not np.isfinite(valeurs).all():
            return (titre, '—', None)
        texte = texte % tuple(map(px, valeurs)) + '  max %s px' % px(limite)
        ok = max(map(abs, valeurs)) <= limite
        return titre, texte, (True if pret else None) if ok else False

    position = ligne('1  Secondaire · vert', None if bord is None else bord[:1], marges['position'], s1,
                     'B et C · %s px')
    centre = ligne('2  Disque · rouge', None if disque is None else (disque[1], disque[0]), marges['disque'],
                   s2 and (position[2] is True or 'BC' in laisses), 'A %s · support %s px')
    rayon = None if reflet is None else (float(np.hypot(*reflet)),)
    primaire = ligne('3  Primaire · bleu', rayon, marges['primaire'], confirme and (centre[2] is True or bool(laisses)))
    if vis and rayon and primaire[1] != '—':         # la vis la plus loin du but
        n = max(vis, key=vis.get)
        primaire = (primaire[0], 'Vis %s · %s px  max %s px' % (n, px(vis[n]), px(marges['primaire'])), primaire[2])
    return [position, centre, primaire]          # hauteur : sa propre case (29/12)


def bords_ok(disque, bord, marges, bruit=0.):
    """Etapes 1 et 2. La hauteur n'en fait pas partie : simple alerte (utilisateur ne touche pas a la vis centrale)."""
    if disque is None or bord is None or not np.isfinite([*disque[:2], *bord[:2]]).all():
        return False
    return abs(bord[0]) <= marges['position'] + bruit and max(map(abs, disque[:2])) <= marges['disque'] + bruit


def sans(disque, bord, laisses=()):
    """Les ecarts qui restent a regler : ceux que l'utilisateur a choisi de passer ('BC', 'support', 'A') comptent pour zero.
    Les vraies mesures restent affichees."""
    if not laisses or disque is None or bord is None:
        return disque, bord
    return ((0. if 'support' in laisses else disque[0], 0. if 'A' in laisses else disque[1], *disque[2:]),
            (0. if 'BC' in laisses else bord[0], *bord[1:]))


def bilan_laisses(disque, bord, laisses, marges):
    """« Rotation laissée à 6,1 px (max 5). » : reglages passes et encore hors tolerance. Vide sinon."""
    if not laisses or disque is None or bord is None:
        return ''
    v = par_vis(disque, bord)
    return ' '.join('%s à %s px (max %s).' % (nom, px(v[n]), px(marges[m])) for cle, nom, n, m in (
        ('BC', 'Vis B et C laissées', 'B', 'position'), ('support', 'Rotation laissée', 'support', 'disque'),
        ('A', 'Vis A laissée', 'A', 'disque'))
        if cle in laisses and v[n] > marges[m])


def marges_fines(disque, bord, fin):
    """Marges qui ne laissent ressortir que la vis la plus loin du but : pour affiner, on commence par elle."""
    if disque is None or bord is None:
        return fin
    pire = max(par_vis(disque, bord).values()) - 1e-6
    return {**fin, 'position': max(fin['position'], pire), 'disque': max(fin['disque'], pire)}


TENIR = 1.5             # un autre geste ne prend la place de celui en cours qu'au-dela de 1,5 fois sa marge


def gestes(disque, bord, marges, sens=None, avant=()):
    """Vis a tourner maintenant : {vis: (px, +1 horaire / -1 antihoraire)} ; 'support' = rotation. Vide si tout est bon.
    Ordre du manuel (p. 19, fig. 8 et 9) : B et C pour le bord du secondaire, puis la rotation, puis A ; B et C jamais pour
    le disque. avant : vis du geste deja demande, garde jusqu'a sa marge (28/12 : A et support alternaient chaque seconde).
    sens : {vis: -1} si le test a montre une vis qui agit a l'envers de la convention, 0 si son sens est incertain."""
    s = {'A': 1, 'B': 1, 'C': 1, **(sens or {})}
    ordre = [('B', bord[0], marges['position']), ('support', disque[0], marges['disque']), ('A', disque[1], marges['disque'])]
    dehors = [n for n, v, m in ordre if abs(v) > m]
    if not dehors:
        return {}
    tenu = next((n for n in dehors if n in avant), None)
    net = [n for n, v, m in ordre if n in dehors and (n == tenu or abs(v) > TENIR * m)] if tenu else dehors
    # le geste en cours continue, sauf si une etape precedente du manuel est nettement a refaire
    n = net[0]
    if n == 'B':
        v = 1 if bord[0] > 0 else -1
        return {'B': (abs(bord[0]), v * s['B']), 'C': (abs(bord[0]), -v * s['C'])}
    if n == 'support':
        return {'support': (abs(disque[0]), 1 if disque[0] < 0 else -1)}
    return {'A': (abs(disque[1]), (1 if disque[1] < 0 else -1) * s['A'])}


def sens_tous(disque, bord, sens=None, fin=1.):
    """{vis: +1 / -1} de chaque case, meme si ce n'est pas encore son tour (29/12). Rien sous la precision de lecture
    ni quand le sens de la vis est incertain."""
    zero, large = (0., 0.), {'position': fin, 'disque': fin}
    out = {}
    for d, b in ((zero, bord), ((disque[0], 0.), zero), ((0., disque[1]), zero)):
        out.update({n: v for n, (_, v) in gestes(d, b, large, sens).items() if v})
    return out


def conseil(disque, bord, marges, sens=None, avant=()):
    """Le prochain geste : quelle vis, quel sens. None si les etapes 1 et 2 sont bonnes."""
    if disque is not None and bord is None:
        return 'Bord noir incertain à l’écran. Clique sur Contrôler pour une mesure au capteur.'
    if disque is None:
        return 'Bord masqué : dégage le champ, ou clique sur Contrôler.'
    g = gestes(disque, bord, marges, sens, avant)
    if not g:
        return None
    if any(v == 0 for _, v in g.values()):
        return 'Sens %s incertain. Ne tourne rien : refais le test des vis A B C.' % ('de A' if 'A' in g else 'de B et C')
    mot = {1: 'horaire', -1: 'antihoraire'}
    if 'support' in g:
        return ('Tourne le support du secondaire, sens %s vu de l’ouverture du tube. '
                'S’il est bloqué, desserre à peine A B C, puis resserre.' % mot[g['support'][1]])
    if 'A' in g:
        return 'Vis A, sens %s.' % mot[g['A'][1]]
    # desserrer avant de serrer
    texte = ', '.join('%s %s (%s)' % ('serre' if v > 0 else 'desserre', n, mot[v])
                      for n, (_, v) in sorted(g.items(), key=lambda i: i[1][1]))
    return texte[0].upper() + texte[1:] + '.'
