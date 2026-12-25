"""Adaptation DirectShow d'OcalVue. Le thread de capture garde la propriété du flux."""
import cv2
import proprietes
CONTROLES = set(proprietes.PROCAMP + proprietes.CAMCTRL)

class Proprietes(proprietes.Proprietes):
    def __init__(self,nom):
        super().__init__(nom)
        self.avant=self.tout()
    def fermer(self):
        for k in ('Exposure','Focus','Gain','Brightness','WhiteBalance'):
            p=self.avant.get(k)
            if p and p['valeur'] is not None and p['manuel_possible']:
                try:
                    if self.lire(k)!=(p['valeur'],p['mode']):
                        self.ecrire(k,p['valeur'],auto=p['mode']=='auto')
                except Exception as exc:
                    print('Restauration impossible',k,exc)

class Capture:
    SAUT=3
    def __init__(self,pilote):
        self.video=cv2.VideoCapture(pilote.index,cv2.CAP_DSHOW)
        self.saut=0
    def isOpened(self): return self.video.isOpened()
    def get(self,k): return self.video.get(k)
    def set(self,k,v): return self.video.set(k,v)
    def read(self):
        while True:
            ok,im=self.video.read()
            if not ok or not self.saut: return ok,im
            self.saut-=1
    def release(self): self.video.release()
