"""Camera de l'OCAL sous Linux (V4L2). Meme interface que proprietes.py : noms(), Proprietes, plage/lire/ecrire/tout.

Les unites sont celles de Windows, pour que tout le reste du programme ne change pas :
la pose est une puissance de 2 en secondes (-7 = 1/128 s), V4L2 compte en 100 microsecondes.
  python camera_linux.py            liste (lecture seule)
"""
import fcntl
import math
import os
import struct
import threading
import time
from pathlib import Path

BASE, CAM = 0x00980900, 0x009a0900
CONTROLES = {'Brightness': BASE, 'Contrast': BASE + 1, 'Saturation': BASE + 2, 'Hue': BASE + 3, 'Gamma': BASE + 16, 'Gain': BASE + 19,
             'WhiteBalance': BASE + 26, 'Sharpness': BASE + 27, 'BacklightCompensation': BASE + 28,
             'Exposure': CAM + 2, 'Focus': CAM + 10, 'Zoom': CAM + 13}
AUTOS = {'WhiteBalance': (BASE + 12, 1, 0), 'Exposure': (CAM + 1, 3, 1), 'Focus': (CAM + 12, 1, 0)}      # (controle, automatique, manuel)
NEUTRES = {'Gain': 0, 'Brightness': 32}         # absent de la camera : valeur fixe, jamais bougee
_QUERYCAP, _G, _S, _QUERY = 0x80685600, 0xC008561B, 0xC008561C, 0xC0445624
DOSSIER = Path('/sys/class/video4linux')


def _pose(brut):
    return math.log2(max(1, brut) * 1e-4)


def _brut(pose):
    return round(2. ** pose * 1e4)


def peripheriques():
    """[(chemin, nom, None)] des appareils qui donnent des images. Un OCAL a aussi un noeud sans image, ecarte."""
    res = []
    for d in sorted(DOSSIER.glob('video*'), key=lambda p: int(p.name[5:])) if DOSSIER.exists() else ():
        chemin = '/dev/' + d.name
        try:
            fd = os.open(chemin, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:                 # garde : l'ouverture dira la vraie raison
            res.append((chemin, (d / 'name').read_text(encoding='utf8', errors='replace').split(':')[0].strip(), None))
            continue
        except OSError:
            continue
        try:
            b = bytearray(104)
            fcntl.ioctl(fd, _QUERYCAP, b)
            toutes, siennes = struct.unpack_from('II', b, 84)
            if (siennes if toutes & 0x80000000 else toutes) & 1:
                nom = (d / 'name').read_text(encoding='utf8', errors='replace').strip()
                res.append((chemin, nom.split(':')[0].strip(), None))       # « ocal4.1: ocal4.1 »
        except OSError:
            pass
        finally:
            os.close(fd)
    return res


def noms():
    return [n for _, n, _ in peripheriques()]


class Proprietes:
    def __init__(self, nom='ocal4.1'):
        for chemin, n, _ in peripheriques():
            if n == nom:
                self.index = chemin
                break
        else:
            raise RuntimeError("La caméra de l'OCAL ne répond pas en direct : vérifie le câble USB.")
        self.fd = os.open(self.index, os.O_RDWR | os.O_NONBLOCK)
        self.infos = {}

    def fermer(self):
        fd, self.fd = self.fd, None
        if fd is not None:
            os.close(fd)

    __del__ = fermer

    def _info(self, ident):
        """(mini, maxi, pas, defaut), None si la camera n'a pas ce controle."""
        if ident not in self.infos:
            b = bytearray(struct.pack('I', ident) + bytes(64))
            try:
                fcntl.ioctl(self.fd, _QUERY, b)
                genre, = struct.unpack_from('I', b, 4)
                mini, maxi, pas, defaut, drapeaux = struct.unpack_from('iiiiI', b, 40)
                self.infos[ident] = None if drapeaux & 1 or genre not in (1, 2, 3, 9) else (mini, maxi, max(1, pas), defaut)
            except OSError:
                self.infos[ident] = None
        return self.infos[ident]

    def _get(self, ident):
        b = bytearray(struct.pack('Ii', ident, 0))
        fcntl.ioctl(self.fd, _G, b)
        return struct.unpack('Ii', b)[1]

    def _set(self, ident, v):
        fcntl.ioctl(self.fd, _S, bytearray(struct.pack('Ii', ident, int(v))))

    def plage(self, nom):
        i = self._info(CONTROLES[nom])
        if i is None:
            if nom not in NEUTRES:
                raise RuntimeError('Cet OCAL ne permet pas de régler %s par le logiciel : mesure automatique impossible.'
                                   % {'Focus': 'la mise au point', 'Exposure': "l'exposition"}.get(nom, nom))
            v = NEUTRES[nom]
            return {'min': v, 'max': v, 'pas': 1, 'defaut': v, 'auto_possible': False, 'manuel_possible': False}
        mini, maxi, pas, defaut = i
        if nom == 'Exposure':
            mini, maxi, pas, defaut = math.ceil(_pose(mini)), math.floor(_pose(maxi) + 1e-6), 1, round(_pose(defaut))
            maxi = max(mini, min(maxi, -1))             # comme sous Windows : une demi-seconde au plus
        return {'min': mini, 'max': maxi, 'pas': pas, 'defaut': defaut,
                'auto_possible': nom in AUTOS and self._info(AUTOS[nom][0]) is not None, 'manuel_possible': True}

    def lire(self, nom):
        if self._info(CONTROLES[nom]) is None:
            return NEUTRES.get(nom), 'manuel'
        v, mode = self._get(CONTROLES[nom]), 'manuel'
        if nom in AUTOS and self._info(AUTOS[nom][0]) is not None:
            a = self._get(AUTOS[nom][0])
            mode = 'manuel' if a == AUTOS[nom][2] else 'auto'
        return (round(_pose(v)) if nom == 'Exposure' else v), mode

    def ecrire(self, nom, valeur=None, auto=False):
        i = self._info(CONTROLES[nom])
        if i is None:
            return self.lire(nom)
        if nom in AUTOS and self._info(AUTOS[nom][0]) is not None:
            ident, oui, non = AUTOS[nom]
            for v in ((oui, 0) if auto and nom == 'Exposure' else (oui if auto else non,)):     # 3 = priorite a l'ouverture, sinon 0
                try:
                    self._set(ident, v)
                    break
                except OSError:
                    if v == 0 or not auto:
                        raise
        if not auto and valeur is not None:
            v = _brut(valeur) if nom == 'Exposure' else int(valeur)
            v = min(i[1], max(i[0], i[0] + round((v - i[0]) / i[2]) * i[2]))
            self._set(CONTROLES[nom], v)
        return self.lire(nom)

    def tout(self):
        res = {}
        for nom in CONTROLES:
            if self._info(CONTROLES[nom]) is None:
                continue
            d = self.plage(nom)
            try:
                d['valeur'], d['mode'] = self.lire(nom)
            except OSError:
                d['valeur'], d['mode'] = None, 'illisible'
            res[nom] = d
        return res


class Capture:
    """Remplace cv2.VideoCapture. Un fil vide sans cesse la file du pilote, qui garde sinon quatre images deja vieilles :
    read() rend toujours une image commencee apres l'appel. Les curseurs passent par Proprietes, en unites de Windows."""
    SAUT = 2                    # images encore en route quand un curseur vient de bouger

    def __init__(self, pilote):
        import cv2
        self.pilote, self.cap = pilote, cv2.VideoCapture(pilote.index, cv2.CAP_V4L2)
        self.curseurs = {cv2.CAP_PROP_GAIN: 'Gain', cv2.CAP_PROP_EXPOSURE: 'Exposure', cv2.CAP_PROP_BRIGHTNESS: 'Brightness',
                         cv2.CAP_PROP_FOCUS: 'Focus'}
        self.cond, self.fil, self.voulu, self.image, self.fini, self.saut = threading.Condition(), None, False, None, False, 0

    def isOpened(self):
        return self.cap.isOpened()

    def get(self, p):
        return self.pilote.lire(self.curseurs[p])[0] if p in self.curseurs else self.cap.get(p)

    def set(self, p, v):
        if p not in self.curseurs:
            return self.cap.set(p, v)
        try:
            self.pilote.ecrire(self.curseurs[p], v)
        except OSError:
            return False
        self.saut = self.SAUT
        return True

    def _vider(self):
        rates = 0
        while not self.fini:
            if not self.cap.grab():
                rates += 1
                if rates > 5:
                    break
                time.sleep(.05)
                continue
            rates = 0
            with self.cond:
                if not self.voulu:
                    continue
                if self.saut > 0:
                    self.saut -= 1
                    continue
                ok, im = self.cap.retrieve()
                self.image, self.voulu = (im if ok else None), False
                self.cond.notify_all()
        with self.cond:
            self.fini = True
            self.cond.notify_all()

    def read(self, delai=6.):
        if self.fini:
            return False, None
        if self.fil is None:
            self.fil = threading.Thread(target=self._vider, daemon=True)
            self.fil.start()
        with self.cond:
            self.voulu, self.image = True, None
            self.cond.wait_for(lambda: not self.voulu or self.fini, delai)
            im, self.image = self.image, None
            return im is not None, im

    def release(self):
        self.fini = True
        if self.fil is not None:
            self.fil.join(3)
        self.cap.release()


if __name__ == '__main__':
    for c, n, _ in peripheriques():
        print(c, n)
        for k, d in Proprietes(n).tout().items():
            print('  %-22s %6s a %-6s defaut %-6s valeur %-6s %s' % (k, d['min'], d['max'], d['defaut'], d['valeur'], d['mode']))
