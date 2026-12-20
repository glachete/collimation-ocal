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
ECART_LARGE = .45          # au-dela de ECART_FD : accepte seulement si rien n'est vu a la taille calculee (autre OCAL, F ou D faux)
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


def _cercles(im, p, n=4):
    """Cercles clairs francs, du plus marque au moins marque : (x, y, r). Un telescope deregle a son primaire loin du centre,
    et un fond peu uniforme trompait la recherche par tache claire (balayage reel du 18/12 : 34 px, aucun bord trouve)."""
    g = cv2.resize(im, None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA).max(axis=2).astype('f')
    g = cv2.GaussianBlur(g, (0, 0), 1.)
    haut = np.percentile(g, 99)
    if haut < 12:
        return []
    g = np.clip(g * 255 / haut, 0, 255).astype('u1')
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, 1, 8, param1=60, param2=12,
                         minRadius=int(p * (1 - ECART_LARGE) / 8), maxRadius=int(p * (1 + ECART_LARGE) / 8) + 1)
    return [] if c is None else [(float(x) * 8 + 3.5, float(y) * 8 + 3.5, float(r) * 8) for x, y, r in c[0][:n]]


def _primaire(im, x, y, r):
    """(x, y, r, nettete) du bord du primaire pres d'un cercle vu. Le bord entier d'abord, sinon sa partie visible."""
    for k in np.array([1., .98, 1.02]) * r / REFERENCE['primaire']:
        try:
            b = bord(im, x, y, k, 429.)
            return x + b[0] * k, y + b[1] * k, b[2] * k, b[3]
        except (ValueError, np.linalg.LinAlgError):
            continue
    m = im.max(axis=2)
    k, r0 = r / REFERENCE['primaire'], REFERENCE['primaire']
    t, pos, secteur, _, contraste = BP.points_primaire(cv2.merge([m, m, m]), (x, y), k, r0)
    c, _, _ = BP.consensus(t, pos, secteur, r0)
    c, v, erreur = BP.consensus(t, pos, secteur, r0, c[:2], libre=True)
    if len(np.unique(secteur[v])) < 44 or max(erreur[:2]) > BP.ERREUR_MAX:
        raise ValueError('Bord du primaire incomplet')
    a, d = t[v][:, None], (pos[v][:, None] + np.array([-1., 1.])) * k
    q = cv2.remap(m.astype('f'), (x + np.cos(a) * d).astype('f'), (y + np.sin(a) * d).astype('f'), cv2.INTER_LINEAR)
    return x + c[0] * k, y + c[1] * k, c[2] * k, float(np.median((q[:, 0] - q[:, 1]) / 2 / contraste[v]))


def porte_oculaire(im, mini, maxi):
    """(x, y, r, nettete) du bord du porte-oculaire, ou qu'il soit dans l'image. bord_po seul ne le voit qu'a 8 px pres du centre."""
    g = cv2.resize(im, None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA).max(axis=2).astype('f')
    g = np.log1p(cv2.GaussianBlur(g, (0, 0), 1.))       # bord sombre contre sombre : echelle logarithmique
    g = ((g - g.min()) * 255 / max(float(np.ptp(g)), .1)).astype('u1')
    for a in np.geomspace(mini, maxi, max(2, int(np.log(maxi / mini) / .12) + 1))[:-1]:
        c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, 1, 6, param1=30, param2=12, minRadius=int(a / 8), maxRadius=int(a * 1.15 / 8) + 1)
        for x, y, q in () if c is None else c[0][:2] * 8.:
            for k in np.array([1., .985, 1.015]) * q / REFERENCE['po']:
                try:
                    b, nettete, _ = bord_po(im, (x + 3.5, y + 3.5), k)
                except (ValueError, np.linalg.LinAlgError):
                    continue
                yield float(x + 3.5 + b[0] * k), float(y + 3.5 + b[1] * k), float(b[2] * k), float(nettete)
                break


def centre_po(flux, log):
    """Centre du porte-oculaire quand la mesure fine ne le trouve pas la ou on l'attend. ValueError si rien de sur."""
    from flux_ocal import CP
    F, E = CP + 'Focus', CP + 'Exposure'
    vus, attendu = [], REFERENCE['po'] * facteur('po')
    flux.put(F, 540)
    base, maxi = flux.base(), flux.plages[E]['max']
    for f in (540, 500, 580, 460, 620):
        flux.put(F, f)
        for e in dict.fromkeys((min(base + 3, maxi), base)):
            flux.put(E, e)
            vus += list(porte_oculaire(flux.brute(), attendu * .94, attendu * 1.06))
        for a in sorted(vus, key=lambda a: -a[3]):
            if sum(np.hypot(a[0] - b[0], a[1] - b[1]) < 4 for b in vus) >= 2:
                log('Porte-oculaire retrouve', [round(v, 2) for v in a])
                return a[:2]
    raise ValueError('Bord du porte-oculaire introuvable. Vérifie que l’OCAL est bien enfoncé.')


class Recherche:
    """Accumule les cercles vus, image apres image, puis choisit les trois bords."""

    def __init__(self, centre):
        self.centre, self.vus = tuple(centre), {c: [] for c in REFERENCE}
        self.images = 0
        self.p = prevues()['primaire']
        t = telescope.lire()
        self.rapport = t['focale'] / t['diametre']

    def echelles(self, cible='secondaire'):
        # rapport des tailles = obstruction x F / distance ; distance >= demi-tube
        a, b = self.p * .95, self.p * min(3., OBSTRUCTION[1] * 2 * self.rapport)
        a, b = max(.4, a / REFERENCE[cible]), max(.41, b / REFERENCE[cible])
        return np.geomspace(a, b, max(2, int(np.ceil(np.log(b / a) / .025)) + 1))

    def ajouter(self, im, focus):
        self.images += 1
        autre = None
        for x, y, r in _cercles(im, self.p):
            try:
                x, y, r, q = _primaire(im, x, y, r)
            except (ValueError, np.linalg.LinAlgError):
                continue
            self.vus['primaire'].append((float(r), float(q), focus, float(x), float(y), self.images))
            autre = autre or (x, y)
        p = self.primaire()
        autre = autre or (p and p[3:5])         # centre du primaire, voisin de celui du secondaire
        mini = self.p * 1.05
        for x, y, r, q in porte_oculaire(im, mini, max(1400., mini * 1.2)):
            self.vus['po'].append((r, q, focus, x, y, self.images))
        for k in self.echelles('secondaire'):
            for c in (self.centre, autre) if autre else (self.centre,):
                try:
                    try:
                        co, q, _, _ = contour_tissu(im, c, k, 429.)
                    except ValueError:          # image du primaire contre le biseau : meme secours que mesure_ocal
                        co, _, _, _, q = BP.entier(im, c, k, 'secondaire', 429.)
                    self.vus['secondaire'].append((float(co[2] * k), float(q), focus, c[0] + co[0] * k, c[1] + co[1] * k, self.images))
                    break
                except (ValueError, np.linalg.LinAlgError):
                    continue
        po = self.porte_oculaire()
        if po:
            self.centre = po[3:5]

    def meilleur(self, cible, bas=0., haut=1e9):
        """Le bord le plus franc, confirme sur au moins deux images differentes. (r, qualite, focus, x, y, image)"""
        v = sorted((a for a in self.vus[cible] if bas < a[0] < haut), key=lambda a: -a[1])
        for a in v:
            if len({b[5] for b in v if abs(b[0] - a[0]) < .012 * a[0]}) >= 2:
                return a
        return None

    def primaire(self):
        """A la taille calculee avec F et D ; sinon le bord le plus franc, meme plus petit ou plus grand."""
        return self.meilleur('primaire', self.p * (1 - ECART_FD), self.p * (1 + ECART_FD)) or self.meilleur('primaire')

    def porte_oculaire(self):
        """Premier bord franc au-dela du secondaire : un reflet fixe, bien plus grand, est parfois plus net que lui."""
        p = self.primaire()
        s = p and self.meilleur('secondaire', p[0] * 1.01)
        if not p:
            return None
        bas = s[0] * 1.02 if s else p[0] * 1.1
        net = self.meilleur('po', bas)
        while net:
            plus_petit = self.meilleur('po', bas, net[0] * .95)
            if not plus_petit or plus_petit[1] < net[1] / 3:
                return net
            net = plus_petit

    def coherent(self):
        """Les trois bords sont vus dans le bon ordre : un faux primaire flou (580 au lieu de 300) arretait la recherche (20/12)."""
        try:
            return bool(self.resultat())
        except ValueError:
            return False

    def trio(self, confirme=True):
        """(primaire, secondaire, po) : le secondaire le plus franc qui tient entre les deux autres, en taille et en mise au point.
        Les faux bords plus grands que le porte-oculaire cachaient le vrai (rapport d'un 254/1200, 20/12)."""
        p = self.primaire()
        for s in sorted(self.vus['secondaire'], key=lambda a: -a[1]) if p else ():
            vues = {b[5] for b in self.vus['secondaire'] if abs(b[0] - s[0]) < .012 * s[0]}
            if not p[0] * 1.01 < s[0] or not p[2] <= s[2] or confirme and len(vues) < 2:
                continue
            po = self.meilleur('po', s[0] * 1.02)
            if po and s[2] <= po[2]:
                return p, s, po
        return None

    def resultat(self):
        """{'po', 'secondaire', 'primaire'} en px, ou ValueError qui dit ce qui manque."""
        try:
            return self._resultat()
        except ValueError:
            t = self.trio()
            if not t:
                raise
            return {'po': t[2][0], 'secondaire': t[1][0], 'primaire': t[0][0]}

    def _resultat(self):
        p = self.primaire()
        if p is None:
            raise ValueError('Bord du miroir primaire introuvable dans l’image. Vérifie qu’il est visible en entier dans OcalQt, sur un fond clair.')
        s = self.meilleur('secondaire', p[0] * 1.01)
        if s is None:
            raise ValueError('Bord du secondaire introuvable. Éclaire mieux le fond clair, bien uniforme.')
        po = self.porte_oculaire()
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
    for passage in range(2):
        vu = 0.
        for i, f in enumerate(focus):
            progression(i / len(focus))
            flux.put(F, f)
            for e, g in poses:
                stop()
                flux.put(G, g)
                flux.put(E, e)
                r.ajouter(flux.brute(), f)
            p = r.primaire()
            if p and p[1] <= vu and f <= p[2] - 160 and r.coherent():
                break                       # nettement passe le maximum (a 80, un premier bord flou arretait tout)
            vu = p[1] if p else 0.
        p = r.primaire()
        if p is None or abs(p[0] / r.p - 1) <= ECART_FD:
            break
        log('Primaire vu a %.0f px au lieu de %.0f : second passage a cette taille' % (p[0], r.p))
        r.p = p[0]                          # les deux autres bords se cherchent d'apres lui
    t = None if r.coherent() else r.trio(confirme=False)
    if t:                                   # secondaire net a une seule mise au point : le revoir la, sans rien demander
        log('Secondaire a confirmer', round(t[1][0]), 'focus', t[1][2])
        for f in (t[1][2], t[1][2] - 15, t[1][2] + 15):
            flux.put(F, f)
            for e, g in poses:
                stop()
                flux.put(G, g)
                flux.put(E, e)
                r.ajouter(flux.brute(), f)
            if r.coherent():
                break
    log('Tailles vues', {c: [(round(a[0]), round(a[1], 2), a[2]) for a in sorted(v, key=lambda a: -a[1])[:6]] for c, v in r.vus.items()})
    t = r.resultat()
    flux.centre = r.centre                  # le porte-oculaire vient d'etre vu : la mesure fine part de la
    log('Tailles apprises', telescope.cle(), {c: round(v, 1) for c, v in t.items()})
    return t
