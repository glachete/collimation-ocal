"""Telescope utilise : focale F et diametre D (mm), d'ou les marges en pixels (demande de utilisateur, 16/12).

Echelle de l'OCAL : 1 px vu a la distance d vaut d x RAD_PX (XX14g : bord du primaire, 178 mm, lu a 367 px pour 1650 mm).
- Primaire : erreur d'axe admise au foyer 0,005 x (F/D)^3 mm, regle usuelle en planetaire. L'OCAL etant au foyer, son
  reflet se decale de deux fois l'erreur : 1 px = F x RAD_PX / 2 mm.
- Disque clair : meme part du rayon du primaire que les 5 px choisis par utilisateur pour le XX14g.
- Position du secondaire : 5 px, decision de utilisateur, gardee telle quelle.
"""
import json
import donnees

FICHIER = donnees.fichier('telescope.json')
DEFAUT = {'focale': 1650., 'diametre': 356.}                        # Orion XX14g, f/4,6
RAD_PX = 178. / 367. / 1650.
AFFINER = .4
FIN = {'disque': 1., 'position': 1., 'primaire': .5}   # px : en dessous, la lecture ne dit plus rien de sur
MIN_PX, MAX_PX = 1., 10.        # bruit de mesure ; au-dela, rien a gagner a etre plus large


def verifier(focale, diametre):
    f, d = float(focale), float(diametre)
    if not (0 < d < 1e5 and 0 < f < 1e6):
        raise ValueError('Focale ou diamètre illisible.')
    return {'focale': f, 'diametre': d}


def plausible(t):
    """Sert a prevenir, jamais a bloquer (utilisateur, 20/12)."""
    f, d = t['focale'], t['diametre']
    return 50 <= d <= 1500 and 200 <= f <= 10000 and 2.5 <= f / d <= 15


def lire():
    try:
        t = json.loads(FICHIER.read_text(encoding='utf8'))
        return verifier(t['focale'], t['diametre'])
    except (OSError, ValueError, KeyError, TypeError):
        return dict(DEFAUT)


def renseigne():
    return FICHIER.exists()


def ecrire(focale, diametre):
    t = verifier(focale, diametre)
    FICHIER.write_text(json.dumps(t), encoding='utf8')
    return t


def cle(t=None):
    """Nom sous lequel les directions des vis de ce telescope sont gardees."""
    t = t or lire()
    return '%.0f-%.0f' % (t['diametre'], t['focale'])


def marges(t=None):
    """{'primaire', 'disque', 'position'} en px."""
    t = t or lire()
    f, n = t['focale'], t['focale'] / t['diametre']
    n0 = DEFAUT['focale'] / DEFAUT['diametre']
    borne = lambda v: round(min(MAX_PX, max(MIN_PX, v)), 1)
    # 'disque' valide ; AFFINER x 'disque' est ce que le programme vise (utilisateur, 19/12 : 5 px acceptes, 2 vises)
    return {'primaire': borne(.005 * n**3 / (f * RAD_PX / 2)), 'disque': borne(5. * n0 / n), 'position': 5.}
