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
