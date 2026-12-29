"""Telescope utilise : focale F et diametre D (mm), d'ou les marges en pixels (demande de utilisateur, 16/12).

Echelle de l'OCAL : 1 px vu a la distance d vaut d x RAD_PX. C'est une constante de la camera (OCAL 4), pas du telescope :
un bord de 178 mm place a 1650 mm est lu a 367 px.
- Primaire : erreur d'axe admise au foyer 0,005 x (F/D)^3 mm, regle usuelle en planetaire. L'OCAL etant au foyer, son
  reflet se decale de deux fois l'erreur : 1 px = F x RAD_PX / 2 mm.
- Disque clair : tolerance de rotation, inversement proportionnelle a F/D.
- Position du secondaire : 5 px, decision de utilisateur, gardee telle quelle.
"""
import json
import re
import donnees

FICHIER = donnees.fichier('telescope.json')
NEUTRE = {'focale': 1200., 'diametre': 200.}     # affichage avant la saisie ; aucune mesure ne part de la (renseigne())
RAD_PX = 178. / 367. / 1650.
AFFINER = .4
VU = {'2': .9, '4': 1.05}       # primaire vu / calcule avec F et D, par modele d'OCAL (envois recus le 25/12) ; OCAL 3 jamais mesure
ECART_DIMENSIONS = .1
DISQUE = 23.2           # px x F/D : 5 px a f/4,6 (choix de utilisateur)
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
        return dict(NEUTRE)


def renseigne():
    return FICHIER.exists()


def ecrire(focale, diametre):
    t = verifier(focale, diametre)
    donnees.ecrire(FICHIER, t)
    return t


def ecart_dimensions(primaire, famille, t=None):
    """Phrase si la taille mesuree du primaire (px) ne va pas avec F et D saisis, '' sinon. Sert a prevenir, jamais a bloquer."""
    if t is None and not renseigne() or not primaire or famille not in VU:
        return ''
    t = t or lire()
    prevu = t['diametre'] / 2 / (t['focale'] * RAD_PX) * VU[famille]
    if abs(primaire / prevu - 1) <= ECART_DIMENSIONS:
        return ''
    return 'La taille du primaire mesurée diffère de celle attendue avec D %g et F %g mm : vérifie ces dimensions. ' % (t['diametre'], t['focale'])


def cle(t=None):
    """Nom sous lequel les directions des vis de ce telescope sont gardees."""
    t = t or lire()
    return '%.0f-%.0f' % (t['diametre'], t['focale'])


def _noms():
    d = donnees.lire(FICHIER.with_name('telescopes.json'), {})
    return {k: v for k, v in d.items() if re.fullmatch(r'\d+-\d+', k) and isinstance(v, str)} if isinstance(d, dict) else {}


def nom(k=None):
    """Nom donne par l'utilisateur, '' sinon. Jamais ecrit dans le journal ni dans un rapport."""
    return _noms().get(k or cle(), '')


def garder(k, texte, ancien=None):
    """Range le telescope k dans la liste sous ce nom. ancien : cle corrigee, oubliee si rien n'a ete appris avec elle."""
    d = _noms()
    if ancien and ancien != k and ancien not in appris():
        d.pop(ancien, None)
    d[k] = ' '.join(texte.split())[:30] or d.get(k, '')
    donnees.ecrire(FICHIER.with_name('telescopes.json'), d)


def appris():
    """{cle: (diametre, focale)} des telescopes dont quelque chose a ete appris ici."""
    out = {}
    for nom in ('tailles.json', 'vis_collimation.json'):
        d = donnees.lire(donnees.fichier(nom), {})
        for k in d if isinstance(d, dict) else ():
            m = re.fullmatch(r'(\d+)-(\d+)(-ocal\d+)?', k)
            if m and int(m[1]) and int(m[2]) and d[k]:
                out['%s-%s' % (m[1], m[2])] = float(m[1]), float(m[2])
    return out


def connus():
    """Les telescopes de la liste : appris, enregistres, et celui en cours."""
    out = {k: tuple(map(float, k.split('-'))) for k in _noms()}
    out.update(appris())
    if renseigne():
        t = lire()
        out[cle(t)] = t['diametre'], t['focale']
    return dict(sorted(out.items(), key=lambda i: i[1]))


def marges(t=None):
    """{'primaire', 'disque', 'position'} en px."""
    t = t or lire()
    f, n = t['focale'], t['focale'] / t['diametre']
    borne = lambda v: round(min(MAX_PX, max(MIN_PX, v)), 1)
    # 'disque' valide ; AFFINER x 'disque' est ce que le programme vise (utilisateur, 19/12 : 5 px acceptes, 2 vises)
    return {'primaire': borne(.005 * n**3 / (f * RAD_PX / 2)), 'disque': borne(DISQUE / n), 'position': 5.}
