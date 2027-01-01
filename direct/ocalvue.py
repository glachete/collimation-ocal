"""Remplace OcalQt sous Linux : memes noms de reglages et memes fonctions que ocalqt.py, mais tout est ici.

L'image de l'OCAL est lue directement, agrandie autour du centre des cercles, et les cercles du manuel sont traces dessus.
Le Center Code ne se lit nulle part sous Linux : c'est celui que l'utilisateur a saisi. Unites : px et curseurs du capteur.
Le fil _tourner lit et dessine ; la fenetre elle-meme est posee par le panneau (afficher), seul fil a toucher Tk."""
import threading
import time

import cv2
import numpy as np

import sys
if sys.platform.startswith("linux"):
    import camera_linux as camera
elif sys.platform == "darwin":
    import camera_mac as camera
else:
    import camera_windows as camera

VUE = 1600, 1200                        # image rendue par image() : la mesure a l'ecran ne depend pas de la fenetre
CP = 'Camera Parameters/'
VERT, ROUGE, BLEU, JAUNE = (60, 230, 60), (60, 60, 255), (255, 150, 60), (40, 220, 250)        # BGR


class _Plage:
    def __init__(self, a, b):
        self.Minimum, self.Maximum = a, b


class _Reglage:
    """Ce que le guidage demande a un controle d'OcalQt."""
    def __init__(self, w, nom):
        self.w, self.nom = w, nom

    @property
    def IsEnabled(self):
        return self.w.ouverte if self.nom == 'Camera/Close' else not self.w.ouverte

    def GetRangeValuePattern(self):
        p = self.w.plage(self.nom)
        return _Plage(p['min'], p['max'])


class Fenetre:
    NativeWindowHandle = None

    def __init__(self):
        self.centre_fixe = None
        self.zoom_inspection = 1.
        self.traits = True
        self.afficher_abc = True
        self.verrou, self.neuf = threading.RLock(), threading.Condition()
        self.v = {CP + 'Zoom': 1, CP + 'Auto Focus': False, CP + 'Auto Exposure': False, CP + 'Night Mode': False,
                  'Center Settings/X': 0, 'Center Settings/Y': 0, 'Center Settings/Enable Center Offset': True,
                  'Reticle Settings/Enable': True}
        for i, r in ((1, 0), (2, 0), (3, 60)):      # vert et rouge : rien avant la premiere mesure
            self.v['Circle %d Settings/Enable' % i], self.v['Circle %d Settings/Radius' % i] = i < 3, r
        self.pilote = self.cap = self.fil = self.brute = None
        self.ouverte, self.numero, self.rendu_numero = False, 0, 0
        self.erreur = None
        self.reduite, self.place, self.tk = True, (0, 0, 1000, 750), None

    # -- Camera
    def ouvrir(self):
        import ocal_modele as MO
        with self.verrou:
            if self.ouverte:
                return
            try:
                self._brancher(*MO.actualiser())
                self.reprendre()
            except Exception as exc:
                self.erreur = exc
                self._liberer()

    def _brancher(self, nom, famille):
        import ocal_modele as MO
        self.identite = nom, famille
        self.natif = MO.TAILLES[famille]
        self.brute = None
        self.numero = self.rendu_numero = 0
        self.pilote = camera.Proprietes(nom)
        if not hasattr(self.pilote, 'avant'):
            self.pilote.avant = self.pilote.tout()
        windows = sys.platform == 'win32'
        self.cap = (MO.ouvrir_video(lambda: camera.Capture(self.pilote), self.pilote, MO.TAILLES[famille], nom, print) if windows
                    else camera.Capture(self.pilote))
        if not self.cap.isOpened():
            raise RuntimeError("La caméra de l'OCAL ne répond pas en direct : vérifie le câble USB.")
        for p, v in ((cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG')), (cv2.CAP_PROP_FRAME_WIDTH, MO.TAILLES[famille][0]),
                     (cv2.CAP_PROP_FRAME_HEIGHT, MO.TAILLES[famille][1])):
            if not windows:
                self.cap.set(p, v)

    def rebrancher(self):
        """Camera rouverte apres une coupure, pendant que la mesure la tient. Les reglages a remettre en fermant restent ceux d'origine."""
        import ocal_modele as MO
        with self.verrou:
            avant = self.pilote.avant
            try:
                self._liberer()
            except Exception as exc:            # l'ancien branchement n'existe plus
                print('Camera non liberee', type(exc).__name__)
            self._brancher(*MO.actualiser())
            self.pilote.avant = avant

    def _liberer(self):
        cap, pilote = self.cap, self.pilote
        self.cap = self.pilote = None
        try:
            if cap is not None:
                cap.release()
        finally:
            if pilote is not None:
                if sys.platform.startswith('linux'):
                    for k, p in getattr(pilote, 'avant', {}).items():
                        if k in ('Exposure','Focus','Gain','Brightness','WhiteBalance') and p.get('valeur') is not None:
                            try:
                                pilote.ecrire(k, p['valeur'], auto=p['mode']=='auto')
                            except (OSError, ValueError):
                                pass
                pilote.fermer()

    def suspendre(self):
        # Une seule lecture à la fois. On garde le même périphérique et le même pilote.
        self.ouverte = False
        if self.fil is not None and self.fil is not threading.current_thread():
            self.fil.join(8)
            if self.fil.is_alive():
                raise RuntimeError("Lecture USB bloquée. Fermer la séance.")
        self.fil = None
        self.brute = self.derniere = None

    def reprendre(self):
        if self.fil is not None or self.cap is None:
            raise RuntimeError('Transition caméra impossible')
        self.cap.saut = self.cap.SAUT
        self.ouverte, self.erreur = True, None
        self.numero = self.rendu_numero = 0
        self.brute = None
        self.fil = threading.Thread(target=self._tourner, args=(self.cap,), daemon=True)
        self.fil.start()

    def fermer_camera(self):
        self.suspendre()
        with self.verrou:
            self._liberer()

    def _tourner(self, cap):
        manquees, depuis = 0, time.monotonic()
        try:
            while self.ouverte and self.cap is cap:
                ok, im = cap.read()
                if not ok or im is None or im.shape != (self.natif[1], self.natif[0], 3):
                    manquees += 1
                    if manquees >= 3 and time.monotonic() - depuis > 3:      # une image manquee n'est pas une panne (31/12)
                        raise RuntimeError('Image du capteur absente ou incomplète')
                    time.sleep(.05)
                    continue
                manquees, depuis = 0, time.monotonic()
                with self.neuf:
                    if not self.ouverte or getattr(cap, 'saut', 0) > 0:
                        continue
                    self.brute = im
                    self.numero += 1
                    self.derniere = im, self.numero, time.monotonic()     # pris d'un bloc par la scene
                    self.neuf.notify_all()
        except Exception as exc:
            if self.ouverte:
                self.erreur = exc
        finally:
            with self.neuf:
                self.ouverte = False
                self.neuf.notify_all()

    # -- Reglages
    def plage(self, k):
        if k.startswith(CP) and k[len(CP):] in camera.CONTROLES and k != CP + 'Zoom':
            with self.verrou:
                if self.pilote and (not hasattr(self.pilote, 'avant') or k[len(CP):] in self.pilote.avant):
                    return self.pilote.plage(k[len(CP):])
                return {'min': 0, 'max': 0}
        return {'min': 1, 'max': 8} if k.endswith('Zoom') else {'min': -2000, 'max': 2000} if k[-2:] in ('/X', '/Y') else {'min': 1, 'max': 3000}

    def get(self, k):
        if k.startswith(CP) and k not in self.v and self.pilote and hasattr(self.pilote, 'avant') and k[len(CP):] not in self.pilote.avant:
            return 0
        if k.startswith('Center Settings/Center Code'):
            import center_code as CC
            import ocal_modele as MO
            code = CC.attendu(MO.nom) or tuple(v // 2 for v in MO.TAILLES[MO.famille])
            return float(code[1 if k.endswith('#1') else 0])
        if k in (CP + 'Auto Focus', CP + 'Auto Exposure'):      # l'etat reel : fermer le flux remet les automatismes d'origine
            with self.verrou:
                nom = k.rsplit(' ', 1)[1]
                if not self.pilote or (hasattr(self.pilote, 'avant') and nom not in self.pilote.avant):
                    return False
                return self.pilote.lire(nom)[1] == 'auto'
        if k in self.v:
            return self.v[k]
        with self.verrou:
            return self.pilote.lire(k[len(CP):])[0] if self.pilote else None

    def put(self, k, v):
        if k == 'Camera/Open':
            return self.ouvrir()
        if k == 'Camera/Close':
            return self.fermer_camera()
        if k in self.v:
            p = self.plage(k) if not isinstance(self.v[k], bool) else None
            self.v[k] = bool(v) if p is None else min(p['max'], max(p['min'], v))
            if k in (CP + 'Auto Focus', CP + 'Auto Exposure') and self.pilote:
                nom = k.rsplit(' ', 1)[1]
                with self.verrou:
                    if self.plage(CP + nom).get('auto_possible'):
                        self.pilote.ecrire(nom, auto=bool(v))
            return None
        with self.verrou:
            if self.pilote:
                p = self.plage(k)
                if p['min'] == p['max']:
                    return
                self.pilote.ecrire(k[len(CP):], min(p['max'], max(p['min'], round(v))))
                if self.cap:
                    self.cap.saut = self.cap.SAUT

    # -- Dessin
    def echelle(self, im, taille=VUE):
        """px de la vue par px du capteur."""
        return min(taille[0] / im.shape[1], taille[1] / im.shape[0]) * float(self.v[CP + 'Zoom'])

    def fixer_centre(self, xy):
        point = tuple(map(float, xy))
        if not np.isfinite(point).all() or len(point) != 2 or self.centre_fixe not in (None, point):
            raise ValueError('Référence du centre modifiée')
        self.centre_fixe = point

    def centre(self):
        if self.centre_fixe is not None:
            return self.centre_fixe
        x, y = self.get('Center Settings/Center Code'), self.get('Center Settings/Center Code#1')
        if self.v['Center Settings/Enable Center Offset']:
            x, y = x + self.v['Center Settings/X'], y + self.v['Center Settings/Y']
        return x, y

    def rendre(self, im, taille=VUE, traits=True, loupe=1.):
        """Vue de l'image autour du centre des cercles, avec les cercles et le reticule."""
        w, h = taille
        H, L = im.shape[:2]
        s = self.echelle(im, taille) * loupe
        x, y = self.centre()
        r = int(np.ceil(1 / s)) if s < .5 else 1            # reduire d'abord par moyenne : pas de crenelage
        if r > 1:
            im = cv2.resize(im[:H // r * r, :L // r * r], (L // r, H // r), interpolation=cv2.INTER_AREA)
        M = np.float32([[s * r, 0, w / 2 + s * ((r - 1) / 2 - x)], [0, s * r, h / 2 + s * ((r - 1) / 2 - y)]])
        vue = cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LINEAR)
        if not traits:
            return vue
        a = np.deg2rad(np.arange(0, 360, .5))
        e = max(1, round(h / 600))
        for i, couleur in ((1, VERT), (2, ROUGE), (3, BLEU)):
            if self.v['Circle %d Settings/Enable' % i] and self.v['Circle %d Settings/Radius' % i] > 0:
                q = self.v['Circle %d Settings/Radius' % i] * s
                points = np.c_[w / 2 + q * np.cos(a), h / 2 + q * np.sin(a)]        # cv2.circle dessinait un polygone visible
                cv2.polylines(vue, [np.round(points * 16).astype('i4')], True, couleur, e, cv2.LINE_AA, 4)
        if self.v['Reticle Settings/Enable']:
            cv2.line(vue, (0, h // 2), (w, h // 2), JAUNE, 1, cv2.LINE_AA)
            cv2.line(vue, (w // 2, 0), (w // 2, h), JAUNE, 1, cv2.LINE_AA)
        return vue

    # -- Fenetre, pilotee comme celle d'OcalQt
    def ranger(self, reduire, place=None):
        if reduire:
            self.zoom_inspection = 1.
            self.traits = True
        self.reduite = bool(reduire)
        if place:
            self.place = place

    def Exists(self, delai=0):
        return True

    def IsMaximize(self):
        return True

    def Maximize(self):
        self.reduite = False

    def SetActive(self):
        self.reduite = False

    def zoomer(self, facteur):
        # La loupe ne modifie ni le réglage de mesure ni la position du réticule.
        z = self.v[CP + 'Zoom']
        self.zoom_inspection = 1. if facteur == 0 else min(12/z, max(1/z, self.zoom_inspection * facteur))

    def afficher(self, root):
        """Appele dix fois par seconde par le panneau, dans son fil."""
        if self.reduite or not self.ouverte or self.brute is None:
            if self.tk is not None:
                self.tk[0].withdraw()
            return
        import tkinter as tk
        from PIL import Image, ImageTk
        if self.tk is None:
            f = tk.Toplevel(root, bg='#080b16')
            from langue import tr
            f.title('OCAL Autonome  ·  EXP4')
            f.protocol('WM_DELETE_WINDOW', lambda: root.event_generate('<<ArreterOCAL>>'))
            bar = tk.Frame(f, bg='#101b2b')
            bar.pack(fill='x')
            self.indication = tk.Label(bar,bg='#101b2b',fg='#69e7cd',font=('Segoe UI',10,'bold'))
            self.indication.pack(side='left',padx=9)
            def basculer():
                self.traits = not self.traits
            for texte, action in [('−', lambda: self.zoomer(1/1.2)), ('+', lambda: self.zoomer(1.2)),
                                  (tr('Cadrage initial'), lambda: self.zoomer(0)), (tr('Repères'), basculer)]:
                tk.Button(bar,text=texte,command=action,bg='#213550',fg='white',relief='flat',
                          padx=10,pady=4).pack(side='left', padx=3,pady=4)
            self.infos = tk.Label(bar, bg='#101b2b',fg='#d6e5fa')
            self.infos.pack(side='right',padx=10)
            label = tk.Label(f, bd=0, bg='#080b16')
            label.pack()
            label.bind('<MouseWheel>', lambda ev: self.zoomer(1.2 if ev.delta>0 else 1/1.2))
            label.bind('<Button-4>', lambda ev: self.zoomer(1.2))
            label.bind('<Button-5>', lambda ev: self.zoomer(1/1.2))
            label.bind('<Double-Button-1>', lambda ev: self.zoomer(0))
            self.tk = [f, label, None, None]
        f, label, _, dernier = self.tk
        etat = self.numero, tuple(self.v.values()), self.place, self.zoom_inspection, self.traits
        if etat != dernier:
            x, y, w, h = self.place
            im = self.brute
            if im is None:
                return
            self.indication.configure(text='×%.2f' % (self.v[CP+'Zoom'] * self.zoom_inspection))
            self.infos.configure(text='%d × %d' % (im.shape[1], im.shape[0]))
            vue = self.rendre(im, (max(240, w-18), max(180, h-90)), self.traits, self.zoom_inspection)
            if self.traits and self.afficher_abc:
                self.lettres(vue)
            photo = ImageTk.PhotoImage(Image.fromarray(vue[..., ::-1]), master=f)
            label.configure(image=photo)
            self.tk[2] = photo
            if dernier is None or dernier[2] != self.place:
                f.geometry('%+d%+d' % (x, y))
            self.tk[3] = etat
        if f.state() == 'withdrawn':
            f.deiconify()

    def lettres(self, vue, s=None):
        """A B C autour du secondaire, comme les reperes poses sur OcalQt."""
        import reperes
        import trois_vis
        flip, connu, noms = trois_vis.places(*reperes.charger())
        h, w = vue.shape[:2]
        import ocal_modele as MO
        if s is None:
            s = min(w / MO.TAILLES[MO.famille][0], h / MO.TAILLES[MO.famille][1]) * self.v[CP + 'Zoom'] * self.zoom_inspection
        rayon = max(60, min(h * .34, w * .30, s * 167))
        for (k, x, y), couleur in zip(reperes.points(w / 2, h / 2 + rayon * .09, rayon, flip, 0), ((103, 223, 255), (255, 230, 99), (255, 165, 243))):
            t = noms.get(k, k) + (' ?' if k != 'A' and not connu else '')
            cv2.putText(vue, t, (x - 9, y + 9), cv2.FONT_HERSHEY_SIMPLEX, .8, (20, 12, 8), 5, cv2.LINE_AA)
            cv2.putText(vue, t, (x - 9, y + 9), cv2.FONT_HERSHEY_SIMPLEX, .8, couleur, 2, cv2.LINE_AA)


_w = None


def fenetre(lancer=True):
    global _w
    if _w is None and lancer:
        _w = Fenetre()
    return _w


def afficher(root):
    from scene import SCENE
    if _w is not None and not SCENE.active:
        _w.afficher(root)


def reglages(w=None):
    w = w or fenetre()
    noms = [*w.v, CP + 'Focus', CP + 'Exposure', CP + 'Gain', CP + 'Brightness', 'Center Settings/Center Code',
            'Center Settings/Center Code#1', 'Camera/Open', 'Camera/Close']
    return {k: _Reglage(w, k) for k in noms}


def lire(nom, r=None):
    return fenetre().get(nom)


def regler(nom, valeur, r=None, attente=0.3):
    w = fenetre()
    w.put(nom, valeur)
    if nom.startswith('Camera/'):
        return None
    time.sleep(min(attente, .05))
    return w.get(nom)


def _suivante(w, delai):
    with w.neuf:
        w.neuf.wait_for(lambda: w.numero != w.rendu_numero or not w.ouverte, delai)
        if w.erreur:
            raise w.erreur
        if not w.ouverte or w.brute is None or w.numero == w.rendu_numero:
            raise ValueError('Image du capteur absente ou incomplète')
        w.rendu_numero = w.numero
        return w.brute


def image(w=None, plein_ecran=True, delai=8.):
    """Prochaine image jamais rendue, avec ses cercles."""
    w = w or fenetre()
    return w.rendre(_suivante(w, delai))


def image_nue(w=None, delai=8.):
    """(image du capteur sans aucun trait, (x, y du centre, px de l'image par px d'OCAL 4)) pour affichage_ocal.mesure.
    Jamais la vue agrandie : au zoom du reglage, le secondaire y depasse en haut et en bas et n'etait plus lu (28/12)."""
    import ocal_modele as MO
    w = w or fenetre()
    im = _suivante(w, delai)
    x, y = w.centre()
    demi = 1.65 * float(w.v['Circle 1 Settings/Radius'] or 0)
    if not demi:
        demi = max(im.shape)
    x0, y0 = max(0, int(x - demi)), max(0, int(y - demi))
    return im[y0:int(y + demi), x0:int(x + demi)], (x - x0, y - y0, MO.facteur())


def fermer():
    if _w is not None:
        _w.reduite = True
        _w.fermer_camera()
