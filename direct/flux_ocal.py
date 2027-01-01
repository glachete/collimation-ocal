"""Flux direct du capteur OCAL pour le guidage : images natives, curseurs regles selon la lumiere.

OcalQt et ce module ne peuvent pas avoir la camera en meme temps : ouvrir() la prend (bouton Close d'OcalQt),
fermer() la lui rend (Open). Les cercles n'existent plus a l'image : le centre est celui du porte-oculaire mesure.

Curseurs, dans l'ordre demande par utilisateur : gain au minimum, exposition, luminosite 32 ; le gain ne monte que
si l'exposition est deja au maximum, et la luminosite seulement si le gain l'est aussi. Aucune valeur d'un jour
d'essai n'est acquise : tout est cherche a chaque seance. Le fond clair (plafond ou ciel) sert de reference de lumiere : la pose
« base » est la plus longue qui ne le brule pas. Le primaire se mesure a la base. Pour le secondaire et le
porte-oculaire, dans la partie sombre, base + 3 n'est qu'une premiere idee : poses_du_bord() (mesure_ocal)
mesure la lumiere sur le bord lui-meme et parcourt au besoin toute l'echelle().
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np

import ocal_modele as MO
import systeme as SY
from en_direct import DIRECT
from scene import SCENE

LARGEUR, HAUTEUR = 4000, 3000
DEMI = 730                  # demi-cote de la zone lue autour du centre (le porte-oculaire fait 675 px de rayon)
CENTER_CODE = None          # lu dans OcalQt, jamais ecrit ni mis a l'echelle : px propres a la camera (utilisateur, 22/12)
CP = 'Camera Parameters/'
CURSEURS = {CP + 'Gain': cv2.CAP_PROP_GAIN, CP + 'Exposure': cv2.CAP_PROP_EXPOSURE,
            CP + 'Brightness': cv2.CAP_PROP_BRIGHTNESS, CP + 'Focus': cv2.CAP_PROP_FOCUS}
NOMS = {CP + 'Gain': 'Gain', CP + 'Exposure': 'Exposure', CP + 'Brightness': 'Brightness', CP + 'Focus': 'Focus'}
BRULE = 235                 # niveau au-dessus duquel le fond clair est considere comme brule
GARDE = 120, 250            # fond clair admis sans toucher a la pose deja validee
SOMBRE = 110                # en dessous, une pose plus longue serait utile
NEUTRE = 32                 # luminosite de depart


def depart():
    """Point du capteur vise par le Center Code, dans les px de travail (4000 de large). Sans code : le milieu de l'image."""
    q = MO.facteur()
    return tuple(v / q for v in (CENTER_CODE or (t / 2 for t in MO.TAILLES[MO.famille])))


def luminosites(plage):
    return [v for v in (48, 64) if v <= plage['max']]


class BordAbsent(ValueError):
    """Occultation possible pendant le réglage des curseurs."""


class ContourIllisible(ValueError):
    """Image disponible, mais bord trop décalé ou instable pour la mesure."""


class Flux:
    famille, natif, hauteur = '4', (LARGEUR, HAUTEUR), HAUTEUR      # modele d'OCAL, fixe par ouvrir()

    def __init__(self, log=print):
        from diag_cible import SUIVI
        self.diag_cible = SUIVI
        self.log, self.cap, self.pilote, self.temoin = log, None, None, None
        self.lum = NEUTRE               # luminosite retenue pour la lumiere du moment
        self.centre = None              # centre du porte-oculaire sur le capteur (px)
        self.regler_tailles()

    demi, part = DEMI, 1.
    _verrouille = False

    @property
    def centre_verrouille(self):
        return self._verrouille

    @property
    def centre(self):
        return self._centre

    @centre.setter
    def centre(self, valeur):
        point = None if valeur is None else tuple(valeur)
        if self.centre_verrouille and point != self._centre:
            raise ValueError('Référence du centre modifiée')
        self._centre = point

    def verrouiller_centre(self):
        if self.centre is None or not np.isfinite(self.centre).all():
            raise ValueError('Centre du porte-oculaire non validé.')
        self._verrouille = True

    def regler_tailles(self):
        """Zone lue et couronne de lumiere a la taille vue sur ce telescope (tailles.py)."""
        import tailles
        c = self.centre if self.centre is not None else depart()
        bord = int(min(c[0], LARGEUR - c[0], c[1], self.hauteur - c[1])) - 22      # X/Y peut encore bouger de 20 px
        if not self.centre_verrouille:
            self.demi = max(DEMI, min(round(DEMI * tailles.facteur_seance(self, 'po')), bord))
        self.part = tailles.facteur('primaire')

    partage = False

    def ouvrir(self, vue=None):
        from proprietes import Proprietes
        self.partage = vue is not None
        self.avant = {}
        self.temoin = None
        if self.partage:
            nom, self.famille = vue.identite
            self.pilote = vue.pilote
        else:
            nom, self.famille = MO.actualiser()
            self.pilote = Proprietes(nom)
        self.avant = self.pilote.tout()
        self.natif = MO.TAILLES[self.famille]
        self.hauteur = round(self.natif[1] / MO.facteur(self.famille))
        self.ecrits = {}
        if self.famille == '4':
            self.plages = {k: self.pilote.plage(n) for k, n in NOMS.items()}
        else:                           # autre modele : memes unites que l'OCAL 4 pour tout le programme
            self.reels = {k: self.avant.get(n) for k, n in NOMS.items()}
            self.plages = {k: MO.plage_programme(n, self.reels[k]) for k, n in NOMS.items()}
        self.log('OCAL', nom, 'image', self.natif, 'curseurs', {k: self.avant.get(n) for k, n in NOMS.items()})
        self.vue, self.reprises, self.en_reprise, self.voulus = vue, 0, False, {}
        self.cap = cap = vue.cap if self.partage else self._capture(nom)
        if not cap.isOpened():
            self.fermer()
            raise RuntimeError("La caméra de l'OCAL ne répond pas en direct : vérifie le câble USB.")
        try:
            self._sans_automatismes()
            t = time.monotonic()
            for _ in range(3):
                im = self.brute()
            self.log('Capture %d x %d, %.2f s par image' % (im.shape[1], im.shape[0], (time.monotonic() - t) / 3))
        except Exception:
            self.fermer()
            raise
        self.log('Flux direct ouvert', {k.split('/')[1]: (p['min'], p['max']) for k, p in self.plages.items()})
        return self

    def _capture(self, nom):
        if SY.LINUX or SY.MAC:
            if SY.LINUX:
                from camera_linux import Capture
            else:
                from camera_mac import Capture
            cap = Capture(self.pilote)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.natif[0])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.natif[1])
            return cap
        return MO.ouvrir_video(lambda: cv2.VideoCapture(self.pilote.index, cv2.CAP_DSHOW), self.pilote, self.natif, nom, self.log)

    def _sans_automatismes(self):
        for nom in ('Exposure', 'Focus'):
            if self.plages[CP + nom]['auto_possible']:
                self.pilote.ecrire(nom)
        if self.famille == '4' or 'WhiteBalance' in self.avant:
            self.pilote.ecrire('WhiteBalance', 5000)        # automatique, elle derive 6 s apres chaque reglage

    vue, reprises, en_reprise, voulus, avant = None, 0, False, None, None

    def rouvrir(self):
        """Plus d'images alors que l'ordinateur voit encore l'OCAL : camera rouverte avec les memes curseurs (01/01). Le centre et les
        references ne changent pas. Deux fois par seance au plus. False : la seance s'arrete, puis repart au retour de l'OCAL (guidage)."""
        if self.en_reprise or self.reprises >= 2 or not self.avant or self.voulus is None:
            return False
        nom, famille = MO.detecter()
        if nom is None or famille != self.famille:
            return False
        self.reprises, self.en_reprise = self.reprises + 1, True
        self.log('Camera : images perdues, reouverture', self.reprises)
        try:
            if self.partage:
                self.vue.rebrancher()
                self.cap, self.pilote = self.vue.cap, self.vue.pilote
            else:
                self.cap.release()
                from proprietes import Proprietes
                self.pilote = Proprietes(nom)
                self.cap = self._capture(nom)
            if not self.cap.isOpened():
                return False
            self._sans_automatismes()
            for k, v in self.voulus.items():
                if not self.cap.set(CURSEURS[k], v):
                    return False
            self.temoin = None
            time.sleep(.35)
            for _ in range(4):
                self.brute()
        except Exception as exc:
            self.log('Camera non rouverte', type(exc).__name__)
            return False
        finally:
            self.en_reprise = False
        self.log('Camera rouverte, la mesure continue')
        return True

    def fermer(self):
        if self.cap is not None:
            if not self.partage:
                self.cap.release()
            self.cap = None
        for nom, d in (getattr(self, 'avant', None) or {}).items():
            if d['manuel_possible'] and d['valeur'] is not None and nom != 'Iris':
                try:
                    if self.pilote.lire(nom) != (d['valeur'], d['mode']):
                        self.pilote.ecrire(nom, d['valeur'], auto=d['mode'] == 'auto')
                except Exception as exc:
                    self.log('Restauration du pilote', nom, exc)

        self.avant = {}
        self.pilote = None

    # -- Curseurs
    def get(self, k):
        if self.famille != '4':
            if self.reels[k] is None:
                return self.plages[k]['min']
            brut = int(round(self.cap.get(CURSEURS[k])))
            if self.ecrits.get(k, (None,))[0] == brut:      # valeur demandee, sans l'arrondi de la conversion
                return self.ecrits[k][1]
            return MO.de_camera(NOMS[k], brut, self.reels[k])
        return int(round(self.cap.get(CURSEURS[k])))

    def put(self, k, v):
        p = self.plages[k]
        v = int(np.clip(round(v), p['min'], p['max']))
        brut = v
        if self.famille != '4' and self.reels[k] is not None:
            brut = MO.vers_camera(NOMS[k], v, self.reels[k])
        if self.voulus is not None and (self.famille == '4' or self.reels[k] is not None):
            self.voulus[k] = brut               # remis tels quels si la camera doit etre rouverte
        if self.get(k) == v:
            return
        if self.famille != '4':
            if self.reels[k] is None:
                return
            self.ecrits[k] = brut, v
        if not self.cap.set(CURSEURS[k], brut) and not self.rouvrir():
            raise RuntimeError('Réglage refusé par la caméra : %s' % k)
        if k == CP + 'Focus':
            DIRECT.focus(v)
            time.sleep(.35)             # course de l'objectif
        # Trames qui portent encore l'ancien reglage (mesure du 29/12, OCAL 4.1) : trois, et une quatrieme gardee par le
        # pilote quand le programme a calcule juste avant. Le focus a deja attendu la course de l'objectif.
        for _ in range(3 if k == CP + 'Focus' else 4):
            self.brute()

    # -- Images
    def brute(self, delai=3.0):
        """Prochaine trame vraiment nouvelle : le pilote ressert la derniere tant que la pose suivante dure.
        Le bruit du capteur suffit a distinguer deux poses."""
        demande = delai
        t, manquees, delai = time.monotonic(), 0, MO.patience(delai, 3)
        # Une image manquee ne finit plus la seance (31/12, OCAL 2) : on attend la suivante, sans jamais resservir l'ancienne.
        while (passe := time.monotonic() - t) < delai or 0 < manquees < 3 and passe < 3 * delai:
            ok, im = self.cap.read()
            if not ok or im is None or im.shape != (self.natif[1], self.natif[0], 3):
                manquees += 1
                time.sleep(.05)
                continue
            temoin = im[800:2200:20, 1300:2700:5].copy()
            if self.temoin is None or not np.array_equal(temoin, self.temoin):
                self.temoin = temoin
                if manquees:
                    self.log('Images manquees', manquees)
                if self.famille != '4':
                    im = cv2.resize(im, (LARGEUR, self.hauteur), interpolation=cv2.INTER_LINEAR)
                SCENE.poser(im, self.centre if self.centre is not None else depart(), self.demi)
                return im
            time.sleep(.004)
        if self.rouvrir():
            return self.brute(demande)
        if manquees:
            raise RuntimeError('Image du capteur absente ou incomplète')
        raise RuntimeError('Image du capteur figée')

    def origine(self):
        c = self.centre if self.centre is not None else depart()
        # fenetre gardee dans le capteur, meme avec un Center Code incoherent (20/12)
        return tuple(max(0, min(int(round(v)) - self.demi, t - 2 * self.demi)) for v, t in zip(c, (LARGEUR, self.hauteur)))

    def image(self):
        """Carre natif, non redimensionne, autour du centre."""
        x0, y0 = self.origine()
        n = 2 * self.demi
        if min(x0, y0) < 0 or x0 + n > LARGEUR or y0 + n > self.hauteur:
            raise ValueError('Centre hors du capteur')
        return self.brute()[y0:y0 + n, x0:x0 + n].copy()

    def centre_image(self):
        """Centre du porte-oculaire dans l'image rendue par image()."""
        c = self.centre if self.centre is not None else depart()
        x0, y0 = self.origine()
        return float(c[0] - x0), float(c[1] - y0)

    # -- Adaptation a la lumiere
    def niveau(self, im=None):
        """Niveau du fond clair vu dans le primaire (entre le reflet central et son bord)."""
        if im is None:
            im = self.image()
        x, y = self.centre_image()
        j, i = np.mgrid[0:im.shape[0]:6, 0:im.shape[1]:6]
        d = np.hypot(i - x, j - y)
        return float(np.percentile(im[::6, ::6][(d > 130*self.part) & (d < 310*self.part)].max(axis=1), 75))

    def base(self, validee=None):
        """Regle les curseurs et rend la pose de base : la plus longue qui ne brule pas le fond clair.
        Une pose deja validee est gardee tant que la lumiere n'a pas franchement change (valide = verrouille) :
        changer d'un cran pour rien deplace la hauteur du secondaire de 0,7 px (mesure du 15/12)."""
        E, GAIN = CP + 'Exposure', CP + 'Gain'
        LUM = CP + 'Brightness'
        self.lum = NEUTRE
        self.put(LUM, NEUTRE)
        self.put(GAIN, self.plages[GAIN]['min'])
        mini, maxi = self.plages[E]['min'], self.plages[E]['max']
        if validee is not None:
            self.put(E, validee)
            n = self.niveau()
            if GARDE[0] <= n <= GARDE[1]:
                self.log('Lumiere : pose validee gardee', validee, 'fond clair %.0f/255' % n)
                self.repere_lumiere = (validee, self.get(GAIN), self.lum), n      # relu si un bord n'est pas trouve (tailles.py)
                return validee
        essais = {}
        e = self.get(E)
        for _ in range(maxi - mini + 3):
            self.put(E, e)
            essais[e] = n = self.niveau()
            if n >= BRULE:
                if e == mini or e - 1 in essais:
                    e = max(mini, e - 1)
                    break
                e -= 1
            else:
                if e == maxi or essais.get(e + 1, 0) >= BRULE:
                    break
                e += 1
        self.put(E, e)
        n = essais.get(e) or self.niveau()
        if n < SOMBRE and e == maxi:                    # pose au maximum et encore sombre : le gain, en dernier
            g, pas = self.get(GAIN), max(1, (self.plages[GAIN]['max'] - self.plages[GAIN]['min']) // 12)
            while n < SOMBRE and g < self.plages[GAIN]['max']:
                g = min(g + pas, self.plages[GAIN]['max'])
                self.put(GAIN, g)
                n = self.niveau()
            for lum in luminosites(self.plages[LUM]):   # luminosite en tout dernier
                if n >= 25:
                    break
                self.lum = lum
                self.put(LUM, lum)
                n = self.niveau()
        self.log('Lumiere : pose de base', e, 'gain', self.get(GAIN), 'luminosite', self.lum, 'fond clair %.0f/255' % n,
                 {k: round(v) for k, v in sorted(essais.items())})
        if n >= BRULE:
            raise ValueError('Trop de lumière, même avec la pose la plus courte. Ne vise jamais près du Soleil.')
        self.repere_lumiere = (e, self.get(GAIN), self.lum), n
        if n < 25:
            raise BordAbsent('Presque pas de lumière, même avec tous les curseurs au maximum.')
        return e

    def echelle(self):
        """Tous les reglages (pose, gain, luminosite), du plus sombre au plus clair, dans l'ordre des curseurs :
        la pose, puis le gain quand elle est au maximum, puis la luminosite quand le gain l'est aussi."""
        pe, pg, pl = (self.plages[CP + k] for k in ('Exposure', 'Gain', 'Brightness'))
        pas = max(1, (pg['max'] - pg['min']) // 5)
        gains = sorted({*range(pg['min'] + pas, pg['max'], pas), pg['max']})
        return ([(e, pg['min'], NEUTRE) for e in range(pe['min'], pe['max'] + 1)]
                + [(pe['max'], g, NEUTRE) for g in gains]
                + [(pe['max'], pg['max'], v) for v in luminosites(pl)])

    def sombre(self, base):
        """Pose pour les bords de la partie sombre : base + 3 crans. Si la pose maximale ne suffit pas, le gain
        remplace les crans manquants (mesure du 15/12 : sans effet jusqu'a 4, 9 = un cran, 15 = presque deux)."""
        maxi = self.plages[CP + 'Exposure']['max']
        manque = base + 3 - maxi
        if manque > 0:
            g = max(9 if manque == 1 else 15, self.get(CP + 'Gain'))
            self.put(CP + 'Gain', g)
            self.log('Pose au maximum : gain', self.get(CP + 'Gain'))
        return min(base + 3, maxi)
