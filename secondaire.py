import numpy as np, cv2
def polar(im,center,scale):
    W=round(509*scale)
    a=cv2.warpPolar(im,(W,720),tuple(map(float,center)),W,cv2.INTER_LINEAR+cv2.WARP_FILL_OUTLIERS)
    # Choose the channel with the most contrast around the secondary.
    a=a.astype(np.float32)
    a=cv2.GaussianBlur(a,(5,1),.85)
    region=a[:,int(365*scale):int(475*scale)]
    strength=np.median(np.ptp(region,axis=1),axis=0)
    return a[:,:,np.argmax(strength)]
def radial_fit(rr,t,good,scale):
    # Fit the first harmonic and allow slight ellipticity.
    A=np.c_[np.ones(len(t)),np.cos(t),np.sin(t),np.cos(2*t),np.sin(2*t)]
    mask=good.copy()
    for _ in range(6):
        if mask.sum()<130:raise ValueError('Trop peu de points')
        co=np.linalg.lstsq(A[mask],rr[mask]/scale,rcond=None)[0]
        res=abs(rr/scale-A@co)
        mask=good & (res<max(2.5,3.8*np.median(res[mask])))
    return co,res,mask
def contour(im,center,scale,jour=False):
    p=polar(im,center,scale)
    if not jour:return ajuster(p,scale,False)
    try:return ajuster(p,scale,True,True)
    except ValueError:return ajuster(p,scale,True)

def ajuster(p,scale,jour,externe=False):
    d=np.diff(p,axis=1) if jour else -np.diff(p,axis=1)
    lo,hi=int((405 if jour else 390)*scale),int(468*scale)
    i=np.arange(720); t=i*np.pi/360
    k=d[:,lo:hi].argmax(axis=1)+lo
    if externe:
        # Bord sombre sur fond clair. Prendre le dernier pic significatif
        # pour separer le contour externe des reflets internes.
        a=d[:,lo:hi]
        peaks=(a>=np.roll(a,1,1))&(a>=np.roll(a,-1,1))&(a>=np.maximum(3,a.max(1,keepdims=True)*.52))
        k=hi-1-peaks[:,::-1].argmax(1)
    l,v,r=d[i,k-1],d[i,k],d[i,k+1]
    rr=k+.5+np.clip(.5*(r-l)/(2*v-l-r+1e-6),-.5,.5)
    co,res,m=radial_fit(rr,t,(v>3)&(k>lo)&(k<hi-1),scale)
    m &= res<3
    sectors=m.reshape(36,20).sum(1)>=10
    if sectors.sum()<30 or not 408<co[0]<451 or np.linalg.norm(co[1:3])>33 or np.linalg.norm(co[3:])>10:
        raise ValueError('Contour du secondaire incomplet ou ambigu')
    score=np.median(v[m])
    if score<6:raise ValueError('Contraste insuffisant')
    return co,score,int(sectors.sum())

def dernier_pic(journal=None):
    """Le dernier succes fournit seulement une amorce, jamais une consigne finale."""
    import re
    from pathlib import Path
    if journal is None:journal=__import__('donnees').fichier('centrage.log')
    try:
        with Path(journal).open('rb') as f:
            f.seek(max(0,f.seek(0,2)-262144))
            lignes=f.read().decode('utf8','replace').splitlines()
    except OSError:return None
    for ligne in reversed(lignes):
        m=re.match(r"^SUCCES SECONDAIRE focus (\d+) exposition -?\d+ rayon rouge \d+ ",ligne)
        if m and 100<int(m[1])<900:return int(m[1])
    return None

OVALE_MAX = 8.          # px à l'échelle du modèle ; au-delà, plusieurs contours mélangés


def contour_tissu(im, centre, scale, rayon, fixe=False, ovale=None, *, diagnostic=None):
    """Arc bas du secondaire, tissu seul. Les angles partent vers la droite, y vers le bas.

    Le biseau supérieur ne participe jamais au calcul. L'incertitude est
    interne à l'ajustement et ne couvre pas un biais commun du biseau.
    ovale : déformation en sin(2t) du bord, en px. None : mesurée sur cette image, propre à chaque télescope.
    """
    t = np.deg2rad(np.arange(37)*5.)
    angles = (t[:, None] + np.deg2rad(np.arange(-2.5, 2.5, .25))).reshape(-1, 1)
    r = rayon + np.arange(-30., 31., .5)
    x, y = centre
    if scale < .4 or min(x, y, im.shape[1]-x, im.shape[0]-y) < r[-1]*scale+1:
        raise ValueError('Arc inférieur hors champ')
    # Conversion limitée à la couronne pour le flux en direct.
    marge = int(np.ceil(r[-1]*scale))+2
    x0,y0 = max(0,int(x)-marge),max(0,int(y)-marge)
    zone = im[y0:int(y)+marge+1,x0:int(x)+marge+1]
    x,y = x-x0,y-y0
    a = cv2.remap(zone.astype(np.float32,copy=False),
                  (x+np.cos(angles)*r*scale).astype('f'),
                  (y+np.sin(angles)*r*scale).astype('f'), cv2.INTER_LINEAR)
    profils = np.median(a.mean(axis=2).reshape(37, 20, -1), axis=1)
    return ajuster_profils(profils, rayon, fixe, ovale, diagnostic)


def ajuster_profils(profils, rayon, fixe=False, ovale=None, diagnostic=None):
    """Ajustement commun au flux et au rejeu des profils du demi-arc bas."""
    t = np.deg2rad(np.arange(37)*5.)
    r = rayon + np.arange(-30., 31., .5)
    lisse = cv2.GaussianBlur(profils, (13, 1), 2)
    d = np.gradient(lisse, axis=1)
    i = np.arange(len(t))
    k = d[:, 8:-18].argmax(axis=1)+8
    # Le flanc montant entre dans le biseau. Le bord extérieur est la
    # descente suivante. Les deux doivent être observables dans le secteur.
    v = d[i,k]
    distance = np.arange(len(r))[None,:]-k[:,None]
    j = np.where((distance>2)&(distance<24),d,np.inf).argmin(axis=1)
    j = np.clip(j,1,len(r)-2)
    g, creux, h = (d[i, j+l] for l in (-1,0,1))
    pos = r[j]+.25*np.clip((g-h)/np.maximum(g+h-2*creux,1e-6),-1,1)
    pics = (d >= np.roll(d,1,1)) & (d > np.roll(d,-1,1))
    autre = pics & (abs(distance)>=10) & (d >= .70*v[:,None])
    bon = (v>.125) & (creux<-.04) & (k>8) & (j<len(r)-3) & (lisse[i,k+2]<248)
    bon &= ~autre[:,4:-4].any(axis=1)
    # Bord vu un peu ovale. Imposer la valeur d'un autre télescope décalait le centre de 1,7 px (22/12).
    A = np.column_stack((np.cos(t),np.sin(t)))
    if fixe:
        pos -= rayon
    else:
        A = np.column_stack((A,np.ones_like(t)))
    if ovale is None:
        A = np.column_stack((A,np.sin(2*t)))
    else:
        pos -= ovale*np.sin(2*t)
    masque = bon.copy()
    for _ in range(10):
        if masque.sum() < 23 or min(masque[:9].sum(), masque[-9:].sum(), masque[14:23].sum()) < 4:
            raise ValueError('Arc incomplet ou plusieurs contours du secondaire')
        B = A[masque]
        c = np.linalg.lstsq(B, pos[masque], rcond=None)[0]
        residu = pos - A@c
        limite = max(1., 3.7*np.median(abs(residu[masque])))
        suivant = bon & (abs(residu) <= limite)
        if np.array_equal(masque, suivant):
            break
        masque = suivant
    else:
        raise ValueError('Ajustement du secondaire instable')
    rms = np.sqrt(np.mean(residu[masque]**2))
    erreur = np.sqrt(np.diag(np.linalg.inv(B.T@B)))*max(.25, rms)
    if ovale is None:
        c, ovale = c[:-1], float(c[-1])
        if abs(ovale) > OVALE_MAX:
            raise ValueError('Bord du secondaire trop déformé')
        pos -= ovale*np.sin(2*t)
    if fixe:
        c=np.r_[c,rayon]
    if rms > 1.5 or max(erreur[:2]) > .75 or abs(c[2]-rayon) > 12:
        raise ValueError('Arc du secondaire trop incertain')
    if diagnostic is not None:
        diagnostic.update(ovale=ovale, masque=masque, pos=pos.copy() + (rayon if fixe else 0),
                          sommet=lisse.max(axis=1))
    return c, float(np.median(v[masque])), int(masque.sum()), erreur
