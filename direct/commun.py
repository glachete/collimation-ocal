"""Modules communs aux deux versions PC (29/12) : une seule copie, dans le dossier principal.
Les ZIP les remettent a cote du programme : rien n'est alors cherche ailleurs. A importer en premier.
« donnees » reste propre a chaque version : il dit ou sont les reglages."""
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
PARTAGES = ('affichage_ocal', 'araignee_ocal', 'auto_po', 'bilan', 'bord_connu', 'bord_partiel', 'camera_linux', 'capture_ocal',
            'cercle_bleu', 'deroule', 'echecs', 'envoi', 'etapes_ocal', 'focus_ocal', 'maj',
            'mesure_ocal', 'methodes', 'ocal_modele', 'parcours_ocal', 'proprietes', 'rapport_ocal', 'reflet_ocal',
            'reprise', 'rotation_ocal', 'secondaire', 'tailles', 'telescope', 'trois_methodes', 'trois_vis',
            'voix_ocal', 'vue_vis')

if not (ICI / (PARTAGES[0] + '.py')).exists():
    sys.path.append(str(ICI.parent))            # en dernier : les modules de ce dossier passent d'abord
