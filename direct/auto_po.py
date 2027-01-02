"""Cercle vert affiché par OcalQt et mémoire du centre validé.

La mesure du porte-oculaire est dans mesure_ocal et tailles.
Les deux éditions PC partagent la lecture et la même convention X/Y.
"""
import cv2
import numpy as np

import donnees

CP='Camera Parameters/'
X,Y='Center Settings/X','Center Settings/Y'
OFF='Center Settings/Enable Center Offset'
R='Circle 1 Settings/Radius'
OVER=['Circle %d Settings/Enable'%i for i in (1,2,3)]+['Reticle Settings/Enable']
CAM=[CP+k for k in ('Auto Focus','Auto Exposure','Night Mode','Gain','Brightness','Focus','Exposure','Zoom')]

def fit(x,y):
    mask=np.ones(len(x),bool)
    for i in range(5):
        a,b=x[mask],y[mask]
        if len(a)<100: raise ValueError('Contour insuffisant')
        u,v,c=np.linalg.lstsq(np.c_[2*a,2*b,np.ones(len(a))],a*a+b*b,rcond=None)[0]
        r=np.sqrt(c+u*u+v*v)
        d=abs(np.hypot(x-u,y-v)-r)
        mask=d<max(1.25,2.7*np.median(d))
    return np.array([u,v,r]),d

def green(im):
    b,g,r=cv2.split(im)
    m=(g>155)&(r<145)&(b<170)&(g.astype(float)-r>55)
    y,x=np.where(m)
    c,d=fit(x.astype(float),y.astype(float))
    if np.median(d)>1.6 or c[2]<80: raise ValueError('Cercle vert non reconnu')
    return c

CACHE=donnees.fichier('dernier_centrage.json')
RAYON = 672          # cercle vert d'attente dans OcalQt, pas une taille mesurée

def remember(values):
    donnees.ecrire(CACHE, values)


def previous():
    try:
        x, y, r = donnees.lire(CACHE)
    except (TypeError, ValueError):
        return None
    if all(type(k) is int for k in (x, y, r)) and max(abs(x), abs(y)) <= 2000 and r > 0:
        return x, y, r
    return None
