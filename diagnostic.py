"""Rapport volontaire, local, par liste blanche. Ne recopie aucune ligne libre."""
import json
import re
import sys
from pathlib import Path

VERSION = '0.1.0-beta.5'
ICI = Path(__file__).resolve().parent
NUM = r'([+-]?\d{1,5}(?:\.\d{0,10})?(?:e[+-]?\d{1,2})?)'
BORD = re.compile(r'Étapes OCAL (po|secondaire|primaire) focus (\d{1,4}) expo (-?\d{1,2}) GD HB R \[\s*' +
                  r'\s+'.join([NUM]*3) + r'\s*\]')
VIS = re.compile(r'Vis en direct (secondaire|primaire) ([ABC123]) \[[^]]{1,90}\] tremblement (\d{1,3}\.\d) derive (\d{1,3}\.\d) px')
ERREURS = {'ValueError','RuntimeError','ImportError','ModuleNotFoundError','OSError','PermissionError','TimeoutError','TypeError','KeyError'}


def resume(lignes):
    bilan = {'version': VERSION, 'python_export': '%d.%d' % sys.version_info[:2], 'seance': None}
    trace = False
    for ligne in lignes:
        if not re.match(r'^\d\d:\d\d:\d\d ', ligne):
            genre = ligne.split(':', 1)[0]
            if trace and genre in ERREURS:
                bilan['seance']['erreurs'][-1] = genre
                trace = False
            continue
        trace = False
        texte = ligne[9:].strip()
        if texte.startswith(('Depart : affichage ', '=' * 20)):
            bilan['seance'] = {'bords': {}, 'vis': {}, 'erreurs': [], 'trois_references': False}
        s = bilan['seance']
        if s is None:
            continue
        b = BORD.fullmatch(texte)
        v = VIS.fullmatch(texte)
        if b:
            nom, f, e, x, y, r = b.groups()
            s['bords'][nom] = dict(focus=int(f), exposition=int(e), x_px=round(float(x),2),
                                    y_px=round(float(y),2), rayon_px=round(float(r),2))
        elif v:
            miroir, vis, bruit, derive = v.groups()
            s['vis'][miroir + ' ' + vis] = dict(bruit_px=float(bruit), derive_px=float(derive))
        elif texte.startswith('Reference impossible, '):
            s['erreurs'].append('reference_indisponible')
        elif texte.startswith('Refus '):
            cible = texte.split()[1:2]
            if cible and cible[0] in ('po', 'secondaire', 'primaire'):
                s['erreurs'].append('refus_' + cible[0])
        elif texte.startswith('Etape 4 reflet stable '):
            s['reflet_stable'] = True
        elif texte.startswith(('Arret demande', 'Accueil stop', 'Evenement stop')):
            s['arret_demande'] = True
        elif texte.startswith('Tailles apprises '):
            s['tailles_apprises'] = True
        elif texte.startswith('Premiere fois avec ce telescope '):
            s['tailles_apprises'] = False
        elif texte.startswith('Trois références du cycle '):
            s['trois_references'] = True
        elif texte.startswith('Traceback (most recent call last)'):
            s['erreurs'].append('exception')
            trace = True
        elif texte.split(':',1)[0] in ERREURS:
            s['erreurs'].append(texte.split(':',1)[0])
    return bilan


def exporter(dossier=ICI):
    journal = dossier / 'donnees' / 'guidage.log'
    with journal.open(encoding='utf8', errors='replace') as f:
        rapport = resume(f)
    if rapport['seance'] is None:
        raise ValueError('Aucune séance identifiable dans le journal.')
    sortie = dossier / 'Diagnostic-OCAL.json'
    sortie.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding='utf8')
    return sortie


if __name__ == '__main__':
    import langue
    if '--en' in sys.argv:
        langue.choisir('en', garder=False)
    try:
        print(exporter().name, langue.tr('créé dans le dossier du programme. Rien n’a été envoyé.'))
    except (OSError, ValueError):
        sys.exit(langue.tr('Export impossible. Vérifie le dossier et lance une séance avant de réessayer.'))
