"""Mesure du reflet du primaire, sans utiliser son repere central."""
import cv2
import numpy as np

class ArcFaible(ValueError):
    def __init__(self):
        super().__init__("Une partie du bord manque de contraste. Dégage l’ouverture et place un fond blanc uniforme et éclairé devant le tube")

def diagnostic(contrast,visible):
    # Diagnostic uniquement après rejet. Inclure les arcs traversant zéro degré.
    q=np.median(contrast.reshape(36,20),axis=1)
    faibles=(~visible)&(q<30)
    if (q>=45).sum()>=10 and (faibles & np.roll(faibles,1) & np.roll(faibles,2)).any():
        raise ArcFaible()

def bord(im,x,y,s,rouge):
    # Le bord du primaire est interieur au secondaire (rayon ~430).
    if not np.isfinite(rouge) or rouge<=0 or rouge*s<160:
        raise ValueError('Rayon du secondaire non exploitable')
    w=round(.97*rouge*s)
    if min(x,y,im.shape[1]-x,im.shape[0]-y)<w:raise ValueError('champ tronqué')
    p=cv2.warpPolar(im,(w,720),(float(x),float(y)),w,cv2.INTER_LINEAR)
    p=cv2.cvtColor(p,cv2.COLOR_BGR2GRAY).astype('f')
    p=cv2.GaussianBlur(p,(5,1),.85)
    lo,hi=round(.76*rouge*s),round(.935*rouge*s)
    if lo<2 or hi+round(8*s)>=w:
        raise ValueError('Marge du secondaire insuffisante')
    g=-np.diff(p,axis=1)
    k=g[:,lo:hi].argmax(1)+lo
    i=np.arange(720)
    a,b,c=g[i,k-1],g[i,k],g[i,k+1]
    rr=(k+.5+np.clip(.5*(c-a)/(2*b-a-c+1e-6),-.5,.5))/s
    inside=p[i,k-round(8*s)]
    outside=p[i,k+round(8*s)]
    contrast=inside-outside
    valid=(b>4)&(contrast>22)&(k>lo+1)&(k<hi-2)
    t=i*np.pi/360
    u,v=rr*np.cos(t),rr*np.sin(t)
    keep=valid.copy()
    for _ in range(6):
        if keep.sum()<400:
            diagnostic(contrast,keep.reshape(36,20).sum(1)>=11)
            raise ValueError('bord trop peu visible')
        h,j=u[keep],v[keep]
        dx,dy,z=np.linalg.lstsq(np.c_[2*h,2*j,np.ones(len(h))],h*h+j*j,rcond=None)[0]
        r=np.sqrt(z+dx*dx+dy*dy)
        err=abs(np.hypot(u-dx,v-dy)-r)
        keep=valid&(err<max(1.5,3.5*np.median(err[keep])))
    keep &= err<2
    sectors=keep.reshape(36,20).sum(1)>=11
    if sectors.sum()<31 or (~sectors&~np.roll(sectors,1)&~np.roll(sectors,2)).any() or not .79*rouge<r<.92*rouge or np.hypot(dx,dy)>26:
        diagnostic(contrast,sectors)
        raise ValueError('contour incomplet ou ambigu')
    score=np.median(b[keep]/contrast[keep])
    return np.array([dx,dy,r,score,sectors.sum(),np.mean(inside[keep]>=250),np.median(contrast[keep])])

def affiner_pic(f,scores,score):
    # Un rejet ne prouve pas une baisse de netteté. Sonder le côté manquant.
    if scores.get(f,0)<=0:raise ValueError('Aucune mesure de netteté valide')
    fine={}
    for side in (-1,1):
        if scores.get(f+30*side,0)<=0:
            t=f+15*side
            if 100<=t<=700:fine[t]=score(t,3)
    for t in range(f-20,f+21,10):
        if 100<=t<=700:fine[t]=score(t,3)
    best=max(fine,key=fine.get)
    for t in (best-10,best+10):
        if fine.get(t,0)>0 and fine[t]>=.98*fine[best] and (t+best)//2 not in fine:
            mid=(t+best)//2
            fine[mid]=score(mid,3)
    for essai in range(4):
        peak=max(fine,key=fine.get)
        if fine[peak]<=0:break
        voisins={**scores,**fine}
        manque=[side for side in (-1,1) if not any(
            0<(t-peak)*side<=50 and 0<q<.98*fine[peak] for t,q in voisins.items())]
        if not manque:return peak
        if essai==3:break
        for side in manque:
            t=next((peak+side*h for h in (5,10,15,20,25)
                    if 100<=peak+side*h<=700 and peak+side*h not in fine),None)
            if t is not None:fine[t]=score(t,3)
    raise ValueError('Pic de netteté non encadré par deux mesures valides')
