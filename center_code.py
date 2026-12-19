"""Center Code de l'OCAL : propre a chaque exemplaire. OcalQt fait foi, le programme ne l'ecrit jamais.

Il est lu a chaque ouverture et confirme une seule fois (utilisateur, 18/12). Il peut aussi etre saisi dans la page materiel
quand on change d'OCAL : la saisie ne remplace pas OcalQt, elle sert de controle. Aucun conflit possible : on mesure
toujours avec le code lu dans OcalQt, et seulement s'il est confirme ou identique a la saisie.
Fichier : {nom de la camera: {'confirme': [x, y], 'saisi': [x, y]}}."""
import donnees

FICHIER = donnees.fichier('center_code.json')


def _tout():
    d = donnees.lire(FICHIER, {})
    return d if isinstance(d, dict) else {}


def _paire(v):
    try:
        x, y = (int(round(float(a))) for a in v)
        return x, y
    except (TypeError, ValueError):
        return None


def verifier(x, y, taille=(4000, 3000)):
    """Code plausible : pres du milieu de l'image."""
    p = _paire((x, y))
    if p is None or abs(p[0] - taille[0] / 2) > taille[0] / 10 or abs(p[1] - taille[1] / 2) > taille[1] / 10:
        raise ValueError('Center Code invraisemblable pour cet OCAL.')
    return p


def confirme(camera):
    return _paire(_tout().get(camera, {}).get('confirme'))


def attendu(camera):
    """Code affiche dans la page materiel : la saisie en attente, sinon le code confirme."""
    return _paire(_tout().get(camera, {}).get('saisi')) or confirme(camera)


def saisir(camera, x, y, taille=(4000, 3000)):
    p, d = verifier(x, y, taille), _tout()
    c = d.setdefault(camera, {})
    c.pop('saisi', None)
    if p != _paire(c.get('confirme')):
        c['saisi'] = list(p)
    donnees.ecrire(FICHIER, d)


def confirmer(camera, code):
    d = _tout()
    d[camera] = {'confirme': list(_paire(code))}
    donnees.ecrire(FICHIER, d)


def etat(camera, lu):
    """'connu' : rien a demander ; 'saisi' : nouveau code, egal a la saisie ; 'premier' ou 'change' : a confirmer."""
    lu, a, c = _paire(lu), attendu(camera), confirme(camera)
    if lu == a:
        return 'connu' if lu == c else 'saisi'
    return 'premier' if a is None else 'change'
