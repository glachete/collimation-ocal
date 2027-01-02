"""Diagnostic ciblé PC Direct. Images analysées BGR en RAM, sans dessin ni capture du bureau.
Un lot figé par clic. Sans clic : un lot par souci, envoyé au fur et à mesure, seulement avec un « Oui » aux bilans automatiques (utilisateur, 02/01/2027).
"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from functools import wraps

import cv2
from langue import tr

CIBLES = ('po', 'secondaire', 'primaire')
MOTIFS = {'Primaire aussi grand': 'primaire_proche_po', 'Secondaire pas entre': 'ordre_rayons',
          'Porte-oculaire net plus bas': 'ordre_focus', 'Secondaire trop grand': 'secondaire_ou_po'}
EN_COURS = threading.Lock()


def facultatif(f):
    """Une panne du diagnostic ne doit jamais interrompre le guidage."""
    @wraps(f)
    def appeler(*a, **kw):
        try:
            return f(*a, **kw)
        except Exception:
            return None
    return appeler


REPOS = 60.                     # secondes : le meme souci sur le meme bord ne redonne pas des images identiques


class Suivi:
    def __init__(self):
        self.contexte = None    # pose par guidage : rend (version, modele, tube)
        self.fils, self.dossier, self.envoyeur, self.rang = [], None, None, 0       # gardes d'une tentative a l'autre
        self.lancer = subprocess.Popen
        self.envoi = threading.Lock()
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.t0 = time.monotonic()
            self.images, self.point, self.events = [], None, []
            self.temps = dict(acquisition_s=0., analyse_s=0., attente_pointage_s=0.)
            self.debut_point = None
            self.cible = None
            self.origine_pile = None
            self.ouvert = set()
            self.sauts = []
            self.partis = {}

    @facultatif
    def duree(self, cle, duree):
        with self.lock:
            self.temps[cle] += duree

    @facultatif
    def noter(self, *a):
        if not a or not isinstance(a[0], str):
            return
        with self.lock:
            if a[0] == 'Bord' and a[1] in CIBLES and a[2] in ('vote','vote_partiel','chemin','arcs','profondeur'):
                self.events.append(dict(cible=a[1], methode=a[2], cercle_focus=None if a[3] is None else list(map(float,a[3][:4]))))
            else:
                for prefixe, code in MOTIFS.items():
                    if a[0].startswith(prefixe):
                        self.events.append(dict(rejet=code))
                        break
            if a[0] == 'Bords par trois methodes' and isinstance(a[1],dict):
                for cible in CIBLES:
                    b = a[1].get(cible)
                    self.events.append(dict(cible=cible,decision='non_confirme' if b is None else 'retenu',
                                            cercle_capteur=None if b is None else list(map(float,b[:4]))))
            self.events = self.events[-40:]

    @facultatif
    def image(self, cible, im, reglages, origine, phase, **meta):
        if cible not in CIBLES or im is None or im.ndim != 3:
            return
        with self.lock:
            if self.cible != cible:
                self.images, self.point = [], None
                self.cible = cible
            f, e, g, l = reglages
            info = dict(cible=cible, phase=phase, t_s=round(time.monotonic()-self.t0, 3),
                        focus=int(f), exposition=int(e), gain=int(g), luminosite=int(l) if l is not None else None,
                        origine=list(map(int,origine)), taille=list(map(int,im.shape[1::-1])), **meta)
            # Les lecteurs OCAL fournissent une nouvelle matrice, jamais annotée sur place.
            if phase == 'balayage':
                self.origine_pile = info['origine']
            if phase == 'pointage':
                self.point = (im, info)
            else:
                self.images = [(x,y) for x,y in self.images if (y['focus'],y['exposition'],y['gain']) != (f,e,g)]
                self.images = self.images[-1:] + [(im,info)]
                if phase != 'controle':
                    self.point = None

    @facultatif
    def manuel(self, cible, im, reglages, origine, centre, c, valide=False):
        with self.lock:
            if self.debut_point is None:
                self.debut_point = time.monotonic()
            self.image(cible, im, reglages, origine, 'pointage',
                       centre_image_px=list(map(float,centre)), points_relatifs=[list(map(float,p)) for p in c.points],
                       cercle_relatif=None if c.fit is None else list(map(float,c.fit[:3])),
                       proposition=bool(c.propose), valide=bool(valide))

    @facultatif
    def sonde(self, flux, cible, im, f, t, t1, erreur=None, mesure=None, score=None):
        self.duree('analyse_s', time.monotonic()-t1)
        self.duree('acquisition_s', t1-t)
        from flux_ocal import CP
        e,g,l = (flux.get(CP+k) for k in ('Exposure','Gain','Brightness'))
        cercle = mesure.get(cible) if isinstance(mesure,dict) else None
        raison = None
        if erreur is not None:
            # Aucun texte libre issu du pilote ou de l'exception.
            raison = next((k for k in ('contraste','satur','champ','rayon','instable','secteur','flou','arc','ambigu')
                           if k in str(erreur).lower()),'non_confirme')
        self.image(cible,im,(f,e,g,l),flux.origine(),'focus',rejet=raison,
                   cercle=None if cercle is None else list(map(float,cercle[:3])),
                   score=None if score is None else float(score))

    @facultatif
    def controle(self, guide, im, cible):
        trame = getattr(guide.ui, 'trame_echec', None)
        if trame is None or im is None or trame[0] is not im or trame[1]['cible'] != cible:
            return
        reglages = tuple(trame[1][k] for k in ('focus','exposition','gain','luminosite'))
        self.image(cible, im, reglages, guide.flux.origine(), 'controle', rejet='non_confirme')

    @facultatif
    def saut(self, cible, paire, reglages, centre, phase, echelle=None):
        """Une mesure change alors que rien ne bouge : les deux images qui se contredisent (testeur, 02/01/2027).
        paire : [(image, (x, y, rayon)), (image, (x, y, rayon))]. Elles remplacent les precedentes."""
        if cible not in CIBLES or len(paire) != 2 or any(im is None or im.ndim != 3 for im, _ in paire):
            return
        cles = 'focus', 'exposition', 'gain', 'luminosite'
        sauts = [(im.copy(), dict(cible=cible, phase=phase, t_s=round(time.monotonic()-self.t0, 3), rejet='saut',
                                  centre_image_px=list(map(float, centre)), echelle=None if echelle is None else float(echelle),
                                  cercle=list(map(float, lu[:3])), taille=list(map(int, im.shape[1::-1])),
                                  **{k: None if v is None else int(v) for k, v in zip(cles, reglages)})) for im, lu in paire]
        with self.lock:
            self.sauts = sauts
        self.souci('saut', cible)

    def deja(self, cible):
        """Vrai si ce bord a deja ete a montrer pendant la seance : le pointage est difficile."""
        with self.lock:
            avant = cible in self.ouvert
            self.ouvert.add(cible)
        self.souci('pointage', cible)
        return avant

    @facultatif
    def souci(self, sorte, cible):
        """Images du souci, preparees et envoyees tout de suite, en arriere-plan. Rien sans l'accord au texte des bilans."""
        import bilan
        ident = bilan.images_permises()
        with self.lock:
            t = time.monotonic()
            if ident is None or self.contexte is None or t - self.partis.get((sorte, cible), -REPOS) < REPOS:
                return
            lot = self.lot(*self.contexte(), saut=sorte == 'saut')
            if not lot[1] or lot[0]['cible'] != cible:
                return
            self.partis[sorte, cible] = t
            lot[0].update(origine='automatique', souci=sorte, bilan=ident)
            fil = threading.Thread(target=self._preparer, args=(lot,), daemon=True)
            self.fils.append(fil)
            fil.start()
            return fil

    @facultatif
    def _preparer(self, lot):
        import bilan
        tampon = io.BytesIO()
        archive(lot, tampon, QUALITE)
        with self.envoi:
            if tampon.tell() > 10 * 1024**2 or bilan.images_permises() != lot[0]['bilan']:      # accord retire, ou autre seance
                return
            if self.envoyeur is None or self.envoyeur.poll() is not None:
                self._ouvrir()
            z = self.dossier / ('%04d.zip' % self.rang)
            self.rang += 1
            z.with_suffix('.tmp').write_bytes(tampon.getvalue())
            z.with_suffix('.tmp').replace(z)                # jamais un lot a moitie ecrit

    def _ouvrir(self):
        """Un processus a part envoie les lots du dossier. Il voit notre fin par son entree standard, finit, puis efface tout."""
        d = Path(tempfile.mkdtemp(prefix='ocal-soucis-'))
        try:
            options = dict(creationflags=0x08004000) if sys.platform == 'win32' else dict(start_new_session=True)
            self.envoyeur = self.lancer([sys.executable, '-B', str(Path(__file__).resolve().with_name('envoi_fin.py')), str(d),
                                         str(chemin_transport())], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, **options)
            self.dossier = d
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise

    @facultatif
    def annuler(self):
        """Accord retire : ce qui n'est pas parti ne part plus."""
        with self.envoi:
            if self.envoyeur is not None:
                (self.dossier / 'annule').touch()
                self.envoyeur.stdin.close()
                self.envoyeur = None

    @facultatif
    def finir(self):
        """Fermeture, avant que le bilan soit clos : ce qui reste part pendant que le programme est deja ferme."""
        import bilan
        for fil in self.fils:
            fil.join(5.)
        self.fils = []
        purger()
        if bilan.images_permises() is None:
            self.annuler()
        with self.envoi:
            if self.envoyeur is not None:
                self.envoyeur.stdin.close()
                self.envoyeur = None

    def fin_point(self):
        with self.lock:
            if self.debut_point is not None:
                self.duree('attente_pointage_s', time.monotonic()-self.debut_point)
                self.debut_point = None

    def lot(self, version, modele, tube, trame=None, saut=True):
        """Trois images au plus. trame : celle du bord en echec, toujours du lot."""
        with self.lock:
            vues = self.images + ([self.point] if self.point else [])
            if saut and self.sauts and self.debut_point is None:         # sauf si un bord est en train d'etre montre
                vues, trame = list(self.sauts), None
            cible = vues[0][1]['cible'] if vues and vues[0][1].get('rejet') == 'saut' else trame[1]['cible'] if trame is not None else self.cible
            vues = [v for v in vues if v[1]['cible'] == cible]      # un seul bord par envoi, celui qui pose probleme
            if trame is not None and not any(im is trame[0] for im, _ in vues):
                vues = vues[-2:] + [trame]
            vues = vues[-3:]
            temps = self.temps.copy()
            if self.debut_point is not None:
                temps['attente_pointage_s'] += time.monotonic()-self.debut_point
            return dict(schema='ocal.cible.1', version=version, cible=cible,
                        ocal=str(modele) if str(modele) in ('2','3','4') else 'auto',
                        diametre=float(tube['diametre']), focale=float(tube['focale']),
                        temps_partiels={k:round(v,3) for k,v in temps.items()},
                        origine_methodes=self.origine_pile, methodes_carre_centre=self.events.copy()), vues


SUIVI = Suivi()


QUALITE = 92                    # images automatiques : dix fois plus legeres, bords intacts a l'oeil ; le bouton reste sans perte


def archive(lot, chemin, qualite=None):
    journal, vues = lot
    if not vues:
        raise ValueError('empty')
    images = []
    with zipfile.ZipFile(chemin,'w') as z:
        for i,(im, meta) in enumerate(vues):
            # WebP sans perte (qualité >100). PNG si OpenCV ne fournit pas WebP.
            ext, opt = ('.webp',[cv2.IMWRITE_WEBP_QUALITY,101]) if cv2.haveImageWriter('.webp') else ('.png',[cv2.IMWRITE_PNG_COMPRESSION,2])
            nom = 'image_%d%s' % (i,ext)
            if qualite:
                opt = [cv2.IMWRITE_WEBP_QUALITY, qualite] if ext == '.webp' else opt
            ok, png = cv2.imencode(ext, im, opt)
            if not ok:
                raise ValueError('encode')
            z.writestr(nom, png.tobytes())
            images.append(dict(meta, fichier=nom))
        z.writestr('journal.json', json.dumps(dict(journal,images=images),allow_nan=False))


def purger(age=3600.):
    """PC eteint pendant un envoi : les images restees dans le dossier temporaire sont effacees, jamais envoyees plus tard."""
    for d in Path(tempfile.gettempdir()).glob('ocal-soucis-*'):
        try:
            vieux = time.time() - d.stat().st_mtime > age
        except OSError:                 # efface entre-temps par l'autre processus
            continue
        if vieux:
            shutil.rmtree(d, ignore_errors=True)


def chemin_transport():
    dossier = Path(__file__).resolve().parent
    chemin = dossier / 'envoi_images.py'
    if not chemin.is_file() and (dossier/'fabriquer.py').is_file():
        chemin = dossier.parent / 'diagnostic-bords' / 'envoi_images.py'
    return chemin


def envoyer(lot, dire, transport=None):
    if transport is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location('envoi_images',chemin_transport())
        transport = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(transport)
    with tempfile.TemporaryDirectory(prefix='ocal-cible-') as d:
        chemin = Path(d)/'diagnostic.zip'
        archive(lot, chemin)
        if chemin.stat().st_size > 10 * 1024**2:
            raise OverflowError
        return transport.envoyer(chemin, dire)


def confirmer(parent, lot):
    """Les images qui partiront, toutes montrees. Rend 'images', 'mesures' ou None. Fermer annule tout."""
    import tkinter as tk
    from PIL import Image, ImageTk
    fen = tk.Toplevel(parent, bg='#101b2b')
    try:
        fen.withdraw()
        fen.transient(parent)
        fen.title(tr('Rapport OCAL'))
        fen.attributes('-topmost', True)
        photos = []
        taille = min(230, max(80, (fen.winfo_screenwidth()-70)//3), max(80, fen.winfo_screenheight()-400))
        for i, (im, meta) in enumerate(lot[1]):
            h, w = im.shape[:2]
            v = cv2.resize(im, (taille, max(1, round(h*taille/w))), interpolation=cv2.INTER_AREA)
            photos.append(ImageTk.PhotoImage(Image.fromarray(v[:, :, ::-1]), master=fen))
            tk.Label(fen, image=photos[-1], bd=0).grid(row=0, column=i, padx=6, pady=10)
        nb = len(photos)
        tk.Label(fen, text=tr('Vérifie les reflets. Ces images de l’OCAL, sans perte, et les mesures partiront au développeur via Google Forms. Garde le programme ouvert pendant l’envoi.'),
                 wraplength=360, bg='#101b2b', fg='white').grid(row=1, columnspan=nb, padx=12, pady=6)
        reponse = None
        def fin(valeur):
            nonlocal reponse
            reponse = valeur
            fen.destroy()
        for i, (t, valeur) in enumerate([('Envoyer avec les images', 'images'), ('Mesures seules', 'mesures'), ('Annuler', None)]):
            tk.Button(fen, text=tr(t), command=lambda v=valeur: fin(v), relief='flat', pady=6,
                      bg='#253957' if i else '#64e0c3', fg='white' if i else '#101b2b').grid(row=i+2, columnspan=nb, padx=12, pady=4, sticky='ew')
        fen.bind('<Escape>', lambda e: fin(None))
        fen.deiconify()
        fen.wait_visibility()
        fen.grab_set()
        fen.wait_window()
        return reponse
    finally:
        if fen.winfo_exists():
            fen.destroy()


def joindre(lot, dire):
    """Envoi des images, apres le rapport. Le verrou est deja pris par le bouton. Rend la phrase de fin."""
    try:
        fini = envoyer(lot, lambda _, p: dire(tr('Envoi des images…') + ' %d %%' % (100*p)))
        return 'Rapport et images envoyés. Merci !' if fini else 'Rapport envoyé, mais pas toutes les images. Vérifie la connexion.'
    except OverflowError:
        return 'Rapport envoyé. Images trop lourdes pour partir.'
    except Exception:
        return 'Rapport envoyé, mais pas toutes les images. Vérifie la connexion.'
