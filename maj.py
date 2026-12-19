"""Nouvelle version disponible ? (utilisateur, 19/12). Lit seulement le numero publie sur GitHub, au demarrage, en fond.
Rien n'est envoye, rien ne s'installe seul. Hors ligne : silence. Le lien ouvert est toujours celui-ci, jamais lu en ligne."""
import re
import threading
import urllib.request

from diagnostic import VERSION

SOURCE = 'https://raw.githubusercontent.com/glachete/collimation-ocal/main/diagnostic.py'
PAGE = 'https://drive.google.com/file/d/1Gd-r5dLrErNF-u5_43yQOUle7xWlRBMZ/view'
NUMERO = re.compile(r'(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:-beta\.(\d{1,3}))?')


def rang(version):
    """'0.1.0-beta.5' -> (0, 1, 0, 5) ; une version finale passe apres ses betas. None si illisible."""
    m = NUMERO.fullmatch(version or '')
    return m and (*map(int, m.groups()[:3]), int(m[4]) if m[4] else 1000)


def publiee():
    """Numero publie, ou None (hors ligne, page absente, texte inattendu)."""
    try:
        with urllib.request.urlopen(SOURCE, timeout=5) as r:
            m = re.search(r"^VERSION = '([^'\n]{1,30})'", r.read(4096).decode('utf8', 'replace'), re.M)
        return m[1] if m and rang(m[1]) else None
    except (OSError, ValueError):
        return None


def nouvelle():
    v = publiee()
    return v if v and rang(v) > rang(VERSION) else None


def surveiller(prevenir):
    """prevenir(version) est appele depuis un autre fil, seulement s'il y a du nouveau."""
    def chercher():
        v = nouvelle()
        if v:
            prevenir(v)
    threading.Thread(target=chercher, daemon=True).start()
