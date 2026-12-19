"""Tout ce qui appartient a l'utilisateur est dans le dossier « donnees », a cote du programme et jamais partage :
reglages, vis apprises, Center Code confirme, centre valide, journal. Le reste du dossier est le programme."""
import json
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent / 'donnees'


def fichier(nom):
    DOSSIER.mkdir(exist_ok=True)
    return DOSSIER / nom


def lire(chemin, defaut=None):
    try:
        return json.loads(Path(chemin).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return defaut


def ecrire(chemin, valeur):
    chemin = Path(chemin)
    tmp = chemin.with_suffix('.tmp')
    tmp.write_text(json.dumps(valeur, ensure_ascii=False), encoding='utf8')
    tmp.replace(chemin)
