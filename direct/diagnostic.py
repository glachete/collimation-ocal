"""Rapport volontaire, local, par liste blanche. Ne recopie aucune ligne libre."""
import re
import sys
from pathlib import Path

import commun
import langue
import rapport_ocal
from rapport_ocal import (ARRET, BORD, CAPTURE, DEMARRAGE, ERREURS, IMAGE, INSTABLE,
                          LIEU, MAL_LU, MATERIEL, STABLE, materiel)

VERSION = '0.1.0-beta.55'
EDITION = 'OCAL Autonome EXP4'
# (francais, anglais), 4 au plus, courtes. Lues aussi en ligne par maj.py : texte simple seulement.
NOUVEAUTES = (
    ('Rapports automatiques : la question est reposée. Les images d’un souci partent avec le bilan, si tu laisses la case cochée (PC direct).',
     'Automatic reports: the question is asked again. Pictures of a problem are sent with the report if you leave the box ticked (PC direct).'),
    ('« Signaler un problème » : quand la mesure saute, les deux images qui se contredisent sont jointes (PC direct).',
     '“Report a problem”: when the measurement jumps, the two conflicting images are attached (PC direct).'),
    ('Mesure qui saute : plus aucun conseil de vis tant qu’elle n’est pas stable (PC et Android).',
     'Jumping measurement: no screw advice until it is stable (PC and Android).'),
    ('Porte-oculaire : si le programme a d’abord pris un miroir pour lui, il reconnaît le bord plus grand autour et se corrige (PC et Android).',
     'Focuser: if the program first mistook a mirror for it, it now recognises the larger edge around it and corrects itself (PC and Android).'),
)
ICI = Path(__file__).resolve().parent
SYSTEME = re.compile(r'Systeme ((?:windows|linux|mac)(?: [A-Za-z0-9._?-]{1,20}){1,3})')


def du_programme(nom):
    return (ICI / nom).exists() or nom[:-3] in commun.PARTAGES


def lieu_arret(exc):
    return rapport_ocal.lieu_arret(exc, du_programme)


def resume(lignes):
    return rapport_ocal.resume(lignes, VERSION, EDITION, du_programme, SYSTEME)


def exporter(dossier=ICI):
    return rapport_ocal.exporter(dossier, resume)


if __name__ == '__main__':
    if '--en' in sys.argv:
        langue.choisir('en', garder=False)
    try:
        print(exporter().name, langue.tr('créé dans le dossier du programme. Rien n’a été envoyé.'))
    except (OSError, ValueError):
        sys.exit(langue.tr('Export impossible. Vérifie le dossier et lance une séance avant de réessayer.'))
