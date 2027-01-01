"""Rapport volontaire, local, par liste blanche. Ne recopie aucune ligne libre."""
import json
import re
import sys
import time
from pathlib import Path

import commun
import langue

VERSION = '0.1.0-beta.45'
EDITION = 'OCAL Autonome EXP4'
# (francais, anglais), 4 au plus, courtes. Lues aussi en ligne par maj.py : texte simple seulement.
NOUVEAUTES = (
    ('Porte-oculaire : un miroir n’est plus pris à sa place, et en cas de doute le cercle t’est montré. L’écran dit clairement quand il faut cliquer. OCAL sans image ou lent : message rapide, quoi faire.',
     'Focuser: a mirror is no longer mistaken for it, and when in doubt the circle is shown to you. The screen says clearly when to click. OCAL slow or without image: quick message, what to do.'),
    ('Deux tutoriels animés, préparation puis collimation, au premier lancement et dans la page « i ». Tout suit le manuel OCAL.',
     'Two animated tutorials, preparation then collimation, at first launch and on the “i” page. They follow the OCAL manual.'),
    ('Un souci pendant la séance ? Le programme dit la cause s’il la connaît, quoi changer, et propose « Réessayer » ou « Signaler un problème ».',
     'Something went wrong during a session? The program gives the cause when it knows it, what to change, and offers “Try again” or “Report a problem”.'),
    ('Même bord lu pour le secondaire et le primaire : c’est dit avant de toucher aux vis. Hauteur : « à monter » ou « à descendre ». Test A B C : A est la vis côté porte-oculaire.',
     'Same edge read for the secondary and the primary: you are told before touching any screw. Height: “to raise” or “to lower”. Test A B C: A is the screw on the focuser side.'),
)
ICI = Path(__file__).resolve().parent
NUM = r'([+-]?\d{1,5}(?:\.\d{0,10})?(?:e[+-]?\d{1,2})?)'
BORD = re.compile(r'Étapes OCAL (po|secondaire|primaire) focus (\d{1,4}) expo (-?\d{1,2}) GD HB R \[\s*' +
                  r'\s+'.join([NUM]*3) + r'\s*\]')
VIS = re.compile(r'Vis en direct (secondaire|primaire) ([ABC123]) \[[^]]{1,90}\] tremblement (\d{1,3}\.\d) derive (\d{1,3}\.\d) px')
ERREURS = {'ValueError','RuntimeError','ImportError','ModuleNotFoundError','OSError','PermissionError','TimeoutError','TypeError','KeyError',
           'ZeroDivisionError','IndexError','AttributeError'}

MATERIEL = re.compile(r'Materiel version (\d+\.\d+\.\d+(?:-beta\.\d+)?) ocal ([234]|auto) reconnu ([234]|non) focale (\d{2,5}) '
                      r'diametre (\d{2,4}) ecran (\d{3,5})x(\d{3,5}) cameras \[([A-Za-z0-9 .,-]{0,200})\]')
CAMERA = re.compile(r'(?i)(oca|usb camera|usb2|4k|hd |mg-)[a-z0-9 .-]{0,30}')   # noms generiques ; un nom personnel n'est jamais repris
IMAGE = re.compile(r'OCAL .{1,40} image \((\d{3,5}), (\d{3,5})\) curseurs ')
CURSEUR = re.compile(r"'Camera Parameters/(Gain|Exposure|Brightness|Focus)': (?:(None)|\{'min': (-?\d{1,6}), 'max': (-?\d{1,6}))")
ARRET = re.compile(r'Lieu de l arret ([a-z_]{2,30}\.py) ligne (\d{1,5}), ([a-z_0-9]{1,40})')
LIEU = re.compile(r'\s*File ".*?([a-z_]{2,30}\.py)", line (\d{1,5}), in ([a-z_]{1,40}|<module>)\s*$')
DERNIERS = 6
DEMARRAGE = ('saisie du telescope', 'ouverture de la fenetre OCAL', 'lecture des reglages', 'ouverture de la camera', 'camera ouverte')
SYSTEME = re.compile(r'Systeme ((?:windows|linux|mac)(?: [A-Za-z0-9._?-]{1,20}){1,3})')
CAPTURE = re.compile(r'Capture (\d{3,5}) x (\d{3,5}), (\d{1,3}\.\d\d) s par image')
PO_VU = re.compile(r'Porte-oculaire : centre capteur (\d{1,4}\.\d\d) (\d{1,4}\.\d\d), rayon (\d{1,4}\.\d), X/Y OcalQt \((-?\d{1,4}), (-?\d{1,4})\)')
CENTRE = re.compile(r"Center Code (?:lu dans OcalQt|local) \((\d{1,4})(?:\.\d+)?, (\d{1,4})(?:\.\d+)?\) X/Y (-?\d{1,4})(?:\.\d+)? (-?\d{1,4})(?:\.\d+)?")
_N = r'(-?\d{1,4}(?:\.\d{1,2})?)'
STABLE = re.compile(r'Stable (primaire|secondaire) gd %s hb %s r %s' % ((_N,) * 3))
INSTABLE = re.compile(r'Instable (primaire|secondaire) \[%s, %s, %s\]' % ((_N,) * 3))
MAL_LU = re.compile(r'Bord mal lu (primaire|secondaire) (\d{1,2}) images sur (\d{1,2})')
LUMIERE = re.compile(r'Lumiere : pose de base (-?\d{1,2}) gain (\d{1,4}) luminosite (\d{1,4}) fond clair (\d{1,3})/255')


def bords_vus(texte):
    """« Tailles vues {...} » -> {bord: [[rayon px, nettete, focus], ...]}, nombres seulement."""
    texte = re.sub(r'np\.\w+\(([^()]*)\)', r'\1', texte)
    return {nom: [[int(r), float(q), int(f)] for r, q, f in re.findall(r'\((\d{1,4}), (-?\d{1,6}\.\d{1,2}), (\d{1,4})\)', liste)]
            for nom, liste in re.findall(r"'(po|secondaire|primaire)': \[([^]]{0,400})\]", texte)}


def materiel(version, choix, reconnu, focale, diametre, ecran, cameras):
    """Ligne du journal relue par resume(). Aucun nom de camera personnel."""
    noms = [c for c in cameras if CAMERA.fullmatch(c)]
    return 'Materiel version %s ocal %s reconnu %s focale %.0f diametre %.0f ecran %dx%d cameras [%s]' % (
        version, choix, reconnu or 'non', focale, diametre, *ecran, ', '.join(noms + ['autre'] * (len(cameras) - len(noms))))


def du_programme(nom):
    return (ICI / nom).exists() or nom[:-3] in commun.PARTAGES


def lieu_arret(exc):
    """Ligne de journal : le dernier endroit du programme traverse par l'erreur, jamais un chemin ni un texte de l'ordinateur."""
    import traceback
    vus = [(Path(f.filename).name, f.lineno, f.name) for f in traceback.extract_tb(exc.__traceback__)]
    vus = [v for v in vus if re.fullmatch(r'[a-z_]{2,30}\.py', v[0]) and du_programme(v[0]) and re.fullmatch('[a-z_0-9]{1,40}', v[2])]
    return 'Lieu de l arret ' + ('%s ligne %d, %s' % vus[-1] if vus else 'inconnu')


def resume(lignes):
    bilan = {'version': VERSION, 'edition': EDITION, 'python_export': '%d.%d' % sys.version_info[:2], 'seance': None}
    trace = False
    for ligne in lignes:
        if not re.match(r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9] ', ligne):
            genre, _, suite = ligne.partition(':')
            lieu = LIEU.match(ligne)
            if trace and lieu and du_programme(lieu[1]):     # fichiers du programme seulement
                bilan['seance']['lieu_erreur'] = '%s ligne %s, %s' % lieu.groups()
            elif trace and genre in ERREURS:
                bilan['seance']['erreurs'][-1] = genre
                if langue.connu(suite):
                    bilan['seance']['message_erreur'] = suite.strip()
                trace = False
            continue
        trace = False
        texte = ligne[9:].strip()
        if texte.startswith(('Depart : affichage ', '=' * 20)):
            avant = bilan['seance'] if texte.startswith('Depart') else None
            bilan['seance'] = {'bords': {}, 'vis': {}, 'erreurs': [], 'trois_references': False}
            bilan['seance'].update({k: avant[k] for k in ('systeme', 'materiel', 'demarrage', 'demarrage_heure') if avant and k in avant})
        s = bilan['seance']
        if s is None:
            continue
        # Dernier événement dans l'ordre du journal, y compris au passage de minuit.
        s['derniere_heure'] = ligne[:8]
        s.setdefault('etat_fin', 'en_cours')
        if (texte.startswith('Traceback (most recent call last)') or
                (texte.startswith('Arret ') and texte != 'Arret demande') or
                texte.split(':', 1)[0] in ERREURS):
            s['etat_fin'] = 'erreur'
        elif texte in ('Camera liberee par Stop', 'OcalQt ferme avec Stop', 'Session terminee') and s['etat_fin'] != 'erreur':
            s['etat_fin'] = 'arrete'
        a = ARRET.fullmatch(texte)
        if a and du_programme(a[1]):
            s['lieu_erreur'] = '%s ligne %s, %s' % a.groups()
        b = BORD.fullmatch(texte)
        v = VIS.fullmatch(texte)
        m, i = MATERIEL.fullmatch(texte), IMAGE.match(texte)
        if b:
            nom, f, e, x, y, r = b.groups()
            s['bords'][nom] = dict(focus=int(f), exposition=int(e), x_px=round(float(x),2),
                                    y_px=round(float(y),2), rayon_px=round(float(r),2))
        elif v:
            miroir, vis, bruit, derive = v.groups()
            s['vis'][miroir + ' ' + vis] = dict(bruit_px=float(bruit), derive_px=float(derive))
        elif m:
            s['materiel'] = dict(version=m[1], ocal_choisi=m[2], ocal_reconnu=m[3], focale=int(m[4]), diametre=int(m[5]),
                                 ecran=[int(m[6]), int(m[7])], cameras=m[8])
        elif i:
            s['image'] = [int(i[1]), int(i[2])]
            s['curseurs'] = {n: 'absent' if rien else [int(a), int(b)] for n, rien, a, b in CURSEUR.findall(texte)}
        elif texte.startswith('Demarrage ') and texte[10:] in DEMARRAGE:
            s['demarrage'], s['demarrage_heure'] = texte[10:], ligne[:8]
        elif SYSTEME.fullmatch(texte):
            s['systeme'] = SYSTEME.fullmatch(texte)[1]
        elif CAPTURE.fullmatch(texte):
            c = CAPTURE.fullmatch(texte)
            s['capture'] = dict(largeur=int(c[1]), hauteur=int(c[2]), secondes_par_image=float(c[3]))
        elif texte.startswith('Tailles vues '):
            s['bords_vus'] = bords_vus(texte)
        elif PO_VU.fullmatch(texte):
            c = PO_VU.fullmatch(texte)
            s['porte_oculaire'] = dict(centre=[float(c[1]), float(c[2])], rayon_px=float(c[3]), decalage=[int(c[4]), int(c[5])])
        elif texte.startswith('Porte-oculaire pas vu au centre attendu'):
            s['porte_oculaire_cherche_partout'] = True
        elif CENTRE.fullmatch(texte):
            s['center_code'], s['xy'] = [int(v) for v in CENTRE.fullmatch(texte).groups()[:2]], [int(v) for v in CENTRE.fullmatch(texte).groups()[2:]]
        elif LUMIERE.match(texte):
            s['lumiere'] = dict(zip(('pose', 'gain', 'luminosite', 'fond_clair'), map(int, LUMIERE.match(texte).groups())))
        elif texte.startswith('Panneau '):
            if langue.connu(texte[8:]):
                s['derniers_messages'] = (s.get('derniers_messages', []) + [ligne[9:].strip()[8:]])[-DERNIERS:]
        elif STABLE.fullmatch(texte) or INSTABLE.fullmatch(texte) or MAL_LU.fullmatch(texte):
            # Les derniers controles : place du bord, ou de combien sa lecture bouge (29/12 : le rapport ne le disait pas).
            c, i, l = STABLE.fullmatch(texte), INSTABLE.fullmatch(texte), MAL_LU.fullmatch(texte)
            vu = (dict(bord=c[1], x_px=float(c[2]), y_px=float(c[3]), rayon_px=float(c[4])) if c else
                  dict(bord=i[1], bouge_px=[float(i[2]), float(i[3]), float(i[4])]) if i else
                  dict(bord=l[1], images_lues=int(l[2]), images=int(l[3])))
            s['controles'] = (s.get('controles', []) + [vu])[-12:]
        elif re.fullmatch(r'Images manquees \d{1,4}', texte):
            s['images_manquees'] = s.get('images_manquees', 0) + int(texte.split()[-1])
        elif texte.startswith('Meme bord lu deux fois'):
            s['meme_bord_lu_deux_fois'] = s.get('meme_bord_lu_deux_fois', 0) + 1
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
    heure = rapport['seance'].pop('demarrage_heure', None)
    if heure:                           # clic trop rapide, ou vraiment bloque ?
        h, m, s = map(int, heure.split(':'))
        t = time.localtime()
        rapport['seance']['demarrage_secondes'] = (t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec - h * 3600 - m * 60 - s) % 86400
    sortie = dossier / 'Diagnostic-OCAL.json'
    sortie.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding='utf8')
    return sortie


if __name__ == '__main__':
    if '--en' in sys.argv:
        langue.choisir('en', garder=False)
    try:
        print(exporter().name, langue.tr('créé dans le dossier du programme. Rien n’a été envoyé.'))
    except (OSError, ValueError):
        sys.exit(langue.tr('Export impossible. Vérifie le dossier et lance une séance avant de réessayer.'))
