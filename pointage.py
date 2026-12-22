"""Quatre points sur le flux direct. Le PO reste verrouillé pendant le pointage."""
import capture_ocal
import queue

import cv2
import numpy as np

from langue import tr


def ajuster(points):
    """Coordonnées relatives au PO. Un cinquième clic peut isoler une erreur."""
    def cercle(a):
        u = a-a.mean(axis=0)
        v, _, rank, _ = np.linalg.lstsq(2*u, (u*u).sum(axis=1), rcond=None)
        if rank < 2:
            return
        centre = a.mean(axis=0)+v
        b = a-centre
        d = np.linalg.norm(b, axis=1)
        r = d.mean()
        angles = np.sort(np.arctan2(b[:,1], b[:,0]))
        if (r <= 0 or np.max(abs(d-r)) > max(4., .02*r)
                or np.diff(np.r_[angles,angles[0]+2*np.pi]).max() > np.deg2rad(200 if len(a)==3 else 165)):
            return
        return (*centre, r)
    if len(points)<3:
        return
    a = np.asarray(points)
    if len(a)==4:
        ids = [a[:,i].argmin() for i in (0,1)] + [a[:,i].argmax() for i in (0,1)]
        if len(set(ids))==4:
            l,t,r,b = a[ids]
            w,u = (r-l)/2
            v,h = (b-t)/2
            tol = max(5., .035*min(w,h))
            if (abs(l[1]+u-t[1]-h)<=tol and abs(t[0]+v-l[0]-w)<=tol
                    and abs(w*u-h*v)<=tol*(w+h) and abs(u*v)<=.65*w*h):
                return l[0]+w,t[1]+h,(w+h)/2
    fit = cercle(a)
    if fit is not None or len(a)!=5:
        return fit
    options = [v for i in range(5) if (v:=cercle(np.delete(a,i,axis=0))) is not None]
    if len(options)==1:
        return options[0]


class Cercle:
    def __init__(self, cote, demi, rayon):
        self.cote = cote
        self.milieu = cote // 2
        self.demi = demi
        self.zoom = 1.
        self.rayon = rayon
        self.glisse = self.pointe = False
        self.points, self.fit = [], None

    @property
    def echelle(self):
        return self.zoom * self.milieu / self.demi

    def souris(self, evt, x, y, flags, param=None):
        if evt == cv2.EVENT_MOUSEWHEEL:
            self.zoom = min(4., max(1., self.zoom * (1.2 if flags > 0 else 1/1.2)))
        if evt == cv2.EVENT_RBUTTONDOWN:
            self.glisse = False
            if self.points:
                self.points.pop()
        elif evt == cv2.EVENT_LBUTTONUP and self.glisse:
            self.glisse = False
            xy = np.array([x-self.milieu, y-self.milieu]) / self.echelle
            if len(self.points) == 5:
                self.points.clear()
            if max(abs(xy)) < self.demi and 0 <= x < self.cote and 0 <= y < self.cote and all(np.linalg.norm(xy-a)>12 for a in self.points):
                self.points.append(xy)
        else:
            if evt == cv2.EVENT_LBUTTONDOWN:
                self.glisse = True
            return
        self.fit = ajuster(self.points)
        self.pointe = self.fit is not None and len(self.points)>=4
        if self.fit is not None:
            self.rayon = self.fit[2]

    def image(self, im, centre, po, secondaire):
        # La même transformation projette le centre capteur, le réticule et les cercles.
        s, m = self.echelle, self.milieu
        mat = np.array([[s, 0, m - s*centre[0]], [0, s, m - s*centre[1]]])
        vue = cv2.warpAffine(im, mat, (self.cote, self.cote))
        if vue.ndim == 2:
            vue = cv2.cvtColor(vue, cv2.COLOR_GRAY2BGR)
        jaune = (60, 220, 255)
        cv2.drawMarker(vue, (m, m), jaune, cv2.MARKER_CROSS, 26, 1, cv2.LINE_AA)
        cv2.circle(vue, (m, m), round(po*s), (110, 210, 80), 1, cv2.LINE_AA)
        couleur = (80, 255, 75) if secondaire else (60, 60, 255)
        for u,v in self.points:
            cv2.circle(vue,(round(m+u*s),round(m+v*s)),5,jaune,2,cv2.LINE_AA)
        if self.fit is not None and len(self.points)==3:
            u,v,r = self.fit
            cv2.circle(vue,(round(m+u*s),round(m+v*s)),round(r*s),couleur,1,cv2.LINE_AA)
        n = len(self.points)
        texte = ('%d/4' % n if n<4 else ('+1' if n==4 else '5/5')) + '   x%.1f' % self.zoom
        for c, ep in [((0, 0, 0), 3), (couleur, 1)]:
            cv2.putText(vue, texte, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, .62, c, ep, cv2.LINE_AA)
        return vue


def choisir(g, G, cible, po, initial):
    """La zone pointée sert uniquement à amorcer la détection sur les images suivantes."""
    g._amorces_points = getattr(g, "_amorces_points", {})
    g._amorces_points.pop(cible, None)
    f = g.flux
    if not f.centre_verrouille:
        raise ValueError('Centre du porte-oculaire non validé.')
    secondaire = cible == 'secondaire'
    nom = tr('Pointage du secondaire') if secondaire else tr('Pointage du primaire')
    bureau = G.bureau()
    x, y, cote = bureau.vue()
    c = Cercle(cote, f.demi, initial)
    curseurs = G.F, G.E, G.GAIN, G.LUM
    avant = tuple(g.get(k) for k in curseurs)
    centre = f.centre_image()
    try:
        # Montrer le meilleur essai disponible, même s'il n'était pas assez stable.
        essai = getattr(g, '_vue_pointage', {}).get(cible)
        if essai:
            for k, v in zip(curseurs, essai[1]):
                g.put(k, v)
        else:
            g.put(G.F, g.mo.amorce_journal(G, cible, 400 if secondaire else 300)[0])
            base = f.base()
            g.put(G.E, f.sombre(base) if secondaire else base)
        while not g.events.empty():
            if g.events.get_nowait() == 'stop':
                raise G.Arret()
        g.ui.placer(*bureau.droite)
        aide = (tr('Secondaire') if secondaire else tr('Primaire')) + ' · ' + tr('Clique en haut, en bas, à gauche et à droite du bord. Clic droit pour annuler un point. Molette pour zoomer.')
        visible = False
        boutons = None
        reglages = tuple(g.get(k) for k in curseurs)
        while not G.ARRET.is_set():
            if f.centre_image() != centre or not f.centre_verrouille:
                raise ValueError('Centre du porte-oculaire non validé.')
            brute = f.image()
            capture_ocal.retenir(g, G, cible, brute, 'pointage', c.rayon, reglages)
            im = c.image(brute, centre, po, secondaire)
            cv2.imshow(nom, im)
            if not visible:
                cv2.moveWindow(nom, x, y)
                cv2.setMouseCallback(nom, c.souris)
                G.devant(nom)
                visible = True
            key = cv2.waitKey(15) & 255
            if G.ARRET.is_set():
                raise G.Arret()
            if key == 27 or cv2.getWindowProperty(nom, cv2.WND_PROP_VISIBLE) == 0:
                return None
            limite = g.virtuel[G.R] if not secondaire else po
            valide = c.pointe and 100 < c.rayon < min(po, limite)
            if boutons != len(c.points):
                if boutons is None:
                    g.actions(mesure='Réessayer', non='Annuler')
                boutons = len(c.points)
                if boutons<4:
                    g.ui.msg(aide)
                if boutons==4 and not valide:
                    g.ui.msg('Pointage incertain. Ajoute un cinquième point sur un autre endroit du bord.')
                elif boutons==5 and not valide:
                    g.ui.msg('Points incompatibles. Clique pour recommencer ou fais un clic droit pour corriger.')
            try:
                ev = g.events.get_nowait()
            except queue.Empty:
                ev = None
            if ev == 'stop':
                raise G.Arret()
            if ev == 'non':
                return None
            if ev == 'mesure':
                return 0.
            if not f.centre_verrouille or f.centre_image()!=centre:
                raise ValueError('Centre du porte-oculaire non validé.')
            if valide:
                g.ui.msg('Points reçus. Je vérifie le bord sur plusieurs images.')
                g._amorces_points[cible] = (centre, c.fit)
                capture_ocal.retenir(g, G, cible, brute, 'validation', c.rayon, reglages)
                return c.rayon
    finally:
        try:
            cv2.destroyWindow(nom)
            cv2.waitKey(1)
        except cv2.error:
            pass
        g.actions()
        for k, v in zip(curseurs, avant):
            g.put(k, v)
    raise G.Arret()
