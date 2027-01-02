"""Étapes 1 à 3 OCAL. Une cible nette par passage, sans commande de vis."""
from dataclasses import dataclass, replace
import itertools
import math
import re
import time
import numpy as np
import cv2
from flux_ocal import BordAbsent, ContourIllisible
from focus_ocal import bord_po, pic_encadre
from cercle_bleu import bord, affiner_pic
from secondaire import contour, contour_tissu, dernier_pic
import bord_connu as BC
import bord_partiel as BP
import donnees
import tailles
import capture_ocal


# Échelle des modèles d'origine, en pixels capteur. Ne pas la confondre
# avec le rayon optique de la séance ni avec le zoom de l'écran.
R_MODELE = 429.
PO_VISE = 672       # marque de guidage.EO_PO, jamais une taille


def _amorce(vert, rouge, facteur=1.):
    # facteur : taille du secondaire de ce telescope / celle du modele ; tout est ramene au modele.
    # Après recalage, le rouge peut désigner l'un ou l'autre miroir.
    # Les plages se chevauchent. Ne jamais en déduire un rayon secondaire.
    # Le modèle amorce la recherche, puis le passage secondaire mesure le vert.
    sur_po = vert == PO_VISE        # secondaire pas encore mesuré
    rs = R_MODELE if sur_po else vert / facteur
    if not np.isfinite(rs) or not .80*R_MODELE <= rs <= 1.20*R_MODELE:
        raise ValueError(f'Rayon initial du secondaire hors plage ({rs:g} px). '
                         'Vérifie le rayon du cercle sur le secondaire et le cadrage.')
    return rs, sur_po


@dataclass(frozen=True)
class Contexte:
    x: float
    y: float
    echelle: float
    angle_deg: float
    cible: str
    rayon_secondaire: float = R_MODELE
    forme: tuple = ()
    focus: int | None = None
    exposition: int | None = None
    sans_frontale: bool = False
    rayon_fixe: bool = False  # compatibilité des anciens fichiers de séance
    niveau_bord: float | None = None  # médiane du biseau à la validation du rayon
    gain: int | None = None           # curseurs retenus avec l'exposition
    luminosite: int = 32
    rayon_mesure: float | None = None  # rayon du bord visé, validé bord entier
    rigide: bool = False  # primaire en partie cache : cercle porte par la partie visible
    direct: bool = False  # flux du capteur : OcalQt n'y dessine aucun cercle
    facteur: float = 1.  # taille du bord vise sur ce telescope / taille de reference (tailles.py) ; rayons ramenes au modele
    pointe: tuple = ()  # départ de recherche relatif au PO, en pixels de l’image
    vert_reference: float = 0.  # rayon virtuel à contrôler à la reprise
    plafond: float = 0.  # rayon du contour englobant confirmé, en pixels capteur
    connu: bool = False  # cercle confirmé par deux méthodes ou montré : lu tout près, bord_connu.py (26/12)
    signe: int = 0  # sens du contraste de ce bord, retenu à sa mise au point
    ovale: float | None = None  # déformation du secondaire de ce télescope, mesurée puis gardée pour la séance

    rayon_montre: float | None = None  # indication en pixels capteur, jamais une mesure

    @property
    def montre(self):
        return self.rayon_montre is not None


# Bande provisoire, symétrique en rapport de lumière. Les variations observées
# de 50 à 60 % ont déplacé la hauteur mesurée de plus d'un pixel.
RAPPORT_BORD = 1.22


# Niveau utile sur le bord visé (0 à 255) : ni noyé dans le noir, ni brûlé. Propre au capteur, pas au lieu.
UTILE = 20., 235.


def niveau_bord(im, centre, echelle, cible, rayon):
    """Lumière reçue par le bord visé, même flou : médiane, par secteur de 5°, du maximum autour du rayon attendu."""
    a0, a1, r0, r1 = (0, 360, 645, 702) if cible == 'po' else (0, 185, rayon-30, rayon+30)
    r = np.arange(r0, r1, 1.)
    t = np.deg2rad(np.arange(a0, a1, .5))[:, None]
    p = cv2.remap(im, (centre[0]+np.cos(t)*r*echelle).astype('f'),
                  (centre[1]+np.sin(t)*r*echelle).astype('f'), cv2.INTER_LINEAR).mean(axis=2)
    p = np.median(p.reshape(-1, 10, len(r)), axis=1)
    return float(np.median(cv2.GaussianBlur(p.astype('f'), (7, 1), 2).max(axis=1)))


def poses_du_bord(flux, depart, regler, niveau, log):
    """Réglages à essayer, du plus prometteur au moins prometteur, choisis sur la lumière reçue par le bord.
    Au départ de chaque séance. Toute l'échelle des curseurs est parcourue avant d'abandonner ; seuls les
    réglages où le bord est noyé ou brûlé sont sautés."""
    ech = flux.echelle()
    i = min(range(len(ech)), key=lambda j: (ech[j][0] != depart[0], abs(ech[j][1]-depart[1]), abs(ech[j][2]-depart[2])))
    lus = {}

    def lu(j):
        if j not in lus:
            regler(ech[j])
            lus[j] = niveau()
        return lus[j]

    # Se placer d'abord dans la bande utile : la première idée peut être fausse sous un autre ciel.
    while lu(i) < UTILE[0] and i+1 < len(ech):
        i += 1
    while lu(i) > UTILE[1] and i > 0:
        i -= 1
    log('Lumière sur le bord', {ech[j]: round(v) for j, v in sorted(lus.items())}, 'première pose', ech[i])
    for j in sorted(range(len(ech)), key=lambda j: (abs(j-i), j > i)):
        if UTILE[0] <= lu(j) <= UTILE[1]:
            yield ech[j]


def _comparable(niveau, reference):
    return 0 < reference / RAPPORT_BORD <= niveau <= reference * RAPPORT_BORD


def _pose_bord(ctx, lire, changer, flux, G):
    """Retrouver le signal initial sans utiliser le déplacement du miroir comme critère."""
    reference = ctx.niveau_bord
    if reference is None:
        return ctx
    libre = replace(ctx, niveau_bord=None, rayon_fixe=False)
    niveaux = {}
    E, gain = G.E, G.GAIN
    pe, pg = flux.plages[E], flux.plages[gain]
    # Échelle monotone. N'augmenter le gain qu'à la pose maximale.
    reglages = [(e, pg['min']) for e in range(pe['min'], pe['max']+1)]
    reglages.extend((pe['max'], g) for g in range(pg['min']+1, pg['max']+1))
    depart = reglages.index((ctx.exposition, flux.get(gain) if ctx.exposition == pe['max'] else pg['min']))

    def sonder(i):
        e, g = reglages[i]
        if e < pe['max']:
            changer(gain, g)
        changer(E, e)
        if e == pe['max']:
            changer(gain, g)
        for _ in range(2):
            m = mesure_etapes(lire(), libre)
            if m is not None:
                G.log('Signal secondaire', e, g, m['niveau_bord'], 'référence', reference)
                niveaux[i] = m['niveau_bord']
                return niveaux[i]
        return None

    v = sonder(depart)
    if v is not None and _comparable(v, reference):
        return ctx
    directions = (1, -1) if v is None else ((-1,) if v > reference else (1,))
    for sens in directions:
        i = depart + sens
        while 0 <= i < len(reglages):
            niveau = sonder(i)
            if niveau is not None:
                if _comparable(niveau, reference):
                    return replace(ctx, exposition=reglages[i][0])
                if (niveau-reference)*sens > 0:
                    break  # le signal de référence est entre deux crans
            i += sens
    # Le signal peut tomber entre deux crans. Reprendre le plus proche
    # en rapport de lumière et confirmer sur une trame fraîche à rayon libre.
    def distance(i):
        niveau = niveaux[i]
        return abs(math.log(max(niveau, 1.e-6)/reference))

    for i in sorted(niveaux, key=distance):
        niveau = sonder(i)
        if niveau is not None:
            G.log('Pose la plus proche', reglages[i], 'niveau confirmé', niveau)
            return replace(libre, exposition=reglages[i][0], niveau_bord=niveau)
    raise BordAbsent('Aucun contour du secondaire mesurable à la reprise.')


def _mesurer(im, ctx):
    if im is None or im.ndim != 3 or im.shape[2] != 3 or im.dtype != np.uint8:
        raise ValueError('Image invalide')
    if ctx.forme and im.shape != ctx.forme:
        raise ValueError('Cadrage modifié')
    if ctx.angle_deg is None or not np.isfinite([ctx.x, ctx.y, ctx.angle_deg,
                                                ctx.echelle, ctx.rayon_secondaire]).all():
        raise ValueError('Orientation ou référence absente')
    x, y, s = ctx.x, ctx.y, ctx.echelle*ctx.facteur
    if ctx.cible == 'po':
        co,score,n = bord_po(im,(x,y),s)
        return {'po': tuple(co*ctx.facteur), 'qualite': n/72},score
    if ctx.direct and ctx.pointe:
        # Un déplacement de la fenêtre n'est jamais un déplacement de la référence.
        u,v = ctx.pointe
        if ctx.connu:
            return _mesurer_connu(im, ctx)
        local = replace(ctx, x=x+u, y=y+v, pointe=(), rigide=ctx.cible=='primaire' or ctx.rigide)
        mesure, score = _mesurer(im, local)
        dx,dy,r = mesure[ctx.cible]
        a = math.radians(ctx.angle_deg)
        mesure[ctx.cible] = (dx+(u*math.cos(a)+v*math.sin(a))/ctx.echelle,
                             dy+(-u*math.sin(a)+v*math.cos(a))/ctx.echelle,r)
        return mesure, score
    if ctx.direct and ctx.cible=='primaire' and ctx.rigide:
        # Pas de contrôle de marge basé sur un secondaire fictif.
        rayon = ctx.rayon_mesure or tailles.REFERENCE['primaire']
        co, vus, niveau, _, score = BP.premier(im, (x,y), s, None, attendu=rayon,
                                              confirme=ctx.rayon_mesure is not None)
        dx,dy,r = co*ctx.facteur
        if niveau >= 250 or (ctx.plafond and r >= ctx.plafond):
            raise ValueError('Bord du primaire saturé ou hors champ')
        a = math.radians(ctx.angle_deg)
        return dict(secondaire=None, primaire=(dx*math.cos(a)+dy*math.sin(a),
                    -dx*math.sin(a)+dy*math.cos(a),r), qualite=len(vus)/72), float(score)
    facteur = ctx.rayon_secondaire / R_MODELE
    if facteur <= 0 or s < .4 or ctx.rayon_secondaire*s < 160:
        raise ValueError('Zoom ou rayon secondaire insuffisant')
    if min(x,y,im.shape[1]-x,im.shape[0]-y) < 470*facteur*s:
        raise ValueError('Champ tronqué ou zoom insuffisant')
    # Un cercle logiciel peut produire un ajustement quasi parfait sur 36 secteurs.
    largeur = round(470*facteur*s)
    p = cv2.warpPolar(im,(largeur,180),(float(x),float(y)),largeur,cv2.INTER_LINEAR)
    lo,hi = (389,469) if ctx.cible=='secondaire' else (324,403)
    bande = p[:,round(lo*facteur*s):round(hi*facteur*s)]
    couleur = (np.ptp(bande,axis=2)>55) & (bande.max(axis=2)>150)
    # En flux direct, seul le liseré coloré du reflet du primaire déclencherait ce refus (16/12, reflet décalé).
    if not ctx.direct and couleur.mean(axis=0).max()>.35:
        raise ValueError('Cercle logiciel sur le bord à mesurer')
    tissu = ctx.sans_frontale and ctx.cible == "secondaire"
    if tissu:
        d = {}
        try:
            dxyr, score, n, erreur = contour_tissu(im, (x, y), s, ctx.rayon_secondaire,
                                                  fixe=False, ovale=ctx.ovale, diagnostic=d)
            ovale = d['ovale']
            niveau = float(np.median(d['sommet'][d['masque']]))
        except ValueError:
            # L'image du primaire, décalée par B/C, vient contre le biseau (16/12 : 21 px, bord pourtant visible).
            try:
                if ctx.rayon_mesure is None:
                    raise ValueError('Rayon pas encore mesuré')
                dxyr, vus, niveau, erreur, score = BP.rigide(im, (x, y), s, 'secondaire', ctx.rayon_mesure,
                                                              ctx.ovale or 0.)
            except ValueError:
                dxyr, vus, niveau, erreur, score = BP.entier(im, (x, y), s, 'secondaire',
                                                             ctx.rayon_mesure or ctx.rayon_secondaire, ctx.ovale)
            n, ovale = len(vus), ctx.ovale
        dx, dy, r = dxyr
    elif ctx.cible == 'secondaire':
        # Éclairage frontal et obturateurs. Ne pas confondre le biseau et le bord.
        # Normaliser seulement la recherche du contour historique. Revenir
        # aux vrais pixels capteur pour les mouvements et le rayon affiché.
        co, score, n = contour(im, (x, y), s*facteur, jour=False)
        r, dx, dy = co[:3]*facteur
    elif ctx.cible == 'primaire':
        # L'ancien paramètre « rouge » de bord représente le rayon du secondaire.
        try:
            if ctx.rigide:
                raise ValueError('Bord en partie caché')
            dx, dy, r, score, n, saturation, contraste = bord(im, x, y, s, ctx.rayon_secondaire)
        except ValueError:
            if ctx.rigide:
                (dx, dy, r), vus, niveau, _, score = BP.premier(im, (x, y), s, ctx.rayon_secondaire)
            elif ctx.rayon_mesure is None:
                raise
            else:
            # Bord connu mais très décalé, hors de la plage de recherche habituelle.
                (dx, dy, r), vus, niveau, _, score = BP.entier(im, (x, y), s, 'primaire', ctx.rayon_mesure)
            n, saturation = len(vus)/2, float(niveau >= 250)
        if saturation >= .15:
            raise ValueError('Bord du primaire saturé')
    else:
        raise ValueError('Cible inconnue')
    dx, dy, r = (v*ctx.facteur for v in (dx, dy, r))        # vrais pixels du capteur
    if ctx.plafond and r >= ctx.plafond:
        raise ValueError("Contour hors de la référence")
    a = math.radians(ctx.angle_deg)
    gd = dx*math.cos(a) + dy*math.sin(a)
    hb = -dx*math.sin(a) + dy*math.cos(a)
    mesure = dict(secondaire=None, primaire=None, qualite=float(n/36))
    mesure[ctx.cible] = (float(gd), float(hb), float(r))
    if tissu:
        mesure['niveau_bord'], mesure['ovale'] = niveau, ovale
        if ctx.niveau_bord is not None and not _comparable(niveau, ctx.niveau_bord):
            mesure['lumiere_changee'] = True
        mesure['qualite'] = n/37
        mesure['incertitude_px'] = float(max(erreur[:2]))*ctx.facteur
    return mesure, float(score)


def _mesurer_connu(im, ctx):
    """Bord déjà confirmé ou montré : suivi autour de ce cercle, sans les exigences de l'ancien détecteur."""
    s, q, secondaire = ctx.echelle, ctx.facteur, ctx.cible == 'secondaire'
    centre = ctx.x+ctx.pointe[0], ctx.y+ctx.pointe[1]
    valide = ctx.rayon_mesure is not None
    rayon = ctx.rayon_montre if ctx.montre else (ctx.rayon_mesure or tailles.REFERENCE[ctx.cible])*q
    try:
        lu = BC.lire(im, centre, rayon*s, secondaire, ctx.signe, BC.LOIN if valide else BC.PRES, BC.RAYON*(.6 if valide else 1))
    except ValueError:
        if secondaire and not valide:
            raise
        # Primaire : la vis A l'a envoye loin (28/12 : 138 px). Secondaire : mesure pendant que le primaire touchait son
        # bord, il parait 7 px plus petit ; une fois le primaire revenu, il ne doit pas etre refuse.
        lu = (BC.lire(im, centre, rayon*s, True, ctx.signe, BC.LOIN) if secondaire
              else BC.primaire_loin(im, centre, rayon*s, axe=(ctx.x, ctx.y)))
    (x,y,r), appui, nettete, signe, ovale = lu
    r /= s
    if ctx.plafond and r >= ctx.plafond:
        raise ValueError('Contour hors de la référence')
    dx, dy, a = (x-ctx.x)/s, (y-ctx.y)/s, math.radians(ctx.angle_deg)
    mesure = dict(secondaire=None, primaire=None, qualite=appui, signe=signe)
    mesure[ctx.cible] = dx*math.cos(a)+dy*math.sin(a), -dx*math.sin(a)+dy*math.cos(a), r
    if secondaire:
        niveau = niveau_bord(im, (x,y), s, 'secondaire', r)
        mesure.update(niveau_bord=niveau, ovale=ovale/q/s, incertitude_px=0.)
        if ctx.niveau_bord is not None and not _comparable(niveau, ctx.niveau_bord):
            mesure['lumiere_changee'] = True
    return mesure, nettete


def cercle_connu(guide, cible, centre):
    """(u, v, rayon, réglages (focus en premier), montré) du bord confirmé par deux méthodes ou montré, relatif au centre ; sinon None."""
    aide = getattr(guide, '_amorces_points', {}).get(cible)
    if aide and aide[0] == centre and cible in getattr(guide, '_rayons_pointes', {}):
        return (*aide[1], *(aide[2:] or ((None,),)), True)
    vus = getattr(guide.flux, 'bords_connus', None)
    b = vus.get(cible) if isinstance(vus, dict) else None
    if not b:
        return None
    ox, oy = guide.flux.centre
    return float(b[0]-ox), float(b[1]-oy), float(b[2]), (int(b[3]),), False


def _focus_bords():
    """{bord: dernier focus reussi} de ce telescope et de son OCAL seulement (utilisateur, 02/01/2027)."""
    d = _focus_cameras().get(_camera(), {})
    return {k: f for k, f in d.items() if type(f) is int and 100 <= f <= 900} if isinstance(d, dict) else {}


def _camera():
    """Center Code : deux OCAL de la meme famille n'ont pas les memes mises au point (relecture de Codex, 02/01/2027)."""
    return '/'.join(map(str, _profil_po()[1:])) or 'inconnu'


def _focus_cameras():
    d = donnees.lire(donnees.fichier('focus_bords%s.json' % tailles.suffixe()), {})
    return d if isinstance(d, dict) else {}


def garder_focus(G, cible, focus):
    try:
        gardes = _focus_bords()
        if gardes.get(cible) != int(focus):
            donnees.ecrire(donnees.fichier('focus_bords%s.json' % tailles.suffixe()),
                           {**{k: v for k, v in _focus_cameras().items() if isinstance(v, dict)}, _camera(): {**gardes, cible: int(focus)}})
    except OSError as exc:
        G.log('Focus du bord non mémorisé', exc)


def amorce_focus(cible, defaut):
    """(focus, deja trouve) : simple point de depart de la recherche, toujours refaite (exigence 6)."""
    f = _focus_bords().get(cible)
    return (defaut, False) if f is None else (f, True)


def mesure_etapes(im, ctx):
    """Seule la cible préparée est renseignée. Qualité = fraction de secteurs."""
    if ctx is None:
        return None
    try:
        return _mesurer(im, ctx)[0]
    except ValueError:
        return None


def suivre_bord(ctx, mesure):
    """Après validation, suivre le miroir sans déplacer le réticule ni changer de rayon."""
    if not ctx.direct or not ctx.pointe or ctx.rayon_mesure is None:
        return ctx
    gd,hb,r = mesure[ctx.cible]
    a = math.radians(ctx.angle_deg)
    u = ctx.echelle*(gd*math.cos(a)-hb*math.sin(a))
    v = ctx.echelle*(gd*math.sin(a)+hb*math.cos(a))
    return replace(ctx, pointe=(u,v))


def mesure_partielle(im, ctx, proche=None):
    """Pendant un geste seulement : centre estimé sur la partie visible du bord, la main cachant le reste.
    Le rayon est celui validé bord entier. None si trop peu de bord est visible.
    Le secondaire exige un point de départ (proche). Le primaire non : support tenu à la main, il bascule de 15 px
    d'un coup et se retrouve sans faute avec 60 % du cercle caché (16/12)."""
    if ctx is None or ctx.rayon_mesure is None or ctx.cible not in ('primaire', 'secondaire'):
        return None
    a = math.radians(ctx.angle_deg)
    if ctx.cible == 'primaire':
        proche = None
    elif proche is None:
        return None
    else:
        gd, hb = proche
        proche = gd*math.cos(a)-hb*math.sin(a), gd*math.sin(a)+hb*math.cos(a)
    q = ctx.facteur
    u,v = ctx.pointe if ctx.direct and ctx.pointe else (0.,0.)
    cible = (ctx.x+u, ctx.y+v)
    if proche is not None:
        proche = ((proche[0]-u/ctx.echelle)/q, (proche[1]-v/ctx.echelle)/q)
    try:
        dx, dy, r = BP.partiel(im, cible, ctx.echelle*q, ctx.cible, ctx.rayon_mesure, proche, ctx.ovale or 0.)
    except ValueError:
        return None
    dx, dy, r = dx*q+u/ctx.echelle, dy*q+v/ctx.echelle, r*q
    mesure = dict(secondaire=None, primaire=None)
    mesure[ctx.cible] = (float(dx*math.cos(a)+dy*math.sin(a)), float(-dx*math.sin(a)+dy*math.cos(a)), float(r))
    return mesure


def _accord_tissu(series, reference=-2):
    # Exiger la pose retenue et une vraie seconde exposition.
    if reference not in series or len(series) < 2:
        raise ValueError('Comparaison des expositions impossible. Vérifie l’éclairage uniforme du fond clair.')
    dispersion = np.ptp(list(series.values()), axis=0)
    if max(dispersion) > .7:
        raise ValueError('Contour sensible à la lumière. Vérifie l’éclairage uniforme du fond clair.')
    return dispersion


def _profil_po():
    # Le code est lu dans OcalQt et exprimé dans les coordonnées normalisées du flux.
    import flux_ocal
    return [tailles.cle(), *(flux_ocal.CENTER_CODE or ())]


def _focus_po():
    for d in _focus_gardes():
        try:
            f, r, score = d['focus'], d['rayon'], d['score']
            if (d['profil'] == _profil_po() and type(f) is int and 100 <= f <= 900
                    and 100 < r < 1500 and 0 < score < 2):
                return f, r, score
        except (KeyError, TypeError, ValueError):
            pass
    return None


def _focus_gardes():
    """Un par telescope et par OCAL, le plus recent d'abord. L'ancien fichier n'en contenait qu'un."""
    d = donnees.lire(donnees.fichier('focus_po.json'), {})
    if not isinstance(d, dict):
        return []
    autres = d.get('autres')
    return [d, *(a for a in (autres if isinstance(autres, list) else []) if isinstance(a, dict))]


def _garder_focus_po(d):
    autres = [{k: v for k, v in a.items() if k != 'autres'} for a in _focus_gardes() if a.get('profil') not in (None, d['profil'])]
    donnees.ecrire(donnees.fichier('focus_po.json'), {**d, **({'autres': autres[:11]} if autres else {})})


def _controle_po(lire, ctx, reference):
    """Cinq images neuves, au moins quatre bonnes. Aucun centre n'est repris."""
    _, rayon, pic = reference
    points = []
    for _ in range(5):
        im = lire()  # les erreurs du flux et Stop doivent remonter
        try:
            m, score = _mesurer(im, ctx)
        except ValueError:
            continue
        if score >= .95 * pic:
            points.append(m['po'])
    if len(points) < 4 or not np.isfinite(points).all() or np.ptp(points, axis=0).max() > 1:
        return None
    if abs(np.median(np.array(points)[:, 2]) - rayon) > 2 * ctx.facteur:
        return None
    return np.asarray(points)


def confirmer_centre_po(guide, G, rayon):
    """Vérification indépendante après le dernier recentrage du cadrage. Jamais de correction."""
    f = guide.flux
    ctx = guide._contextes_ocal['po']
    x, y = f.centre_image()
    ctx = replace(ctx, x=x, y=y)
    derniere = None

    def lire():
        nonlocal derniere
        for _ in range(14):
            if G.ARRET.is_set():
                raise G.Arret()
            im = f.image()
            if im is not None and im.size and not np.array_equal(im, derniere):
                derniere = im.copy()
                return im
            time.sleep(.05)
        raise ValueError('Image figée')

    for _ in range(2):
        pts = _controle_po(lire, ctx, (ctx.focus, rayon, 0.))
        if pts is not None and np.linalg.norm(np.median(pts[:, :2], axis=0)) <= 1.:
            G.log('Confirmation du PO (dx, dy, rayon)', np.median(pts, axis=0))
            return
    raise ValueError('Centre du porte-oculaire non validé.')


def mesurer_po(guide, G):
    """Première référence. Une vérification après correction reprend le pic du cycle."""
    preparer_etapes(guide,G,'po',0,eclairage='tissu')
    return guide._centre_po


def _score_partiel(im, ctx):
    """Sonde de secours du primaire sur la trame déjà acquise, sans valider le bord."""
    try:
        return _mesurer(im, replace(ctx, rigide=True))[1]
    except ValueError:
        return 0.


def _sonde_partielle(sonde, notes, scores, stop):
    """Ne pas refaire le balayage initial. Toujours confirmer le pic sur trois images neuves."""
    def lire(f, n=1):
        stop()
        if n == 1 and f in notes:
            scores[f] = notes[f]
            return scores[f]
        return sonde(f, n)
    return lire


def preparer_etapes(guide, G, *args, **kw):
    """La recherche d'un bord, reprise si la lumiere a coupe ou change entre-temps (01/01, tempete) : sans cela, un bord devenu
    invisible passait pour un bord mal regle, et le programme relisait toutes les tailles du telescope."""
    def stop():
        if G.ARRET.is_set():
            raise G.Arret()
    for reste in (2, 1, 0):
        try:
            return _preparer_etapes(guide, G, *args, **kw)
        except tailles.LumiereInstable:
            if not reste:
                raise
            tailles.attendre_lumiere(guide.flux, stop, guide.ui.msg, G.log)
            if getattr(guide, 'en_preparation', False):
                guide.ui.msg('Centrage et mises au point en cours. Ne touche ni au télescope ni à l’OCAL : rien à aligner.')


def _preparer_etapes(guide, G, cible='primaire', angle_deg=None, *,
                    sans_frontale=False, focus=None, exposition=None, eclairage=None):
    """Une fois par cible. Le guidage doit confirmer la branche qui indique le haut.

    sans_frontale active la mesure expérimentale du secondaire au zoom 1.
    Fournir ensemble focus et exposition pour réutiliser une référence de séance.
    Laisser les cercles masqués pendant les mesures. Les rayons vert et rouge
    sont réglés pour l'affichage ultérieur, sans écriture du Center Offset.
    """
    from auto_po import green
    if angle_deg is None or not math.isfinite(angle_deg):
        raise ValueError('Confirmer la branche haute de l’araignée avant la mesure')
    if cible not in ('po', 'primaire', 'secondaire'):
        raise ValueError('Cible inconnue')
    if eclairage not in (None,'tissu','frontale'):
        raise ValueError('Éclairage inconnu')
    po = cible == 'po'
    q, qs = (tailles.facteur_seance(guide, cible), tailles.facteur_seance(guide, 'secondaire')) if getattr(guide,'flux',None) else (1., 1.)
    tissu = (sans_frontale or eclairage == 'tissu') and cible == 'secondaire'
    zoom = 1 if po else 2
    if (focus is None) != (exposition is None):
        raise ValueError('Fournir le focus et son exposition ensemble')
    if focus is not None and not (100 <= focus <= 900
                                  and exposition in range(-13,1)):
        raise ValueError('Référence de séance hors plage')
    get, put = guide.get, guide.put
    F, E, Z = G.F, G.E, G.Z
    # Flux direct : pas de cercle à l'image, centre = porte-oculaire mesuré, pose selon la lumière du moment.
    flux = getattr(guide, 'flux', None)
    bases = getattr(guide, '_bases_ocal', {})
    base = flux.base(bases.get(cible if cible != 'secondaire' else 'secondaire_tissu',
                               next(reversed(bases.values()), None))) if flux else -5
    # secondaire et porte-oculaire : partie sombre, trois crans de plus (le gain complète si la pose est au maximum)
    sombre = flux.sombre(base) if flux and cible != 'primaire' else min(base+3, -1)
    af, ae, gain, lum = [G.CP+k for k in ('Auto Focus','Auto Exposure','Gain','Brightness')]
    vert, rouge, bleu, croix = G.OVER
    R, R2 = G.R, 'Circle 2 Settings/Radius'
    # Ne pas appeler l'ancien Guide.verifier après adaptation du rayon vert :
    # c'est maintenant le secondaire. Conserver X/Y et l'état de l'offset.
    fixed = (G.X, G.Y, G.OFF)
    ref = tuple(map(get, fixed))
    # Les centres et expositions mesurés restent propres à cette séance.
    memoire = getattr(guide, '_pics_ocal', {})
    cle = 'secondaire_tissu' if tissu else cible
    precedent = memoire.get(cle)
    if po and precedent and precedent[0] != ref and len(memoire) == 1:
        # Le guidage a demandé l'accord avant de corriger X/Y. Pas de nouveau balayage.
        memoire = {cle:(ref,*precedent[1:])}
        precedent = memoire[cle]
    if focus is not None:
        if precedent and precedent[1:] != (focus, exposition):
            raise ValueError('Référence différente de celle de la séance')
        precedent = (ref, focus, exposition)
    guide.ctx = None
    if any(val[0] != ref for val in memoire.values()):
        raise ValueError('Centre modifié depuis le premier passage. Reprendre la séance.')
    avant = {k:get(k) for k in (af,ae,gain,E,lum,F,Z,R,R2,*G.OVER)}
    ok = False
    dernier = None

    def stop():
        if G.ARRET.is_set():
            raise G.Arret()

    def changer(k, v):
        stop()
        if get(k) != v:
            put(k, v)
            if k in (F,E,Z) and not flux:
                time.sleep(max(.35, 2.3*2.**get(E)))

    def verifier_lumiere():
        if flux and (n := tailles.lumiere_changee(flux)) is not None:
            G.log('Lumiere relue', round(n), 'au lieu de', round(flux.repere_lumiere[1]))
            raise tailles.LumiereInstable('La lumière a changé pendant la mesure.')

    def lire():
        nonlocal dernier
        for _ in range(14 if tissu or po else 6):
            stop()
            im = flux.image() if flux else G.o.image(guide.w)
            if im is None or not im.size:
                raise ValueError('Image indisponible')
            # Tout blanc ou tout noir : deux images identiques sont normales, la camera n'est pas figee.
            if dernier is None or not np.array_equal(dernier, im) or im.min() >= 250 or im.max() <= 5:
                dernier = im
                stop()
                return im
            time.sleep(.12)
        raise ValueError('Image figée')

    try:
        contextes = getattr(guide,'_contextes_ocal',{})
        if eclairage == 'tissu' and not po and precedent and cle in contextes:
            # La référence appartient à ce Guide. Les mesures stables du guidage
            # suivent immédiatement, sans second balayage ni cercle à détecter.
            ctx = contextes[cle]
            rayon_modifie = (avant[R] != ctx.vert_reference if ctx.vert_reference
                              else abs(avant[R]/qs-ctx.rayon_secondaire)>1)
            if ctx.angle_deg != angle_deg or rayon_modifie:
                raise ValueError('Orientation ou rayon de référence modifié')
            for k in G.OVER:
                changer(k,False)
            if flux:        # la lumière a pu changer (nuage, soir) : même focus, pose décalée d'autant
                ctx = replace(ctx, rayon_fixe=False, exposition=int(np.clip(ctx.exposition+base-guide._bases_ocal[cle],-13,-1)))
            gain_repris = 0
            if flux:        # même lumière : gain retenu avec la pose ; sinon celui qui vient d'être calculé
                gain_repris = ctx.gain if ctx.gain is not None and base == guide._bases_ocal[cle] else avant[gain]
            for k,v in ((af,False),(ae,False),(gain,gain_repris),(E,ctx.exposition),
                        (lum,max(flux.lum,ctx.luminosite) if flux else 32),(Z,zoom),(F,ctx.focus)):
                changer(k,v)
            if flux and tissu:
                ctx = _pose_bord(ctx, lire, changer, flux, G)
            stop()
            if (get(F),get(E),get(Z)) != (ctx.focus,ctx.exposition,zoom) or tuple(map(get,fixed)) != ref:
                raise ValueError('Référence de séance non rétablie')
            G.log('Retour au réglage mémorisé',cible,ctx.focus,ctx.exposition)
            guide.ctx,guide.derniere_image,ok = ctx,None,True
            return ctx
        debut = precedent[2] if precedent else (sombre if tissu or po else base)
        for k,v in [(af,False),(ae,False),*([] if flux else [(gain,0)]),(E,debut),(lum,flux.lum if flux else 32),(Z,zoom),
                    (rouge,False),(bleu,False),(croix,False),(vert,not flux)]:
            changer(k,v)
        if not flux:
            time.sleep(.45)
        vue = lire()
        x,y,rv = (*flux.centre_image(), avant[R]) if flux else green(vue)
        # Transition depuis l'ancien jeu de couleurs ou un démarrage à froid.
        if avant[R] <= 0:
            raise ValueError('Rayon vert invalide')
        try:
            if flux and cible == 'primaire':
                # Le facteur q vient de son rayon pointé, appris ou estimé, pas du secondaire.
                rs, sur_po = R_MODELE, False
            elif cible == 'secondaire' and cible in getattr(guide, '_rayons_pointes', {}):
                rs, sur_po = R_MODELE, False
            else:
                rs, sur_po = _amorce(avant[R],avant[R2],qs)
        except ValueError as exc:
            G.log('Refus du rayon',str(exc))
            raise
        if sur_po:
            G.log("Vert sur PO, rouge ignoré", avant[R2], "amorce modèle", rs)
        limites = (408/R_MODELE,451/R_MODELE) if cible=='secondaire' else (.79,.92)
        plage = '%.1f à %.1f px' % (limites[0]*rs*q,limites[1]*rs*q)
        if po:
            plage = '%.0f à %.0f px' % (657*q,689*q)
        if flux and cible=='primaire':
            plage = '%.1f à %.1f px' % ((tailles.REFERENCE[cible]-36)*q,(tailles.REFERENCE[cible]+36)*q)
        G.log('Recherche',cible,'plage en px',plage)
        rejets = {}
        ctx = Contexte(x,y,rv/avant[R],angle_deg,cible,rs,vue.shape,sans_frontale=tissu,direct=bool(flux),facteur=q)
        if flux and not po:
            aide = cercle_connu(guide, cible, (x,y))
            if aide and aide[4]:
                ctx = replace(ctx,pointe=aide[:2],rigide=cible=='primaire')
            if cible=='primaire' and 'secondaire_tissu' in contextes:
                ctx = replace(ctx,plafond=avant[R]+.5)
            elif cible=='secondaire' and hasattr(guide,'_centre_po'):
                ctx = replace(ctx,plafond=guide._centre_po[2])
        changer(vert,False)
        if not flux:
            time.sleep(.4)
        if not flux and green_visible(lire(), x, y, rv):
            raise ValueError('Le cercle vert masque le contour')
        aide = aide if flux and not po else None
        connu = False
        rapide = _focus_po() if po and flux and precedent is None else None
        if precedent is None:
            seed = {'po': 550, 'secondaire': 400, 'primaire': 280}[cible]
            if flux:
                seed, connu = amorce_focus(cible, seed)
            elif cible == 'secondaire':     # ancien mode pas à pas, sans flux direct
                seed = dernier_pic(donnees.fichier('centrage.log')) or seed
            elif not po:
                seed = G.lire_focus_primaire()[0]
            seed = int(np.clip(seed,100,900))
            vu = getattr(flux, 'focus_po', None) if po and flux else None
            if rapide:
                seed, connu = rapide[0], True
            elif isinstance(vu, (int, float)) and 100 <= vu <= 900:       # la ou il vient d'etre trouve, ou montre a la main
                seed, connu = int(vu), True
        else:
            _, pic_initial, expo_initiale = precedent
            G.log('Reprise du focus de séance',cible,pic_initial,expo_initiale)
        haute = 900       # toute la plage de la camera, pour les trois bords (utilisateur, 02/01/2027)
        if aide and precedent is None and aide[3][0] is not None:
            seed = int(np.clip(aide[3][0],100,haute))
        scores = {}
        meilleur_score = -1.
        if flux and not po:
            guide._vue_pointage = {}

        partiels = {}

        def sonde(f,n=1):
            nonlocal meilleur_score
            if not 100<=f<=haute:
                return 0.
            changer(F,f)
            valeurs=[]
            for _ in range(n):
                diag = getattr(flux, 'diag_cible', None)
                debut = time.monotonic()
                im=lire()
                mesure_t = time.monotonic()
                try:
                    m,q=_mesurer(im,ctx)
                except ValueError as exc:
                    if diag:
                        diag.sonde(flux, cible, im, f, debut, mesure_t, erreur=exc)
                    rejets[str(exc)] = rejets.get(str(exc),0)+1
                    if (flux and cible == 'primaire' and eclairage == 'tissu'
                            and not ctx.rigide and n == 1 and not any(scores.values())):
                        partiels[f] = _score_partiel(im, ctx)
                    continue
                if diag:
                    diag.sonde(flux, cible, im, f, debut, mesure_t, mesure=m, score=q)
                valeurs.append(q)
            scores[f]=float(np.median(valeurs)) if len(valeurs)>n//2 else 0.
            if flux and scores[f] > meilleur_score:
                meilleur_score = scores[f]
                capture_ocal.retenir(guide, G, cible, im, 'focus', getattr(guide, '_rayons_pointes', {}).get(cible))
            if flux and not po and scores[f] > guide._vue_pointage.get(cible, (0,))[0]:
                guide._vue_pointage[cible] = (scores[f], (f, get(E), get(gain), get(lum)))
            return scores[f]

        # Même exposition pendant toute la recherche du pic.
        essais = (-5,-4,-6,-3) if cible=='secondaire' else (-4,-3,-5,-6,-2)
        if cible=='primaire' and eclairage=='tissu':
            essais = (base,base+1,base-1,base+2,base-2,base+3)
        if tissu:
            essais = (sombre,sombre-1,sombre+1,sombre-2)
        elif po:
            essais = (sombre,sombre+1,sombre-1,sombre-2)
        def pic_connu():
            """Autour de la mise au point où ce bord a été vu ; ailleurs, le reflet flou d'un autre bord lui ressemble."""
            nonlocal ctx
            ctx = replace(ctx, signe=0)
            for f in (seed,seed-20,seed+20,seed-40,seed+40):
                if not 100 <= f <= haute:
                    continue
                changer(F,f)
                m = mesure_etapes(lire(),ctx)
                if m:
                    ctx = replace(ctx, signe=m['signe'])
                    break
            else:
                return None
            scores.clear()
            for f in range(seed-80,seed+81,20):
                sonde(f)
            G.log('Bord connu',cible,'signe',ctx.signe,'focus',{f:round(v,3) for f,v in scores.items()})
            return max(scores,key=scores.get) if scores and max(scores.values()) else None

        def chercher_pic():
            nonlocal ctx
            if ctx.connu:
                return pic_connu()
            scores.clear()
            partiels.clear()  # une seule pose, un seul balayage
            if po or tissu or eclairage == 'tissu':
                bas,sommet = (max(100,seed-autour),min(haute,seed+autour)) if autour else (100,haute)
                mode_initial = ctx.rigide
                resultat = pic_encadre(sonde,seed,bas,sommet)
                if resultat is None and cible == 'primaire' and flux and not ctx.rigide:
                    ctx = replace(ctx, rigide=True)         # nulle part lisible en entier : partie visible seulement
                    scores.clear()
                    secours = _sonde_partielle(sonde, partiels, scores, stop)
                    resultat = pic_encadre(secours,seed,bas,sommet)
                    if resultat is None:
                        ctx = replace(ctx, rigide=mode_initial)
                    else:
                        G.log('Primaire lu sur la partie visible du bord')
                G.log('Balayage initial',cible,expo,scores,'pic',resultat)
                return resultat
            for f in (seed,seed-30,seed+30):
                sonde(f)
            if not max(scores.values()):
                return None
            for _ in range(12):
                f=max(scores,key=scores.get)
                if min(scores)<f<max(scores):
                    break
                t=f+(-30 if f==min(scores) else 30)
                if not 100<=t<=haute:
                    break
                sonde(t)
            try:
                return affiner_pic(max(scores,key=scores.get),scores,sonde)
            except ValueError:
                return None

        essais = [(e,None,None) for e in essais if -13 <= e <= -1]
        if precedent is not None:
            ancien = contextes.get(cle)
            essais = [(expo_initiale, *((ancien.gain, ancien.luminosite) if flux and ancien else (None,None)))]
        elif flux:
            def regler(pose):
                for k,v in zip((E,gain,lum), pose):
                    if v is not None:
                        changer(k,v)
            niveau = ((lambda: flux.niveau(lire())) if cible == 'primaire' else
                      (lambda: niveau_bord(lire(),(x+ctx.pointe[0],y+ctx.pointe[1]) if ctx.pointe else (x,y),ctx.echelle*q,cible,rs)))

            def au_besoin():        # une pose n'est essayee que si la precedente n'a pas suffi (18/12 : 30 s gagnees par bord)
                source = iter(poses_du_bord(flux,(debut,get(gain),get(lum)),regler,niveau,G.log))
                while True:
                    changer(F,seed)
                    pose = next(source,None)
                    if pose is None:
                        return
                    yield pose
            essais = au_besoin()
        if flux and cible == 'primaire' and precedent is None:
            # Fond inegal : le cote sombre du bord demande plus de pose, quitte a bruler le cote clair (16/12, guirlandes).
            def plus_claires(source):
                e0 = next(source,None)
                if e0 is None:
                    return
                plus = [(e0[0]+i, *e0[1:]) for i in (1, 2) if e0[0]+i <= -1]
                yield e0
                yield from plus
                yield from (p for p in source if p not in plus)
            essais = plus_claires(essais)
        # D'abord pres du dernier focus trouve, deux poses (20 s) ; toute la course ensuite seulement (16/12 : 3 min).
        def passages(source):
            vues = []
            if connu:
                for p in itertools.islice(source,3):
                    vues.append(p)
                    yield p,90
            yield from ((p,None) for p in itertools.chain(vues,source))
        tours = passages(iter(essais))
        if getattr(guide,'recherche_courte',False):     # fond irregulier ou bord tres decale : le dire vite, puis reprendre en entier
            tours = itertools.islice(tours,4)
        # Une seule tentative courte. En cas de doute, le parcours normal reste entier.
        if rapide:
            premier = next(tours,None)
            tours = itertools.chain([premier]*2,tours) if premier else ()
        if po and getattr(guide,'passes_po',None):      # taille gardée peut-être fausse : le dire vite (8 min 30 perdues le 28/12)
            tours = itertools.islice(tours,guide.passes_po)
        if aide and precedent is None:
            ancien_ctx, apres = ctx, tours

            def dabord_connu():
                nonlocal ctx
                ctx = replace(ancien_ctx, pointe=aide[:2], connu=True)
                yield from ((p,None) for p in itertools.islice(plus_claires(au_besoin()) if cible=='primaire' else au_besoin(),4))
                ctx = ancien_ctx
                if not aide[4]:         # montré à la main : jamais redemandé, voir plus bas
                    yield from apres
            tours = dabord_connu()
        for index, ((expo,g_essai,l_essai),autour) in enumerate(tours):
            for k,v in ((E,expo),(gain,g_essai),(lum,l_essai)):
                if v is not None:
                    changer(k,v)
            court = rapide is not None and index == 0
            pic = seed if court else (chercher_pic() if precedent is None else pic_initial)
            if pic is None:
                verifier_lumiere()
                continue
            changer(F,pic)
            if court:
                points = _controle_po(lire, ctx, rapide)
                G.log('Controle rapide PO', pic, 'valide' if points is not None else 'incertain, reprise du balayage')
                if points is None:
                    continue
            else:
                tous = []
                for _ in range(1 if precedent is None else 4):      # reglage deja valide : une hesitation n'est pas un refus
                    vals=[mesure_etapes(lire(),ctx) for _ in range(5)]
                    points=np.array([m[cible] for m in vals if m is not None])
                    bon = len(points)>=4 and np.max(np.ptp(points,axis=0))<=1
                    if bon:
                        break
                    tous.extend(points)
                if not bon and po and len(tous) >= 15:      # penombre : bruit reparti, mediane de 20 images (17/12)
                    etendue = np.max(np.ptp(np.array(tous),axis=0))
                    G.log('Porte-oculaire bruité', len(tous), 'images, étendue %.2f px' % etendue)
                    if etendue <= 3:
                        points, bon = np.array(tous), True
                if not bon:
                    verifier_lumiere()
                    continue
            r=round(np.median(points[:,2]))
            if tissu:
                G.log('Incertitude interne arc (px)',max(m['incertitude_px'] for m in vals if m))
                if not flux and cle not in memoire:
                    series = {expo: np.median(points,axis=0)}
                    for autre in (expo-1,expo,expo+1):
                        if autre == expo or autre > -1:
                            continue
                        changer(E,autre)
                        if get(E) != autre or get(F) != pic:
                            raise ValueError('Exposition ou focus non confirmé')
                        mesures = [mesure_etapes(lire(),ctx) for _ in range(3)]
                        a = np.array([m[cible] for m in mesures if m])
                        if len(a) >= 2 and np.max(np.ptp(a,axis=0)) <= 1:
                            series[autre] = np.median(a,axis=0)
                    G.log('Comparaison tissu à focus fixe',series)
                    # Les poses très longues peuvent déplacer le bord par halo.
                    # Valider la pose retenue avec sa voisine moins exposée.
                    if expo-1 in series:
                        accord = {expo-1:series[expo-1], expo:series[expo]}
                    else:
                        accord = series
                    G.log('Dispersion tissu GD HB R',_accord_tissu(accord, expo))
                    changer(E,expo)
            if get(F)!=pic or get(Z)!=zoom or get(E)!=expo:
                raise ValueError('Focus, zoom ou exposition modifié pendant le contrôle')
            if tuple(map(get,fixed))!=ref:
                raise ValueError('Référence du centre modifiée')
            if cible=='primaire' and sur_po:
                changer(R,round(rs*qs))
            if cible=='secondaire':
                ovales = [m['ovale'] for m in vals if m and m.get('ovale') is not None] if tissu and not precedent else []
                ctx=replace(ctx,rayon_secondaire=float(np.median(points[:,2]))/q,rayon_fixe=False,
                            ovale=float(np.median(ovales)) if ovales else ctx.ovale)
                if ovales:
                    G.log('Déformation du secondaire propre à ce télescope (px)', round(ctx.ovale*q, 2))
                for _ in range(4):      # une hesitation n'est pas un refus (17/12, 09:35) ; meme limite de 1 px a chaque essai
                    controles = [mesure_etapes(lire(),ctx) for _ in range(3)]
                    valides = [m[cible] for m in controles if m is not None]
                    ecart = np.median(valides,axis=0)-np.median(points,axis=0) if len(valides)>=2 else None
                    if ecart is not None and np.max(np.abs(ecart))<=1:
                        break
                    G.log('Secondaire relu', len(valides), 'images sur 3, écart GD HB R', ecart, 'bord', np.median(points,axis=0))
                else:
                    verifier_lumiere()
                    raise ValueError('Rayon du secondaire instable après mise à jour')
                if flux and tissu:
                    niveaux = [m['niveau_bord'] for m in controles if m]
                    ctx = replace(ctx, niveau_bord=float(np.median(niveaux)))
            if tuple(map(get,fixed)) != ref:
                raise ValueError('Référence du centre modifiée')
            if not po:
                changer(R if cible=='secondaire' else R2,r)
            stop()
            G.log('Étapes OCAL',cible,'focus',pic,'expo',expo,'GD HB R',np.median(points,axis=0))
            if flux:
                garder_focus(G, cible, pic)
            if not po:
                guide._bords_mesures = {**getattr(guide,'_bords_mesures',{}),cible:tuple(map(float,np.median(points,axis=0)))}
            ctx=replace(ctx,focus=int(pic),exposition=int(expo),gain=get(gain),luminosite=get(lum) if flux else 32,
                        rayon_mesure=None if po else float(np.median(points[:,2]))/q)
            if flux and cible=='primaire':
                ctx = replace(ctx,vert_reference=get(R))
            guide._pics_ocal={**memoire,cle:(ref,ctx.focus,ctx.exposition)}
            guide._contextes_ocal={**contextes,cle:ctx}
            guide._bases_ocal={**getattr(guide,'_bases_ocal',{}),cle:base}
            if po:
                guide._centre_po=tuple(map(float,np.median(points,axis=0)))
                # Ne jamais abaisser le seuil par reprises successives.
                if flux and precedent is None and not court and scores.get(pic, 0) > 0:
                    try:
                        _garder_focus_po(dict(profil=_profil_po(), focus=int(pic),
                                              rayon=guide._centre_po[2], score=float(scores[pic])))
                    except OSError as exc:
                        G.log('Focus PO non mémorisé', exc)
            if {'po','secondaire_tissu','primaire'} <= guide._pics_ocal.keys() and cle not in memoire:
                G.log('Trois références du cycle (focus, exposition)',
                      {k:v[1:] for k,v in guide._pics_ocal.items()})
            guide.ctx=ctx
            guide.derniere_image=None
            ok=True
            return ctx
        G.log('Refus',cible,'rayon recherché',plage,'motifs',rejets)
        if aide and aide[4] and precedent is None:
            # L'utilisateur a validé ce cercle : il fait foi (utilisateur, 26/12). Le suivi en direct le relira dès qu'il pourra.
            for k,v in zip((F,E,gain,lum),aide[3]):
                if v is not None:
                    changer(k,v)
            a = math.radians(angle_deg)
            u,v,r = aide[:3]
            ctx = replace(ancien_ctx,pointe=(u,v),connu=True,focus=int(get(F)),exposition=int(get(E)),gain=get(gain),
                          luminosite=get(lum),rayon_mesure=None,rayon_montre=r)
            if cible == 'secondaire':
                ctx = replace(ctx,rayon_secondaire=r/q)
            changer(R if cible=='secondaire' else R2,round(r))
            if cible == 'primaire':
                ctx = replace(ctx,vert_reference=get(R))
            G.log('Cercle montré gardé tel quel',cible,'focus',get(F),'GD HB R',
                  round(u*math.cos(a)+v*math.sin(a),1),round(-u*math.sin(a)+v*math.cos(a),1),round(r,1))
            guide._pics_ocal={**memoire,cle:(ref,ctx.focus,ctx.exposition)}
            guide._contextes_ocal={**contextes,cle:ctx}
            guide._bases_ocal={**getattr(guide,'_bases_ocal',{}),cle:base}
            guide.ctx,guide.derniere_image,ok = ctx,None,True
            return ctx
        if precedent is not None:
            raise ContourIllisible(f'Contour du {cible} instable au focus de séance {pic_initial}. '
                             'Vérifie la lumière et le porte-oculaire avant de reprendre.')
        raise ContourIllisible(f'Aucun pic stable du {cible} dans la plage de rayon {plage}. '
                         'Vérifie le rayon du secondaire, le cadrage et l’éclairage.')
    finally:
        if not ok:
            for k in (Z,F,R,R2,*G.OVER,gain,E,lum,ae,af):
                try:
                    if get(k)!=avant[k]:
                        put(k,avant[k])
                except Exception as exc:
                    G.log('Restauration impossible',k,exc)


def green_visible(im,x,y,rv):
    from auto_po import green
    try:
        return np.linalg.norm(green(im)-[x,y,rv])<3
    except ValueError:
        return False
