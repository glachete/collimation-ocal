"""Langue de l'affichage : francais ou anglais (utilisateur, 19/12). Le programme raisonne et ecrit son journal en francais ;
la traduction se fait au moment d'afficher, a partir de anglais.py. N'utilise que Python seul : l'installation s'en sert."""
import ctypes
import os
import re
import sys
from functools import lru_cache

import donnees
from anglais import TEXTES

FICHIER = donnees.fichier('preferences.json')
LANGUES = ('fr', 'en')
JOKERS = {'{n}': r'([+-]?\d+(?:[.,]\d+)?)', '{v}': r'([ABC123](?: [B2] [C3])?)', '{}': r'(.+?)'}
_active = None


def _windows():
    """Francais si Windows (ou Linux) est en francais, anglais sinon."""
    if sys.platform.startswith('linux'):
        v = next((os.environ[k] for k in ('LC_ALL', 'LC_MESSAGES', 'LANG') if os.environ.get(k)), '')
        return 'fr' if v.startswith('fr') else 'en'
    if sys.platform == 'darwin':
        import subprocess
        try:
            v = subprocess.run(['defaults', 'read', '-g', 'AppleLocale'], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            v = ''
        return 'fr' if v.startswith('fr') else 'en'
    try:
        return 'fr' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x0c else 'en'
    except (AttributeError, OSError):
        return 'fr'


def active():
    global _active
    if _active is None:
        d = donnees.lire(FICHIER)
        voulu = d.get('langue') if isinstance(d, dict) else None
        _active = voulu if voulu in LANGUES else _windows()
    return _active


def choisir(langue, garder=True):
    """garder=False : pour cette execution seulement (essais)."""
    global _active
    if langue not in LANGUES:
        raise ValueError(langue)
    _active = langue
    if garder:
        d = donnees.lire(FICHIER)
        donnees.ecrire(FICHIER, {**(d if isinstance(d, dict) else {}), 'langue': langue})


def basculer():
    choisir('en' if active() == 'fr' else 'fr')


def _plat(t):
    return t.replace('’', "'")


def _modele(fr):
    return re.compile(''.join(JOKERS.get(m, re.escape(m)) for m in re.split(r'(\{[nv]?\})', _plat(fr))), re.S)


EXACTS = {_plat(fr): en for fr, en in TEXTES if '{' not in fr}
MODELES = [(_modele(fr), re.sub(r'\{[nv]\}', '{}', en)) for fr, en in TEXTES if '{' in fr]


def _entier(t):
    """Traduction d'un texte connu en entier, sinon None."""
    if t in EXACTS:
        return EXACTS[t]
    for motif, en in MODELES:
        m = motif.fullmatch(t)
        if m:
            return en.format(*(_anglais(g) for g in m.groups()))
    return None


@lru_cache(4096)
def _anglais(t):
    nu = t.strip()
    if not nu:
        return t
    avant, apres = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
    e = None
    if '\n' in nu:
        e = '\n'.join(_anglais(ligne) for ligne in nu.split('\n'))
    else:
        e = _entier(nu)
    if e is None:                       # plusieurs phrases accolees : la plus longue suite connue d'abord
        e = nu
        for c in reversed([m.end() for m in re.finditer(r'[.!?](?= )', nu)]):
            debut = _entier(nu[:c])
            if debut is not None:
                e = debut + ' ' + _anglais(nu[c + 1:])
                break
    return avant + e + apres


CONNUS = [_modele(fr) for fr, _ in TEXTES if '{' in fr and '{}' not in fr]       # phrases du programme, nombres et vis seulement


def connu(t):
    """True si chaque phrase vient du programme, sans partie libre : elle peut figurer dans le diagnostic partage."""
    t = _plat(t).strip()
    entier = lambda x: x in EXACTS or any(m.fullmatch(x) for m in CONNUS)
    return not t or entier(t) or any(entier(t[:m.end()]) and connu(t[m.end():]) for m in re.finditer(r'[.!?](?= )', t))


def tr(t):
    """Texte a afficher dans la langue choisie ; un texte inconnu reste tel quel."""
    if t:          # la fenetre qui y remplace OcalQt (vue_linux)
        return _tr(t) if t.startswith('Version publique ') else re.sub(r'(?<!sans )(?<!without )OcalQt', 'OcalVue', _tr(t))
    return _tr(t)


def _tr(t):
    if active() == 'fr' or not t:
        return t
    return re.sub(r'(?<=\d),(?=\d)', '.', _anglais(_plat(t)))
