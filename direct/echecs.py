"""Ce qui est dit quand la séance s'arrête (utilisateur, 31/12) : la cause si elle est connue, quoi changer avant de réessayer,
et l'invitation à envoyer un rapport. Le texte exact de l'erreur reste dans le journal."""
import re

SIGNALER = ('Signale aussi le problème avec le bouton : ton rapport aide à trouver la cause et à la corriger.')
MONTRER = 'Au prochain essai, tu montreras toi-même les deux miroirs.'
ABANDON = 'Les bords ne restent pas centrés'
TAILLE = .025           # meme taille a moins de cela (01/01, bilan a 1,8 %) ; ailleurs le secondaire depasse le primaire de 24 % au moins
MEME = .015             # part du rayon : même taille et même place à moins de cela, c'est sans doute un seul bord

CAUSES = [(genre, re.compile(motif, re.I), cause, essai) for genre, motif, cause, essai in (
    ('saisie', r'Saisis le bon Center Code|Porte-oculaire non pointé|Center Code (illisible|incomplet)|Focale ou diamètre', None, ''),
    ('bouge', r'L.OCAL bouge encore', 'L’OCAL ne revient pas à sa place.',
     'Visse-le à fond et vérifie qu’il n’a pas de jeu dans le porte-oculaire, puis réessaie.'),
    ('refus', r'ne permet pas de régler|n’autorise pas la caméra', None, ''),
    ('camera', r'Réglage refusé|Reglage refuse|réglages USB|demande USB refusée|Exposition ou focus non confirmé',
     'L’OCAL refuse un réglage.',
     'Ferme les autres applications caméra, débranche l’OCAL, rebranche-le directement sur l’ordinateur, puis réessaie.'),
    ('camera', r'absente ou incomplète|fig[ée]e|ne répond pas en direct|ne s.ouvre pas|Lecture USB bloquée|Transition caméra|'
               r'branchement de l OCAL|camera .*introuvable|OCAL introuvable|Camera indisponible|Image (indisponible|invalide)',
     'L’OCAL n’envoie plus d’images.',
     'Rebranche-le sur une autre prise USB de l’ordinateur, sans rallonge, puis réessaie. Si rien ne change, essaie un autre câble.'),
    ('lumiere', r'Trop de lumière', 'Il y a trop de lumière.', 'Vise un fond clair moins lumineux, jamais près du Soleil, puis réessaie.'),
    ('lumiere', r'Presque pas de lumière', 'Il n’y a presque pas de lumière.',
     'Éclaire le fond devant le tube : un mur clair ou un écran allumé, bien uniforme. Puis réessaie.'),
    ('lumiere', r'La lumière a changé|Comparaison des expositions|Contour sensible à la lumière', 'La lumière a changé pendant la mesure.',
     'Attends une lumière stable, avec un fond clair bien uniforme, puis réessaie.'),
    ('centre', r'Référence du centre modifiée|Centre modifié|Référence de séance|Référence différente|Orientation ou référence absente|Cadrage modifié',
     'Le centre ne correspond plus à celui du début de la séance.', 'Vérifie que l’OCAL est bien serré, sans jeu, puis réessaie.'),
    ('po', r'^(Bord du |(Le )?centre du |Rayon du |Ajustement du |Le )?porte-oculaire|^(Contour|Aucun pic stable) du po\b', 'Le bord du porte-oculaire n’est pas lu avec certitude.',
     'Vérifie que l’OCAL est bien enfoncé et serré, avec un fond clair bien uniforme, puis réessaie.'),
    ('abandon', ABANDON, 'Au contrôle final, les bords ne restent pas centrés.',
     'Quelque chose bouge encore. Vérifie que l’OCAL et le porte-oculaire n’ont pas de jeu et que les vis sont serrées, sans forcer, puis réessaie.'),
    ('bords', r'contour|bord|rayon|secondaire|primaire|netteté|cercle|arc |zoom|orientation', 'Le bord d’un miroir est mal lu.',
     'Place un fond clair bien uniforme devant le tube et ne touche plus au télescope, puis réessaie.'),
)]


def genre(exc):
    return next((g for g, m, *_ in CAUSES if m.search(str(exc))), 'inconnu')


REVIENT = 'Dès qu’il est rebranché, je recommence tout seul.'


def message(exc, absent=None, montrer=True, relance=True, seul=False):
    """Phrase affichée. absent : texte de ocal_modele.absent() quand l'ordinateur ne voit plus l'OCAL.
    seul : la seance repartira sans clic au retour de l'OCAL."""
    texte = str(exc)
    g, cause, essai = next(((g, c, e) for g, m, c, e in CAUSES if m.search(texte)), ('inconnu', 'Arrêt imprévu, la cause n’est pas connue.',
                                                                                   'Tu peux réessayer.'))
    if g == 'saisie':                       # rien n'est en panne : pas de rapport demandé
        return texte
    if g == 'refus':
        return texte + ' ' + SIGNALER
    if g == 'camera' and absent:
        cause, essai = absent, 'Puis réessaie.'
    if not relance:
        return cause + ' Ferme avec Stop, puis relance.'
    return ' '.join(p for p in (cause, essai, REVIENT if seul and g == 'camera' else '', MONTRER if montrer and g == 'bords' else '', SIGNALER) if p)


def meme_bord(secondaire, primaire):
    """Deux cercles (x, y, rayon) presque identiques. Une vraie superposition existe (manuel p. 8) : question posée, jamais un refus."""
    (x, y, r), (u, v, s) = secondaire[:3], primaire[:3]
    return abs(r - s) <= TAILLE * s and ((x - u) ** 2 + (y - v) ** 2) ** .5 <= MEME * s
