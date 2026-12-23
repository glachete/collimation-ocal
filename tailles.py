"""Taille des trois bords vus par l'OCAL, apprise sur place pour chaque telescope (utilisateur, 18/12 : « valable pour
n'importe quel setup », « plus long la premiere fois »).

Chaque bord est ramene a l'echelle de travail des detecteurs : facteur = taille vue / REFERENCE. REFERENCE n'est qu'une
unite interne : aucune taille, aucun rapport entre miroirs n'est attendu d'apres un autre telescope (utilisateur, 22/12).

Apprentissage : on balaie la mise au point et on essaie les detecteurs a toutes les tailles. Trois indices trient :
- porte-oculaire : mesure en premier, sans prevision, du centre vers le bord ;
- secondaire : partout entre le primaire et le porte-oculaire vus ;
- primaire : F et D saisis donnent sa taille probable, jamais une limite ;
- plus un bord est pres, plus sa mise au point est haute : primaire, secondaire, porte-oculaire.
Telescopes de Newton. Essaye en vrai sur un seul telescope, les autres tailles sont simulees."""
import cv2
import numpy as np

import bord_partiel as BP
import deroule as DR
import donnees
import ocal_modele as MO
import telescope
from cercle_bleu import bord
from focus_ocal import bord_po
from secondaire import contour_tissu

FICHIER = donnees.fichier('tailles.json')
REGLE = 2       # avant la beta 17, les tailles pouvaient etre faussees par un autre telescope : reapprises une fois (22/12)
REFERENCE = {'po': 673., 'secondaire': 421., 'primaire': 367.}
ANCIEN = '356-1650'          # premier profil : ses fichiers existent deja, sans suffixe. Un nom, pas une mesure.
REFLET = 115500.            # px x mm : demi-loupe sur le reflet de l'OCAL, qui grossit en 1/F
ECART_FD = .18              # ecart admis entre la taille vue du primaire et celle calculee avec F et D
MIROIR_MAXI = .9            # du porte-oculaire : plus grand, c'est son propre bord revu (254/1200, 23/12)
PRIMAIRE_MINI = 140.       # px : limite de resolution du detecteur, pas une taille attendue


def cle():
    return telescope.cle() + ('' if MO.famille == '4' else '-ocal' + MO.famille)


def suffixe():
    """Fin des noms de fichiers propres a un telescope ; vide pour le premier, dont les fichiers existent deja."""
    return '' if cle() == ANCIEN else '_' + cle()


def lire():
    """{'po', 'secondaire', 'primaire'} en px, ou None si ce telescope n'a pas encore ete appris."""
    t = donnees.lire(FICHIER, {})
    t = t.get(cle()) if isinstance(t, dict) else None
    try:
        if t['regle'] != REGLE:
            return None
        t = {c: float(t[c]) for c in REFERENCE}
        return t if all(100 < v < 1500 for v in t.values()) else None
    except (TypeError, KeyError, ValueError):
        return None


def ecrire(t):
    tout = donnees.lire(FICHIER, {})
    tout = tout if isinstance(tout, dict) else {}
    tout[cle()] = {**{c: round(float(t[c]), 1) for c in REFERENCE}, 'regle': REGLE}
    donnees.ecrire(FICHIER, tout)


def facteur(cible):
    t = lire()
    if cible == 'po' and not t:
        return 1.  # échelle neutre du détecteur, jamais une prédiction optique
    return (t or prevues())[cible] / REFERENCE[cible]


def facteur_seance(guide, cible):
    """Un clic ne modifie jamais le profil enregistré."""
    if cible == 'po':
        rayon = getattr(getattr(guide, 'flux', guide), 'rayon_po', None)
        return rayon / REFERENCE['po'] if rayon else facteur('po')
    r = getattr(guide, '_rayons_pointes', {}).get(cible)
    if not r and not lire():
        r = prevues(getattr(getattr(guide, 'flux', None), 'rayon_po', None))[cible]
    return r / REFERENCE[cible] if r else facteur(cible)


def prevues(po=None):
    """Avant l'apprentissage : primaire calcule avec F et D, secondaire a mi-chemin du porte-oculaire mesure.
    Simple depart de recherche, jamais une limite."""
    t = telescope.lire()
    p = t['diametre'] / 2 / (t['focale'] * telescope.RAD_PX)
    return {'primaire': p, 'secondaire': (p * po) ** .5 if po and po > p else p * 1.2}


def champs():
    """Demi-cotes des vues du reflet de l'OCAL (recherche, gros plan) et rayon maximal du disque sombre, en px.
    Le disque suit l'obstruction (40 % au plus), le reflet de l'OCAL grossit quand la focale raccourcit."""
    p = REFERENCE['primaire'] * facteur('primaire')
    return round(.62 * p), max(70, round(REFLET / telescope.lire()['focale'])), .48 * p


def _cercles(im, maxi, n=3):
    """Cercles clairs francs, du plus marque au moins marque : (x, y, r). Un telescope deregle a son primaire loin du centre,
    et un fond peu uniforme trompait la recherche par tache claire (balayage reel du 18/12 : 34 px, aucun bord trouve).
    Toutes les tailles jusqu'a maxi (porte-oculaire mesure), par bandes : aucune taille prevue ne limite la recherche."""
    g = cv2.resize(im, None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA).max(axis=2).astype('f')
    g = cv2.GaussianBlur(g, (0, 0), 1.)
    haut = np.percentile(g, 99)
    if haut < 12:
        return []
    g = np.clip(g * 255 / haut, 0, 255).astype('u1')
    out = []
    bornes = np.geomspace(PRIMAIRE_MINI, maxi, max(2, int(np.ceil(np.log(maxi / PRIMAIRE_MINI) / .4)) + 1))
    for a, b in zip(bornes[:-1], bornes[1:]):
        c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, 1, 2, param1=60, param2=12, minRadius=int(a / 8), maxRadius=int(b / 8) + 1)
        garde = []
        t = np.arange(0, 2 * np.pi, np.pi / 36)
        for x, y, r in () if c is None else c[0][:300]:      # clair dedans, sombre dehors : le vrai bord n'est pas toujours parmi les premiers
            u = [cv2.remap(g, (x + (r + d) * np.cos(t)).astype('f'), (y + (r + d) * np.sin(t)).astype('f'), cv2.INTER_LINEAR).ravel().astype('f') for d in (-1.5, 1.5)]
            part = float(np.mean(u[0] - u[1] > 8))
            if part >= .5:
                garde.append((part, float(x) * 8 + 3.5, float(y) * 8 + 3.5, float(r) * 8))
        out += [v[1:] for v in sorted(garde, reverse=True)[:n]]
    return out


def _primaire(im, x, y, r, clair=None, secteurs=44):
    """(x, y, r, nettete) du bord du primaire pres d'un cercle vu. Le bord entier d'abord, sinon sa partie visible.
    secteurs : moins de 44 sert seulement a reperer un primaire en partie cache, jamais a le mesurer."""
    for k in np.array([1., .98, 1.02]) * r / REFERENCE['primaire']:
        try:
            b = bord(im, x, y, k, 429.)
            return x + b[0] * k, y + b[1] * k, b[2] * k, b[3]
        except (ValueError, np.linalg.LinAlgError):
            continue
    clair = im.max(axis=2) if clair is None else clair
    m = clair
    k = r / REFERENCE['primaire']
    t, pos, secteur, _, contraste = BP.points_primaire(m[:, :, None], (x, y), k, REFERENCE['primaire'])
    for dr in (0., -4., 4., -8., 8.):       # cercle connu a quelques px pres : pattes et porte-oculaire cachent parfois un quart du bord
        r0 = REFERENCE['primaire'] + dr
        try:
            c, _, _ = BP.consensus(t, pos, secteur, r0)
            c, v, erreur = BP.consensus(t, pos, secteur, r0, c[:2], libre=True)
        except (ValueError, np.linalg.LinAlgError):
            continue
        if len(np.unique(secteur[v])) >= secteurs and max(erreur[:2]) <= (BP.ERREUR_MAX if secteurs >= 44 else .35):
            break
    else:
        raise ValueError('Bord du primaire incomplet')
    a, d = t[v][:, None], (pos[v][:, None] + np.array([-1., 1.])) * k
    q = cv2.remap(m, (x + np.cos(a) * d).astype('f'), (y + np.sin(a) * d).astype('f'), cv2.INTER_LINEAR)
    q = q.astype('f')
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


def candidats_po(im):
    """Recherche sur le champ utile du capteur, indépendante du tube."""
    h, w = im.shape[:2]
    maxi = min(w, h) / 2 * .96
    mini = .4 * REFERENCE['po']  # limite de résolution de bord_po
    if maxi <= mini:
        return
    # Amorce radiale de Claude. Affiner la dernière transition clair-sombre
    # sur son maximum de pente, puis confirmer sur les pixels d'origine.
    centre = w / 2, h / 2
    angles = np.arange(72)[:, None] * (np.pi / 36)
    r = np.arange(60., maxi, 2.)
    u, v = np.cos(angles), np.sin(angles)
    profils = cv2.remap(im, (centre[0]+u*r).astype('f'), (centre[1]+v*r).astype('f'),
                        cv2.INTER_LINEAR).mean(axis=2)
    d = -np.gradient(cv2.GaussianBlur(profils, (11,1), 1.5), axis=1)
    pics = (d > 6) & (d == cv2.dilate(d, np.ones((1, 9), 'u1')))
    ok = pics.any(axis=1)
    amorce = None
    if ok.sum() >= 58:
        distances = r[len(r)-1-pics[:, ::-1].argmax(axis=1)]
        A = np.column_stack((u, v, np.ones(72)))
        for _ in range(3):
            if ok.sum() < 44:
                break
            c = np.linalg.lstsq(A[ok], distances[ok], rcond=None)[0]
            erreur = abs(distances-A@c)
            ok &= erreur <= max(3., 3*np.median(erreur[ok]))
        if ok.sum() >= 44 and mini < c[2] < maxi:
            k = c[2] / REFERENCE['po']
            xy = np.array(centre) + c[:2]
            try:
                co, score, _ = bord_po(im, xy, k)
                amorce = (*map(float, xy + co[:2]*k), float(co[2]*k), float(score))
                yield amorce
            except (ValueError, np.linalg.LinAlgError):
                pass
    # Conserver aussi les bords sombres ou de polarité inverse.
    for b in porte_oculaire(im, mini, maxi):
        if not amorce or abs(amorce[2]-b[2]) > 4:
            yield b


def centre_po(flux, log):
    """Deux images concordantes avant la mesure fine et le verrouillage."""
    from flux_ocal import CP
    if getattr(flux, 'centre_verrouille', False):
        raise ValueError('Centre déjà verrouillé')
    F, E = CP + 'Focus', CP + 'Exposure'
    flux.put(F, 540)
    base, maxi = flux.base(), flux.plages[E]['max']
    precedent = []
    # Le porte-oculaire est le bord le plus proche, donc au focus le plus haut : plus bas, on lirait un miroir a sa place.
    for f in (540, 500, 580, 460, 620, 660, 700, 740, 780, 820, 860, 900):
        flux.put(F, f)
        for e in (min(base+3, maxi), base):
            flux.put(E, e)
            candidats = list(candidats_po(flux.brute()))
            # Un contour plus petit ne doit pas gagner si le bord extérieur
            # n'est visible que sur une des deux images.
            exterieur = max((a[2] for a in candidats + precedent), default=0.)
            communs = [a for a in candidats if a[2] >= exterieur - 4 and any(
                np.hypot(a[0]-b[0], a[1]-b[1]) < 4 and abs(a[2]-b[2]) < 4
                for b in precedent)]
            if communs:
                a = max(communs, key=lambda a: a[2])
                flux.rayon_po, flux.focus_po = a[2], f
                log('Porte-oculaire retrouve', [round(v, 2) for v in a])
                return a[:2]
            if candidats:
                precedent = candidats
    raise ValueError('Bord du porte-oculaire introuvable. Vérifie que l’OCAL est bien enfoncé.')


def primaire_entier(im, rayon, po):
    """(x, y, r) si le primaire repere cache est maintenant vu en entier, sinon None."""
    for x, y, r in _cercles(im, po * .97):
        if abs(r / rayon - 1) < .05:
            try:
                x, y, r, _ = _primaire(im, x, y, r)
            except (ValueError, np.linalg.LinAlgError):
                continue
            if abs(r / rayon - 1) < .03:
                return x, y, r
    return None


class Recherche:
    """Accumule les cercles vus, image apres image, puis choisit les trois bords."""

    def __init__(self, centre, po=None):
        """po : rayon du porte-oculaire deja mesure et confirme, ou None."""
        self.po = po
        self.centre, self.vus = tuple(centre), {c: [] for c in REFERENCE}
        self.images = 0
        self.caches = []                 # primaire vu en partie seulement : (r, nettete, focus, x, y, image)
        self.ovale = 0., None           # nettete, deformation du secondaire vue sur ce telescope
        self.p = prevues()['primaire']

    def echelles(self, cible='secondaire'):
        """Du primaire vu (sinon la limite du detecteur) au porte-oculaire vu (sinon le bord de l'image)."""
        p, po = self.meilleur('primaire'), self.po or max((a[0] for a in self.vus['po']), default=self.champ)
        petits = [a[0] for a in self.vus['primaire'] if p and a[1] > .5 * p[1]]
        a, b = max(.4, .97 * min(petits, default=0.) / REFERENCE[cible]), po * MIROIR_MAXI / REFERENCE[cible]
        if b <= a:
            return np.array([])
        return np.geomspace(a, b, max(2, int(np.ceil(np.log(b / a) / .025)) + 1))

    def ajouter(self, im, focus):
        self.images += 1
        self.champ = min(im.shape[:2]) / 2 * .96
        autre, clair = None, im.max(axis=2)
        for x, y, r in _cercles(im, (self.po or self.champ) * .97):
            try:
                x, y, r, q = _primaire(im, x, y, r, clair)
            except (ValueError, np.linalg.LinAlgError):
                self._cache(im, x, y, r, clair, focus)
                continue
            if self.po and r >= MIROIR_MAXI * self.po:
                continue
            self.vus['primaire'].append((float(r), float(q), focus, float(x), float(y), self.images))
            autre = autre or (x, y)
        p = self.primaire()
        autre = autre or (p and p[3:5])         # centre du primaire, voisin de celui du secondaire
        for x, y, r, q in candidats_po(im):
            self.vus['po'].append((r, q, focus, x, y, self.images))
        self._secondaire(im, focus, autre)
        po = self.porte_oculaire()
        if po:
            self.centre = po[3:5]

    def _cache(self, im, x, y, r, clair, focus):
        try:
            x, y, r, q = _primaire(im, x, y, r, clair, secteurs=32)
        except (ValueError, np.linalg.LinAlgError):
            return
        if not self.po or r < MIROIR_MAXI * self.po:
            self.caches.append((float(r), float(q), focus, float(x), float(y), self.images))

    def primaire_cache(self):
        """PrimaireCache si le secondaire est vu et le primaire seulement en partie (254/1200, 23/12), sinon None."""
        if self.primaire() or not self.po:
            return None
        for c in sorted(self.caches, key=lambda a: -a[1]):
            if len({b[5] for b in self.caches if abs(b[0] - c[0]) < .012 * c[0]}) < 2:
                continue
            s = self.meilleur('secondaire', c[0] * 1.01, self.po * MIROIR_MAXI)
            if s:
                return PrimaireCache(c, s, self.po, self.centre)
        return None

    def ajouter_secondaire(self, im, focus, autre):
        """Une image de plus pour le secondaire seul, les deux autres bords etant deja connus."""
        self.images += 1
        self.champ = min(im.shape[:2]) / 2 * .96
        self._secondaire(im, focus, autre)

    def _secondaire(self, im, focus, autre):
        for k in self.echelles('secondaire'):
            for c in (self.centre, autre) if autre else (self.centre,):
                try:
                    try:
                        d = {}
                        co, q, _, _ = contour_tissu(im, c, k, 429., diagnostic=d)
                        self.ovale = max(self.ovale, (q, d['ovale']), key=lambda v: v[0])
                    except ValueError:          # image du primaire contre le biseau : meme secours que mesure_ocal
                        ov = self.ovale[1] if self.ovale[1] is not None else (0., -4., 4.)[self.images % 3]
                        co, _, _, _, q = BP.entier(im, c, k, 'secondaire', 429., ov)
                    self.vus['secondaire'].append((float(co[2] * k), float(q), focus, c[0] + co[0] * k, c[1] + co[1] * k, self.images))
                    break
                except (ValueError, np.linalg.LinAlgError):
                    continue

    def meilleur(self, cible, bas=0., haut=1e9):
        """Le bord le plus franc, confirme sur au moins deux images differentes. (r, qualite, focus, x, y, image)"""
        v = sorted((a for a in self.vus[cible] if bas < a[0] < haut), key=lambda a: -a[1])
        for a in v:
            if len({b[5] for b in v if abs(b[0] - a[0]) < .012 * a[0]}) >= 2:
                return a
        return None

    def primaire(self):
        """Le bord clair le plus franc. F et D ne departagent que deux bords presque aussi nets : la mesure fait foi."""
        haut = self.po * MIROIR_MAXI if self.po else 1e9
        a = self.meilleur('primaire', 0., haut)
        b = self.meilleur('primaire', self.p * (1 - ECART_FD), min(haut, self.p * (1 + ECART_FD)))
        return b if b and b[1] >= .75 * a[1] else a

    def a_confirmer(self):
        """Secondaire bien plus net que celui retenu mais vu sur une seule image : a revoir avant de conclure. None sinon."""
        p = self.primaire()
        if not p:
            return None
        haut = self.po * MIROIR_MAXI if self.po else 1e9
        s = self.meilleur('secondaire', p[0] * 1.01, haut)
        z = max((a for a in self.vus['secondaire'] if p[0] * 1.01 < a[0] < haut and a[2] >= p[2]), key=lambda a: a[1], default=None)
        return z if z and (not s or z[1] > 1.5 * s[1]) else None

    def porte_oculaire(self):
        """Premier bord franc au-dela du secondaire : un reflet fixe, bien plus grand, est parfois plus net que lui."""
        p = self.primaire()
        s = p and self.meilleur('secondaire', p[0] * 1.01, self.po * MIROIR_MAXI if self.po else 1e9)
        if not p:
            return None
        if self.po:                 # deja mesure et confirme : rien a deviner
            return self.po, 1., 1000, *self.centre, 0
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
            if not p[0] * 1.01 < s[0] < (self.po or 1e9) * MIROIR_MAXI or not p[2] <= s[2] or confirme and len(vues) < 2:
                continue
            po = self.porte_oculaire() if self.po else self.meilleur('po', s[0] * 1.02)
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
        s = self.meilleur('secondaire', p[0] * 1.01, self.po * MIROIR_MAXI if self.po else 1e9)
        if s is None:
            raise ValueError('Bord du secondaire introuvable. Éclaire mieux le fond clair, bien uniforme.')
        po = self.porte_oculaire()
        if po is None:
            raise ValueError('Bord du porte-oculaire introuvable. Vérifie que l’OCAL est bien enfoncé.')
        if not p[2] <= s[2] <= po[2]:
            raise ValueError('Les trois bords se confondent : recommence avec une lumière plus uniforme.')
        return {'po': po[0], 'secondaire': s[0], 'primaire': p[0]}


class ApprentissageIncomplet(ValueError):
    """Le balayage a fini sans obtenir les trois bords."""


class PrimaireCache(ApprentissageIncomplet):
    """Secondaire vu, primaire en partie cache : la tranche du secondaire le masque d'un cote."""

    def __init__(self, c, s, po, centre):
        super().__init__('Bord du miroir primaire caché en partie : règle l’inclinaison du secondaire.')
        self.rayon, self.focus, self.po = c[0], c[2], po
        self.secondaire = s[3], s[4], s[0]
        self.ecart = float(np.hypot(s[3] - centre[0], s[4] - centre[1]))
        dx, dy = c[3] - s[3], c[4] - s[4]              # il est cache du cote vers lequel il est decale
        self.cote = ('à droite' if dx > 0 else 'à gauche') if abs(dx) >= abs(dy) else ('en bas' if dy > 0 else 'en haut')


def poses(flux):
    """Les quatre reglages (pose, gain) d'un balayage, tires de la lumiere du moment."""
    from flux_ocal import CP
    E, G = CP + 'Exposure', CP + 'Gain'
    base = flux.base()
    gain, maxi = flux.get(G), flux.plages[E]['max']
    return list(dict.fromkeys([(base, gain), (min(base + 1, maxi), gain), (min(base + 3, maxi), gain if base + 3 <= maxi else max(9, gain)),
                               (maxi, flux.plages[G]['max'])]))


def _confirmer_po(flux, centre, stop):
    """Le porte-oculaire deja mesure, affine au cercle deroule autour de sa mise au point. Il ne change que de 3 % au plus."""
    from flux_ocal import CP
    F, E = CP + 'Focus', CP + 'Exposure'
    f0, r0, best = flux.focus_po, flux.rayon_po, None
    maxi = flux.plages[E]['max']
    base = flux.base()
    for f in (f0 - 40, f0, f0 + 40):
        stop()
        flux.put(F, f)
        flux.put(E, min(base + 1, maxi))
        for a in DR.cercles(flux.brute(), centre, .9 * r0, 1.1 * r0, portee=24, n=3):
            if abs(a[1] / r0 - 1) < .03 and (best is None or a[0] > best[0]):
                best = a
    return (best[2:4], best[1]) if best else (centre, r0)


# Coupee le 23/12 : sur le XX14g reel, secondaire appris 458 px au lieu de 422. Les images du banc ne l'avaient pas montre.
RAPIDE = False


def rapide(flux, centre, stop, log, progression=lambda fait: None):
    """Porte-oculaire deja mesure. Le primaire est repere au cercle deroule, puis le secondaire cherche entre les deux.
    Rend {'po', 'secondaire', 'primaire'} en px, ou ValueError : le balayage complet prend alors le relais."""
    from flux_ocal import CP
    F, E, G = CP + 'Focus', CP + 'Exposure', CP + 'Gain'
    fpo = flux.focus_po
    if getattr(flux, 'centre_verrouille', False):
        c, po = tuple(flux.centre), flux.rayon_po
    else:
        c, po = _confirmer_po(flux, centre, stop)
    flux.put(F, 300)
    reglages = poses(flux)
    base, gain = reglages[0]
    focus = range(min(fpo, 500) // 40 * 40, 99, -80)
    vus = {}
    for i, f in enumerate(focus):
        progression(.5 * i / len(focus))
        stop()
        flux.put(F, f)
        flux.put(G, gain)
        flux.put(E, base)
        vus[f] = [a for a in DR.cercles(flux.brute(), c, PRIMAIRE_MINI, 1.05 * po) if a[1] < .95 * po]
    sommets = [max(p, key=lambda a: a[1]) for p in DR.pistes(vus)]
    if not sommets:
        raise ValueError('Primaire non repere')
    f, _, r0, x, y = max(sommets, key=lambda a: a[1])
    flux.put(F, f)
    px, py, pr, q = _primaire(flux.brute(), x, y, r0)
    r = Recherche(c, po)
    r.images = 2
    r.vus['primaire'] = [(float(pr), float(q), f, float(px), float(py), n) for n in (1, 2)]
    r.primaire = lambda: r.vus['primaire'][0]           # deja choisi : les images du secondaire n'y touchent pas
    haut = range(min(fpo, f + 240), f - 1, -40)          # plus loin que le porte-oculaire, plus pres que le primaire
    for i, g in enumerate(haut):
        progression(.5 + .5 * i / len(haut))
        flux.put(F, g)
        for e, gg in reglages[2::-1]:                    # le plus clair d’abord : le secondaire est dans la partie sombre
            stop()
            flux.put(G, gg)
            flux.put(E, e)
            r.ajouter_secondaire(flux.brute(), g, (px, py))
    for _ in range(2):
        z = r.a_confirmer()
        if not z:
            break
        for g in (z[2] - 15, z[2] + 15):
            stop()
            flux.put(F, max(100, min(900, g)))
            flux.put(G, gain)
            flux.put(E, min(base + 1, flux.plages[E]['max']))
            r.ajouter_secondaire(flux.brute(), g, (px, py))
    s = r.meilleur('secondaire', pr * 1.01, po * MIROIR_MAXI)
    if s is None or not f <= s[2] <= fpo:
        raise ValueError('Secondaire non trouve')
    if not getattr(flux, 'centre_verrouille', False):
        flux.centre, flux.rayon_po = c, po
    # Une seule image tres nette peut se tromper de quelques px : le milieu des bonnes mesures voisines (22/12).
    proches = [a[0] for a in r.vus['secondaire'] if a[1] >= .6 * s[1] and abs(a[0] - s[0]) < .02 * s[0]]
    return {'po': float(po), 'secondaire': float(np.median(proches)), 'primaire': float(pr)}


def apprendre(flux, centre, stop, log, progression=lambda fait: None, douter=False):
    """Balayage reel, du plus pres au plus loin. flux : camera ouverte ; stop() leve une exception si on arrete."""
    from flux_ocal import CP
    F, E, G = CP + 'Focus', CP + 'Exposure', CP + 'Gain'
    if douter:
        flux.rayon_po = None
    rayon = getattr(flux, 'rayon_po', None)
    if not douter and not rayon and not getattr(flux, 'centre_verrouille', False):
        try:                                # le porte-oculaire d'abord : il donne le centre et borne les deux miroirs
            centre = centre_po(flux, log)
            rayon = flux.rayon_po
        except ValueError as exc:
            log('Porte-oculaire pas encore vu, il sera cherche pendant le balayage', exc)
    if RAPIDE and rayon and not douter and getattr(flux, 'focus_po', None):
        try:
            t = rapide(flux, centre, stop, log, progression)
            log('Tailles apprises', telescope.cle(), {c: round(v, 1) for c, v in t.items()}, 'recherche rapide')
            return t
        except (ValueError, np.linalg.LinAlgError) as exc:
            log('Recherche rapide sans resultat, balayage complet', exc)
    r = Recherche(centre, rayon)
    libre = rayon and not getattr(flux, 'centre_verrouille', False)
    flux.put(F, 300)
    reglages = poses(flux)
    focus = list(range(900, 99, -40))
    vu = 0.
    for i, f in enumerate(focus):
        progression(i / len(focus))
        flux.put(F, f)
        for e, g in reglages:
            stop()
            flux.put(G, g)
            flux.put(E, e)
            r.ajouter(flux.brute(), f)
        p = r.primaire()
        # Le primaire est plus loin que le porte-oculaire, donc net plus bas : un cercle tres flou vu au-dessus n'arrete rien (22/12).
        if p and p[1] <= vu and f <= p[2] - 160 and p[2] < getattr(flux, 'focus_po', 900) and r.coherent():
            break                           # nettement passe le maximum (a 80, un premier bord flou arretait tout)
        vu = p[1] if p else 0.
    p = r.primaire()
    if p and abs(p[0] / r.p - 1) > ECART_FD:
        log('Primaire vu a %.0f px, F et D saisis en donnaient %.0f : la mesure fait foi' % (p[0], r.p))
    for _ in range(3):                      # secondaire net a une seule mise au point : le revoir la, sans rien demander
        z = r.a_confirmer()
        if not z:
            break
        log('Secondaire a confirmer', round(z[0]), 'focus', z[2])
        for f in (z[2], max(100, z[2] - 15), min(900, z[2] + 15)):
            flux.put(F, f)
            for e, g in reglages:
                stop()
                flux.put(G, g)
                flux.put(E, e)
                r.ajouter(flux.brute(), f)
            if not r.a_confirmer():
                break
    log('Tailles vues', {c: [(round(a[0]), round(a[1], 2), a[2]) for a in sorted(v, key=lambda a: -a[1])[:6]] for c, v in r.vus.items()})
    try:
        t = r.resultat()
    except ValueError as exc:
        cache = r.primaire_cache()
        if cache:
            log('Primaire cache en partie', cache.cote, 'secondaire', round(cache.secondaire[2]), 'po', round(cache.po))
            raise cache from exc
        if libre:                           # un miroir pris pour le porte-oculaire bloquerait tout : recommencer sans rien supposer
            log('Porte-oculaire remis en doute', round(rayon), exc)
            return apprendre(flux, centre, stop, log, progression, douter=True)
        raise ApprentissageIncomplet(str(exc)) from exc
    if not getattr(flux, 'centre_verrouille', False):
        flux.centre = r.centre              # amorce seulement, avant validation du PO
    log('Tailles apprises', telescope.cle(), {c: round(v, 1) for c, v in t.items()})
    return t
