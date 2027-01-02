"""Modele d'OCAL : taille d'image, echelle et curseurs (demande de utilisateur, 17/12).

Le site officiel (ocalworld.com) ne publie ni la taille du capteur ni celle de l'image. Les tailles viennent du
logiciel officiel OcalQt 5.0, qui choisit le format selon le nom de la camera ; le site dit ce logiciel compatible 2.0 et plus.
Toutes les mesures du programme sont en px d'OCAL 4 (4000 de large). Pour un autre modele, l'image est ramenee a cette
largeur et les curseurs a ces plages : une meme tolerance garde donc le meme sens.
Hypothese A VERIFIER sur un vrai OCAL 2 ou 3 : meme champ en largeur. Aucun essai reel, seul un 4.1 est disponible.
"""
import json
import donnees

FICHIER = donnees.fichier('ocal_modele.json')      # choix
CHOIX = {'auto': 'Automatique', '4': 'OCAL 4.0 / 4.1', '3': 'OCAL 3.0 / 3.5 / 3.0 MAX', '2': 'OCAL 2.0 / 2.0 PRO'}
TAILLES = {'4': (4000, 3000), '3': (3840, 2160), '2': (3264, 2448)}
# noms de camera reconnus par OcalQt 5.0, dans son ordre
NOMS = {'4k hd camera': '4', 'ocal4.1': '4', 'ocal4.0': '4', 'usb camera dsj': '3', 'mg-x16': '3', 'ocal3.5': '3',
        'ocal3': '3', 'oca calibration': '2', 'ocal2.0': '2', 'ocal2': '2'}
# plages de l'OCAL 4.1, lues dans son pilote : les unites du programme
PLAGES = {'Gain': (0, 15), 'Exposure': (-13, -1), 'Brightness': (1, 64), 'Focus': (100, 900)}
NEUTRES = {'Gain': 0, 'Exposure': -7, 'Brightness': 32, 'Focus': 500}

nom, famille = 'ocal4.1', '4'       # camera en service, mis a jour par actualiser()


def choix():
    try:
        c = json.loads(FICHIER.read_text(encoding='utf8'))['ocal']
        return c if c in CHOIX else 'auto'
    except (OSError, ValueError, KeyError, TypeError):
        return 'auto'


def choisir(c):
    if c not in CHOIX:
        raise ValueError('Modèle OCAL inconnu')
    donnees.ecrire(FICHIER, {'ocal': c})


def reconnaitre(cameras, voulu='auto'):
    """(nom, famille) parmi les cameras branchees. La camera reconnue l'emporte sur le choix manuel ; (None, famille) sinon."""
    vues = {str(c).strip().lower(): c for c in cameras}
    # un nom « ocal » d'abord : « 4K HD Camera » peut etre une autre webcam (Codex, 17/12)
    for n, f in sorted(NOMS.items(), key=lambda i: not i[0].startswith('oca')):
        if n in vues:
            return vues[n], f
    return None, voulu if voulu in TAILLES else '4'


def cameras():
    """Noms des cameras branchees, sans les ouvrir."""
    import systeme              # noqa: F401  sous Linux, remplace proprietes
    import proprietes
    return proprietes.noms()


def detecter():
    try:
        return reconnaitre(cameras(), choix())
    except Exception:                       # affichage seulement : la mesure dira si la camera manque
        return reconnaitre([], choix())


def absence():
    """Pourquoi aucun OCAL n'est vu, pour le bilan : trois mots fixes, jamais le nom d'une camera (02/01)."""
    try:
        return 'camera_non_reconnue' if cameras() else 'aucune_camera'
    except Exception:
        return 'liste_illisible'


def absent():
    """Phrases a afficher quand aucun OCAL n'est reconnu, None s'il y en a un ou si la liste est illisible.
    Les noms des cameras restent a l'ecran : ni journal ni rapport (30/12)."""
    try:
        vues = [str(c) for c in cameras()]
    except Exception:
        return None
    if reconnaitre(vues)[0]:
        return None
    return ('OCAL non détecté.\n' + ('Caméras vues par l’ordinateur : %s.\n' % ', '.join(vues) if vues else 'L’ordinateur ne voit aucune caméra.\n') +
            'Branche l’OCAL directement sur l’ordinateur. S’il l’est déjà, essaie un autre câble USB, qui transmet les données.')


LENTE = .8              # secondes par image : au-dela, la cadence est demandee a la camera
_cadences = {}          # nom de la camera -> cadence qui a servi, 0 si aucune n'aide : cherchee une seule fois par lancement


lente = 0.              # secondes par image quand la camera reste lente malgre tout, sinon 0
LENTES = ('Les images de l’OCAL arrivent lentement. Branche-le directement sur un autre port USB de l’ordinateur, '
          'sans rallonge ni hub, puis relance.')


def patience(secondes, images):
    """Delai prevu pour recevoir ce nombre d'images : inchange, sauf avec une camera lente (utilisateur, 01/01)."""
    return max(secondes, 1.5 * images * lente)


def _regler(cap, taille, cadence=0):
    import cv2
    for p, v in ((cv2.CAP_PROP_FPS, cadence),) * bool(cadence) + (
            (cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG')), (cv2.CAP_PROP_FRAME_WIDTH, taille[0]), (cv2.CAP_PROP_FRAME_HEIGHT, taille[1])):
        cap.set(p, v)


def _duree(cap, taille, n=3, delai=7., muette=5.):
    """Secondes entre deux images vraiment nouvelles ; infini si elles n'arrivent pas ou pas a la bonne taille,
    None si aucune n'est venue au bout de `muette` secondes."""
    import time
    import numpy as np
    avant, t, fin = None, [], time.monotonic() + delai
    while len(t) < n and time.monotonic() < fin:
        if not t and time.monotonic() > fin - delai + muette:
            return None
        ok, im = cap.read()
        if not ok or im is None or im.shape[:2] != (taille[1], taille[0]):
            time.sleep(.02)
            continue
        vu = im[::20, ::20].copy()
        if avant is None or not np.array_equal(vu, avant):
            t.append(time.monotonic())
            avant = vu
    return (t[-1] - t[0]) / (n - 1) if len(t) == n else float('inf')


def ouvrir_video(creer, pilote, taille, camera, log=lambda *a: None):
    """Camera ouverte a sa taille (Windows). Un OCAL 3 donnait une image toutes les 1,6 s (bilans du 31/12) : sans cadence demandee,
    Windows garde celle par defaut de la camera. Elle n'est demandee que si les images sont lentes meme avec une pose courte,
    et l'ouverture habituelle est reprise si cela n'aide pas."""
    global lente
    cap = creer()
    if not cap.isOpened():
        return cap
    connue = _cadences.get(camera)
    _regler(cap, taille, connue or 0)
    if connue is not None:
        return cap
    d = _duree(cap, taille)
    if d is None:                       # aucune image : panne, pas lenteur. Dit tout de suite, sans essayer les cadences (01/01)
        log('Aucune image a l ouverture')
        return cap
    if d < LENTE:
        return cap
    try:
        pose, mode = pilote.lire('Exposure')
        p = pilote.plage('Exposure')
        pilote.ecrire('Exposure', min(max(-6, p['min']), p['max']))      # une pose longue suffit a ralentir les images
    except Exception as exc:
        log('Cadence non verifiee', type(exc).__name__)
        return cap
    reste = 0.
    try:
        _duree(cap, taille)                                             # images encore prises avec l'ancienne pose
        depart = reste = min(_duree(cap, taille) or float('inf'), 3.5)
        if depart < LENTE:
            reste = 0.
            return cap
        for cadence in (30, 15, 0):
            cap.release()
            cap = creer()
            _regler(cap, taille, cadence)
            if not cadence:
                break
            d = _duree(cap, taille) or float('inf')
            log('Cadence demandee %d, %.2f s par image au lieu de %.2f' % (cadence, d, depart))
            if d < .6 * depart:
                reste = d if d >= LENTE else 0.
                break
        _cadences[camera] = cadence
        if reste:
            log('Camera lente, %.2f s par image' % reste)
        return cap
    finally:
        lente = reste
        try:
            pilote.ecrire('Exposure', pose, auto=mode == 'auto')
        except Exception as exc:
            log('Cadence : pose non rendue', type(exc).__name__)


def actualiser():
    global nom, famille
    n, famille = detecter()
    nom = n or 'ocal4.1'
    return nom, famille


def facteur(f=None):
    """px de cet OCAL par px d'OCAL 4."""
    return TAILLES[f or famille][0] / TAILLES['4'][0]


def vers_camera(curseur, v, reel):
    """Valeur du programme -> curseur reel. reel = {'min', 'max', 'defaut'}."""
    a, b = reel['min'], reel['max']
    if curseur == 'Exposure':               # meme unite partout : puissance de 2 en secondes
        return int(min(b, max(a, round(v))))
    m, M = PLAGES[curseur]
    v = min(M, max(m, v))
    if curseur == 'Brightness':             # 32 = neutre = valeur d'usine du modele
        n, d = NEUTRES[curseur], reel['defaut']
        return round(a + (v - m) / (n - m) * (d - a) if v <= n else d + (v - n) / (M - n) * (b - d))
    return round(a + (v - m) / (M - m) * (b - a))


def de_camera(curseur, v, reel):
    a, b = reel['min'], reel['max']
    if curseur == 'Exposure':
        return int(v)
    m, M = PLAGES[curseur]
    if b <= a:
        return NEUTRES[curseur]
    if curseur == 'Brightness':
        n, d = NEUTRES[curseur], reel['defaut']
        return round(m + (v - a) / max(1, d - a) * (n - m) if v <= d else n + (v - d) / max(1, b - d) * (M - n))
    return round(m + (v - a) / (b - a) * (M - m))


def plage_programme(curseur, reel):
    """Plage vue par le programme. Curseur absent de ce modele : une seule valeur, il n'est jamais bouge."""
    if reel is None:
        if curseur in ('Focus', 'Exposure'):
            raise RuntimeError("Cet OCAL ne permet pas de régler %s par le logiciel : mesure automatique impossible."
                               % {'Focus': 'la mise au point', 'Exposure': "l'exposition"}[curseur])
        v = NEUTRES[curseur]
        return {'min': v, 'max': v, 'pas': 1, 'defaut': v, 'auto_possible': False, 'manuel_possible': False}
    m, M = PLAGES[curseur]
    if curseur == 'Exposure':
        m, M = max(m, reel['min']), min(M, reel['max'])
    return {**reel, 'min': m, 'max': M, 'defaut': de_camera(curseur, reel['defaut'], reel)}
