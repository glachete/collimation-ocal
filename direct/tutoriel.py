"""Tutoriel anime de la premiere fois (utilisateur, 31/12) : une video 3D sans texte par scene, textes ecrits ici dans la langue choisie.
Deux films a la suite, preparation puis collimation : plein ecran, au premier lancement puis depuis la page « i ». Boucle : la scene utile, en petit, pendant l'etape.
Affichage seul, aucune mesure. Video absente ou illisible : rien ne s'affiche, le programme continue."""
import time
import tkinter as tk
from functools import lru_cache
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageTk

import langue
import panneau_ocal as P
from langue import tr
from tutoriel_textes import SCENES

DOSSIER = Path(__file__).resolve().parent / 'tutoriel'
if not DOSSIER.is_dir():            # ZIP public : un seul dossier de videos pour Windows, Linux et Mac
    DOSSIER = DOSSIER.parents[1] / 'tutoriel'
IPS = 15
W, H = 1080, 720                # videos ; les textes sont places dans un cadre 4/3 plus grand
K = W / 1440
FILMS = (('Préparation', 0, 6), ('Collimation', 6, 12))      # premiere scene et fin (utilisateur, 31/12) ; ordre du manuel OCAL p. 16 a 22
# etape -> (scene, premiere image, fin) a repasser en boucle
ETAPES = {'noms': (1, 20, 112), 'depart': (2, 41, 128), 'feuille': (2, 130, 210), 'rotation': (3, 20, 186),
          'abc1': (4, 15, 100), 'abc2': (4, 101, 186), '123': (5, 22, 126), '1': (5, 22, 57), '2': (5, 57, 91), '3': (5, 91, 126)}


class Lecteur:
    """Images d'une scene, lues dans l'ordre."""
    def __init__(self, scene, debut=0):
        self.n, self.fin, self.im = -1, SCENES[scene][1], None
        self.v = cv2.VideoCapture(str(DOSSIER / ('%d.mp4' % (scene + 1))))
        while self.n < debut - 1 and self.v.grab():
            self.n += 1

    def image(self, n):
        """Image n, ou la derniere lue si la video s'arrete avant ; None si rien n'est lisible."""
        n = min(n, self.fin - 1)
        while self.n < n:
            if not self.v.grab():
                break
            self.n += 1
            if self.n == n:
                ok, im = self.v.retrieve()
                self.im = im if ok else self.im
        return self.im

    def fermer(self):
        self.v.release()


def disponible():
    return all((DOSSIER / ('%d.mp4' % (i + 1))).is_file() for i in range(len(SCENES)))


@lru_cache(maxsize=3)
def habillage(scene, consigne, textes, fini, survol, _langue, k):
    """Titre, consigne, textes et boutons, a poser sur l'image, k fois plus grands que la video. Rend (calque, zones cliquables)."""
    F, dernier = P.F, scene == len(SCENES) - 1
    debut, fin = next(f[1:] for f in FILMS if f[1] <= scene < f[2])
    c = F * k
    im = Image.new('RGBA', (round(W * c), round(H * c)))
    d, zones = ImageDraw.Draw(im), []

    def ecrire(x, y, t, taille, couleur, gras=False, ancre='mm', large=None, ombre=0):
        lignes, taille = [tr(l) for l in t.split('\n')], round(taille * k)
        while large and taille > 10 and max(d.textlength(l, font=P.police(taille, gras)) for l in lignes) > large * c:
            taille -= 1
        pas = taille * 1.4 * F
        for i, l in enumerate(lignes):
            d.text((x * c, y * c + (i - (len(lignes) - 1) / 2) * pas), l, font=P.police(taille, gras), fill=couleur, anchor=ancre,
                   stroke_width=round(ombre * c), stroke_fill=(10, 14, 20, 200))

    def bouton(x0, y0, x1, y1, t, ev, principal=False):
        s = survol == ev
        d.rounded_rectangle([x0 * c, y0 * c, x1 * c, y1 * c], (y1 - y0) / 2 * c, width=round(c),
                            fill=(P.melange(P.CYAN, P.BLANC, .35) if s else P.CYAN) if principal else P.SURVOL if s else (24, 30, 40, 235),
                            outline=P.CYAN if s or principal else P.BORD)
        ecrire((x0 + x1) / 2, (y0 + y1) / 2 - 1, t, 18, P.HAUT if principal else P.BLANC, True, large=x1 - x0 - 24)
        zones.append((x0, y0, x1, y1, ev))

    ecrire(36, 43, SCENES[scene][0], 32, P.BLANC, True, 'lm', large=500)
    for x, y, t, couleur, taille, gras in textes:
        ecrire(x * K, y * K, t, taille * K, couleur, bool(gras), large=112 * K if t.endswith('horaire') else 2 * min(x * K, W - x * K) - 24, ombre=2)
    d.rounded_rectangle([30 * c, 582 * c, (W - 30) * c, 660 * c], 16 * c, fill=(24, 30, 40, 235))
    d.rounded_rectangle([30 * c, 594 * c, 35 * c, 648 * c], 2 * c, fill=P.CYAN)
    ecrire(W / 2, 620, consigne, 24, P.BLANC, large=W - 110)
    for i, (nom, a, _) in enumerate(FILMS):
        bouton(565 + 143 * i, 23, 700 + 143 * i, 63, nom, a, a == debut)
    bouton(W - 206, 23, W - 30, 63, 'Fermer' if dernier else 'Passer', 'fermer')
    if scene:
        bouton(30, 670, 190, 710, '‹  Précédent', scene - 1)
    bouton(W - 190, 670, W - 30, 710, 'Terminer' if dernier else 'Collimation  ›' if scene == fin - 1 else 'Suivant  ›', 'fermer' if dernier else scene + 1, not dernier or fini)
    for i in range(debut, fin):
        x = W / 2 + 34 * (i - (debut + fin - 1) / 2)
        r = 7 if i == scene or survol == i else 5
        d.ellipse([(x - r) * c, (690 - r) * c, (x + r) * c, (690 + r) * c], fill=P.CYAN if i == scene else P.TEXTE if survol == i else (70, 82, 98))
        zones.append((x - 17, 672, x + 17, 708, i))
    return im.resize((round(W * k), round(H * k)), Image.LANCZOS), zones


def dessiner(im, scene, n, survol=None, k=1.):
    """Une image du tutoriel, textes compris. Rend (image, zones cliquables dans le cadre de la video)."""
    _, fin, consignes, textes = SCENES[scene]
    n = min(n, fin - 1)
    consigne = next(t for a, b, t in consignes if a <= n < b)
    calque, zones = habillage(scene, consigne, tuple(t[2:] for t in textes if t[0] <= n < t[1]), n == fin - 1, survol, langue.active(), k)
    if (im.shape[1], im.shape[0]) != calque.size:
        im = cv2.resize(im, calque.size, interpolation=cv2.INTER_LINEAR)
    im = Image.fromarray(im[..., ::-1])
    im.paste(calque, (0, 0), calque)
    return im, zones


class Tutoriel:
    """Tutoriel par-dessus toute la fenetre du programme (utilisateur, 31/12). Suivant, Precedent, un point ou les fleches du
    clavier changent de scene ; « Passer » ou Echap le ferment."""
    def __init__(self, root, scene=0):
        self.survol, self.zones, self.etat, self.lecteur, self.k, self.coin = None, [], None, None, 1., (0, 0)
        self.f = self.c = tk.Canvas(root, highlightthickness=0, bd=0, bg='#060a10')
        self.c.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.c)
        self.image = self.c.create_image(0, 0, anchor='nw')
        self.c.bind('<Motion>', lambda e: self.survoler(self.sous(e.x, e.y)))
        self.c.bind('<Leave>', lambda e: self.survoler(None))
        self.c.bind('<Button-1>', lambda e: self.cliquer(self.sous(e.x, e.y)))
        for touche, geste in (('<Escape>', lambda: self.cliquer('fermer')), ('<Left>', lambda: self.montrer(max(0, self.scene - 1))),
                              ('<Right>', lambda: self.montrer(min(len(SCENES) - 1, self.scene + 1)))):
            self.c.bind(touche, lambda e, geste=geste: (geste(), 'break')[1])        # Echap ne doit pas aussi quitter le plein ecran
        self.c.bind('<Destroy>', lambda e: self.lecteur and self.lecteur.fermer())
        self.montrer(scene)
        self.c.focus_set()
        self.avancer()

    def montrer(self, scene):
        if self.lecteur:
            self.lecteur.fermer()
        self.scene, self.debut, self.lecteur = scene, time.monotonic(), Lecteur(scene)

    def sous(self, x, y):
        x, y = (x - self.coin[0]) / self.k, (y - self.coin[1]) / self.k
        return next((z[4] for z in self.zones if z[0] <= x <= z[2] and z[1] <= y <= z[3]), None)

    def survoler(self, ev):
        if ev != self.survol:
            self.survol = ev
            self.c.configure(cursor='' if ev is None else 'hand2')

    def cliquer(self, ev):
        if ev == 'fermer':
            self.c.destroy()
        elif ev is not None:
            self.montrer(ev)

    def avancer(self):
        if not self.c.winfo_exists():
            return
        n, fin = int((time.monotonic() - self.debut) * IPS), SCENES[self.scene][1]
        if n >= fin and self.scene < len(SCENES) - 1:
            self.montrer(self.scene + 1)
            n = 0
        im = self.lecteur.image(n)
        if im is None:                      # video illisible sur cet ordinateur
            self.c.destroy()
            return
        w, h = max(300, self.c.winfo_width()), max(200, self.c.winfo_height())
        etat = self.scene, min(n, SCENES[self.scene][1] - 1), self.survol, langue.active(), w, h
        if etat != self.etat:
            self.etat, self.k = etat, min(w / W, h / H)
            im, self.zones = dessiner(im, *etat[:3], self.k)
            self.coin = (w - im.width) // 2, (h - im.height) // 2
            self.photo = ImageTk.PhotoImage(im, master=self.c)
            self.c.configure(bg='#%02x%02x%02x' % im.getpixel((1, im.height // 3)))
            self.c.coords(self.image, *self.coin)
            self.c.itemconfigure(self.image, image=self.photo)
        self.c.after(33, self.avancer)


class Boucle:
    """Scene d'une etape, en petit et sans texte : la consigne est deja dans le panneau. Images gardees au premier passage."""
    def __init__(self, etape, largeur):
        self.scene, self.a, self.b = ETAPES[etape]
        self.taille = largeur, largeur * H // W
        self.images, self.debut, self.lecteur = [], time.monotonic(), Lecteur(self.scene, self.a)

    def image(self):
        """(numero, image RGB) du moment, None si la video est illisible."""
        n = int((time.monotonic() - self.debut) * IPS)
        while self.lecteur and len(self.images) <= n:
            k = self.a + len(self.images)
            im = self.lecteur.image(k) if k < self.b else None
            if im is None or self.lecteur.n < k:
                self.lecteur.fermer()
                self.lecteur, self.debut, n = None, time.monotonic(), 0
                break
            self.images.append(cv2.resize(im, self.taille, interpolation=cv2.INTER_AREA)[..., ::-1])
        if not self.images:
            return None
        return n % len(self.images), self.images[n % len(self.images)]
