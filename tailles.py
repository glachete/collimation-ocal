"""Taille des trois bords vus par l'OCAL, apprise sur place pour chaque telescope (utilisateur, 18/12 : « valable pour
n'importe quel setup », « plus long la premiere fois »).

Les detecteurs ont ete mis au point sur un Dobson de 356 mm a f/4,6. Plutot que de les refaire, chaque bord est ramene a
l'echelle ou ils sont eprouves : facteur = taille vue / taille de reference. Sur ce Dobson le facteur vaut 1, rien ne change.

Apprentissage : on balaie la mise au point et on essaie les detecteurs a toutes les tailles. Trois indices trient :
- primaire : F et D donnent sa taille (l'OCAL est pres du foyer) ;
- secondaire : 20 a 40 % du diametre, entre le primaire et le porte-oculaire ;
- plus un bord est pres, plus sa mise au point est haute : primaire, secondaire, porte-oculaire.
Telescopes de Newton. Essaye en vrai sur un seul telescope, les autres tailles sont simulees."""
import cv2
import numpy as np

import bord_partiel as BP
import donnees
import ocal_modele as MO
import telescope
from cercle_bleu import bord
from focus_ocal import bord_po
from secondaire import contour_tissu

FICHIER = donnees.fichier('tailles.json')
REFERENCE = {'po': 673., 'secondaire': 421., 'primaire': 367.}
CONNU = telescope.cle(telescope.DEFAUT)
ECART_FD = .18              # ecart admis entre la taille vue du primaire et celle calculee avec F et D
OBSTRUCTION = .20, .40


def cle():
    return telescope.cle() + ('' if MO.famille == '4' else '-ocal' + MO.famille)


def suffixe():
    """Fin des noms de fichiers propres a un telescope ; vide pour le premier, dont les fichiers existent deja."""
    return '' if cle() == CONNU else '_' + cle()


def lire():
    """{'po', 'secondaire', 'primaire'} en px, ou None si ce telescope n'a pas encore ete appris."""
    t = donnees.lire(FICHIER, {})
    t = t.get(cle()) if isinstance(t, dict) else None
    try:
        t = {c: float(t[c]) for c in REFERENCE}
        return t if all(100 < v < 1500 for v in t.values()) else None
    except (TypeError, KeyError, ValueError):
        return None


def ecrire(t):
    tout = donnees.lire(FICHIER, {})
    tout = tout if isinstance(tout, dict) else {}
    tout[cle()] = {c: round(float(t[c]), 1) for c in REFERENCE}
    donnees.ecrire(FICHIER, tout)


def facteur(cible):
    t = lire()
    return (t or prevues())[cible] / REFERENCE[cible]


def prevues():
    """Avant l'apprentissage : primaire calcule, les deux autres supposes au-dela."""
    if cle() == CONNU:
        return dict(REFERENCE)
    t = telescope.lire()
    p = t['diametre'] / 2 / (t['focale'] * telescope.RAD_PX)
    return {'primaire': p, 'secondaire': p * 1.15, 'po': max(REFERENCE['po'], p * 1.4)}


def champs():
    """Demi-cotes des vues du reflet de l'OCAL (recherche, gros plan) et rayon maximal du disque sombre, en px.
    Le disque suit l'obstruction (40 % au plus), le reflet de l'OCAL grossit quand la focale raccourcit."""
    if cle() == CONNU:
        return 150, 70, 110
    p = REFERENCE['primaire'] * facteur('primaire')
    return round(.62 * p), round(70 * max(1., telescope.DEFAUT['focale'] / telescope.lire()['focale'])), .48 * p


def _clair(im, centre):
    """Centre du grand disque clair (image du primaire) : un telescope deregle peut etre loin du centre."""
    g = cv2.GaussianBlur(cv2.resize(im, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA).max(axis=2), (9, 9), 0)
    haut = np.percentile(g, 97)
    if haut < 40:
        return None
    m = cv2.morphologyEx((g > haut / 2).astype('u1'), cv2.MORPH_CLOSE, np.ones((15, 15), 'u1'))
    n, _, st, ce = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    k = 1 + st[1:, cv2.CC_STAT_AREA].argmax()
    x, y, l, h = st[k, :4]
    c = (x + l / 2 - .5) * 4 + 1.5, (y + h / 2 - .5) * 4 + 1.5
    return c if .8 < l / h < 1.25 and np.hypot(c[0] - centre[0], c[1] - centre[1]) < 160 else None


class Recherche:
    """Accumule les cercles vus, image apres image, puis choisit les trois bords."""

    def __init__(self, centre):
        self.centre, self.vus = tuple(centre), {c: [] for c in REFERENCE}
        self.images = 0
        self.p = prevues()['primaire']
        t = telescope.lire()
        self.rapport = t['focale'] / t['diametre']

    def echelles(self, cible):
        if cible == 'primaire':
            a, b = self.p * (1 - ECART_FD), self.p * (1 + ECART_FD)
        elif cible == 'secondaire':         # rapport des tailles = obstruction x F / distance ; distance >= demi-tube
            a, b = self.p * .95, self.p * min(3., OBSTRUCTION[1] * 2 * self.rapport)
        else:
            a, b = self.p * 1.05, 1400.
        a, b = max(.4, a / REFERENCE[cible]), max(.41, b / REFERENCE[cible])
        return np.geomspace(a, b, max(2, int(np.ceil(np.log(b / a) / .025)) + 1))

    def ajouter(self, im, focus):
        self.images += 1
        autre = _clair(im, self.centre)
        for cible in REFERENCE:
            for k in self.echelles(cible):
                for c in (self.centre, autre) if cible != 'po' and autre else (self.centre,):
                    try:
                        if cible == 'po':
                            co, q, _ = bord_po(im, c, k)
                        elif cible == 'secondaire':
                            try:
                                co, q, _, _ = contour_tissu(im, c, k, 429.)
                            except ValueError:      # image du primaire contre le biseau : meme secours que mesure_ocal
                                co, _, _, _, q = BP.entier(im, c, k, 'secondaire', 429.)
                        else:
                            co = bord(im, *c, k, 429.)
                            q = co[3]
                        self.vus[cible].append((float(co[2] * k), float(q), focus, c[0] + co[0] * k, c[1] + co[1] * k, self.images))
                        break
                    except (ValueError, np.linalg.LinAlgError):
                        continue
        po = self.meilleur('po')
        if po:
            self.centre = po[3:5]

    def meilleur(self, cible, bas=0., haut=1e9):
        """Le bord le plus franc, confirme sur au moins deux images differentes. (r, qualite, focus, x, y, image)"""
        v = sorted((a for a in self.vus[cible] if bas < a[0] < haut), key=lambda a: -a[1])
        for a in v:
            if len({b[5] for b in v if abs(b[0] - a[0]) < .012 * a[0]}) >= 2:
                return a
        return None

    def resultat(self):
        """{'po', 'secondaire', 'primaire'} en px, ou ValueError qui dit ce qui manque."""
        p = self.meilleur('primaire')
        if p is None:
            raise ValueError('Bord du primaire introuvable. Vérifie F et D, puis éclaire mieux le fond clair.')
        s = self.meilleur('secondaire', p[0] * 1.01)
        if s is None:
            raise ValueError('Bord du secondaire introuvable. Éclaire mieux le fond clair, bien uniforme.')
        po = self.meilleur('po', s[0] * 1.02)
        if po is None:
            raise ValueError('Bord du porte-oculaire introuvable. Vérifie que l’OCAL est bien enfoncé.')
        if not p[2] <= s[2] <= po[2]:
            raise ValueError('Les trois bords se confondent : recommence avec une lumière plus uniforme.')
        return {'po': po[0], 'secondaire': s[0], 'primaire': p[0]}


def apprendre(flux, centre, stop, log, progression=lambda fait: None):
    """Balayage reel, du plus pres au plus loin. flux : camera ouverte ; stop() leve une exception si on arrete."""
    from flux_ocal import CP
    F, E, G = CP + 'Focus', CP + 'Exposure', CP + 'Gain'
    r = Recherche(centre)
    flux.put(F, 300)
    base = flux.base()
    gain, maxi = flux.get(G), flux.plages[E]['max']
    poses = list(dict.fromkeys([(base, gain), (min(base + 1, maxi), gain), (min(base + 3, maxi), gain if base + 3 <= maxi else max(9, gain)),
                                (maxi, flux.plages[G]['max'])]))
    focus = list(range(900, 99, -40))
    vu = 0.
    for i, f in enumerate(focus):
        progression(i / len(focus))
        flux.put(F, f)
        for e, g in poses:
            stop()
            flux.put(G, g)
            flux.put(E, e)
            r.ajouter(flux.brute(), f)
        p = r.meilleur('primaire')
        if p and p[1] <= vu and f <= p[2] - 80 and r.meilleur('secondaire', p[0] * 1.01):
            break                           # primaire passe par son maximum : plus rien a voir plus loin
        vu = p[1] if p else 0.
    log('Tailles vues', {c: [(round(a[0]), round(a[1], 2), a[2]) for a in sorted(v, key=lambda a: -a[1])[:6]] for c, v in r.vus.items()})
    t = r.resultat()
    log('Tailles apprises', telescope.cle(), {c: round(v, 1) for c, v in t.items()})
    return t
