"""Rapport volontaire, local, par liste blanche. Ne recopie aucune ligne libre."""
import re
import sys
from pathlib import Path

import commun
import langue
import rapport_ocal
from rapport_ocal import (ARRET, BORD, CAPTURE, DEMARRAGE, ERREURS, IMAGE, INSTABLE,
                          LIEU, MAL_LU, MATERIEL, STABLE, materiel)

VERSION = '0.1.0-beta.56'
EDITION = 'OCAL Autonome EXP4'
# (francais, anglais), 4 au plus, courtes. Lues aussi en ligne par maj.py : texte simple seulement.
NOUVEAUTES = (
    ('Primaire : la mise au point du reflet de l’OCAL tombe au même endroit à chaque fois, l’image est nette (PC et Android).',
     'Primary: the OCAL reflection is now focused at the same place every time, with a sharp image (PC and Android).'),
    ('Secondaire dans la tolérance : le bouton s’appelle « Continuer » et passe directement à la suite (PC et Android).',
     'Secondary within tolerance: the button reads “Continue” and goes straight to the next step (PC and Android).'),
    ('Rapports automatiques : la question est reposée. Les images d’un souci partent pendant la séance, si tu laisses la case cochée (PC direct).',
     'Automatic reports: the question is asked again. Pictures of a problem are sent during the session if you leave the box ticked (PC direct).'),
    ('Mesure qui saute d’un bord à son voisin sans rien toucher : corrigé, même quand le secondaire coupe le reflet du primaire (PC et Android).',
     'Measurement jumping between two neighbouring edges with nothing touched: fixed, even when the secondary cuts the primary reflection (PC and Android).'),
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
