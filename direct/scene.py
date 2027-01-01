"""Fenetre plein ecran de la version directe : l'image en direct a gauche, le panneau a droite (utilisateur, 22/12).

Tout ce que le guidage montrait dans des fenetres OpenCV separees arrive ici : installer() remplace cv2.imshow et ses
voisines, le guidage ne change pas. Une image deux fois plus large que haute est montree en deux vues cote a cote.
Sans fenetre du guidage, la derniere image de l'OCAL est montree telle quelle, meme pendant les mises au point.
Aucune mesure ici. Seul le fil de Tk dessine ; les clics sont rendus au guidage dans son propre fil (waitKey)."""
import threading
import time
from contextlib import contextmanager
from collections import OrderedDict, deque

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageTk

import contour_direct
import disposition
import systeme as SY
import tutoriel
import panneau_ocal as P
from langue import tr

VERT, ROUGE, BLEU, JAUNE = (122, 227, 75), (107, 107, 255), (255, 150, 90), (90, 220, 250)     # BGR
ORANGE = 0, 150, 255                    # bord reel du secondaire, lu point par point (utilisateur, 27/12)
MARGE, TROU = 18, 14
REPOS = 2.5                     # s sans bouger la souris : les boutons poses sur l'image s'effacent (utilisateur, 29/12 : rien sous l'image)
DEMI = 730                      # demi-champ montre au depart, avant la mesure du porte-oculaire (unites de l'OCAL 4)
FIGE = 1.                       # au-dela, l'image affichee n'est plus « en direct » : le programme calcule
PANNE = 2.                      # la vue en direct n'a plus d'image neuve : camera ou cable en cause
ARRONDI = 20


def cadrer(im, centre, s, taille, point=None):
    """Partie de l'image autour de point (le centre par defaut), a s px d'ecran par px d'image."""
    w, h = taille
    x, y = point or centre
    a, b = int(np.ceil(w / 2 / s)) + 2, int(np.ceil(h / 2 / s)) + 2         # decouper d'abord : bien plus rapide
    x0, y0 = max(0, int(x) - a), max(0, int(y) - b)
    im = im[y0:max(y0, int(y) + b), x0:max(x0, int(x) + a)]
    if not im.size:
        return np.zeros((h, w, 3), np.uint8)
    r = max(1, int(1 / s)) if s < .7 else 1                                 # reduire par moyenne : pas de crenelage
    if r > 1 and min(im.shape[:2]) >= r:
        H, L = im.shape[:2]
        im = cv2.resize(im[:H // r * r, :L // r * r], (L // r, H // r), interpolation=cv2.INTER_AREA)
    else:
        r = 1
    M = np.float32([[s * r, 0, w / 2 + s * ((r - 1) / 2 + x0 - x)], [0, s * r, h / 2 + s * ((r - 1) / 2 + y0 - y)]])
    return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LINEAR if s < 2 else cv2.INTER_CUBIC, borderValue=(16, 11, 8))


def cercle(vue, x, y, r, couleur, e=1):
    a = np.deg2rad(np.arange(0, 360, .25 if r > 1500 else .5))
    cv2.polylines(vue, [np.round(np.c_[x + r * np.cos(a), y + r * np.sin(a)] * 16).astype('i4')], True, couleur, e, cv2.LINE_AA, 4)


def contour(vue, x, y, s, morceaux):
    """Bord lu, en morceaux de points autour du centre pose en x, y."""
    for m in morceaux:
        cv2.polylines(vue, [np.round((np.array([x, y]) + m * s) * 16).astype('i4')], False, ORANGE, 2, cv2.LINE_AA, 4)


def ensemble(im, centre, s, taille, cercles=(), reticule=True, bord=()):
    vue = cadrer(im, centre, s, taille)
    w, h = taille
    for r, couleur in cercles:
        cercle(vue, w / 2, h / 2, r * s, couleur, 2 if h > 700 else 1)
    contour(vue, w / 2, h / 2, s, bord)
    if reticule:
        cv2.line(vue, (0, h // 2), (w, h // 2), JAUNE, 1, cv2.LINE_AA)
        cv2.line(vue, (w // 2, 0), (w // 2, h), JAUNE, 1, cv2.LINE_AA)
    return vue


def bords(im, centre, s, taille, rayon, couleur, bord=()):
    """Quatre morceaux du bord vise, agrandis, chacun dans son coin : entre les branches de l'araignee."""
    w, h = taille
    t, vue = 6, np.full((h, w, 3), (30, 20, 14), np.uint8)
    a, b = (w - t) // 2, (h - t) // 2
    d = rayon * np.sqrt(.5)
    for i, u in enumerate((-1, 1)):
        for j, v in enumerate((-1, 1)):
            p = cadrer(im, centre, s, (a, b), (centre[0] + u * d, centre[1] + v * d))
            cercle(p, a / 2 - u * d * s, b / 2 - v * d * s, rayon * s, couleur, 2)
            contour(p, a / 2 - u * d * s, b / 2 - v * d * s, s, bord)
            vue[j * (b + t):j * (b + t) + b, i * (a + t):i * (a + t) + a] = p
    return vue


def deux_bords(images, centre, cercles, cote):
    """Secondaire puis primaire, cote a cote, chacun avec son cercle (x, y, rayon) lu autour du centre."""
    s = cote / (2.3 * max(np.hypot(x, y) + r for x, y, r in (c[:3] for c in cercles)))
    vues = []
    for im, (x, y, r), couleur in zip(images, (c[:3] for c in cercles), (VERT, ROUGE)):
        vue = cadrer(im, centre, s, (cote, cote))
        cercle(vue, cote / 2 + x * s, cote / 2 + y * s, r * s, couleur, 2)
        vues.append(vue)
    return np.hstack(vues)


def etiquette(texte, couleur):
    l = round(P.large(texte, 17, True)) + 52
    F = P.F
    im = Image.new('RGBA', (l * F, 36 * F))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, l * F - 1, 36 * F - 1], 18 * F, fill=(*P.HAUT, 215), outline=(*P.BORD, 255), width=F)
    d.ellipse([15 * F, 13 * F, 25 * F, 23 * F], fill=couleur)
    d.text((35 * F, 18 * F), tr(texte), font=P.police(17, True), fill=P.BLANC, anchor='lm')
    return im.resize((l, 36), Image.LANCZOS)


GARDE = 10.             # s : cercles gardes quand la camera change de main
TENIR = 3.              # s : avant d'agrandir l'autre bord


class Scene:
    ovale = False           # ovale orange : eteint, utilisateur prefere sans apres essai reel (28/12). Seul essais/direct.py l'allume

    def __init__(self):
        self.verrou, self.root = threading.RLock(), None
        self.fenetres, self.legendes = OrderedDict(), {}
        self.trame = self.rayons = None
        self.gardes = self.cercle = self.autre = None   # derniers cercles, bord agrandi, bord qui veut prendre sa place
        self.origine = {}
        self.prise = None
        self.tenue = False      # la vue du guidage reste affichee pendant un detour de la camera
        self.suivi = contour_direct.Suivi()
        self.photos = {}
        self.etape, self.boucle = None, (None, None)        # scene du tutoriel rejouee en petit pendant une etape

    @property
    def active(self):
        return self.root is not None

    # -- Appele par le guidage, dans son fil
    def poser(self, im, centre, demi):
        """Derniere image du capteur, dessinee telle quelle par le fil de Tk."""
        if self.active:
            with self.verrou:
                self.trame = im, tuple(map(float, centre)), float(demi), time.monotonic()

    def reperer(self, nom, vert, rouge):
        """Cercles a tracer sur l'image en direct ; l'ancienne fenetre de ce nom s'efface."""
        with self.verrou:
            self.rayons = vert, rouge
            self.fenetres.pop(nom, None)

    def legender(self, nom, *titres):
        self.legendes[nom] = titres

    def montrer_etape(self, etape):
        """Scene du tutoriel a rejouer dans le coin de l'image (utilisateur, 31/12) ; None pour l'enlever."""
        self.etape = etape

    def imshow(self, nom, im):
        with self.verrou:
            f = self.fenetres.setdefault(nom, {'n': 0, 'rappel': None, 'file': deque(maxlen=200)})
            f['im'], f['n'], f['t'] = im, f['n'] + 1, time.monotonic()
            self.fenetres.move_to_end(nom)

    @contextmanager
    def tenir(self):
        """Garde la vue du guidage pendant qu'il lit d'autres images (araignee reprise a l'etape 4).
        Sans cela l'ecran passait a l'image brute apres 1,5 s, puis revenait, toutes les 8 s (29/12)."""
        self.tenue = True
        try:
            yield
        finally:
            with self.verrou:
                nom = next(reversed(self.fenetres), None)
                if nom:
                    self.fenetres[nom]['t'] = time.monotonic()
                self.tenue = False

    def rappel(self, nom, fonction, param=None):
        with self.verrou:
            if nom in self.fenetres:
                self.fenetres[nom]['rappel'] = fonction
                self.fenetres[nom]['file'].clear()

    def attendre(self, ms=0):
        """waitKey : rend au guidage les gestes de souris. Le clavier appartient a la fenetre."""
        with self.verrou:
            gestes = [(f['rappel'], f['file'].popleft()) for f in self.fenetres.values() for _ in range(len(f['file']))]
        for fonction, g in gestes:
            if fonction:
                fonction(*g, None)
        if ms > 1:
            time.sleep(ms / 1000)
        return -1

    def fermer(self, nom=None):
        with self.verrou:
            if nom is None:
                self.fenetres.clear()
                self.rayons = None
            else:
                self.fenetres.pop(nom, None)

    def visible(self, nom, _=None):
        return 1. if nom in self.fenetres else 0.

    # -- Fenetre
    def installer(self, root, panneau, source=lambda: None):
        """panneau : panneau_ocal.Fenetre deja cree avec cadre. source() rend la vue OCAL quand elle a la camera."""
        import tkinter as tk
        self.panneau, self.source = panneau, source
        # le plein ecran du Mac range les autres fenetres dans un autre bureau : la, une grande fenetre au depart
        self.zoom, self.plein = 1., not SY.MAC
        self.survol, self.touches, self.places, self.etat, self.etat_barre, self.souris = None, [], [], None, None, 0.
        self.photos, self.etiquettes = {}, {}
        self.c = tk.Canvas(root, highlightthickness=0, bd=0, bg='#%02x%02x%02x' % P.HAUT)
        self.c.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lower(self.c)
        self.c.bind('<Motion>', self.bouger)
        self.c.bind('<Leave>', self.sortir)
        self.c.bind('<Double-Button-1>', self.recadrer)
        for bouton, ev in (('<ButtonPress-1>', cv2.EVENT_LBUTTONDOWN), ('<ButtonRelease-1>', cv2.EVENT_LBUTTONUP),
                           ('<ButtonPress-3>', cv2.EVENT_RBUTTONDOWN)):
            self.c.bind(bouton, lambda e, ev=ev: self.geste(ev, e.x, e.y))
        if SY.MAC:                      # bouton droit : numero 2
            self.c.bind('<ButtonPress-2>', lambda e: self.geste(cv2.EVENT_RBUTTONDOWN, e.x, e.y))
        self.c.bind('<MouseWheel>', lambda e: self.geste(cv2.EVENT_MOUSEWHEEL, e.x, e.y, 1 if e.delta > 0 else -1))
        self.c.bind('<Button-4>', lambda e: self.geste(cv2.EVENT_MOUSEWHEEL, e.x, e.y, 1))
        self.c.bind('<Button-5>', lambda e: self.geste(cv2.EVENT_MOUSEWHEEL, e.x, e.y, -1))
        root.bind('<F11>', lambda e: self.basculer('plein'))
        root.bind('<Escape>', lambda e: self.plein and self.basculer('plein'))
        for nom, f in (('imshow', self.imshow), ('waitKey', self.attendre), ('setMouseCallback', self.rappel),
                       ('destroyWindow', self.fermer), ('destroyAllWindows', self.fermer), ('getWindowProperty', self.visible),
                       ('setWindowProperty', lambda *a: None), ('moveWindow', lambda *a: None), ('namedWindow', lambda *a: None)):
            self.origine[nom] = getattr(cv2, nom)
            setattr(cv2, nom, f)
        self.root = root

    def retirer(self):
        for nom, f in self.origine.items():
            setattr(cv2, nom, f)
        self.origine, self.root, disposition.SCENE = {}, None, None
        self.fenetres.clear()
        self.suivi.oublier()
        self.trame = self.rayons = self.panneau = self.c = None
        self.etape, self.boucle = None, (None, None)
        self.gardes = self.cercle = self.autre = None
        self.source, self.photos, self.etiquettes = (lambda: None), {}, {}      # aucune image de Tk gardee par un autre fil

    def agrandir(self):
        self.root.resizable(True, True)
        self.root.minsize(900, 560)
        self.root.attributes('-topmost', False)
        self.root.attributes('-fullscreen', self.plein)
        if not self.plein:
            try:
                self.root.state('zoomed')
            except Exception:           # Linux : pas d'etat « zoomed »
                self.root.attributes('-zoomed', True)
            if SY.MAC:
                b = disposition.bureau()
                self.root.geometry('%dx%d+%d+%d' % (b.largeur, b.hauteur, b.x, b.y))

    # -- Ce qui est montre
    def titre(self, nom, i):
        t = self.legendes.get(nom, ())
        return t[i] if i < len(t) else nom if i == 0 else ''

    def tenir_cercles(self, rayons, demi, maintenant):
        """Pendant un controle, la camera change de main et les cercles manquent un instant : les derniers restent, sinon la
        fenetre passe de deux vues a une et revient (28/12). Gardes en part de la vue, dont l'echelle change."""
        if rayons and max(rayons) > 0:
            self.gardes = tuple(r / demi for r in rayons), maintenant
        elif self.gardes and maintenant - self.gardes[1] < GARDE:
            return tuple(r * demi for r in self.gardes[0])
        return rayons or (0, 0)

    def anneau_stable(self, maintenant):
        """anneau(), mais un autre bord n'est agrandi que s'il est demande TENIR secondes de suite."""
        quel = self.anneau()
        if self.cercle is None or quel == self.cercle:
            self.cercle, self.autre = quel, None
        elif self.autre is None or self.autre[0] != quel:
            self.autre = quel, maintenant
        elif maintenant - self.autre[1] >= TENIR:
            self.cercle, self.autre = quel, None
        return self.cercle

    def anneau(self):
        """Cercle de l'etape a corriger : le rouge pour le disque, le vert sinon."""
        for titre, _, ok in self.panneau.etapes:
            if ok is False and titre.rpartition(' · ')[2] in ('vert', 'rouge'):
                return titre.rpartition(' · ')[2]
        return 'vert'

    def contenu(self, w, h):
        """(cle, [(titre, vivante, dessin(taille), nom ou None, carree)]). La cle change quand il faut redessiner."""
        with self.verrou:
            nom = next(reversed(self.fenetres), None)
            f = dict(self.fenetres[nom]) if nom else None
            trame, rayons = self.trame, self.rayons
        maintenant = time.monotonic()
        if f and trame and not self.tenue and trame[3] - f['t'] > 1.5:         # le guidage lit de nouvelles images sans les montrer
            f = None
        if f:
            im = f['im'] if f['im'].ndim == 3 else cv2.cvtColor(f['im'], cv2.COLOR_GRAY2BGR)
            H, L = im.shape[:2]
            n = max(1, round(L / H)) if L % H == 0 else 1
            q, vif = L // n, maintenant - f['t'] < FIGE
            return (nom, f['n'], vif), [(self.titre(nom, i), vif, im[:, i * q:(i + 1) * q], nom, i * q) for i in range(n)]
        v = self.source()
        d = getattr(v, 'derniere', None)
        if v is not None and v.ouverte and not v.reduite and d is not None:
            import ocal_modele as MO
            im, centre, demi = d[0], v.centre(), (trame[2] if trame else DEMI) * MO.facteur()
            vif = maintenant - d[2] < PANNE                 # plus d'image neuve : le dire, pas « en direct »
            actif = lambda i: v.v['Circle %d Settings/Enable' % i] and v.v['Circle %d Settings/Radius' % i] or 0
            rayons, numero, abc = (actif(1), actif(2)), ('vue', d[1], *v.v.values()), v.afficher_abc
        elif trame:
            im, centre, demi, t = trame
            vif, numero, abc = maintenant - t < FIGE, ('flux', t), False
        else:
            return ('vide',), []
        prepare = bool(self.panneau.boutons.get('gris'))
        rayons = (0, 0) if prepare else self.tenir_cercles(rayons, demi, maintenant)
        bord = ()
        if self.ovale and abc and not prepare and rayons[0] > 0:      # reglage du secondaire a l'oeil : son vrai bord
            bord, vert = self.suivi.demander(im, d[1], d[2], centre, rayons[0])
            rayons = vert or rayons[0], rayons[1]
        bleu = v.v['Circle 3 Settings/Radius'] if v is not None and numero[0] == 'vue' and v.v['Circle 3 Settings/Enable'] else 0
        traces = [(r, c) for r, c in zip((*rayons, bleu), (VERT, ROUGE, BLEU)) if r > 0]
        quel = self.anneau_stable(maintenant)
        rayon, couleur = (rayons[1], ROUGE) if quel == 'rouge' and rayons[1] > 0 else (rayons[0], VERT)

        def dessin(taille):
            s = min(taille) / (2 * demi * 1.02) * self.zoom
            vue = ensemble(im, centre, s, taille, traces, not prepare, bord)
            if abc and not prepare:
                v.lettres(vue, s)
            return vue
        attente = 'Image figée' if numero[0] == 'vue' else 'Dernière image' if self.panneau.boutons.get('pret') or 'ok' in self.panneau.boutons and not prepare else 'Calcul en cours'
        vues = [('L’OCAL en direct' if vif else attente, vif, dessin, None, 0)]
        if rayon > 0:
            vues.append(('Bord du cercle rouge' if couleur == ROUGE else 'Bord du cercle vert', vif,
                         lambda taille: bords(im, centre, min(taille) / (2 * demi) * 4, taille, rayon, couleur, bord), None, 0))
        return (numero, centre, rayons, prepare, quel, vif or attente, id(bord)), vues

    def zones(self, n):
        """Place des n vues, du panneau et de la barre dans la fenetre."""
        W, H = max(700, self.root.winfo_width()), max(400, self.root.winfo_height())
        p = round(min(P.L, max(360, W * .31)))
        w, h = W - p - 2 * MARGE, H - 2 * MARGE
        q = (w - TROU * (n - 1)) // max(1, n)
        return p, (w, h), [(MARGE + i * (q + TROU), MARGE, q, h) for i in range(max(1, n))]

    def habiller(self, vue, titre, vif, bas=False):
        """Coins arrondis et titre, poses sur l'image."""
        im = Image.fromarray(vue[..., ::-1])
        cle = im.size
        if self.photos.get('masque', (None,))[0] != cle:
            m = Image.new('L', (cle[0] * 2, cle[1] * 2))
            ImageDraw.Draw(m).rounded_rectangle([0, 0, cle[0] * 2 - 1, cle[1] * 2 - 1], ARRONDI * 2, fill=255)
            self.photos['masque'] = cle, m.resize(cle, Image.LANCZOS)
        im = Image.composite(im, Image.new('RGB', cle, P.HAUT), self.photos['masque'][1])
        if titre:
            k = tr(titre), vif
            if k not in self.etiquettes:
                self.etiquettes[k] = etiquette(titre, P.VERT if vif else (255, 200, 97))
            e = self.etiquettes[k]
            im.paste(e, (14, cle[1] - 50 if bas else 14), e)      # en bas : le guidage ecrit en haut de ses images
        return im

    def dessiner(self):
        if not self.active:
            return
        p, zone, _ = self.zones(1)
        disposition.SCENE = zone
        self.panneau.cadrer(p, self.root.winfo_height())
        cle, vues = self.contenu(*zone)
        _, _, places = self.zones(len(vues))
        etat = cle, tuple(places), self.zoom, P.langue.active()
        if etat != self.etat:
            self.etat = etat
            self.c.delete('vue')
            photos, neuves = [], []
            for (titre, vif, vue, nom, decalage), (x, y, w, h) in zip(vues, places):
                k = 1.
                if nom:                             # image du guidage : entiere, sans deformation
                    k = min(w / vue.shape[1], h / vue.shape[0])
                    t = max(1, round(vue.shape[1] * k)), max(1, round(vue.shape[0] * k))
                    if t != (vue.shape[1], vue.shape[0]):
                        vue = cv2.resize(vue, t, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
                    x, y, w, h = x + (w - t[0]) // 2, y + (h - t[1]) // 2, *t
                else:
                    vue = vue((w, h))
                photos.append(ImageTk.PhotoImage(self.habiller(vue, titre, vif, nom is not None), master=self.root))
                self.c.create_image(x, y, anchor='nw', image=photos[-1], tags='vue')
                neuves.append((x, y, w, h, nom, decalage, k))
            if not vues:
                x, y, w, h = places[0]
                self.c.create_text(x + w / 2, y + h / 2, text=tr('J’attends l’image de l’OCAL…'), fill='#a9b8dc',
                                   font=('Segoe UI', -24), tags='vue')
            self.photos['vues'], self.places = photos, neuves
        self.barre(bool(vues) and vues[0][3] is None)
        self.vignette(*zone)

    def vignette(self, w, h):
        """En bas a gauche. Un clic l'enleve pour l'etape en cours."""
        etape, vue = 'feuille' if self.panneau.boutons.get('note') else self.etape, self.boucle       # feuille blanche demandee (manuel p. 9)
        if etape != vue[0]:
            if vue[1] and vue[1].lecteur:
                vue[1].lecteur.fermer()
            t = max(240, min(420, w * 2 // 5, h * 3 // 5))
            self.boucle = vue = etape, tutoriel.Boucle(etape, t) if etape and tutoriel.disponible() else None
        im = vue[1] and vue[1].image()
        if not im:
            self.c.delete('vignette')
            self.photos.pop('vignette', None)
            return
        cle = etape, im[0], w, h
        ancienne = self.photos.get('vignette')
        if ancienne and ancienne[0] == cle:
            self.c.tag_raise('vignette')
            return
        im = Image.fromarray(im[1])
        g = ImageDraw.Draw(im)
        L, H = im.size
        g.rectangle([0, 0, L - 1, H - 1], outline=P.CYAN)
        g.text((L - 18, 16), '×', font=P.police(11, True), fill=P.BLANC, anchor='mm')
        photo = ImageTk.PhotoImage(im, master=self.root)
        self.c.delete('vignette')
        self.c.create_image(MARGE + 12, MARGE + h - 12, anchor='sw', image=photo, tags='vignette')
        self.photos['vignette'] = cle, photo

    def sur_vignette(self, x, y):
        boite = self.c.bbox('vignette') if self.photos.get('vignette') else None
        return bool(boite) and boite[0] <= x < boite[2] and boite[1] <= y < boite[3]

    def barre(self, direct):
        """Boutons poses sur l'image en direct, seulement quand la souris y bouge. Jamais sur une image du guidage, ou l'on pointe."""
        montre = direct and self.places and (self.survol or time.monotonic() - self.souris < REPOS)
        coin = (self.places[-1][0] + self.places[-1][2], self.places[-1][1] + self.places[-1][3]) if montre else None
        etat = coin, self.survol, self.zoom > 1, self.plein, P.langue.active()
        if etat == self.etat_barre:
            self.c.tag_raise('barre')
            return
        self.etat_barre, self.touches, F = etat, [], P.F
        self.c.delete('barre')
        if not montre:
            return
        choix = [('cadrage', 'Cadrage initial', False)] * (self.zoom > 1) + [
            ('plein', 'Quitter le plein écran' if self.plein else 'Plein écran', False)]
        larges = [round(P.large(t, 16, True)) + 28 for _, t, _ in choix]
        w = sum(larges) + 6 * (len(larges) - 1)
        im = Image.new('RGBA', (w * F, 38 * F))
        d, x = ImageDraw.Draw(im), 0
        x0, y0 = coin[0] - w - 14, coin[1] - 52
        for (ev, texte, allume), l in zip(choix, larges):
            s = self.survol == ev
            d.rounded_rectangle([x * F, 0, (x + l) * F - 1, 38 * F - 1], 19 * F, width=F, fill=(*(P.SURVOL if s else P.HAUT), 225),
                                outline=(*(P.CYAN if allume or s else P.BORD), 255))
            d.text(((x + l / 2) * F, 19 * F), tr(texte), font=P.police(16, True), fill=P.CYAN if allume else P.BLANC, anchor='mm')
            self.touches.append((x0 + x, y0, x0 + x + l, y0 + 38, ev))
            x += l + 6
        self.photos['barre'] = ImageTk.PhotoImage(im.resize((w, 38), Image.LANCZOS), master=self.root)
        self.c.create_image(x0, y0, anchor='nw', image=self.photos['barre'], tags='barre')

    # -- Souris
    def sortir(self, e):
        self.souris = 0.
        self.survoler(None)

    def recadrer(self, e):
        """Double-clic sur l'image en direct : cadrage initial."""
        if not self.survol and any(p[4] is None and p[0] <= e.x < p[0] + p[2] and p[1] <= e.y < p[1] + p[3] for p in self.places):
            self.basculer('cadrage')

    def bouger(self, e):
        self.souris = time.monotonic()
        self.survoler(next((z[4] for z in self.touches if z[0] <= e.x <= z[2] and z[1] <= e.y <= z[3]), None))
        self.geste(cv2.EVENT_MOUSEMOVE, e.x, e.y)

    def survoler(self, ev):
        if ev != self.survol:
            self.survol = ev
            self.c.configure(cursor='hand2' if ev else '')

    def basculer(self, ev):
        if ev in ('plus', 'moins'):
            self.zoom = min(8., max(1., self.zoom * (1.25 if ev == 'plus' else .8)))
        elif ev == 'cadrage':
            self.zoom = 1.
        elif ev == 'plein':
            self.plein = not self.plein
            self.agrandir()

    def geste(self, ev, x, y, cran=0):
        if ev == cv2.EVENT_LBUTTONDOWN:
            touche = next((z[4] for z in self.touches if z[0] <= x <= z[2] and z[1] <= y <= z[3]), None)
            if touche:
                return self.basculer(touche)
            if self.sur_vignette(x, y):
                self.boucle = self.boucle[0], None
                return
        tenue = self.prise if ev in (cv2.EVENT_MOUSEMOVE, cv2.EVENT_LBUTTONUP) else None      # bouton tenu : suivi hors de l'image
        if ev != cv2.EVENT_MOUSEMOVE:
            self.prise = None
        for place in ([tenue] if tenue else self.places):
            x0, y0, w, h, nom, decalage, k = place
            if tenue or x0 <= x < x0 + w and y0 <= y < y0 + h:
                if ev == cv2.EVENT_LBUTTONDOWN and nom:
                    self.prise = place
                if nom is None:
                    if ev == cv2.EVENT_MOUSEWHEEL:
                        self.basculer('plus' if cran > 0 else 'moins')
                    return
                with self.verrou:
                    f = self.fenetres.get(nom)
                    if f and f['rappel']:
                        f['file'].append((ev, int((x - x0) / k) + decalage, int((y - y0) / k), cran * 7864320))
                return


SCENE = Scene()
