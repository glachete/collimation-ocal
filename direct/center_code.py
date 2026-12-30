"""Center Code de l'OCAL : propre a chaque exemplaire. OcalQt fait foi, le programme ne l'ecrit jamais.

Il est lu a chaque ouverture et confirme une seule fois (utilisateur, 18/12). Il peut aussi etre saisi dans la page materiel
quand on change d'OCAL : la saisie ne remplace pas OcalQt, elle sert de controle. Aucun conflit possible : on mesure
toujours avec le code lu dans OcalQt, et seulement s'il est confirme ou identique a la saisie.
Fichier : {nom de la camera: {'confirme': [x, y], 'saisi': [x, y]}}."""
import re

import donnees

FICHIER = donnees.fichier('center_code.json')


def _tout():
    d = donnees.lire(FICHIER, {})
    return d if isinstance(d, dict) else {}


def _paire(v):
    try:
        x, y = (float(a) for a in v)
        return (x, y) if 0 < x < 10000 and 0 < y < 10000 else None
    except (TypeError, ValueError):
        return None


def lire(texte):
    """Les deux nombres ecrits par l'utilisateur, avec ou sans decimales : « 2012 / 1521 », « 2012,0 1521,0 », « 2012,1521 »."""
    m = re.fullmatch(r"\s*(?:0\s+0\s+)?(?:[Xx]\s*[:=]?\s*)?(\d{3,4}(?:[.,]\d{1,8})?)(?:\s*[/;,]\s*|\s+)(?:[Yy]\s*[:=]?\s*)?(\d{3,4}(?:[.,]\d{1,8})?)\s*", texte)
    if not m:
        raise ValueError("Center Code incomplet")
    return verifier(*(v.replace(",",".") for v in m.groups()))

def plausible(code, taille=(4000, 3000)):
    """Pres du milieu de l'image. Sert a prevenir, jamais a bloquer (utilisateur, 20/12)."""
    return all(abs(v - t / 2) <= t / 10 for v, t in zip(code, taille))


def conseil(code, modele, tailles):
    """(phrase, code corrige ou None) pour un code incoherent avec ce modele d'OCAL ; None si tout va bien. Jamais bloquant."""
    if plausible(code, tailles[modele]):
        return None
    if plausible(code[::-1], tailles[modele]):
        return 'X et Y du Center Code semblent inversés.', tuple(code[::-1])
    if any(plausible(code, t) for t in tailles.values()):
        return 'Ce Center Code va avec un autre modèle d’OCAL. Vérifie le modèle choisi.', None
    return 'Ce Center Code paraît incohérent pour cet OCAL.', None


def verifier(x, y):
    p = _paire((x, y))
    if p is None:
        raise ValueError('Center Code illisible dans Matériel.')
    return p


def confirme(camera):
    return _paire(_tout().get(camera, {}).get('confirme'))


def attendu(camera):
    """Code affiche dans la page materiel : la saisie en attente, sinon le code confirme."""
    return _paire(_tout().get(camera, {}).get('saisi')) or confirme(camera)


def saisir(camera, x, y):
    p, d = verifier(x, y), _tout()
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


def ocals():
    """[{'nom', 'modele', 'code'}] : les OCAL enregistres dans « Ton matériel » (utilisateur, 29/12)."""
    l = donnees.lire(FICHIER.with_name('ocals.json'), [])
    return [{'nom': str(x.get('nom', '')), 'modele': str(x.get('modele', 'auto')), 'code': _paire(x.get('code'))}
            for x in l if isinstance(x, dict) and _paire(x.get('code'))] if isinstance(l, list) else []


def garder_ocal(i, nom, modele, code):
    """Corrige l'OCAL i de la liste, ou l'ajoute (i None). Un meme Center Code reste un seul OCAL."""
    l = ocals()
    p = verifier(*code)
    if i is None or i >= len(l):
        i = next((j for j, x in enumerate(l) if x['code'] == p), len(l))
    ancien = l[i]['nom'] if i < len(l) else ''
    l[i:i + 1] = [{'nom': ' '.join(nom.split())[:30] or ancien, 'modele': modele, 'code': p}]
    donnees.ecrire(FICHIER.with_name('ocals.json'), l)
