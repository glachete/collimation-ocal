"""Centrage hors ligne OCAL 4.1, 4000 x 3000, ClickLock de utilisateur."""
from pathlib import Path
import time, sys, traceback
import systeme  # sous Linux, remplace ocalqt
import cv2
import numpy as np
import ocalvue as o

BASE=Path(__file__).resolve().parent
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

def edge(im,c,rad,jour=False):
    x,y,r=c
    scale=r/rad
    # Bande autour du PO uniquement. Le secondaire est a environ 415 px.
    w=int(730*scale)
    p=cv2.warpPolar(im.astype(np.float32),(w,720),(float(x),float(y)),w,
                    cv2.INTER_LINEAR+cv2.WARP_FILL_OUTLIERS)
    p=cv2.GaussianBlur(p,(5,1),1)
    lo,hi=int(636*scale),int(709*scale)
    grad=np.diff(p,axis=1)
    strength=np.median(abs(grad[:,lo:hi]).max(axis=1),axis=0)
    ch=int(np.argmax(strength))
    d=grad[:,:,ch]
    sign=np.sign(np.median(p[:,hi,ch]-p[:,lo,ch]))
    if jour:
        # En lumiere ambiante la polarite change autour du PO.
        lo,hi=int(651*scale),int(692*scale)
        d=np.max(abs(grad),axis=2)
    else:
        d=d*sign
    i=np.arange(720); k=d[:,lo:hi].argmax(axis=1)+lo
    l,v,u=d[i,k-1],d[i,k],d[i,k+1]
    rr=k+.5+np.clip(.5*(u-l)/(2*v-l-u+1e-6),-.5,.5)
    t=i*np.pi/360
    good=(v>max(2,0.10*np.median(v)))&(k>lo)&(k<hi-1)
    f,err=fit((x+rr*np.cos(t))[good],(y+rr*np.sin(t))[good])
    valid=good.copy();valid[good]=err<max(1.6,3*scale)
    # Un vote par secteur : une zone brillante ne doit pas peser davantage.
    residual=np.hypot(x+rr*np.cos(t)-f[0],y+rr*np.sin(t)-f[1])-f[2]
    rows=[]; ids=[]
    for j in range(36):
        ix=np.flatnonzero(valid & (i//20==j))
        if len(ix)<10: continue
        a=np.median(t[ix])
        rows.append([np.cos(a),np.sin(a),1.,np.median(residual[ix])])
        ids.append(j)
    if len(rows)<31 or np.median(v)<4: raise ValueError('Bord trop peu visible')
    data=np.array(rows)
    med=np.median(data[:,3])
    keep=abs(data[:,3]-med)<=max(.85,3.5*np.median(abs(data[:,3]-med)))
    use=np.zeros(36,bool);use[np.array(ids)[keep]]=True
    if use.sum()<31 or np.any(~use & ~np.roll(use,1) & ~np.roll(use,2)):
        raise ValueError('Trop de secteurs masques ou reflet etendu')
    f+=np.linalg.lstsq(data[keep,:3],data[keep,3],rcond=None)[0]
    if not 657<f[2]/scale<689: raise ValueError('Rayon hors plage')
    return (f-c)/scale,int(use.sum())

def mesure_bord(im,c,rad,jour,z):
    try:
        return edge(im,c,rad,jour)
    except ValueError:
        if not jour or z!=2:raise
    # Meme largeur de filtre en pixels capteur qu'au zoom 1.
    h,w=im.shape[:2]
    reduced=cv2.resize(im[:h-h%2,:w-w%2],(w//2,h//2),interpolation=cv2.INTER_AREA)
    return edge(reduced,(c-np.array([.5,.5,0]))/2,rad,True)

def consensus(samples):
    from itertools import combinations
    for size in (3,2):
        groups=[]
        for keys in combinations(samples,size):
            a=np.array([samples[k] for k in keys])
            span=max(np.linalg.norm(u[:2]-v[:2]) for u,v in combinations(a,2))
            if span<=1.5 and np.ptp(a[:,2])<=2:
                groups.append((span,keys,np.median(a,axis=0)))
        if groups:
            _,keys,e=min(groups,key=lambda g:g[0])
            return keys,e
    raise ValueError('Moins de deux expositions concordantes')

import donnees
CACHE=donnees.fichier('dernier_centrage.json')
RAYON = 672          # cercle vert d'attente dans OcalQt, pas une taille mesurée

def remember(values):
    import json
    tmp=CACHE.with_suffix('.tmp')
    tmp.write_text(json.dumps(values),encoding='utf8')
    tmp.replace(CACHE)

def previous():
    import json
    try:
        x,y,r=json.loads(CACHE.read_text(encoding='utf8'))
        if all(type(k) is int for k in (x,y,r)) and max(abs(x),abs(y))<=2000 and r>0:
            return x,y,r
    except (OSError,ValueError,TypeError): pass

def stable(values,coverage):
    return len(values)==5 and min(coverage)>=34 and np.max(np.ptp(values,axis=0))<=.45

def reglages_prets(w):
    from _ctypes import COMError
    for i in range(5):
        try:
            regs=o.reglages(w)
            if all(k in regs for k in CAM+OVER+[X,Y,R,OFF,'Camera/Open','Camera/Close']):
                return regs
        except COMError as exc:
            print('Interface OCAL en cours de chargement',i+1,exc)
        time.sleep(.8)
    raise RuntimeError('Commandes OCAL indisponibles apres cinq essais')

import itertools
def choisir(samples):
    groups=[]
    for keys in itertools.combinations(sorted(samples),3):
        vals=[samples[k][0] for k in keys]
        if max(np.linalg.norm(a[:2]-b[:2]) for a,b in itertools.combinations(vals,2))<=1.5 and np.ptp(np.array(vals)[:,2])<=2:
            groups.append((min(samples[k][1] for k in keys),-(keys[-1]-keys[0]),keys))
    if not groups:
        # Meme consensus a deux expositions que le controle complet.
        keys,_=consensus({k:v[0] for k,v in samples.items()})
        return keys
    return max(groups)[2]

def selection(w,get,put,pause=time.sleep):
    put(OVER[0],True);pause(.55)
    c=green(o.image(w));rad=get(R)
    put(OVER[0],False);pause(.55)
    samples={}
    for exp in range(-11,-1):
        put(CP+'Exposure',exp);pause(max(.4,2.5*2.**exp))
        vals=[];scores=[];last=None
        try:
            for _ in range(3):
                pause(max(.12,1.2*2.**exp))
                im=o.image(w)
                if last is not None and np.array_equal(im,last):raise ValueError('Image figee')
                last=im
                v,n=edge(im,c,rad,True)
                if n<32:raise ValueError('Couverture faible')
                x,y=c[:2]+v[:2]*c[2]/rad
                r=(v[2]+rad)*c[2]/rad
                width=int(r+14)
                polar=cv2.warpPolar(im,(width,360),(float(x),float(y)),width,cv2.INTER_LINEAR)
                k=int(r)
                band=polar[:,k-7:k+8].astype(float)
                ch=np.argmax(np.median(np.ptp(band,axis=1),axis=0))
                if (band[:,:,ch]>=253).mean()>.03:raise ValueError('Saturation du bord')
                scores.append(np.median(np.ptp(band[:,:,ch],axis=1)))
                vals.append(v)
            if np.max(np.ptp(vals,axis=0))>.9:raise ValueError('Mesure instable')
            samples[exp]=(np.median(vals,axis=0),float(np.median(scores)))
            print('Expo',exp,samples[exp])
        except ValueError as exc:print('Rejet',exp,exc)
    return choisir(samples)
class _ArretRecalage(Exception):
    pass


def run(arret=None):
    """Le guidage garde le signal Stop et annonce lui-même la fin."""
    try:
        _recaler(arret)
    except _ArretRecalage:
        print('Recalage interrompu')


def _recaler(arret):
    def verifier():
        if arret is not None and arret.is_set():
            raise _ArretRecalage()

    def pause(delai):
        if arret is None:
            time.sleep(delai)
        elif arret.wait(delai):
            raise _ArretRecalage()

    verifier()
    print('Recherche de la fenetre OCAL')
    w=o.fenetre()
    if not w.IsMaximize(): w.Maximize()
    pause(1)
    r=reglages_prets(w)
    if not r['Camera/Close'].IsEnabled:
        print('Ouverture de la camera')
        if not r['Camera/Open'].IsEnabled: raise RuntimeError('Camera indisponible')
        verifier()
        o.regler('Camera/Open',None,r,attente=3)
        for _ in range(24):
            if r['Camera/Close'].IsEnabled:
                pause(1)
                r=reglages_prets(w)
                break
            pause(.5)
        else: raise RuntimeError('Verifier le branchement de l OCAL')
    def get(k): return o.lire(k,r)
    def put(k,v):
        verifier()
        ecrire(k,v)
    def ecrire(k,v):
        if get(k)!=v:
            if o.regler(k,v,r,attente=.09)!=v: raise RuntimeError('Reglage refuse : '+k)
    before={k:get(k) for k in CAM+[X,Y,R,OFF]+OVER}
    print('Avant',before)
    ok=False
    try:
        for k,v in zip(CAM,[False,False,False,0,32,550,-4,1]): put(k,v)
        put(OFF,True)
        for k in OVER[1:]: put(k,False)
        put(R,RAYON)
        jour=False
        def measure(z,expos,full=False):
            put(CP+'Zoom',z)
            put(OVER[0],True);pause(max(.34,2.2*2**get(CP+'Exposure')))
            c=green(o.image(w));rad=get(R)
            put(OVER[0],False);pause(max(.28,2.2*2**get(CP+'Exposure')))
            if jour and len(expos)==2:
                full=True
                print('PO controle complet sur deux expositions')
            samples={}
            for exp in expos:
                put(CP+'Exposure',exp)
                delay=max(.075,1.1*2.**exp)
                pause(max(.28,delay*2.5))
                values=[];coverage=[];last=None
                needed=8
                for n in range(10):
                    verifier()
                    start=time.monotonic()
                    im=o.image(w)
                    if last is not None and np.array_equal(im,last):
                        for _ in range(4):
                            pause(delay)
                            im=o.image(w)
                            if not np.array_equal(im,last):break
                        else: raise ValueError('Image figee')
                    last=im
                    if n==0 and green_check(im,c): raise ValueError('Cercle encore affiche')
                    try:
                        if jour and z==2 and n==0:
                            pass
                        val,count=mesure_bord(im,c,rad,jour,z)
                        values.append(val);coverage.append(count)
                    except ValueError as exc:
                        print('Image rejetee',exp,n,exc)
                    if n==4 and not full:
                        if stable(values,coverage):
                            needed=5
                            break
                        print('PO instable, extension a 10 images',exp)
                    if n<9: pause(max(0,delay-(time.monotonic()-start)))
                if len(values)<needed:
                    print('Exposition rejetee',exp,'images valides',len(values));continue
                a=np.array(values);m=np.median(a,axis=0)
                valid=(np.linalg.norm(a[:,:2]-m[:2],axis=1)<=1.) & (abs(a[:,2]-m[2])<=1.)
                if valid.sum()<needed:
                    print('Exposition instable',exp);continue
                samples[exp]=np.median(a[valid],axis=0)
                print('Zoom',z,'expo',exp,'images',valid.sum(),'secteurs min',min(coverage),'ecart',samples[exp].round(3))
            if not samples and not full and z==1:
                raise ValueError('Bord invisible aux trois expositions')
            if not full and (len(samples)<3 or np.max(np.ptp(list(samples.values()),axis=0))>.9):
                print('PO controle complet des trois expositions')
                return measure(z,expos,True)
            keys,e=consensus(samples)
            best=-4 if -4 in keys else min(keys,key=lambda k:np.linalg.norm(samples[k]-e))
            put(CP+'Exposure',best)
            print('Consensus',keys,'Zoom',z,'X Y R',get(X),get(Y),rad,'ecart',e.round(3))
            return e
        exposures=(-5,-4,-3)
        try:
            e=measure(1,exposures)
        except ValueError as exc:
            print('Recherche jour apres echec du reglage standard',exc)
            jour=True
            exposures=selection(w,get,put,pause)
            print('Expositions jour retenues',exposures)
            e=measure(1,exposures)
        def adjust(e):
            x,y,radius=[round(get(k)+d) for k,d in zip((X,Y,R),e)]
            if max(abs(x),abs(y))>20 or not 657<=radius<=689: raise ValueError('Hors plage')
            for k,v in zip((X,Y,R),(x,y,radius)): put(k,v)
        adjust(e)
        for _ in range(4):
            e=measure(2,exposures)
            if np.linalg.norm(e[:2])<1 and abs(e[2])<1: break
            adjust(e)
        else: raise ValueError('Pas de convergence')
        final=measure(1,exposures)
        if np.linalg.norm(final[:2])>2 or abs(final[2])>2 or np.linalg.norm(final[:2]-e[:2])>1.8: raise ValueError('Desaccord entre les zooms')
        put(OVER[0],True)
        for k in OVER[1:]: put(k,before[k])
        pause(max(.34,2.2*2**get(CP+'Exposure')))
        green(o.image(w))
        centre=[int(get(k)) for k in (X,Y,R)]
        verifier()
        remember(centre)
        print('SUCCES X=%g Y=%g rayon=%g exposition=%g'%(get(X),get(Y),get(R),get(CP+'Exposure')))
        ok=True
    finally:
        if not ok:
            saved=None if arret is not None and arret.is_set() else previous()
            if saved:
                before.update(dict(zip((X,Y,R),saved)))
                before[OFF]=before[OVER[0]]=True
                print('Restauration du dernier centrage valide',saved)
            for k in CAM+[OFF,X,Y,R]+OVER:
                try: ecrire(k,before[k])
                except Exception as exc: print('Restauration impossible',k,exc)

def green_check(im,c):
    try: return int(np.linalg.norm(green(im)-c)<3)
    except ValueError: return 0

# Lance par guidage.py (raccourci « Collimation »), seulement avec l'accord de utilisateur.
