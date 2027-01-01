"""Verifie ce qu'il faut sur ce PC et propose d'installer ce qui manque. Rien n'est installe sans un clic.
N'utilise que Python seul : c'est le premier fichier lance sur un PC neuf. Lancer : Installer Collimation.bat"""
import importlib.util
import os
import site
import subprocess
import sys
import threading
from pathlib import Path

import donnees
import langue
from diagnostic import VERSION
from langue import tr

ICI = Path(__file__).resolve().parent
MODULES = {'numpy': 'numpy', 'cv2': 'opencv-python', 'PIL': 'pillow', 'win32gui': 'pywin32', 'comtypes': 'comtypes',
           'uiautomation': 'uiautomation'}
if sys.platform.startswith('linux'):
    MODULES = {m: MODULES[m] for m in ('numpy', 'cv2', 'PIL')}
MEMOIRE = donnees.fichier('ocalqt.json')
SANS_FENETRE = 0x08000000


def manquants():
    """Paquets a installer."""
    importlib.invalidate_caches()
    return [p for m, p in MODULES.items() if importlib.util.find_spec(m) is None]


def _chercher(racine, profondeur):
    """OcalQt.exe sous racine, sans descendre trop loin ni dans les dossiers illisibles."""
    pile = [(Path(racine), 0)]
    while pile:
        d, n = pile.pop()
        try:
            entrees = list(os.scandir(d))
        except OSError:
            continue
        for e in entrees:
            try:
                if e.name.lower() == 'ocalqt.exe' and e.is_file():
                    return Path(e.path)
                if n < profondeur and e.is_dir(follow_symlinks=False) and e.name[0] not in '.$' and e.name not in (
                        'node_modules', 'Windows', 'metrologie', '__pycache__'):
                    pile.append((Path(e.path), n + 1))
            except OSError:
                pass
    return None


def ocalqt(chercher=True):
    """Chemin d'OcalQt : celui deja trouve, sinon recherche aux endroits habituels. None si introuvable."""
    m = donnees.lire(MEMOIRE)
    if isinstance(m, str) and Path(m).is_file():
        return Path(m)
    if not chercher:
        return None
    maison = Path.home()
    lieux = [(ICI.parent.parent, 4), (maison / 'Desktop', 5), (maison / 'OneDrive' / 'Desktop', 5), (maison / 'OneDrive' / 'Bureau', 5),
             (maison / 'Downloads', 4), (maison / 'Documents', 4), (os.environ.get('ProgramFiles', r'C:\Program Files'), 3),
             (os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), 3), (Path(ICI.anchor), 2)]
    for racine, n in lieux:
        exe = _chercher(racine, n)
        if exe:
            donnees.ecrire(MEMOIRE, str(exe))
            return exe
    return None


def camera():
    """Nom de l'OCAL branche, ou None. Suppose les modules installes."""
    import ocal_modele
    return ocal_modele.reconnaitre(ocal_modele.cameras())[0]


def bilan():
    """[(titre, detail, True bon / False a installer / None a faire soi-meme)]"""
    m = manquants()
    exe = ocalqt()
    lignes = [('Python', '%d.%d, 64 bits' % sys.version_info[:2] if sys.maxsize > 2**32 else '32 bits : il faut la version 64 bits',
               sys.maxsize > 2**32 and sys.version_info >= (3, 11) or None),
              ('Modules', 'tous présents' if not m else 'à installer : ' + ', '.join(m), not m),
              ('OcalQt', str(exe.parent) if exe else 'introuvable : indique où il est, ou télécharge-le sur le site OCAL', bool(exe) or None)]
    if not m:
        try:
            c = camera()
        except Exception as exc:
            c = None
            print('Camera', exc)
        lignes.append(('OCAL', 'branché : %s' % c if c else 'non branché, à brancher avant la collimation', bool(c) or None))
    return lignes


def installer(paquets):
    """Installe les paquets pour cet utilisateur. Rend (reussi, fin du message de pip)."""
    py = Path(sys.executable).with_name('python.exe')
    r = subprocess.run([str(py if py.exists() else sys.executable), '-m', 'pip', 'install', '--disable-pip-version-check', *paquets],
                       capture_output=True, text=True, encoding='utf8', errors='replace', creationflags=SANS_FENETRE)
    for d in {*site.getsitepackages(), site.getusersitepackages()}:     # pywin32 n'est visible qu'apres relecture de ses chemins
        if os.path.isdir(d):
            site.addsitedir(d)
    return r.returncode == 0, (r.stdout + r.stderr)[-600:]


def raccourci(dossier=None):
    """Raccourci « Collimation » sur le Bureau."""
    import win32com.client
    shell = win32com.client.Dispatch('WScript.Shell')
    lien = Path(dossier or shell.SpecialFolders('Desktop')) / 'Collimation.lnk'
    s = shell.CreateShortcut(str(lien))
    pyw = Path(sys.executable).with_name('pythonw.exe')
    s.TargetPath, s.Arguments = str(pyw if pyw.exists() else sys.executable), '-B "%s"' % (ICI / 'guidage.py')
    s.WorkingDirectory, s.IconLocation = str(ICI), str(ICI / 'icones' / 'collimation.ico')
    s.Save()
    return lien


def page():
    """Fenetre de verification."""
    import tkinter as tk
    from tkinter import filedialog
    FOND, CARTE, BLANC, TEXTE, CYAN = '#0b1226', '#16213f', '#eef3ff', '#a9b8dc', '#63e6ff'
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    root.configure(bg=FOND, padx=26, pady=20)
    root.resizable(False, False)
    tete = tk.Frame(root, bg=FOND)
    tete.pack(fill='x', pady=(0, 12))
    titre = tk.Label(tete, bg=FOND, fg=BLANC, font=('Segoe UI Semibold', -30))
    titre.pack(side='left')
    choix = tk.Button(tete, relief='flat', bd=0, cursor='hand2', padx=14, pady=5, font=('Segoe UI Semibold', -17), bg=CARTE, fg=CYAN,
                      activebackground='#26345a', activeforeground=CYAN, command=lambda: (langue.basculer(), nommer(), verifier()))
    choix.pack(side='right')

    def nommer():
        root.title(tr('Installer Collimation ' + VERSION))
        titre.config(text=tr('Ce PC est-il prêt ?'))
        choix.config(text='English' if langue.active() == 'fr' else 'Français')
    nommer()
    corps = tk.Frame(root, bg=FOND)
    corps.pack(fill='x')
    etat = tk.Label(root, bg=FOND, fg=TEXTE, font=('Segoe UI', -18), justify='left', wraplength=640)
    etat.pack(anchor='w', pady=12)
    bas = tk.Frame(root, bg=FOND)
    bas.pack(anchor='e')
    fini = []

    def bouton(texte, action, principal=False):
        tk.Button(bas, text=tr(texte), command=action, relief='flat', bd=0, cursor='hand2', padx=20, pady=9,
                  font=('Segoe UI Semibold', -19), bg=CYAN if principal else CARTE, fg='#090f22' if principal else BLANC,
                  activebackground='#9aeeff' if principal else '#26345a',
                  activeforeground='#090f22' if principal else BLANC).pack(side='right', padx=(10, 0))

    def vider(f):
        for w in f.winfo_children():
            w.destroy()

    def en_fond(travail, suite, texte):
        """Travail long hors de la fenetre, qui reste vivante."""
        vider(bas)
        choix.config(state='disabled')
        etat.config(text=tr(texte))
        rendu = []

        def faire():
            try:
                rendu.append((travail(), None))
            except Exception as exc:
                rendu.append((None, exc))
        threading.Thread(target=faire, daemon=True).start()

        def attendre():
            if not rendu:
                root.after(150, attendre)
                return
            choix.config(state='normal')
            if rendu[0][1]:
                etat.config(text=tr('Erreur : %s' % rendu[0][1]))
                bouton('Vérifier de nouveau', verifier)
            else:
                suite(rendu[0][0])
        attendre()

    def verifier():
        en_fond(bilan, montrer, 'Vérification en cours…')

    def montrer(lignes, message=''):
        vider(corps)
        for titre, detail, ok in lignes:
            f = tk.Frame(corps, bg=CARTE, padx=16, pady=10)
            f.pack(fill='x', pady=4)
            signe, couleur = {True: ('✓', '#4be37a'), False: ('↓', CYAN), None: ('!', '#ffc85a')}[ok]
            tk.Label(f, text=signe, bg=CARTE, fg=couleur, font=('Segoe UI Semibold', -24), width=2).pack(side='left')
            tk.Label(f, text=titre, bg=CARTE, fg=BLANC, font=('Segoe UI Semibold', -20), width=9, anchor='w').pack(side='left')
            tk.Label(f, text=tr(detail), bg=CARTE, fg=TEXTE, font=('Segoe UI', -17), wraplength=470, justify='left', width=52,
                     anchor='w').pack(side='left')
        vider(bas)
        bons = {t: ok for t, _, ok in lignes}
        etat.config(text=tr(message or ('Tout est prêt.' if bons['Modules'] and bons['OcalQt'] and bons['Python'] else 'Il manque encore quelque chose.')))
        if bons['Modules'] is False:
            bouton('Installer les modules', lambda: en_fond(lambda: installer(manquants()), installe,
                                                            'Téléchargement et installation en cours…'), True)
        elif bons['OcalQt'] is None:
            bouton('Indiquer OcalQt.exe', choisir, True)
        elif bons['Python']:
            bouton('Créer le raccourci', creer, True)
        bouton('Vérifier de nouveau', verifier)
        bouton('Fermer', root.destroy)

    def installe(r):
        if r[0]:
            verifier()
        else:
            montrer(bilan(), 'L’installation a échoué. Vérifie la connexion Internet.\n' + r[1])

    def choisir():
        p = filedialog.askopenfilename(title=tr('Où est OcalQt.exe ?'), filetypes=[('OcalQt', 'OcalQt.exe')])
        if p:
            donnees.ecrire(MEMOIRE, str(Path(p)))
            verifier()

    def creer():
        import reprise
        reprise.reprendre()             # l'ancien raccourci dit ou sont les anciens reglages : avant de le remplacer
        raccourci()
        fini.append(1)
        etat.config(text=tr('Le raccourci « Collimation » est sur le Bureau.'))

    root.after(50, verifier)
    root.actions = {'montrer': montrer}
    return root


def garde():
    """Au lancement de Collimation : s'il manque un module, la page d'installation remplace le programme."""
    if manquants() and sys.platform.startswith('linux'):
        sys.exit('Lance ./installer-linux.sh  /  Run ./installer-linux.sh')
    if manquants():
        page().mainloop()
        if manquants():
            sys.exit(3)


if __name__ == '__main__':
    if '--en' in sys.argv:              # lance par le fichier anglais
        langue.choisir('en')
    page().mainloop()
