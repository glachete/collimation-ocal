"""Mise au point sur un bord de l'OCAL, une recherche par cible et par séance."""
import cv2
import numpy as np


def pic_encadre(sonde, depart, bas=100, haut=700):
    """Étendre la recherche avant d'affiner. Un rejet ne prouve pas une baisse."""
    notes = {}

    def noter(f):
        if bas <= f <= haut and f not in notes:
            notes[f] = sonde(f)
        return notes.get(f, 0.)

    for distance in range(0, haut-bas+1, 30):
        noter(depart-distance)
        noter(depart+distance)
        if any(notes.values()):
            break
    if not any(notes.values()):
        return None
    for pas in (30, 15, 5):
        while True:
            f = max(notes, key=notes.get)
            noter(f-pas)
            noter(f+pas)
            if notes[f] == max(notes.values()):
                break
    meilleur = max(notes, key=notes.get)
    # Confirmer le candidat sur des images indépendantes.
    q = sonde(meilleur, 3)
    if not q or q < .85*notes[meilleur]:
        return None
    for signe in (-1, 1):
        for delta in (15, 30, 10, 20, 5, 25, 40):
            voisin = noter(meilleur+signe*delta)
            if voisin > 1.05*q:
                return None
            if 0 < voisin < .97*q:
                break
        else:
            return None
    return meilleur


def bord_po(im, centre, echelle):
    """Contraste local du bord du PO au tissu seul, en pixels capteur."""
    x,y = centre
    if echelle < .4 or min(x,y,im.shape[1]-x,im.shape[0]-y) < 704*echelle:
        raise ValueError('Porte-oculaire hors champ')
    r = np.arange(645.,702.,.5)
    a = np.deg2rad(np.arange(0.,360.,.5))[:,None]
    p = cv2.remap(im, (x+np.cos(a)*r*echelle).astype('f'),
                  (y+np.sin(a)*r*echelle).astype('f'), cv2.INTER_LINEAR)
    if np.mean((p[:,:,1]>155) & (p[:,:,2]<145) & (p[:,:,0]<170),axis=0).max()>.35:
        raise ValueError('Cercle vert visible')
    p = np.median(p.mean(axis=2).reshape(72,10,-1),axis=1)
    p = cv2.GaussianBlur(p,(17,1),2.5)
    d = abs(np.gradient(p,.5,axis=1))
    i = np.arange(72)
    k = d[:,4:-4].argmax(axis=1)+4
    v = d[i,k]
    gauche,droite = d[i,k-1],d[i,k+1]
    pos = r[k]+.25*np.clip((droite-gauche)/np.maximum(2*v-gauche-droite,1e-8),-1,1)
    valide = (v>.15) & (v>3*np.median(d,axis=1)) & (k>6) & (k<len(r)-7)
    if valide.sum()<36:
        raise ValueError('Porte-oculaire peu visible')
    t = np.deg2rad(i*5+2.25)
    A = np.column_stack((np.cos(t),np.sin(t),np.ones(72)))
    m = valide & (abs(pos-np.median(pos[valide]))<8)
    for _ in range(8):
        if m.reshape(4,18).sum(axis=1).min()<5 or m.sum()<36:
            raise ValueError('Porte-oculaire incomplet')
        co = np.linalg.lstsq(A[m],pos[m],rcond=None)[0]
        res = abs(pos-A@co)
        suivant = valide & (res<max(1.2,3*np.median(res[m])))
        if np.array_equal(suivant,m):
            break
        m = suivant
    else:
        raise ValueError('Ajustement du porte-oculaire instable')
    if not 657<co[2]<689 or np.median(res[m])>1.5:
        raise ValueError('Rayon du porte-oculaire incertain')
    # Raideur normalisée pour limiter l’influence de la luminosité.
    contraste = np.ptp(p,axis=1)
    score = np.median(v[m]/np.maximum(contraste[m],1.))
    return co,float(score),int(m.sum())
