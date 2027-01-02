"""Fenetre de la collimation, meme style que le Bureau astro : nuit bleue, cartes arrondies, gros chiffres.

Tout est dessine par Pillow (bords lisses), puis pose dans une fenetre Tk. Aucune mesure ici, seulement l'affichage.
"""
import ctypes
import math
import re
import subprocess
import sys
import tkinter as tk
from functools import lru_cache
from disposition import bureau
import envoi
import langue
from langue import tr

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

L = 620                 # largeur ; la hauteur suit le contenu
F = 2                   # dessin en double puis reduit : bords lisses
HAUT, BAS = (8, 11, 22), (14, 20, 40)
CARTE, BORD, SURVOL = (23, 31, 54), (40, 52, 84), (38, 52, 90)
BLANC, TEXTE, GRIS, CYAN = (238, 243, 255), (169, 184, 220), (118, 134, 172), (99, 230, 255)
VERT, ROUGE, AMBRE = (75, 227, 122), (255, 107, 107), (255, 183, 77)
CERCLES = {'vert': (75, 227, 122), 'rouge': (255, 90, 90), 'bleu': (90, 150, 255)}


@lru_cache(None)
def police(taille, gras=False):
    for nom in (('seguisb.ttf', 'segoeuib.ttf') if gras else ('segoeui.ttf',)):
        try:
            return ImageFont.truetype(nom, taille * F)
        except OSError:
            pass
    if sys.platform.startswith('linux'):
        try:
            f = subprocess.run(['fc-match', '-f', '%{file}', 'sans:bold' if gras else 'sans'], capture_output=True, text=True, timeout=5).stdout
            return ImageFont.truetype(f, round(taille * F * .92))       # un peu plus large que Segoe
        except (OSError, subprocess.SubprocessError):
            pass
    if sys.platform == 'darwin':
        for f, i in ((('/System/Library/Fonts/HelveticaNeue.ttc', 1), ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', 0)) if gras else
                     (('/System/Library/Fonts/HelveticaNeue.ttc', 0), ('/System/Library/Fonts/Supplemental/Arial.ttf', 0))):
            try:
                return ImageFont.truetype(f, round(taille * F * .97), index=i)
            except OSError:
                pass
    return ImageFont.load_default(taille * F)


def melange(a, b, k):
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


class Dessin:
    def __init__(self, h):
        t = (L * F, h * F)
        self.im = Image.composite(Image.new('RGB', t, BAS), Image.new('RGB', t, HAUT), Image.linear_gradient('L').resize(t))
        for x, y, r, couleur, force in ((L, -40, 420, (70, 90, 255), 62), (-40, h, 380, (20, 190, 215), 34)):
            halo = ImageOps.invert(Image.radial_gradient('L')).resize((2 * r * F, 2 * r * F)).point(
                lambda v, f=force: max(0, v - 75) * f // 180)           # lueur douce dans deux coins
            self.im.paste(couleur, ((x - r) * F, (y - r) * F), halo)
        self.d = ImageDraw.Draw(self.im)

    def rond(self, x, y, r, fond=None, trait=None, e=2):
        self.d.ellipse([(x - r) * F, (y - r) * F, (x + r) * F, (y + r) * F], fill=fond, outline=trait, width=round(e * F))

    def carte(self, x0, y0, x1, y1, fond, trait=BORD, r=18, e=1):
        self.d.rounded_rectangle([x0 * F, y0 * F, x1 * F, y1 * F], r * F, fill=fond, outline=trait, width=round(e * F))

    def texte(self, x, y, t, taille, couleur=BLANC, gras=False, ancre='lm'):
        self.d.text((x * F, y * F), tr(t), font=police(taille, gras), fill=couleur, anchor=ancre)

    def coche(self, x, y, r, couleur):
        self.d.line([((x + a * r) * F, (y + b * r) * F) for a, b in ((-.45, .02), (-.12, .36), (.48, -.34))],
                    fill=couleur, width=round(r * .22 * F), joint='curve')

    def fleche(self, x, y, r, horaire, couleur):
        """Fleche tournante, dans le sens ou tourner la vis."""
        m = 1 if horaire else -1            # l'autre sens est l'image dans un miroir
        self.d.arc([(x - r) * F, (y - r) * F, (x + r) * F, (y + r) * F], *((0, 285) if horaire else (-105, 180)),
                   fill=couleur, width=round(r * .26 * F))
        a, b = math.radians(285), .87 * r   # bout de l'arc : la pointe y suit le mouvement
        px, py, tx, ty = b * math.cos(a), b * math.sin(a), -math.sin(a), math.cos(a)
        pointe = [(px + u * r * tx + v * r * math.cos(a), py + u * r * ty + v * r * math.sin(a))
                  for u, v in ((.8, 0), (-.1, .5), (-.1, -.5))]
        self.d.polygon([((x + m * u) * F, (y + v) * F) for u, v in pointe], fill=couleur)


def large(t, taille, gras=False):
    return police(taille, gras).getlength(tr(t)) / F


def couper(t, taille, largeur):
    """Traduit, puis retour a la ligne entre les mots."""
    out = []
    for bloc in tr(t).split('\n'):
        ligne = ''
        for mot in bloc.split(' '):
            essai = (ligne + ' ' + mot).strip()
            if ligne and police(taille).getlength(essai) / F > largeur:
                out.append(ligne)
                ligne = mot
            else:
                ligne = essai
        out.append(ligne)
    return out


def bouton_langue(c, x1, zone):
    """FR | EN, la langue en service est allumee ; un clic passe a l'autre (utilisateur, 19/12)."""
    x0 = x1 - 84
    s = zone(x0, 20, x1, 56, 'langue')
    c.carte(x0, 20, x1, 56, SURVOL if s else CARTE, CYAN if s else BORD, 18)
    for i, l in enumerate(langue.LANGUES):
        x, ici = x0 + 23 + 38 * i, l == langue.active()
        if ici:
            c.carte(x - 19, 24, x + 19, 52, CYAN, None, 14, 0)
        c.texte(x, 38, l.upper(), 16, HAUT if ici else TEXTE, ici, 'mm')


NOTES = {           # pointage difficile : manuel p. 9 (2.32), textes valides par utilisateur le 26/12 ; jamais pour le primaire
    'secondaire': 'Place une feuille blanche derrière le secondaire, sans toucher au miroir ni aux vis.',
    'po': 'Place une grande feuille blanche contre la paroi du tube, en face du porte-oculaire. Elle doit dépasser tout autour du bord.'}


def tenir(t, largeur):
    """Taille et texte traduit qui tiennent sur une ligne."""
    t = tr(t)
    for taille in (18, 17, 16, 15):
        if police(taille).getlength(t) / F <= largeur:
            return taille, t
    while t and police(15).getlength(t + '…') / F > largeur:
        t = t[:-1]
    return 15, t.rstrip() + '…'


def rendre(etapes, vis, message, boutons, survol=None, demo=False, sous_titre='', mini=0, direct=None):
    """Image complete et zones cliquables [(x0, y0, x1, y1, evenement)]. direct : (je mesure, je vois, doute)."""
    m, trou, hl = 22, 9, 62
    refaire = boutons.get('refaire')            # cartes des vis cliquables : refaire une seule vis
    note = NOTES.get(boutons.get('note'))
    aide = boutons.get('aide')                  # pointage deja tente : proposer le rapport
    materiel = boutons.get('materiel')          # ouverture : le telescope peut encore etre change
    gris, pret = boutons.get('gris'), boutons.get('pret')       # preparation en cours : boutons grises et moulinet ; puis coche
    choisi = boutons.get('choisi')              # vue montree : son bouton est en surbrillance, a sa place
    boutons = {k: v for k, v in boutons.items() if k not in ('refaire', 'gris', 'pret', 'choisi', 'note', 'aide', 'materiel')}
    tour = re.findall(r'sens (anti)?horaire', message or '')     # une seule rotation demandee : sa fleche devant la consigne
    tour = tour[0] == '' if len(tour) == 1 and not (gris or pret) else None
    icone = 30 if gris or pret or tour is not None else 0
    lignes = couper(message, 21, L - 2 * m - 54 - icone) if message else []
    rang = min(3, len(vis)) or 1
    nv = (len(vis) + rang - 1) // rang if vis else 0
    hm, hv = (len(lignes) * 30 + 30 if lignes else 0), 116
    ln = couper(note, 19, L - 2 * m - 54) if note else []
    if aide:
        ln += couper('Si ça continue, ouvre « i » puis « Signaler un problème ».', 19, L - 2 * m - 54)
    hn = 58 + len(ln) * 27 if ln else 0
    hd = 98 if direct else 0
    tailles = {ev: max(104, large(t, 20, True) + 44) for ev, t in boutons.items()}
    passer = tailles['passer'] + trou if 'passer' in boutons else 0         # a droite de l'action principale
    seul = 'ok' in boutons and bool(passer) or 'ok' in boutons and sum(tailles.values()) + trou * (len(boutons) - 1) > L - 2 * m      # trop large : sa propre ligne
    h = 74 + 61 * seul + len(etapes) * (hl + trou) + nv * (hv + trou) + (hm + trou if hm else 0) + (hn + trou if hn else 0) + (hd + trou if hd else 0) + 60 + m + 4
    h = max(round(h), round(mini))            # plein ecran : le fond descend jusqu'en bas
    c, zones = Dessin(h), []

    def zone(x0, y0, x1, y1, ev):
        zones.append((x0, y0, x1, y1, ev))
        return survol == ev

    c.texte(m, 38, 'Collimation', 30, BLANC, True)
    if demo:
        c.texte(L - m, 38, 'Simulation', 18, CYAN, ancre='rm')
        bouton_langue(c, L - m - 110, zone)
    else:
        ouvert = not gris and ('abc' in boutons or materiel or not boutons)     # pendant un reglage, le telescope ne se change pas
        l = large(sous_titre, 17) + 30 + 18 * bool(ouvert)
        if not ouvert:
            c.texte(L - m, 38, sous_titre, 17, TEXTE, ancre='rm')
        else:
            s = zone(L - m - l, 20, L - m, 56, 'telescope')
            c.carte(L - m - l, 20, L - m, 56, SURVOL if s else CARTE, r=18)
            c.texte(L - m - l / 2 - 9, 38, sous_titre, 17, CYAN if s else BLANC, ancre='mm')
            x = L - m - 20                      # petite fleche : c'est un menu
            c.d.polygon([(a * F, b * F) for a, b in ((x - 6, 35), (x + 6, 35), (x, 42))], fill=CYAN)
        xi = L - m - l - 28                     # petit « i », toujours la : retrouver le mode d'emploi
        s = zone(xi - 18, 20, xi + 18, 56, 'info')
        c.rond(xi, 38, 17, SURVOL if s else CARTE, CYAN, 1.5)
        c.texte(xi, 38, 'i', 20, CYAN, True, 'mm')
        bouton_langue(c, xi - 30, zone)

    y = 74
    for titre, valeur, ok in etapes:
        num, _, reste = titre.partition('  ')
        if not reste:
            num, reste = '', titre
        nom, _, cercle = reste.partition(' · ')
        etat = {True: VERT, False: ROUGE, None: GRIS}[ok]
        # carte neutre ; seule l'etape a corriger ressort
        c.carte(m, y, L - m, y + hl, melange(CARTE, etat, .12) if ok is False else CARTE,
                melange(BORD, etat, .6) if ok is False else BORD)
        cx, cy = m + 34, y + hl / 2
        if ok:
            c.rond(cx, cy, 17, VERT)
            c.coche(cx, cy, 17, HAUT)
        else:
            c.rond(cx, cy, 17, None, etat, 2.5)
            c.texte(cx, cy, num or '•', 18, etat, True, 'mm')
        c.texte(m + 66, cy, nom, 23, BLANC, True)
        if cercle in CERCLES:           # l'anneau rappelle le cercle a regarder dans OcalQt
            c.rond(m + 66 + large(nom, 23, True) + 22, cy + 1, 8, None, CERCLES[cercle], 3)
        valeur, _, note = valeur.partition('  ')
        if note:
            c.texte(L - m - 20, cy - 10, valeur, 23, etat if ok is not None else TEXTE, True, 'rm')
            c.texte(L - m - 20, cy + 16, note.strip(), 15, GRIS if note.strip().startswith('max') else (255, 207, 107), ancre='rm')
        else:
            c.texte(L - m - 20, cy, valeur, 25, etat if ok is not None else TEXTE, True, 'rm')
        y += hl + trou

    for i, (texte, ok) in enumerate(vis):
        k, r = i % rang, i // rang
        nr = min(rang, len(vis) - r * rang)         # derniere rangee : ses cases prennent toute la largeur
        lc = (L - 2 * m - trou * (nr - 1)) / nr
        x, y0 = m + k * (lc + trou), y + r * (hv + trou)
        etat = {True: VERT, False: ROUGE, None: GRIS}[ok]
        nom, _, reste = texte.partition('   ')
        s = refaire and zone(x, y0, x + lc, y0 + hv, 'vis:' + nom.split()[-1])
        c.carte(x, y0, x + lc, y0 + hv, SURVOL if s else melange(CARTE, etat, .12) if ok is not None else CARTE,
                CYAN if s else melange(BORD, etat, .7) if ok is not None else BORD, 22, 1.5)
        valeur, _, sens = reste.partition('   ')
        c.texte(x + lc / 2, y0 + 22, nom, 18, TEXTE, ancre='mm')
        c.texte(x + lc / 2, y0 + 57, valeur.replace('.', ','), 38, etat, True, 'mm')
        decale, discret = 0, sens[:1] == '('          # pas encore son tour : sens en gris, sans surbrillance
        sens = sens.strip('()')
        if sens[:1] in ('↻', '↺'):
            horaire, sens, decale = sens[0] == '↻', sens[1:].strip(), 14
            c.fleche(x + lc / 2 + decale - large(sens, 18, True) / 2 - 18, y0 + 93, 10, horaire, GRIS if discret else CYAN)
        c.texte(x + lc / 2 + decale, y0 + 93, sens or ('bon' if ok else ''), 18, GRIS if discret else BLANC if sens else etat, bool(sens) and not discret, 'mm')
    y += nv * (hv + trou)

    if lignes:
        c.carte(m, y, L - m, y + hm, melange(HAUT, CARTE, .45), melange(HAUT, BORD, .6))
        if gris:
            zones.append((m + 14, y + hm / 2 - 17, m + 48, y + hm / 2 + 17, '_moulinet'))
        elif pret:
            c.rond(m + 31, y + hm / 2, 16, VERT)
            c.coche(m + 31, y + hm / 2, 16, HAUT)
        elif tour is not None:
            c.fleche(m + 32, y + hm / 2, 14, tour, CYAN)
        else:
            c.d.rounded_rectangle([(m + 14) * F, (y + 17) * F, (m + 18) * F, (y + hm - 17) * F], 2 * F, fill=CYAN)
        for i, t in enumerate(lignes):
            c.texte(m + 32 + icone, y + 30 + i * 30, t, 21)
        y += hm + trou

    if ln:
        jaune = (255, 207, 107)
        c.carte(m, y, L - m, y + hn, melange(CARTE, jaune, .10), melange(BORD, jaune, .55))
        c.texte(m + 24, y + 28, 'Bord difficile à voir ?', 20, jaune, True)
        for i, t in enumerate(ln):
            c.texte(m + 24, y + 58 + i * 27, t, 19)
        y += hn + trou

    if direct:
        c.carte(m, y, L - m, y + hd, HAUT, melange(HAUT, BORD, .8))
        for i, (nom, t) in enumerate(zip(('Je mesure', 'Je vois', 'Doute'), direct)):
            doute = i == 2 and bool(t)
            yl = y + 21 + i * 28
            c.texte(m + 20, yl, nom, 16, AMBRE if doute else GRIS, doute)
            taille, t = tenir(t or ('aucun' if i == 2 else '—'), L - 2 * m - 150)
            c.texte(m + 128, yl, t, taille, AMBRE if doute else GRIS if i == 2 else TEXTE if i == 0 else BLANC)
        y += hd + trou

    y += 4
    x = L - m
    y += 61 * seul
    for ev in ('stop', 'mesure', 'net', 'lumiere', 'rotation', '123', 'abc', 'non', 'ok', 'passer'):     # de droite a gauche, l'action principale a gauche
        if ev not in boutons:
            continue
        t, principal = boutons[ev], ev == 'ok'
        l = tailles[ev]
        x0, x1 = (m, L - m - passer if seul else m + l) if principal else (L - m - l, L - m) if ev == 'passer' else (x - l, x)
        if principal and seul:
            y -= 61
        inactif = gris and ev != 'stop'
        s = not inactif and zone(x0, y, x1, y + 52, ev)
        if inactif:
            c.carte(x0, y, x1, y + 52, melange(HAUT, CARTE, .5), melange(HAUT, BORD, .6), 26)
            x -= 0 if principal else l + trou
        elif principal:
            c.carte(x0, y, x1, y + 52, melange(CYAN, BLANC, .35) if s else CYAN, None, 26, 0)
        elif ev == choisi:
            c.carte(x0, y, x1, y + 52, melange(CYAN, BLANC, .35) if s else CYAN, None, 26, 0)
            x -= l + trou
        else:
            c.carte(x0, y, x1, y + 52, SURVOL if s else CARTE, melange(BORD, ROUGE, .45) if ev == 'stop' else BORD, 26)
            x -= l + trou
        c.texte((x0 + x1) / 2, y + 26, t, 20, melange(CARTE, GRIS, .55) if inactif else HAUT if principal or ev == choisi else (255, 170, 170) if ev == 'stop' else BLANC, True, 'mm')
    return c.im.resize((L, round(h)), Image.LANCZOS), zones


def barre_sombre(fenetre):
    """Barre de titre Windows assortie au fond."""
    try:
        fenetre.update_idletasks()
        h = ctypes.windll.user32.GetParent(fenetre.winfo_id())
        for attribut, v in ((20, 1), (35, HAUT[0] | HAUT[1] << 8 | HAUT[2] << 16)):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(h, attribut, ctypes.byref(ctypes.c_int(v)), 4)
    except (OSError, AttributeError):
        pass


def ajuster(im, zones, aide=False):
    """Réduire ensemble le dessin et les surfaces cliquables."""
    w, h = bureau().ajuster(*im.size, aide)
    if (w, h) == im.size:
        return im, zones
    sx, sy = w / im.width, h / im.height
    return im.resize((w, h), Image.LANCZOS), [
        (round(a*sx), round(b*sy), round(c*sx), round(d*sy), ev) for a,b,c,d,ev in zones]


@lru_cache(maxsize=64)
def moulinet(n, t):
    """Image n sur 12 du moulinet, t pixels, bords lisses."""
    im = Image.new('RGBA', (t * 4, t * 4))
    d, b = ImageDraw.Draw(im), t // 3
    d.arc([b, b, 4 * t - b, 4 * t - b], 0, 360, fill=(*BORD, 255), width=t // 2)
    d.arc([b, b, 4 * t - b, 4 * t - b], n * 30, n * 30 + 100, fill=(*CYAN, 255), width=t // 2)
    return im.resize((t, t), Image.LANCZOS)


class Fenetre:
    """Affiche l'etat et renvoie les clics. clic(ev) recoit 'ok', 'non', 'mesure', 'lumiere', 'abc', '123', 'rotation', 'stop', 'info', 'langue' ou 'telescope'."""

    def __init__(self, root, etapes, clic, demo=False, sous_titre=lambda: '', cadre=None):
        self.zone = None                    # (largeur, hauteur) imposees par la fenetre plein ecran
        self.root, self.clic, self.demo, self.sous_titre = root, clic, demo, sous_titre
        self.etapes, self.vis, self.message, self.boutons = list(etapes), [], '', {'stop': 'Stop'}
        self.direct = None                  # (je mesure, je vois, doute)
        self.survol, self.zones, self.etat = None, [], None
        self.c = tk.Canvas(root, width=L, height=10, highlightthickness=0, bd=0, bg='#%02x%02x%02x' % HAUT)
        if cadre is None:
            self.c.pack()
        self.image = self.c.create_image(0, 0, anchor='nw')
        self.roue, self.tour = self.c.create_image(0, 0, anchor='center', state='hidden'), 0
        self.c.bind('<Motion>', lambda e: self.survoler(e.x, e.y))
        self.c.bind('<Leave>', lambda e: self.survoler(-1, -1))
        self.c.bind('<Button-1>', self.cliquer)
        barre_sombre(root)
        self.dessiner()

    def cadrer(self, largeur, hauteur):
        """Colonne de droite de la fenetre plein ecran."""
        if self.zone != (largeur, hauteur) and hauteur > 1:
            self.zone, self.etat = (largeur, hauteur), None
            self.c.place(relx=1, y=0, anchor='ne', width=largeur, height=hauteur)

    def sous(self, x, y):
        return next((z[4] for z in self.zones if z[4][0] != '_' and z[0] <= x <= z[2] and z[1] <= y <= z[3]), None)

    def survoler(self, x, y):
        ev = self.sous(x, y)
        if ev != self.survol:
            self.survol = ev
            self.c.configure(cursor='hand2' if ev else '')
            self.dessiner()

    def cliquer(self, e):
        ev = self.sous(e.x, e.y)
        if ev:
            self.clic(ev)

    def dessiner(self):
        self.redessiner()
        z = next((z for z in self.zones if z[4] == '_moulinet'), None)
        if z is None:
            self.c.itemconfigure(self.roue, state='hidden')
            return
        self.tour = (self.tour + 1) % 12
        self.photo_roue = ImageTk.PhotoImage(moulinet(self.tour, round(z[2] - z[0])), master=self.root)
        self.c.itemconfigure(self.roue, image=self.photo_roue, state='normal')
        self.c.coords(self.roue, (z[0] + z[2]) / 2, (z[1] + z[3]) / 2)

    def redessiner(self):
        etat = (tuple(map(tuple, self.etapes)), tuple(map(tuple, self.vis)), self.message,
                tuple(self.boutons.items()), self.survol, self.demo, langue.active(), self.direct, self.sous_titre())
        if etat == self.etat:               # rien de neuf : pas de scintillement
            return
        self.etat = etat
        w, h = self.zone or (L, 0)
        im, self.zones = rendre(self.etapes, self.vis, self.message, self.boutons, self.survol, self.demo, etat[-1], h * L / w, self.direct)
        if self.zone:
            k = min(w / im.width, h / im.height)            # contenu trop haut : tout est reduit ensemble
            l, x = round(im.width * k), (w - round(im.width * k)) // 2
            fond = Image.new('RGB', (w, h), HAUT)
            fond.paste(im.resize((l, min(h, round(im.height * k))), Image.LANCZOS), (x, 0))
            self.zones = [(a * k + x, b * k, c * k + x, d * k, ev) for a, b, c, d, ev in self.zones]
            im = fond
        else:
            im, self.zones = ajuster(im, self.zones, False)
        self.photo = ImageTk.PhotoImage(im, master=self.root)
        self.c.configure(width=im.width, height=im.height)
        self.c.itemconfigure(self.image, image=self.photo)


ETAPES_INFO = [     # pour un proprietaire d'OCAL qui connait la collimation : seulement ce qui est propre au programme (utilisateur, 18/12)
    ('Montage', 'OCAL toujours dans le même sens, branche d’araignée du porte-oculaire en haut de l’image.'),
    ('Ouverture', 'Centrage, mises au point et curseurs automatiques. Ne bouge pas le télescope avant « Prêt ».'),
    ('Secondaire · A B C', 'Rouge : suis la consigne. Vert : n’y touche plus. A est la vis côté porte-oculaire (manuel p. 16). '
                           'Test A B C une fois par télescope, en deux gestes : desserre d’abord, resserre ensuite.'),
    ('Primaire · 1 2 3', 'Reflet dans le cercle bleu, le réticule se place seul. Molette : zoom. Test 1 2 3 facultatif, '
                         'vis par vis si besoin.'),
]


def rendre_info(materiel, masquer, survol=None, rapport='', bilans='désactivés'):
    """Mode d'emploi. materiel : lignes (titre, valeur). Rend (image, zones cliquables)."""
    m, trou, marge = 22, 9, 64
    blocs = [(t, couper(x, 18, L - 2 * m - marge - 16)) for t, x in ETAPES_INFO]
    haut = lambda n: 46 + n * 24
    valeurs = [(t, couper(v, 18, L - 2 * m - 190)) for t, v in materiel]
    hm = 62 + sum(len(v) * 24 + 7 for _, v in valeurs)
    lr = large('Signaler un problème', 18, True) + 40
    souci = couper(rapport or ('Mesures et erreur. Images OCAL sur accord uniquement.' if envoi.actif() else
                               'Crée un fichier à envoyer. Rien ne part tout seul.'), 16, L - 2 * m - lr - 50)
    hs = max(60, 22 + len(souci) * 21)
    hb = 60
    h = 74 + sum(haut(len(x)) + trou for _, x in blocs) + hm + trou + hs + trou + hb + trou + 4 + 52 + m
    c, zones = Dessin(h), []

    def zone(x0, y0, x1, y1, ev):
        zones.append((x0, y0, x1, y1, ev))
        return survol == ev

    c.texte(m, 38, 'L’essentiel', 30, BLANC, True)
    x = L - m                                               # les deux tutoriels (utilisateur, 31/12)
    for t, ev in (('Tuto collimation', 'tutoriel:6'), ('Tuto préparation', 'tutoriel:0')):
        l = large(t, 17, True) + 34
        s = zone(x - l, 17, x, 57, ev)
        c.carte(x - l, 17, x, 57, melange(CARTE, CYAN, .3) if s else SURVOL, CYAN, 20)
        c.texte(x - l / 2, 37, t, 17, CYAN, True, 'mm')
        x -= l + 8
    y = 74
    for i, (titre, lignes) in enumerate(blocs):
        b = haut(len(lignes))
        c.carte(m, y, L - m, y + b, CARTE)
        c.rond(m + 32, y + 30, 16, None, CYAN, 2)
        c.texte(m + 32, y + 30, str(i + 1), 18, CYAN, True, 'mm')
        c.texte(m + marge, y + 23, titre, 20, BLANC, True)
        for j, t in enumerate(lignes):
            c.texte(m + marge, y + 50 + j * 24, t, 18, TEXTE)
        y += b + trou

    c.carte(m, y, L - m, y + hm, CARTE)
    c.texte(m + 20, y + 30, 'Ton matériel', 20, BLANC, True)
    l = large('Modifier', 18, True) + 40
    s = zone(L - m - 14 - l, y + 11, L - m - 14, y + 49, 'telescope')
    c.carte(L - m - 14 - l, y + 11, L - m - 14, y + 49, melange(CARTE, CYAN, .3) if s else SURVOL, CYAN, 19)
    c.texte(L - m - 14 - l / 2, y + 30, 'Modifier', 18, CYAN, True, 'mm')
    yy = y + 68
    for t, lignes in valeurs:
        c.texte(m + 20, yy, t, 18, TEXTE)
        for ligne in lignes:
            c.texte(m + 170, yy, ligne, 18, BLANC)
            yy += 24
        yy += 7
    y += hm + trou

    c.carte(m, y, L - m, y + hs, CARTE)
    s = zone(m + 14, y + hs / 2 - 19, m + 14 + lr, y + hs / 2 + 19, 'signaler')
    c.carte(m + 14, y + hs / 2 - 19, m + 14 + lr, y + hs / 2 + 19, melange(CARTE, CYAN, .3) if s else SURVOL, CYAN, 19)
    c.texte(m + 14 + lr / 2, y + hs / 2, 'Signaler un problème', 18, CYAN, True, 'mm')
    for i, t in enumerate(souci):
        c.texte(m + lr + 32, y + hs / 2 + (i - (len(souci) - 1) / 2) * 21, t, 16, BLANC if rapport else TEXTE)
    y += hs + trou

    c.carte(m, y, L - m, y + hb, CARTE)
    l = large('Bilans automatiques', 18, True) + 40
    s = zone(m + 14, y + 11, m + 14 + l, y + 49, 'bilans')
    c.carte(m + 14, y + 11, m + 14 + l, y + 49, melange(CARTE, CYAN, .3) if s else SURVOL, CYAN, 19)
    c.texte(m + 14 + l / 2, y + 30, 'Bilans automatiques', 18, CYAN, True, 'mm')
    c.texte(m + l + 32, y + 30, bilans, 16, TEXTE)
    y += hb + trou + 4

    s = zone(m, y, m + 300, y + 52, 'masquer')
    c.carte(m, y + 13, m + 26, y + 39, CYAN if masquer else CARTE, CYAN if s or masquer else GRIS, 7, 2)
    if masquer:
        c.coche(m + 13, y + 26, 13, HAUT)
    c.texte(m + 40, y + 26, 'Ne plus afficher au démarrage', 18, BLANC)
    l = large('Fermer', 20, True) + 52
    s = zone(L - m - l, y, L - m, y + 52, 'fermer')
    c.carte(L - m - l, y, L - m, y + 52, melange(CYAN, BLANC, .35) if s else CYAN, None, 26, 0)
    c.texte(L - m - l / 2, y + 26, 'Fermer', 20, HAUT, True, 'mm')
    return c.im.resize((L, round(h)), Image.LANCZOS), zones


class Info:
    """Page du mode d'emploi. materiel() et masquee() sont relus en continu ; clic(ev) : 'telescope' ou 'masquer'."""

    def __init__(self, root, materiel, masquee, clic, bilans=lambda: 'désactivés'):
        self.materiel, self.masquee, self.clic, self.bilans = materiel, masquee, clic, bilans
        self.survol, self.zones, self.etat, self.rapport = None, [], None, ''
        self.f = tk.Toplevel(root, bg='#%02x%02x%02x' % HAUT)
        self.f.resizable(False, False)
        self.f.attributes('-topmost', True)
        self.c = tk.Canvas(self.f, width=L, height=10, highlightthickness=0, bd=0, bg='#%02x%02x%02x' % HAUT)
        self.c.pack()
        self.image = self.c.create_image(0, 0, anchor='nw')
        self.c.bind('<Motion>', lambda e: self.survoler(self.sous(e.x, e.y)))
        self.c.bind('<Leave>', lambda e: self.survoler(None))
        self.c.bind('<Button-1>', lambda e: self.cliquer(self.sous(e.x, e.y)))
        self.f.bind('<Escape>', lambda e: self.f.destroy())
        barre_sombre(self.f)
        self.dessiner()
        x, y, w, _ = bureau().gauche
        self.f.geometry('+%d+%d' % (x + (w-self.photo.width())//2, y))
        self.suivre()

    def sous(self, x, y):
        return next((z[4] for z in self.zones if z[0] <= x <= z[2] and z[1] <= y <= z[3]), None)

    def survoler(self, ev):
        if ev != self.survol:
            self.survol = ev
            self.c.configure(cursor='hand2' if ev else '')
            self.dessiner()

    def cliquer(self, ev):
        if ev == 'fermer':
            self.f.destroy()
        elif ev:
            rendu = self.clic(ev)
            if ev == 'signaler':
                self.rapport = rendu or ''
            self.dessiner()

    def dessiner(self):
        etat = tuple(map(tuple, self.materiel())), self.masquee(), self.survol, self.rapport, self.bilans(), langue.active()
        if etat != self.etat:
            self.etat = etat
            self.f.title(tr('Mode d’emploi'))
            im, self.zones = rendre_info(*etat[:5])
            im, self.zones = ajuster(im, self.zones, True)
            self.photo = ImageTk.PhotoImage(im, master=self.f)
            self.c.configure(width=im.width, height=im.height)
            self.c.itemconfigure(self.image, image=self.photo)

    def suivre(self):
        if self.f.winfo_exists():
            self.dessiner()
            self.f.after(300, self.suivre)


TEXTE_ACCORD = (       # montre a utilisateur avant publication (29/12)
    'Ces rapports servent à améliorer le programme, tes réussites comme tes échecs. À la fin de chaque séance, un bilan part à son '
    'auteur, dans un formulaire Google. Si tu ne veux pas, décoche la case avant de continuer.',
    'Envoyé : version, système, modèle d’OCAL, F et D du télescope, durée de chaque étape, recherches des bords, réglages de '
    'lumière, écarts mesurés, alertes « même bord », résultat du test de rotation, raison si l’OCAL n’est pas vu, boutons utilisés '
    'et résultat.',
    'Si un bord est mal lu, si la mesure saute ou si tu dois montrer un bord : les images de l’OCAL concernées partent avec le bilan. On y voit l’intérieur du télescope, avec ses reflets.',
    'Jamais envoyé : nom, adresse, fichier de l’ordinateur. Le numéro du bilan est tiré au hasard à chaque séance.',
    'Sans Internet, le bilan est abandonné, rien n’est gardé pour plus tard. Tu peux changer d’avis à tout moment dans la page « i ».')


CASE_ACCORD = 'Envoyer ces rapports'


def rendre_accord(coche, survol=None):
    """Question des bilans automatiques, case a decocher. Rend (image, zones cliquables)."""
    m = 22
    lignes = []
    for t in TEXTE_ACCORD:
        lignes += [None] * bool(lignes) + couper(t, 19, L - 2 * m)
    h = 74 + sum(28 if t else 12 for t in lignes) + 40 + 16 + 52 + m
    c, zones = Dessin(h), []
    c.texte(m, 38, 'Aider à améliorer le programme ?', 28, BLANC, True)
    y = 86
    for t in lignes:
        if t:
            c.texte(m, y, t, 19, TEXTE)
        y += 28 if t else 12
    s = survol == 'coche'
    c.carte(m, y + 2, m + 28, y + 30, CYAN if coche else CARTE, CYAN if s or coche else TEXTE, 7, 2)
    if coche:
        c.coche(m + 14, y + 16, 9, HAUT)
    c.texte(m + 40, y + 16, CASE_ACCORD, 20, BLANC, True, 'lm')
    zones.append((m, y - 4, L - m, y + 36, 'coche'))
    y, t = h - m - 52, 'Continuer'
    l = large(t, 20, True) + 52
    zones.append((m, y, m + l, y + 52, 'ok'))
    c.carte(m, y, m + l, y + 52, melange(CYAN, BLANC, .35) if survol == 'ok' else CYAN, None, 26, 0)
    c.texte(m + l / 2, y + 26, t, 20, HAUT, True, 'mm')
    return c.im.resize((L, round(h)), Image.LANCZOS), zones


def rendre_maj(version, actuelle, survol=None, nouveautes=()):
    """Petite fenetre « nouvelle version », ou ses nouveautes au premier lancement (actuelle=None). Rend (image, zones cliquables)."""
    m = 22
    lignes = couper('Version publique %s (base actuelle %s). Elle utilise OcalQt sous Windows. Garde Autonome séparé.' % (version, actuelle), 19, L - 2 * m) if actuelle else []
    for i, (fr, en) in enumerate(nouveautes):
        if i or lignes:
            lignes.append(None)                         # petit espace entre deux nouveautes
        lignes += couper(en if langue.active() == 'en' else fr, 19, L - 2 * m)
    if actuelle:
        lignes += [None] * bool(nouveautes) + couper('Décompresse-la dans le même dossier : tes réglages sont gardés.', 19, L - 2 * m)
    h = 74 + sum(28 if t else 10 for t in lignes) + 16 + 52 + m
    c, zones = Dessin(h), []
    c.texte(m, 38, 'Mise à jour de la version publique' if actuelle else 'Nouveautés', 28, BLANC, True)
    y = 86
    for t in lignes:
        if t:
            c.texte(m, y, t, 19, TEXTE)
        y += 28 if t else 10
    y, x = h - m - 52, m
    for ev, t in (('telecharger', 'Voir la version publique'), ('fermer', 'Plus tard')) if actuelle else (('fermer', 'Compris'),):
        l, s, principal = large(t, 20, True) + 52, survol == ev, ev == 'telecharger' or not actuelle
        zones.append((x, y, x + l, y + 52, ev))
        c.carte(x, y, x + l, y + 52, (melange(CYAN, BLANC, .35) if s else CYAN) if principal else SURVOL if s else CARTE,
                None if principal else BORD, 26, 0 if principal else 1)
        c.texte(x + l / 2, y + 26, t, 20, HAUT if principal else BLANC, True, 'mm')
        x += l + 9
    return c.im.resize((L, round(h)), Image.LANCZOS), zones


class Maj(Info):
    """Meme fenetre que le mode d'emploi, posee devant Collimation. clic('telecharger') ouvre la page."""
    def __init__(self, root, version, actuelle, clic=None, nouveautes=()):
        self.versions, self.nouveautes = (version, actuelle), list(nouveautes)
        super().__init__(root, lambda: (), lambda: False, clic)
        root.update_idletasks()
        self.f.geometry('+%d+%d' % (root.winfo_x(), root.winfo_y() + 60))

    def cliquer(self, ev):
        if ev:
            if ev != 'fermer':
                self.clic(ev)
            self.f.destroy()

    def dessiner(self):
        etat = self.survol, langue.active()
        if etat != self.etat:
            self.etat = etat
            self.f.title(tr('Mise à jour de la version publique' if self.versions[1] else 'Nouveautés'))
            im, self.zones = ajuster(*rendre_maj(*self.versions, self.survol, self.nouveautes), True)
            self.photo = ImageTk.PhotoImage(im, master=self.f)
            self.c.configure(width=im.width, height=im.height)
            self.c.itemconfigure(self.image, image=self.photo)


class Accord(Info):
    """Question des bilans automatiques : case cochee d'office (utilisateur, 02/01/2027), rien ne part avant « Continuer ».
    Un « Non » a ce texte reste decoche dans la page « i ». Fermer sans repondre vaut « Non » la premiere fois, et ne change rien ensuite."""
    def __init__(self, root, accord, choisir):
        self.accord, self.choisir = accord, choisir
        self.coche = accord() is not False
        super().__init__(root, lambda: (), lambda: False, None)
        root.update_idletasks()
        self.f.geometry('+%d+%d' % (root.winfo_x(), root.winfo_y() + 60))
        self.f.protocol('WM_DELETE_WINDOW', self.fermer)
        self.f.bind('<Escape>', lambda e: self.fermer())
        self.f.lift()

    def fermer(self):
        if self.accord() is None:
            self.choisir(False)
        self.f.destroy()

    def cliquer(self, ev):
        if ev == 'coche':
            self.coche = not self.coche
            self.dessiner()
        elif ev:
            self.choisir(self.coche)
            self.f.destroy()

    def dessiner(self):
        etat = self.coche, self.survol, langue.active()
        if etat != self.etat:
            self.etat = etat
            self.f.title(tr('Bilans automatiques'))
            im, self.zones = ajuster(*rendre_accord(*etat[:2]), True)
            self.photo = ImageTk.PhotoImage(im, master=self.f)
            self.c.configure(width=im.width, height=im.height)
            self.c.itemconfigure(self.image, image=self.photo)
