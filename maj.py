"""Nouvelle version disponible ? (utilisateur, 19/12). Lit seulement le numero publie sur GitHub, au demarrage, en fond.
Rien n'est envoye, rien ne s'installe seul. Hors ligne : silence. Le lien ouvert est toujours celui-ci, jamais lu en ligne."""
import ast
import re
import threading
import urllib.request

import donnees
from diagnostic import NOUVEAUTES, VERSION

SOURCE = 'https://raw.githubusercontent.com/glachete/collimation-ocal/main/diagnostic.py'
PAGE = 'https://drive.google.com/file/d/1Gd-r5dLrErNF-u5_43yQOUle7xWlRBMZ/view'
VUE = donnees.fichier('preferences.json')
NUMERO = re.compile(r'(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:-beta\.(\d{1,3}))?')


def rang(version):
    """'0.1.0-beta.5' -> (0, 1, 0, 5) ; une version finale passe apres ses betas. None si illisible."""
    m = NUMERO.fullmatch(version or '')
    return m and (*map(int, m.groups()[:3]), int(m[4]) if m[4] else 1000)


def nouveautes(source):
    """Liste (francais, anglais) ecrite dans ce texte de diagnostic.py ; vide au moindre doute. Rien n'est execute."""
    m = re.search(r'^NOUVEAUTES = (\(\n.{0,3000}?^\))', source, re.M | re.S)
    try:
        v = ast.literal_eval(m[1]) if m else ()
        return [(fr[:200], en[:200]) for fr, en in v][:4] if all(isinstance(t, str) for p in v for t in p) else []
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return []


en_ligne = []                   # nouveautes de la version publiee, remplies par publiee()


def publiee():
    """Numero publie, ou None (hors ligne, page absente, texte inattendu)."""
    try:
        with urllib.request.urlopen(SOURCE, timeout=5) as r:
            source = r.read(8192).decode('utf8', 'replace').replace('\r\n', '\n')
        m = re.search(r"^VERSION = '([^'\n]{1,30})'", source, re.M)
        en_ligne[:] = nouveautes(source)
        return m[1] if m and rang(m[1]) else None
    except (OSError, ValueError):
        return None


def nouvelle():
    v = publiee()
    return v if v and rang(v) > rang(VERSION) else None


def a_presenter(deja_utilise):
    """Nouveautes a montrer une seule fois, au premier lancement de cette version. Rien a une toute premiere installation."""
    d = donnees.lire(VUE, {})
    d = d if isinstance(d, dict) else {}
    repris = d.pop('repris_de', None)           # reglages de l'ancienne version, copies par reprise.py : dit une fois
    if d.get('version_vue') == VERSION and not repris:
        return []
    donnees.ecrire(VUE, {**d, 'version_vue': VERSION})
    dit = [('Réglages repris de la version %s : télescopes, vis et Center Code. L’ancien dossier n’a pas été modifié.' % repris,
            'Settings taken from version %s: telescopes, screws and Center Code. The old folder was not changed.' % repris)] if repris else []
    return dit + list(NOUVEAUTES) if deja_utilise or repris else []


def surveiller(prevenir):
    """prevenir(version) est appele depuis un autre fil, seulement s'il y a du nouveau."""
    def chercher():
        v = nouvelle()
        if v:
            prevenir(v)
    threading.Thread(target=chercher, daemon=True).start()
