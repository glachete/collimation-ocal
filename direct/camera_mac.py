"""La caméra OCAL sur Mac. Images par AVFoundation (OpenCV) ; réglages (netteté, pose, gain, luminosité) par des demandes USB
standard « UVC » envoyées avec IOKit, comme l'outil libre uvc-util. Ni mot de passe administrateur, ni pilote à installer.
Mêmes noms et mêmes unités que proprietes.py sous Windows : la pose est en puissances de 2 de la seconde."""
import ctypes as C
import math
import os
import time

os.environ.setdefault('OPENCV_AVFOUNDATION_SKIP_AUTH', '1')      # l'autorisation est demandée au départ, par le fil principal
import cv2

SET, CUR, MIN, MAX, RES, DEF = 0x01, 0x81, 0x82, 0x83, 0x84, 0x87
# nom : (unité, sélecteur, octets, signé, bit dans bmControls)
REGLAGES = {'Focus': ('objectif', 0x06, 2, False, 5), 'Exposure': ('objectif', 0x04, 4, False, 3),
            'Gain': ('image', 0x04, 2, False, 9), 'Brightness': ('image', 0x02, 2, True, 0),
            'WhiteBalance': ('image', 0x0A, 2, False, 6)}
AUTOS = {'Focus': ('objectif', 0x08, 1, False, 17), 'Exposure': ('objectif', 0x02, 1, False, 1), 'WhiteBalance': ('image', 0x0B, 1, False, 12)}
CV = {cv2.CAP_PROP_FOCUS: 'Focus', cv2.CAP_PROP_EXPOSURE: 'Exposure', cv2.CAP_PROP_GAIN: 'Gain', cv2.CAP_PROP_BRIGHTNESS: 'Brightness'}
NEUTRES = {'Gain': 0, 'Brightness': 32, 'WhiteBalance': 5000}         # absent de la caméra : valeur fixe, jamais bougée
CONTROLES = set(REGLAGES)
SECONDE = 10000                              # la pose UVC se compte en dix millièmes de seconde
EXCLUSIF, PAS_OUVERT = 0xE00002C5, 0xE00002CD


# -- Description de la caméra
def unites(d):
    """Descripteur USB -> {'interface', 'objectif': (numéro, bits), 'image': (numéro, bits)}, ou None si ce n'est pas une caméra."""
    res, i, controle = {}, 0, False
    while i + 2 < len(d) and d[i] >= 2:
        n, genre = d[i], d[i + 1]
        e = d[i:i + n]
        if genre == 0x04 and n >= 9:                         # interface : vidéo (14), contrôle (1)
            controle = e[5] == 14 and e[6] == 1
            if controle:
                res.setdefault('interface', e[2])
        elif genre == 0x24 and controle:
            if e[2] == 0x02 and n >= 15 and e[4] | e[5] << 8 == 0x0201:                 # l'objectif
                res.setdefault('objectif', (e[3], int.from_bytes(e[15:15 + e[14]], 'little')))
            elif e[2] == 0x05 and n >= 8:                                               # le traitement d'image
                res.setdefault('image', (e[3], int.from_bytes(e[8:8 + e[7]], 'little')))
        i += n
    return res if 'interface' in res else None


# -- USB
class Uuid(C.Structure):
    _fields_ = [('o', C.c_uint8 * 16)]

    @classmethod
    def de(cls, t):
        return cls((C.c_uint8 * 16)(*bytes.fromhex(t.replace('-', ''))))


class Demande(C.Structure):
    _fields_ = [('type', C.c_uint8), ('demande', C.c_uint8), ('valeur', C.c_uint16), ('index', C.c_uint16), ('longueur', C.c_uint16),
                ('donnees', C.c_void_p), ('faits', C.c_uint32)]


class Cherche(C.Structure):
    _fields_ = [(n, C.c_uint16) for n in ('classe', 'sous', 'protocole', 'variante')]


GREFFON = Uuid.de('C244E858-109C-11D4-91D4-0050E4C6426F')
APPAREIL, APPAREIL_I = Uuid.de('9DC7B780-9EC0-11D4-A54F-000A27052861'), Uuid.de('5C8187D0-9EF3-11D4-8B45-000A27052861')
INTERFACE, INTERFACE_I = Uuid.de('2D9786C6-9EF3-11D4-AD51-000A27052861'), Uuid.de('73C97AE8-9EF3-11D4-B1D0-000A27052861')
P, PP = C.c_void_p, C.POINTER(C.c_void_p)


def appel(objet, rang, *args):
    """Fonction n° rang d'un objet IOKit (ordre de IOUSBLib.h : réservé, QueryInterface, AddRef, Release, puis les autres)."""
    table = C.cast(objet, C.POINTER(PP))[0]
    f = C.CFUNCTYPE(C.c_int32, P, *[t for t, _ in args])(table[rang])
    return f(objet, *[v for _, v in args]) & 0xFFFFFFFF


def _iokit():
    k = C.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
    f = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    f.CFUUIDCreateFromUUIDBytes.argtypes, f.CFUUIDCreateFromUUIDBytes.restype = [P, Uuid], P
    k.IOServiceMatching.argtypes, k.IOServiceMatching.restype = [C.c_char_p], P
    k.IOServiceGetMatchingServices.argtypes = [C.c_uint32, P, C.POINTER(C.c_uint32)]
    k.IOIteratorNext.argtypes, k.IOIteratorNext.restype = [C.c_uint32], C.c_uint32
    k.IOObjectRelease.argtypes = [C.c_uint32]
    k.IORegistryEntryGetName.argtypes = [C.c_uint32, C.c_char_p]
    k.IOCreatePlugInInterfaceForService.argtypes = [C.c_uint32, P, P, PP, C.POINTER(C.c_int32)]
    return k, f


def _objet(k, f, service, genre, interface):
    """L'objet IOKit d'un service, ou None."""
    g, note = P(), C.c_int32()
    if k.IOCreatePlugInInterfaceForService(service, f.CFUUIDCreateFromUUIDBytes(None, genre), f.CFUUIDCreateFromUUIDBytes(None, GREFFON),
                                           C.byref(g), C.byref(note)) or not g.value:
        return None
    o = P()
    rate = appel(g, 1, (Uuid, interface), (PP, C.byref(o)))
    appel(g, 3)
    return None if rate or not o.value else o


class Usb:
    """La partie « contrôle » de la caméra, choisie parmi tous les appareils branchés."""

    def __init__(self, nom, identifiant, iokit=None):
        k, f = iokit or _iokit()
        self.codes, meilleur = {}, None
        for classe in (b'IOUSBHostDevice', b'IOUSBDevice'):
            it = C.c_uint32()
            if k.IOServiceGetMatchingServices(0, k.IOServiceMatching(classe), C.byref(it)):
                continue
            while True:
                s = k.IOIteratorNext(it.value)
                if not s:
                    break
                c = self._candidat(k, f, s, nom, identifiant)
                k.IOObjectRelease(s)
                if c and (meilleur is None or c[0] > meilleur[0]):
                    meilleur = c
            k.IOObjectRelease(it.value)
            if meilleur:
                break
        if meilleur is None:
            raise OSError('réglages USB de la caméra introuvables')
        _, self.appareil, self.unites = meilleur
        self.interface = self._interface(k, f)

    def _candidat(self, k, f, service, nom, identifiant):
        t = C.create_string_buffer(256)
        k.IORegistryEntryGetName(service, t)
        o = _objet(k, f, service, APPAREIL, APPAREIL_I)
        if o is None:
            return None
        v, p, lieu, d = C.c_uint16(), C.c_uint16(), C.c_uint32(), P()
        appel(o, 13, (P, C.addressof(v)))
        appel(o, 14, (P, C.addressof(p)))
        appel(o, 20, (P, C.addressof(lieu)))
        u = None
        if not appel(o, 21, (C.c_uint8, 0), (P, C.addressof(d))) and d.value:
            u = unites(C.string_at(d.value, int.from_bytes(C.string_at(d.value + 2, 2), 'little')))
        ident = identifiant.lower()
        note = 4 * ident.endswith('%04x%04x' % (v.value, p.value)) + 2 * (t.value.decode('utf8', 'replace').strip().lower() == nom.strip().lower()) \
            + (bool(lieu.value) and '%x' % lieu.value in ident)
        if u is None or note < 2:
            appel(o, 3)
            return None
        return note, o, u

    def _interface(self, k, f):
        it = C.c_uint32()
        self.codes['interface'] = '%08x' % appel(self.appareil, 28, (P, C.addressof(cherche := Cherche(14, 1, 0xFFFF, 0xFFFF))), (P, C.addressof(it)))
        s = it.value and k.IOIteratorNext(it.value)
        o = s and _objet(k, f, s, INTERFACE, INTERFACE_I)
        for x in (s, it.value):
            if x:
                k.IOObjectRelease(x)
        return o or None

    def demander(self, sens, demande, unite, selecteur, donnees):
        """Une demande UVC. donnees : tampon ctypes. Lève OSError avec le code du Mac."""
        q = Demande(sens, demande, selecteur << 8, self.unites[unite][0] << 8 | self.unites['interface'], C.sizeof(donnees), C.addressof(donnees), 0)
        code = None
        if self.interface:
            code = appel(self.interface, 24, (C.c_uint8, 0), (P, C.addressof(q)))
            if code == PAS_OUVERT:                          # ouverte juste le temps de la demande, pour ne pas gêner les images
                ouvert = appel(self.interface, 8)
                if ouvert in (0, EXCLUSIF):
                    code = appel(self.interface, 24, (C.c_uint8, 0), (P, C.addressof(q)))
                if ouvert == 0:
                    appel(self.interface, 9)
        if code != 0:
            autre = appel(self.appareil, 26, (P, C.addressof(q)))
            self.codes['%s %02x %02x' % (unite, selecteur, demande)] = '%s %08x' % (code if code is None else '%08x' % code, autre)
            code = autre
        if code:
            raise OSError('demande USB refusée (%08x)' % code)

    def lire(self, r, quoi=CUR):
        unite, sel, n, signe, _ = r
        t = (C.c_uint8 * n)()
        self.demander(0xA1, quoi, unite, sel, t)
        return int.from_bytes(bytes(t), 'little', signed=signe)

    def ecrire(self, r, v):
        unite, sel, n, signe, _ = r
        self.demander(0x21, SET, unite, sel, (C.c_uint8 * n)(*int(v).to_bytes(n, 'little', signed=signe)))

    def existe(self, r):
        return r[0] in self.unites and bool(self.unites[r[0]][1] >> r[4] & 1)


# -- Appareils vus par le Mac
def _appareils():
    """Caméras dans l'ordre d'OpenCV : vidéo puis mixtes, triées par identifiant."""
    from AVFoundation import AVCaptureDevice
    return sorted([d for genre in ('vide', 'muxx') for d in AVCaptureDevice.devicesWithMediaType_(genre) or ()], key=lambda d: str(d.uniqueID()))


def noms():
    return [str(d.localizedName()) for d in _appareils()]


def autorisation(attente=0.):
    """Vrai si le Mac laisse le Terminal utiliser la caméra. À appeler au départ, depuis la fenêtre principale : le Mac pose alors la question."""
    from AVFoundation import AVCaptureDevice
    etat = AVCaptureDevice.authorizationStatusForMediaType_('vide')
    if etat == 0 and attente:
        from Foundation import NSDate, NSRunLoop
        AVCaptureDevice.requestAccessForMediaType_completionHandler_('vide', lambda ok: None)
        fin = time.monotonic() + attente
        while etat == 0 and time.monotonic() < fin:
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.2))
            etat = AVCaptureDevice.authorizationStatusForMediaType_('vide')
    return etat == 3


def _pose(u):
    return math.log2(max(u, 1) / SECONDE)


class Proprietes:
    """Même usage que proprietes.Proprietes. Sans réglages USB, tout() est vide et le journal dit pourquoi."""

    def __init__(self, nom, usb=None):
        if not autorisation():
            raise RuntimeError('Le Mac n’autorise pas la caméra. Réglages Système, Confidentialité et sécurité, Caméra : autorise Terminal, puis recommence.')
        for i, d in enumerate(_appareils()):
            if str(d.localizedName()) == nom:
                self.index, self.camera = i, d
                break
        else:
            raise RuntimeError('OCAL introuvable. Vérifie le câble USB.')
        self.info, self.mode_pose = {}, None
        try:
            self.usb = usb or Usb(nom, str(d.uniqueID()))
            self.info = dict(unites=self.usb.unites, codes=self.usb.codes)
        except Exception as exc:
            print('USB', exc)
            self.usb, self.info = None, dict(erreur='%s: %s' % (type(exc).__name__, exc))
        self.avant = self.tout()

    def _la(self, n):
        return self.usb is not None and self.usb.existe(REGLAGES[n])

    def plage(self, n):
        if n not in self.avant:
            if n not in NEUTRES:
                raise RuntimeError('Cet OCAL ne permet pas de régler %s par le logiciel : mesure automatique impossible.'
                                   % {'Focus': 'la mise au point', 'Exposure': "l'exposition"}.get(n, n))
            v = NEUTRES[n]
            return dict(min=v, max=v, pas=1, defaut=v, auto_possible=False, manuel_possible=False)
        return {k: self.avant[n][k] for k in ('min', 'max', 'pas', 'defaut', 'auto_possible', 'manuel_possible')}

    def fermer(self):
        """Remet les réglages trouvés à l'ouverture."""
        for n, p in self.avant.items():
            try:
                if self.lire(n) != (p['valeur'], p['mode']):
                    self.ecrire(n, p['valeur'], auto=p['mode'] == 'auto')
            except (OSError, ValueError) as exc:
                print('Restauration impossible', n, exc)

    def tout(self):
        res = {}
        for n, r in REGLAGES.items():
            if self.usb is None or not self.usb.existe(r):
                continue
            try:
                bas, haut, usine = (self.usb.lire(r, q) for q in (MIN, MAX, DEF))
                if n == 'Exposure':
                    bas, haut, usine = math.ceil(_pose(bas) - .01), min(-1, math.floor(_pose(haut) + .01)), round(_pose(usine))
                v, mode = self.lire(n)
            except OSError as exc:
                print('Réglage illisible', n, exc)
                continue
            if haut > bas:
                res[n] = dict(min=bas, max=haut, pas=1, defaut=usine, valeur=v, mode=mode, manuel_possible=True, auto_possible=self._auto(n))
        return res

    def _auto(self, n):
        return n in AUTOS and self.usb.existe(AUTOS[n])

    def lire(self, n):
        if not self._la(n):
            return NEUTRES.get(n), 'manuel'
        v = self.usb.lire(REGLAGES[n])
        a = self.usb.lire(AUTOS[n]) if self._auto(n) else 0
        if n == 'Exposure':
            if self.mode_pose is None and a:
                self.mode_pose = a                          # 1 et 4 : pose manuelle ; 2 et 8 : automatique
            return round(_pose(v)), 'auto' if a in (2, 8) else 'manuel'
        return v, 'auto' if a else 'manuel'

    def ecrire(self, n, valeur=None, auto=False):
        if not self._la(n):
            return self.lire(n)
        if valeur is not None and n in getattr(self, 'avant', {}):
            valeur = min(self.avant[n]['max'], max(self.avant[n]['min'], round(valeur)))
        if valeur is None:
            valeur = self.lire(n)[0]
        if self._auto(n):
            if n == 'Exposure':
                self.lire(n)
                self.usb.ecrire(AUTOS[n], self.mode_pose if auto and self.mode_pose in (2, 8) else 1)
            else:
                self.usb.ecrire(AUTOS[n], 1 if auto else 0)
        if not auto:
            self.usb.ecrire(REGLAGES[n], max(1, round(SECONDE * 2. ** valeur)) if n == 'Exposure' else valeur)
        return self.lire(n)


class Capture:
    """Remplace cv2.VideoCapture : mêmes méthodes, les réglages passent par l'USB et la grande taille est demandée au Mac."""
    SAUT = 3                                                # images encore en route quand un réglage vient de bouger

    def __init__(self, pilote):
        self.pilote, self.taille, self.verrou, self.saut = pilote, {}, False, 0
        self.cap = cv2.VideoCapture(pilote.index, cv2.CAP_AVFOUNDATION)

    def isOpened(self):
        return self.cap.isOpened()

    def set(self, p, v):
        if p in CV:
            n = CV[p]
            try:
                self.pilote.ecrire(n, v)
            except OSError as exc:
                print('Réglage', n, exc)
                return False
            return True
        if p in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT):
            self.taille[p] = int(v)
            if len(self.taille) == 2:
                self._format(self.taille[cv2.CAP_PROP_FRAME_WIDTH], self.taille[cv2.CAP_PROP_FRAME_HEIGHT])
                self.taille = {}
            return True
        return True                                         # le format MJPG est l'affaire du Mac

    def _format(self, large, haut):
        try:
            from CoreMedia import CMVideoFormatDescriptionGetDimensions as mesure
            cam, choix = self.pilote.camera, []
            for f in cam.formats():
                m = mesure(f.formatDescription())
                choix.append((int(m.width), int(m.height), max([float(r.maxFrameRate()) for r in f.videoSupportedFrameRateRanges()] or [0.]), f))
            self.pilote.info['tailles'] = sorted({c[:2] for c in choix})
            # la taille voulue, sinon la plus grande
            l, h, _, f = max(choix, key=lambda c: (c[:2] == (large, haut), c[0] * c[1], c[2]))
            r = cam.lockForConfiguration_(None)
            self.verrou = bool(r[0] if isinstance(r, tuple) else r)
            if self.verrou:                                 # gardé jusqu'à la fin, sinon le Mac peut revenir à une petite taille
                cam.setActiveFormat_(f)
                large, haut = l, h
        except Exception as exc:
            print('Taille d’image', exc)
            self.pilote.info['format'] = '%s: %s' % (type(exc).__name__, exc)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, large)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, haut)

    def get(self, p):
        if p not in CV:
            return self.cap.get(p)
        return self.pilote.lire(CV[p])[0]

    def read(self):
        while True:
            ok, im = self.cap.read()
            if not ok or self.saut <= 0:
                return ok, im
            self.saut -= 1

    def release(self):
        self.cap.release()
        if self.verrou:
            self.pilote.camera.unlockForConfiguration()
            self.verrou = False
