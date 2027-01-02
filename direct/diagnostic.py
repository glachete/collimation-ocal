"""Rapport volontaire, local, par liste blanche. Ne recopie aucune ligne libre."""
import re
import sys
from pathlib import Path

import commun
import langue
import rapport_ocal
from rapport_ocal import (ARRET, BORD, CAPTURE, DEMARRAGE, ERREURS, IMAGE, INSTABLE,
                          LIEU, MAL_LU, MATERIEL, STABLE, materiel)

VERSION = '0.1.0-beta.53'
EDITION = 'OCAL Autonome EXP4'
# (francais, anglais), 4 au plus, courtes. Lues aussi en ligne par maj.py : texte simple seulement.
NOUVEAUTES = (
    ('Porte-oculaire : si le programme a d’abord pris un miroir pour lui, il reconnaît le bord plus grand autour et se corrige (PC et Android).',
     'Focuser: if the program first mistook a mirror for it, it now recognises the larger edge around it and corrects itself (PC and Android).'),
    ('Netteté : toute la plage de la caméra est cherchée pour les trois bords, porte-oculaire très proche compris (PC et Android).',
     'Sharpness: the whole focus range of the camera is searched for all three edges, including a very close focuser (PC and Android).'),
    ('Primaire à montrer à la main : la netteté est faite avant de te demander les points (PC et Android).',
     'Showing the primary by hand: the image is focused before you are asked for the points (PC and Android).'),
    ('Bouton « Autre netteté » aussi pour montrer le secondaire et le primaire (PC).',
     '“Other sharpness” button also when showing the secondary and the primary (PC).'),
    ('La hauteur du secondaire est toujours donnée à la fin, même quand elle est bonne (PC et Android).',
     'The secondary height is always given at the end, even when it is fine (PC and Android).'),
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
