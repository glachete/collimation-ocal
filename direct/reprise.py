"""Nouvelle version dans un nouveau dossier : les reglages de l'ancienne sont repris tout seuls (utilisateur, 01/01/2027).
Lecture seule de l'ancien dossier, copie une seule fois, et seulement si rien n'est encore appris ici. Journaux et captures restent
la-bas. L'ancien dossier est trouve par son raccourci, puis a cote de celui-ci, sur le Bureau et dans Telechargements."""
import os
import re
import sys
import time
from pathlib import Path

import donnees
from diagnostic import VERSION

APPRIS = ('telescope.json', 'telescopes.json', 'tailles.json', 'vis_collimation.json', 'center_code.json', 'ocals.json')
# Seuls fichiers copies. Jamais bilans.json : l'accord pour les bilans se donne ici, il ne vient pas d'un autre dossier.
REGLAGES = (*APPRIS, 'focus_po.json', 'focus_bords.json', 'focus_primaire.json', 'hauteur_secondaire.json', 'dernier_centrage.json', 'rotation.json',
            'reperes.json', 'gestes_ocal.json', 'ocal_modele.json', 'ocalqt.json')
# Reperes propres a un telescope et a son OCAL : hauteur_secondaire_254-1200.json, _254-1200-ocal2.json (tailles.suffixe)
PAR_TELESCOPE = re.compile(r'(dernier_centrage|focus_bords|hauteur_secondaire)_\d{1,5}-\d{1,6}(-[\w.-]{1,40})?\.json')
PREFERENCES = ('langue', 'info_masquee', 'tutoriel_vu')
LIENS = ('OCAL Autonome EXP4.lnk', 'Collimation.lnk')
NUMERO = re.compile(r"^VERSION = '(\d+\.\d+\.\d+)-beta\.(\d+)'", re.M)
ETAT = 'reprise.json'           # {de, version} pendant la copie : interrompue, elle est finie au lancement suivant
DUREE = 4.                      # s : la recherche ne retarde jamais l'ouverture plus que cela


def rang(texte):
    m = NUMERO.search(texte)
    return m and (*map(int, m[1].split('.')), int(m[2]))


def noms(ici):
    return {'PC-direct', 'direct'} if ici.name in ('PC-direct', 'direct') else {ici.name}


def version(dossier):
    """« 0.1.0-beta.46 » si ce dossier est bien ce programme, pas plus recent que celui-ci, avec au moins un reglage appris lisible. Sinon None."""
    try:
        if not any(isinstance(v := donnees.lire(dossier / 'donnees' / n), (dict, list)) and v for n in APPRIS):
            return None
        texte = (dossier / 'diagnostic.py').read_text(encoding='utf8', errors='replace')[:8192]
        v = rang(texte)
        return '%d.%d.%d-beta.%d' % v if v and v <= rang("VERSION = '%s'" % VERSION) else None
    except OSError:
        return None


def servi(dossier):
    """Derniere utilisation : le journal est ecrit a chaque lancement ; a defaut, le dernier reglage appris."""
    d = dossier / 'donnees'
    journal = d / 'guidage.log'
    return max(f.stat().st_mtime for f in ([journal] if journal.is_file() else [d / n for n in APPRIS if (d / n).is_file()]))


def raccourcis():
    """Dossiers vers lesquels pointent les raccourcis deja crees."""
    trouves = []
    try:
        if sys.platform == 'win32':
            import win32com.client
            shell = win32com.client.Dispatch('WScript.Shell')
            for n in LIENS:
                lien = Path(shell.SpecialFolders('Desktop')) / n
                if lien.exists():
                    trouves.append(Path(shell.CreateShortcut(str(lien)).WorkingDirectory))
        elif sys.platform.startswith('linux'):
            for f in (Path.home() / '.local/share/applications').glob('*.desktop'):
                m = re.search(r'^Path=(.+)$', f.read_text(encoding='utf8', errors='replace'), re.M) if 'ocal' in f.name.lower() else None
                if m:
                    trouves.append(Path(m[1]))
    except Exception:           # un raccourci illisible n'empeche pas l'ouverture
        pass
    return trouves


def sous_dossiers(base, fin):
    """Dossiers directs. L'heure est regardee a chaque entree : un grand dossier sans rien d'utile ne retarde pas l'ouverture."""
    try:
        with os.scandir(base) as entrees:
            for e in entrees:
                if time.monotonic() > fin:
                    return
                try:
                    if e.is_dir(follow_symlinks=False):
                        yield Path(e.path)
                except OSError:
                    continue
    except OSError:
        return


def voisins(ici, fin):
    """Autres exemplaires du programme, deux dossiers plus bas au plus."""
    bases = list(ici.parents[:3])
    if sys.platform != 'darwin':        # le Mac demanderait une autorisation pour chacun de ces dossiers
        bases += [Path.home() / n for n in ('Desktop', 'Bureau', 'Downloads', 'Téléchargements')]
    for base in dict.fromkeys(bases):
        for d1 in sous_dossiers(base, fin):
            for d2 in (d1, *sous_dossiers(d1, fin)):
                for nom in noms(ici):
                    if (d2 / nom).is_dir():
                        yield d2 / nom


def ancien(ici):
    """(dossier, version), ou None. Le raccourci dit quelle version servait : il passe avant tout le reste (Codex, 01/01/2027).
    Sans lui, celle qui a servi en dernier."""
    def valables(dossiers):
        for d in dossiers:
            try:
                if d.resolve() != ici and d.name in noms(ici) and (v := version(d)):
                    yield servi(d), str(d), v
            except OSError:
                continue
    t = next(valables(raccourcis()), None) or max(valables(voisins(ici, time.monotonic() + DUREE)), default=None)
    return t and (Path(t[1]), t[2])


def interrompue(d):
    """(dossier, version) d'une copie commencee et pas finie, si l'ancien dossier est toujours la. Sinon None."""
    if not isinstance(d, dict) or not isinstance(d.get('de'), str):
        return None
    v = version(Path(d['de']))
    return (Path(d['de']), v) if v else None


def reprendre():
    """Copie les reglages de l'ancienne version. Rend son numero, ou None s'il n'y a rien a reprendre."""
    ici = donnees.DOSSIER.parent
    etat = donnees.fichier(ETAT)
    try:
        t = encours = interrompue(donnees.lire(etat))
        if t is None:
            etat.unlink(missing_ok=True)
            if any((donnees.DOSSIER / n).exists() for n in APPRIS):
                return None
            t = ancien(ici.resolve())
        if t is None:
            return None
        if not encours:
            donnees.ecrire(etat, {'de': str(t[0]), 'version': t[1]})
        tubes = sorted(f.name for f in (t[0] / 'donnees').iterdir() if PAR_TELESCOPE.fullmatch(f.name))
        for n in (*REGLAGES, *tubes):
            v, f = donnees.lire(t[0] / 'donnees' / n), donnees.fichier(n)
            if v is not None and not f.exists():        # fichier abime : laisse de cote ; choix fait ici : garde
                donnees.ecrire(f, v)
        vieilles, p = (donnees.lire(f, {}) for f in (t[0] / 'donnees' / 'preferences.json', donnees.fichier('preferences.json')))
        vieilles = {k: vieilles[k] for k in PREFERENCES if k in vieilles} if isinstance(vieilles, dict) else {}
        donnees.ecrire(donnees.fichier('preferences.json'), {**vieilles, **(p if isinstance(p, dict) else {}), 'repris_de': t[1]})
        etat.unlink(missing_ok=True)
        return t[1]
    except OSError:
        return None


if __name__ == '__main__':              # appele par l'installation, avant de remplacer l'ancien raccourci
    v = reprendre()
    if v:
        print('Réglages repris de la version', v, '/ Settings taken from version', v)
