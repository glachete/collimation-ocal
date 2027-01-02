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
import time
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
REGLE = 3       # tailles d'avant les trois methodes (25/12), parfois fausses : reapprises une fois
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


def distincts(primaire, secondaire, po):
    """Aucun miroir de la taille du porte-oculaire : sinon c'est un seul bord compte plusieurs fois."""
    return max(primaire, secondaire) < MIROIR_MAXI * po


def lire():
    """{'po', 'secondaire', 'primaire'} en px, ou None si ce telescope n'a pas encore ete appris."""
    t = donnees.lire(FICHIER, {})
    t = t.get(cle()) if isinstance(t, dict) else None
    try:
        if t['regle'] != REGLE:
            return None
        t = {c: float(t[c]) for c in REFERENCE}
        return t if all(100 < v < 1500 for v in t.values()) and distincts(t['primaire'], t['secondaire'], t['po']) else None
    except (TypeError, KeyError, ValueError):
        return None


def ecrire(t):
    tout = donnees.lire(FICHIER, {})
    tout = tout if isinstance(tout, dict) else {}
    vu = po_vu()
    tout[cle()] = {**{c: round(float(t[c]), 1) for c in REFERENCE}, 'regle': REGLE, **({'po_vu': vu} if vu else {})}
    donnees.ecrire(FICHIER, tout)


def po_vu():
    """Rayon du porte-oculaire accepte par l'utilisateur pour ce telescope, ou 0 (01/01)."""
    t = donnees.lire(FICHIER, {})
    t = t.get(cle()) if isinstance(t, dict) else None
    v = t.get('po_vu') if isinstance(t, dict) else None
    return float(v) if isinstance(v, (int, float)) and v > 1 else 0.


def po_accepte(rayon, accepte):
    """Meme cercle que celui accepte ? Au-dela de 5 %, un autre bord a pu prendre sa place : la question revient."""
    return bool(accepte) and abs(rayon - accepte) <= .05 * accepte + 1e-6      # 5 % juste compris, malgre l'arrondi


def noter_po_vu(rayon):
    """Sans tailles gardees (apprentissage incomplet), rien a noter : la question revient au lancement suivant."""
    tout = donnees.lire(FICHIER, {})
    if lire():
        tout[cle()]['po_vu'] = round(float(rayon), 1)
        donnees.ecrire(FICHIER, tout)


def douter():
    """Miroirs lus sur un seul bord : les tailles servent encore a cette seance, puis sont reapprises au prochain lancement (31/12)."""
    tout = donnees.lire(FICHIER, {})
    if isinstance(tout, dict) and isinstance(tout.get(cle()), dict):
        tout[cle()]['douteux'] = True
        donnees.ecrire(FICHIER, tout)


def douteux():
    t = donnees.lire(FICHIER, {})
    t = t.get(cle()) if isinstance(t, dict) else None
    return isinstance(t, dict) and t.get('douteux') is True


def corriger_po(rayon):
    """Le porte-oculaire mesuré remplace une taille gardée fausse ; sinon la même recherche perdue revient à chaque lancement (28/12)."""
    t = lire()
    if not t or abs(rayon / t['po'] - 1) < .01 or not distincts(t['primaire'], t['secondaire'], rayon):
        return False
    bords = lire_bords((0., 0.))
    ecrire({**t, 'po': rayon})
    ecrire_bords(bords, (0., 0.))
    return True


def ecrire_bords(bords, centre):
    """Place des deux miroirs par rapport au porte-oculaire : dit seulement où regarder au lancement suivant, tout est remesuré."""
    tout = donnees.lire(FICHIER, {})
    if bords and isinstance(tout, dict) and isinstance(tout.get(cle()), dict):
        tout[cle()]['bords'] = {c: [round(float(b[0] - centre[0]), 1), round(float(b[1] - centre[1]), 1), round(float(b[2]), 1), int(b[3])]
                                for c, b in bords.items()}
        donnees.ecrire(FICHIER, tout)


def lire_bords(centre):
    """{'secondaire', 'primaire'} : [x, y, rayon, focus], ou {} si rien n'est gardé ou si une taille ne colle plus."""
    t, tout = lire(), donnees.lire(FICHIER, {})
    try:
        b = {c: [float(v) for v in tout[cle()]['bords'][c]] for c in ('secondaire', 'primaire')}
        if t and all(len(v) == 4 and np.isfinite(v).all() and abs(v[2] / t[c] - 1) < .03 and 100 <= v[3] <= 900 for c, v in b.items()):
            return {c: [v[0] + centre[0], v[1] + centre[1], v[2], int(v[3])] for c, v in b.items()}
    except (TypeError, KeyError, ValueError):
        pass
    return {}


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
    t = telescope.pour_calcul()
    p = t['diametre'] / 2 / (t['focale'] * telescope.RAD_PX)
    return {'primaire': p, 'secondaire': (p * po) ** .5 if po and po > p else p * 1.2}


def champs():
    """Demi-cotes des vues du reflet de l'OCAL (recherche, gros plan) et rayon maximal du disque sombre, en px.
    Le disque suit l'obstruction (40 % au plus), le reflet de l'OCAL grossit quand la focale raccourcit."""
    p = REFERENCE['primaire'] * facteur('primaire')
    return round(.62 * p), max(70, round(REFLET / telescope.pour_calcul()['focale'])), .48 * p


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


def _primaire(im, x, y, r, clair=None):
    """(x, y, r, nettete) du bord du primaire pres d'un cercle vu. Le bord entier d'abord, sinon sa partie visible."""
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
        if len(np.unique(secteur[v])) >= 44 and max(erreur[:2]) <= BP.ERREUR_MAX:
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


FOCUS_PO = (540, 500, 580, 460, 620, 660, 700, 740, 780, 820, 860, 900, 380, 340)
NETTETE_PO = .10            # en dessous, un cercle seul est montre, pas retenu. Regle sur nos images, a confirmer sur d'autres tubes


def suites_po(vus):
    """Un meme bord suivi d'une mise au point a la voisine. vus : (focus, pose, (x, y, r, nettete)).
    Une image ne donne qu'une voix par bord : lu deux fois sur la meme, il ne commence pas une suite a lui, qui oublierait
    les mises au point basses et ferait passer un miroir (555ac6ff3e, 01/01)."""
    suites = []
    for f, e, c in sorted(vus, key=lambda v: (v[0], v[1], v[2][2])):
        proches = []
        for s in suites:
            f0, _, c0 = s[-1]
            if (f - f0 <= 120 and abs(c[2] / c0[2] - 1) < .015 + .0005 * (f - f0)
                    and np.hypot(c[0] - c0[0], c[1] - c0[1]) < .02 * c0[2]):
                proches.append((abs(c[2] - c0[2]), len(proches), s))
        if proches:
            s = min(proches)[2]
            if all(v[:2] != (f, e) for v in s):
                s.append((f, e, c))
        else:
            suites.append([(f, e, c)])
    return suites


def juger_po(vus):
    """(bord a retenir ou None, bord a montrer ou None), chacun (focus, pose, (x, y, r, nettete)). Ni F ni D ici.
    Le porte-oculaire est le bord le plus proche : un bord plus net aux focus bas est un miroir. Vu en bas seulement, on ne sait pas."""
    surs, faibles = [], []
    for s in suites_po(vus):
        bas = [v[2][3] for v in s if v[0] <= 400]
        haut = [v[2][3] for v in s if v[0] >= 460]
        if bas and haut and max(bas) > 1.1 * max(haut):
            continue
        (surs if haut and len(s) >= 2 else faibles).append(max(s, key=lambda v: v[2][3]))
    nets = [v for v in surs if v[2][3] >= NETTETE_PO]
    if len(nets) == 1:                          # une trace a peine visible a cote ne fait pas un concurrent
        return nets[0], None
    montre = max(nets or surs or faibles, key=lambda v: (500 <= v[0] <= 620, v[2][3]), default=None)
    return None, montre


def centre_po(flux, log, stop=lambda: None):
    """Porte-oculaire cherche sur tout le champ : toutes les mises au point, puis comparaison (releve du 01/01 sur 16 series).
    S'arreter au premier cercle faisait retenir un miroir. Un seul bord net est retenu, sinon il est propose a l'utilisateur."""
    from flux_ocal import CP
    if getattr(flux, 'centre_verrouille', False):
        raise ValueError('Centre déjà verrouillé')
    F, E = CP + 'Focus', CP + 'Exposure'
    flux.put(F, FOCUS_PO[0])
    base, limites = flux.base(), flux.plages[E]
    poses = sorted({min(limites['max'], max(limites['min'], v)) for v in (base + 3, base, base - 2)})
    vus = []
    for f in FOCUS_PO:
        flux.put(F, f)
        for e in poses:
            stop()
            flux.put(E, e)
            vus += [(f, e, tuple(a)) for a in candidats_po(flux.brute())]
    retenu, montre = juger_po(vus)
    log('Porte-oculaire sur tout le champ', len(vus), 'cercles, retenu', retenu, 'a montrer', montre)
    if retenu:
        f, e, a = retenu
        flux.put(F, f)
        flux.put(E, e)
        flux.rayon_po, flux.focus_po = a[2], f
        return a[:2]
    if montre:
        f, _, a = montre
        flux.proposes = {**(getattr(flux, 'proposes', None) or {}), 'po': [*a[:3], f]}
        flux.focus_nets = {**(getattr(flux, 'focus_nets', None) or {}), 'po': f}
    raise ValueError('Bord du porte-oculaire introuvable. Vérifie que l’OCAL est bien enfoncé.')


class Recherche:
    """Accumule les cercles vus, image apres image, puis choisit les trois bords."""

    def __init__(self, centre, po=None):
        """po : rayon du porte-oculaire deja mesure et confirme, ou None."""
        self.po = po
        self.centre, self.vus = tuple(centre), {c: [] for c in REFERENCE}
        self.images = 0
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
        if not telescope.plausible(telescope.lire()):
            return a                    # F ou D faux : la mesure seule
        b = self.meilleur('primaire', self.p * (1 - ECART_FD), min(haut, self.p * (1 + ECART_FD)))
        return b if b and b[1] >= .75 * a[1] else a

    def porte_oculaire(self):
        """Premier bord franc au-dela du secondaire : un reflet fixe, bien plus grand, est parfois plus net que lui."""
        p = self.primaire()
        s = p and self.meilleur('secondaire', p[0] * 1.01, self.po * MIROIR_MAXI if self.po else 1e9)
        if not p:
            return None
        if self.po:                 # deja mesure et confirme : rien a deviner
            return self.po, 1., 1000, *self.centre, 0
        bas = (s or p)[0] / MIROIR_MAXI
        net = self.meilleur('po', bas)
        while net:
            plus_petit = self.meilleur('po', bas, net[0] * .95)
            if not plus_petit or plus_petit[1] < net[1] / 3:
                return net
            net = plus_petit

    def trio(self, confirme=True):
        """(primaire, secondaire, po) : le secondaire le plus franc qui tient entre les deux autres, en taille et en mise au point.
        Les faux bords plus grands que le porte-oculaire cachaient le vrai (rapport d'un 254/1200, 20/12)."""
        p = self.primaire()
        for s in sorted(self.vus['secondaire'], key=lambda a: -a[1]) if p else ():
            vues = {b[5] for b in self.vus['secondaire'] if abs(b[0] - s[0]) < .012 * s[0]}
            if not p[0] * 1.01 < s[0] < (self.po or 1e9) * MIROIR_MAXI or not p[2] <= s[2] or confirme and len(vues) < 2:
                continue
            po = self.porte_oculaire() if self.po else self.meilleur('po', s[0] / MIROIR_MAXI)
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
        if not p[2] <= s[2] <= po[2] or not distincts(p[0], s[0], po[0]):
            raise ValueError('Les trois bords se confondent : recommence avec une lumière plus uniforme.')
        return {'po': po[0], 'secondaire': s[0], 'primaire': p[0]}


class ApprentissageIncomplet(ValueError):
    """Le balayage a fini sans obtenir les trois bords."""

    def __init__(self, texte, bords=None):
        super().__init__(texte)
        self.bords = bords or {}
        self.manquent = [c for c in REFERENCE if not self.bords.get(c)]


def poses(flux):
    """Les quatre reglages (pose, gain) d'un balayage, tires de la lumiere du moment."""
    from flux_ocal import CP
    E, G = CP + 'Exposure', CP + 'Gain'
    base = flux.base()
    gain, maxi = flux.get(G), flux.plages[E]['max']
    return list(dict.fromkeys([(base, gain), (min(base + 1, maxi), gain), (min(base + 3, maxi), gain if base + 3 <= maxi else max(9, gain)),
                               (maxi, flux.plages[G]['max'])]))


ECART_LUMIERE = 1.4         # en dessous, le soir qui tombe ou un nuage : la recherche s'en arrange


class LumiereInstable(ValueError):
    """La lumiere a coupe ou change pendant une recherche : ce qui n'a pas ete vu ne prouve rien."""


def lumiere_changee(flux):
    """Fond clair relu aux reglages du depart. Rend son niveau s'il a franchement change, sinon None."""
    repere = getattr(flux, 'repere_lumiere', None)
    if not repere:
        return None
    from flux_ocal import CP
    for nom, v in zip(('Gain', 'Brightness', 'Exposure'), (repere[0][1], repere[0][2], repere[0][0])):
        flux.put(CP + nom, v)
    n = flux.niveau()
    return n if franche(n, repere[1]) else None


def franche(n, avant):
    return not avant / ECART_LUMIERE <= n <= avant * ECART_LUMIERE or n >= 253 > 250 >= avant


def attendre_lumiere(flux, stop, dire, log, heure=time.monotonic):
    """Pause jusqu'a une lumiere utilisable : revenue comme avant, ou stable autrement. Presque noire, deux minutes lui sont laissees."""
    avant = flux.repere_lumiere[1]
    log('Lumiere changee pendant la recherche, pause', round(avant))
    dire('La lumière a changé. Ne touche à rien : je reprends dès qu’elle est stable.')
    debut, vus = heure(), []
    while True:
        stop()
        n, t = flux.niveau(), heure()
        vus.append((t, n))
        recents = [v for u, v in vus if t - u <= 6]
        stable = max(recents) <= 1.15 * min(recents) + 2
        if stable and t - debut >= 3 and not franche(n, avant) and all(not franche(v, avant) for u, v in vus if t - u <= 3):
            break
        if stable and t - debut >= 6 and (n >= 25 or t - debut > 120):
            break
        time.sleep(.2)
    log('Lumiere stable, reprise', round(n))


def po_en_premier(flux, log, stop):
    """Le porte-oculaire d'abord (accord de l'utilisateur, 01/01/2027) : il donne le centre et borne les deux miroirs, au lieu d'etre
    devine dans la meme image qu'eux. Seulement s'il est seul et net. Sinon rien n'est retenu et la recherche reste celle d'avant."""
    avant = flux.centre
    try:
        flux.centre = tuple(map(float, centre_po(flux, log, stop)))
        if lumiere_changee(flux) is not None:
            raise ValueError('lumiere changee')
        flux.po_trouve = True
    except ValueError as exc:
        flux.centre, flux.po_trouve, flux.rayon_po = avant, False, None
        log('Porte-oculaire pas retenu en premier', exc)
    return flux.po_trouve


def contient(grand, petit):
    """Le porte-oculaire entoure les miroirs et il est le plus proche, donc net au moins aussi haut (a deux pas pres). grand est confirme par deux
    methodes. Cas reel du 02/01/2027 : secondaire net a 535, retenu seul, le porte-oculaire bien visible autour."""
    return bool(grand and petit and petit[2] < .93 * grand[2] and grand[3] >= petit[3] - 80
                and np.hypot(grand[0] - petit[0], grand[1] - petit[1]) < .25 * grand[2])


def balayer(flux, stop, progression=lambda fait: None, pile=None):
    """Images de toutes les mises au point, du plus pres au plus loin, fusionnees pour la recherche des bords.
    Toujours toute la plage de la camera (utilisateur, 02/01/2027). pile : second essai, avec la lumiere du moment."""
    from flux_ocal import CP
    import methodes
    F, E, G = CP + 'Focus', CP + 'Exposure', CP + 'Gain'
    if pile:
        pile._p.clear()                         # lectures des anciennes images
    else:
        pile = methodes.Pile()
    flux.put(F, 300)
    reglages = poses(flux)
    focus = [f for f in range(900, 99, -40) if flux.plages[F]['min'] <= f <= flux.plages[F]['max']]
    diag = getattr(flux, 'diag_cible', None)
    for i, f in enumerate(focus):
        debut = time.monotonic()
        progression(i / len(focus))
        flux.put(F, f)
        images = []
        for e, g in reglages:
            stop()
            flux.put(G, g)
            flux.put(E, e)
            im = flux.brute()
            h, w = im.shape[:2]
            c = min(h, w)
            pile.origine = (w - c) // 2, (h - c) // 2
            images.append(im[pile.origine[1]:pile.origine[1] + c, pile.origine[0]:pile.origine[0] + c].copy())
        if diag:
            diag.duree('acquisition_s', time.monotonic()-debut)
            if i in (len(focus)//4, len(focus)//2):
                j = min(2 if i == len(focus)//4 else 1, len(images)-1)
                diag.image('po', images[j], (f, *reglages[j], getattr(flux,'lum',None)), pile.origine, 'balayage')
        debut = time.monotonic()
        pile.ajouter(f, images)
        if diag:
            diag.duree('analyse_s', time.monotonic()-debut)
    return pile


def apprendre(flux, centre, stop, log, progression=lambda fait: None, dire=lambda texte: None):
    """Un balayage, puis trois methodes par bord, chacune dans son ordre (trois_methodes.py, utilisateur, 25/12).
    Un bord que deux methodes ne confirment pas n'est pas devine : ApprentissageIncomplet dit lesquels montrer a la main."""
    import trois_methodes as TM
    trouve = getattr(flux, 'po_trouve', False) and not getattr(flux, 'po_pointe', False)
    pile = getattr(flux, 'pile_bords', None)            # porte-oculaire montre entre-temps : memes images
    if pile is None:
        for _ in range(3):
            pile = flux.pile_bords = balayer(flux, stop, lambda fait: progression(.75 * fait))
            if lumiere_changee(flux) is None:
                break
            attendre_lumiere(flux, stop, dire, log)         # images prises sous deux lumieres : toutes reprises
        else:
            flux.pile_bords = None
            raise LumiereInstable('La lumière a changé pendant la mesure.')
    ox, oy = pile.origine
    montre = getattr(flux, 'po_pointe', False) or getattr(flux, 'centre_verrouille', False) or trouve
    po = [flux.centre[0] - ox, flux.centre[1] - oy, flux.rayon_po, flux.focus_po if trouve else 0] if montre and getattr(flux, 'rayon_po', None) else None
    diag = getattr(flux, 'diag_cible', None)
    debut = time.monotonic()
    r = TM.Recherche(pile, stop, log, lambda fait: progression(.75 + .25 * fait))
    t = r.trois(po)
    if trouve and not all(t.values()):                  # les miroirs ne vont pas avec lui : relus sans lui, sur les memes images
        seuls = r.trois()
        if all(seuls.values()) and not r.doute:
            log('Porte-oculaire du premier passage écarté', po, seuls['po'])
            t, po, montre, flux.po_trouve = seuls, None, False, False
        elif contient(seuls['po'], po):                 # c'etait un miroir : le vrai bord est autour, meme s'il manque un miroir
            log('Le premier passage avait pris un miroir pour le porte-oculaire', po, seuls['po'])
            t, po = seuls, seuls['po']
            flux.centre, flux.rayon_po, flux.focus_po = (float(po[0] + ox), float(po[1] + oy)), float(po[2]), int(po[3])
            r.doute = False
        elif not seuls['po'] and contient(r.proposes.get('po'), po):        # une seule methode le voit autour : montre, jamais retenu
            log('Premier passage douteux, bord plus grand à montrer', po, r.proposes['po'])
            t, po, montre, flux.po_trouve, flux.rayon_po = seuls, None, False, False, None
        else:
            r.doute = False
            t = r.trois(po)
    if diag:
        diag.duree('analyse_s', time.monotonic()-debut)
    if not all(t.values()) and not r.doute:             # un seul nouvel essai avant de demander a l'utilisateur (25/12)
        log('Second essai pour', [c for c in t if not t[c]])
        if not getattr(pile, 'refaite', False):         # images reprises une fois ; porte-oculaire montre ensuite : memes images
            balayer(flux, stop, lambda fait: progression(.6 * fait), pile)
            pile.refaite = True
        debut = time.monotonic()
        avant, r = r, TM.Recherche(pile, stop, log, lambda fait: progression(.6 + .4 * fait), True)
        t = r.completer(t, avant, po)
        if diag:
            diag.duree('analyse_s', time.monotonic()-debut)
    flux.focus_nets = r.nets()
    flux.proposes = {c: [b[0] + ox, b[1] + oy, *b[2:]] for c, b in r.proposes.items()}      # a montrer, jamais retenus seuls
    flux.focus_nets.update({c: int(b[3]) for c, b in flux.proposes.items()})
    log('Bords proposes sans confirmation', flux.proposes)
    t = {c: b and [b[0] + ox, b[1] + oy, *b[2:]] for c, b in t.items()}
    log('Bords par trois methodes', t)
    flux.bords_connus = {c: b for c, b in t.items() if b and c != 'po'}      # suivis ensuite tout pres (bord_connu.py)
    if t['po'] and not montre:
        flux.centre, flux.rayon_po, flux.focus_po = tuple(map(float, t['po'][:2])), float(t['po'][2]), int(t['po'][3])
    manquent = [c for c in t if not t[c]]
    if manquent:
        raise ApprentissageIncomplet('Bords non confirmes : ' + ', '.join(manquent), t)
    flux.pile_bords = None
    r = {c: float(b[2]) for c, b in t.items()}
    log('Tailles apprises', telescope.cle(), {c: round(v, 1) for c, v in r.items()})
    return r
