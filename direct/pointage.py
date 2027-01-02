"""Quatre points sur le flux direct. Le PO reste verrouillé pendant le pointage."""
import capture_ocal
from diag_cible import SUIVI
import queue

import cv2
import numpy as np

from focus_ocal import bord_po
from langue import tr
from scene import SCENE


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


FIN = 6                 # bouton maintenu : le point avance six fois moins vite que la souris (utilisateur, 25/12)


class Cercle:
    def __init__(self, cote, demi, rayon):
        self.cote = cote
        self.milieu = cote // 2
        self.demi = demi
        self.zoom = 1.
        self.rayon = rayon
        self.glisse = self.pointe = self.propose = False
        self.repris = None
        self.points, self.fit = [], None
        self.vise = self.milieu, self.milieu

    def proposer(self, u, v, r):
        """Cercle vu par une seule methode : a valider tel quel ; le premier clic l'efface (utilisateur, 25/12)."""
        self.fit, self.rayon, self.pointe, self.propose = (u, v, r), r, True, True

    def oublier(self):
        """Autre mise au point : le bord change un peu de taille, les points deja poses ne valent plus (relecture de Codex)."""
        if not self.propose:
            self.points, self.fit, self.pointe, self.glisse = [], None, False, False

    @property
    def echelle(self):
        return self.zoom * self.milieu / self.demi

    def souris(self, evt, x, y, flags, param=None):
        if evt == cv2.EVENT_MOUSEMOVE and 0 <= x < self.cote and 0 <= y < self.cote:
            self.vise = x, y
        if evt == cv2.EVENT_MOUSEWHEEL:
            self.zoom = min(4., max(1., self.zoom * (1.2 if flags > 0 else 1/1.2)))
        if evt == cv2.EVENT_RBUTTONDOWN:
            self.glisse = self.propose = False
            if self.points:
                self.points.pop()
        elif evt == cv2.EVENT_LBUTTONUP and self.glisse:
            self.glisse = False
            self.vise = self.fin(x, y)
            xy = self.mesure(self.vise)
            if self.repris is not None:
                self.points.insert(self.repris, xy)
            else:
                if len(self.points) == 5:
                    self.points.clear()
                if max(abs(xy)) < self.demi and all(0 <= v < self.cote for v in self.vise) and all(np.linalg.norm(xy-a)>12 for a in self.points):
                    self.points.append(xy)
        elif evt == cv2.EVENT_MOUSEMOVE and self.glisse:
            self.vise = self.fin(x, y)
            return
        else:
            if evt == cv2.EVENT_LBUTTONDOWN and 0 <= x < self.cote and 0 <= y < self.cote:
                self.saisir(x, y)
            return
        self.fit = ajuster(self.points)
        self.pointe = self.fit is not None and len(self.points)>=4
        if self.fit is not None:
            self.rayon = self.fit[2]

    def mesure(self, p):
        return np.array([p[0]-self.milieu, p[1]-self.milieu]) / self.echelle

    def saisir(self, x, y):
        """Clic sur un point deja pose : on le reprend. Ailleurs : nouveau point."""
        if self.propose:
            self.fit, self.pointe, self.propose = None, False, False
        self.glisse, self.souris0, self.depart, self.repris = True, (x, y), (float(x), float(y)), None
        for i, a in enumerate(self.points):
            p = self.milieu + a * self.echelle
            if np.hypot(p[0]-x, p[1]-y) <= max(10, 12 * self.echelle):
                self.repris, self.depart = i, (float(p[0]), float(p[1]))
                self.points.pop(i)
                self.fit, self.pointe = None, False
                break
        self.vise = self.depart

    def fin(self, x, y):
        return tuple(d + (v - s) / FIN for d, v, s in zip(self.depart, (x, y), self.souris0))

    def provisoire(self):
        """Points a dessiner, celui qui est tenu compris."""
        return [*self.points, self.mesure(self.vise)] if self.glisse else self.points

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
        for u,v in self.provisoire():
            cv2.circle(vue,(round(m+u*s),round(m+v*s)),5,jaune,2,cv2.LINE_AA)
        if self.fit is not None and (self.propose or len(self.points)>=3):
            u,v,r = self.fit
            cv2.circle(vue,(round(m+u*s),round(m+v*s)),round(r*s),couleur,1,cv2.LINE_AA)
        n = len(self.points)
        texte = ('%d/4' % n if n<4 else ('+1' if n==4 else '5/5')) + '   x%.1f' % self.zoom
        for c, ep in [((0, 0, 0), 3), (couleur, 1)]:
            cv2.putText(vue, texte, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, .62, c, ep, cv2.LINE_AA)
        return vue

    def loupe(self, im, centre, fois=4):
        """Ce qui est sous la souris, agrandi : poser le point pile sur le bord."""
        s, m = self.echelle, self.milieu
        k = s * fois
        x, y = (centre[i] + (self.vise[i] - m) / s for i in (0, 1))
        vue = cv2.warpAffine(im, np.array([[k, 0, m - k * x], [0, k, m - k * y]]), (self.cote, self.cote), flags=cv2.INTER_CUBIC)
        if vue.ndim == 2:
            vue = cv2.cvtColor(vue, cv2.COLOR_GRAY2BGR)
        cv2.drawMarker(vue, (m, m), (60, 220, 255), cv2.MARKER_CROSS, 60, 1, cv2.LINE_AA)
        return vue


def proposition(f, cible, centre):
    """(u, v, rayon) du bord vu par une seule methode, autour de ce centre du capteur. Montre une seule fois."""
    p = getattr(f, 'proposes', None)
    b = p.pop(cible, None) if isinstance(p, dict) else None
    return b and (float(b[0] - centre[0]), float(b[1] - centre[1]), float(b[2]))


PROPOSE = 'Une seule méthode voit ce bord. Le cercle le suit-il ? Valide, ou clique quatre points pour le refaire.'


ANCIEN = 'Ton ancien cercle est affiché. Pour le refaire, clique quatre points sur le bord : il disparaît au premier clic.'


def raideur(im, centre, mini, maxi):
    """Pente la plus forte entre ces deux rayons, mediane sur le tour : juge la nettete sans connaitre le rayon du bord."""
    t, q = np.arange(72)[:, None] * np.pi / 36, np.arange(mini, maxi, 2.)
    v = im.max(axis=2) if im.ndim == 3 else im
    v = cv2.remap(v, (centre[0] + np.cos(t) * q).astype('f'), (centre[1] + np.sin(t) * q).astype('f'), cv2.INTER_LINEAR).astype('f')
    return float(np.median(np.abs(np.gradient(cv2.GaussianBlur(v, (5, 1), 1.), axis=1)).max(axis=1)))


def focus_primaire(g, G, centre, maxi, depart):
    """Mise au point ou le primaire est net, avant de demander de le montrer (02/01/2027 : image floue chez un testeur).
    Il est dans le secondaire et plus loin que lui : net a un focus plus bas. Essaye sur dix series d'images reelles."""
    f, notes = g.flux, {}

    def noter(foc):
        if G.ARRET.is_set():
            raise G.Arret()
        if 100 <= foc <= 900 and foc not in notes:
            g.put(G.F, foc)
            notes[foc] = raideur(f.image(), centre, .45 * maxi, .97 * maxi)
    for foc in range(100, 901, 40):
        noter(foc)
    if not notes or max(notes.values()) < 2.:       # rien de lisible : le depart prevu reste
        return depart
    pic = max(notes, key=notes.get)
    noter(pic - 20)
    noter(pic + 20)
    pic = max(notes, key=notes.get)
    G.log('Mise au point du primaire avant pointage', pic, {k: round(v, 1) for k, v in sorted(notes.items())})
    return pic


def choisir(g, G, cible, po, initial, ancien=None):
    """La zone pointée sert uniquement à amorcer la détection sur les images suivantes.
    ancien : (u, v, r) montré plus tôt, laissé à l'écran jusqu'au premier clic ; il n'est jamais validé une seconde fois."""
    g._amorces_points = getattr(g, "_amorces_points", {})
    g._amorces_points.pop(cible, None)
    f = g.flux
    if not f.centre_verrouille:
        raise ValueError('Centre du porte-oculaire non validé.')
    secondaire = cible == 'secondaire'
    nom = tr('Pointage du secondaire') if secondaire else tr('Pointage du primaire')
    bureau = G.bureau()
    x, y, cote = bureau.vue(2) if SCENE.active else bureau.vue()
    SCENE.legender(nom, nom, 'Loupe sous la souris')
    aide_rapport = not ancien and SUIVI.deja(cible)
    c = Cercle(cote, f.demi, initial)
    b = ancien or proposition(f, cible, f.centre)
    if b:
        c.proposer(*b)
    curseurs = G.F, G.E, G.GAIN, G.LUM
    avant = tuple(g.get(k) for k in curseurs)
    centre = f.centre_image()
    ctx = getattr(g, '_contextes_ocal', {}).get('secondaire_tissu' if secondaire else cible) if ancien else None
    try:
        # Montrer le meilleur essai disponible, même s'il n'était pas assez stable.
        essai = getattr(g, '_vue_pointage', {}).get(cible)
        if ctx:                     # ce bord a déjà sa mise au point et sa pose
            for k, v in zip(curseurs, (ctx.focus, ctx.exposition, ctx.gain, ctx.luminosite)):
                if v is not None:
                    g.put(k, v)
        elif essai:
            for k, v in zip(curseurs, essai[1]):
                g.put(k, v)
        else:
            nets = getattr(f, 'focus_nets', None)
            vu = nets.get(cible) if isinstance(nets, dict) else None
            g.put(G.F, vu or g.mo.amorce_focus(cible, 400 if secondaire else 300)[0])
            base = f.base()
            g.put(G.E, f.sombre(base) if secondaire else base)
        if not secondaire and not ctx:
            g.put(G.F, focus_primaire(g, G, centre, min(po, g.virtuel[G.R]), g.get(G.F)))
        while not g.events.empty():
            if g.events.get_nowait() == 'stop':
                raise G.Arret()
        g.ui.placer(*bureau.droite)
        aide = (tr('Secondaire') if secondaire else tr('Primaire')) + ' · ' + tr('Clique en haut, en bas, à gauche et à droite du bord. Clic droit pour annuler un point. Molette pour zoomer.')
        visible = False
        boutons = None
        reglages = tuple(g.get(k) for k in curseurs)
        n, depart = 0, reglages[0]
        while not G.ARRET.is_set():
            if f.centre_image() != centre or not f.centre_verrouille:
                raise ValueError('Centre du porte-oculaire non validé.')
            brute = f.image()
            capture_ocal.retenir(g, G, cible, brute, 'pointage', c.rayon, reglages)
            im = c.image(brute, centre, po, secondaire)
            cv2.imshow(nom, np.hstack((im, c.loupe(brute, centre))) if SCENE.active else im)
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
            mini = g.virtuel[G.R2] if ancien and secondaire else 100
            valide = c.pointe and mini < c.rayon < min(po, limite) and not (ancien and c.propose)
            SUIVI.manuel(cible, brute, reglages, f.origine() if hasattr(f,'origine') else (0,0), centre, c)
            if boutons != (len(c.points), valide):
                boutons = len(c.points), valide
                g.actions(**({'ok': 'C’est bon'} if valide else {**({'note': cible} if secondaire else {}), 'aide': aide_rapport}),
                          **({'non': 'Garder l’ancien cercle'} if ancien else {'net': 'Autre netteté', 'mesure': 'Réessayer', 'non': 'Annuler'}))
                if ancien and c.propose:
                    g.ui.msg(ANCIEN)
                elif valide:
                    g.ui.msg(PROPOSE if c.propose else 'Le cercle suit-il le bord ? Tu peux reprendre un point, puis valide.')
                elif len(c.points)<4:
                    g.ui.msg(aide)
                elif len(c.points)==4:
                    g.ui.msg('Pointage incertain. Ajoute un cinquième point sur un autre endroit du bord.')
                else:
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
            if ev == 'net':                 # bouton demande par l'utilisateur (02/01/2027), comme au porte-oculaire
                n += 1
                g.put(G.F, min(900, max(100, depart + (0, 40, -40, 80, -80)[n % 5])))
                reglages = tuple(g.get(k) for k in curseurs)
                c.oublier()
                boutons = None
            if not f.centre_verrouille or f.centre_image()!=centre:
                raise ValueError('Centre du porte-oculaire non validé.')
            if ev == 'ok' and valide and not c.glisse:      # jamais avant son accord (utilisateur, 25/12)
                g.ui.msg('Points reçus. Je vérifie le bord sur plusieurs images.')
                g._amorces_points[cible] = (centre, c.fit, reglages)
                SUIVI.manuel(cible, brute, reglages, f.origine() if hasattr(f,'origine') else (0,0), centre, c, True)
                capture_ocal.retenir(g, G, cible, brute, 'validation', c.rayon, reglages)
                return c.rayon
    finally:
        SUIVI.fin_point()
        try:
            cv2.destroyWindow(nom)
            cv2.waitKey(1)
        except cv2.error:
            pass
        g.actions()
        for k, v in zip(curseurs, avant):
            g.put(k, v)
    raise G.Arret()


def affiner_po(g, G, montre):
    """Le vrai bord tout pres du cercle montre (3 % au plus), a sa mise au point nette ; sinon le cercle montre, tel quel.
    Montre a la main sur une image un peu floue, il etait 2 % trop grand (utilisateur, 25/12)."""
    f, (x0, y0, r0) = g.flux, montre
    pose, depart = g.get(G.E), g.get(G.F)
    maxi = f.plages[G.E]['max']

    def lire():
        vus = []
        im = f.brute()
        for k in (.985, 1., 1.015):
            try:
                b, score, _ = bord_po(im, (x0, y0), k * r0 / 673)
            except (ValueError, np.linalg.LinAlgError):
                continue
            q = k * r0 / 673
            v = float(score), x0 + float(b[0]) * q, y0 + float(b[1]) * q, float(b[2]) * q
            if abs(v[3] / r0 - 1) < .03 and np.hypot(v[1] - x0, v[2] - y0) < .03 * r0:
                vus.append(v)
        return max(vus, default=None)
    essais = []
    for d in (0, -40, 40, -80, 80, -120, 120):
        for e in dict.fromkeys((pose, min(pose + 1, maxi))):
            if G.ARRET.is_set():
                raise G.Arret()
            foc = min(900, max(100, depart + d))
            g.put(G.F, foc)
            g.put(G.E, e)
            v = lire()
            if v:
                essais.append((v[0], foc, e))
    if essais:
        _, foc, e = max(essais)
        g.put(G.F, foc)
        g.put(G.E, e)
        v = [a[1:] for a in (lire() for _ in range(5)) if a]
        if len(v) >= 4 and np.ptp(v, axis=0).max() < 1.5:
            x, y, r = map(float, np.median(v, axis=0))
            f.focus_net_po = foc
            G.log('Porte-oculaire montre puis affine', [round(a, 1) for a in montre], [round(a, 1) for a in (x, y, r)], 'focus', foc)
            return x, y, r
    G.log('Porte-oculaire montre garde tel quel', [round(a, 1) for a in montre])
    return montre


CERCLE_PO = 'Le cercle vert suit-il le bord du porte-oculaire ? Valide, ou clique quatre points sur ce bord pour le refaire.'


def porte_oculaire(g, G, lu=None):
    """Le programme ne voit pas le bord du porte-oculaire avec certitude (254/1200, 24/12) : quatre clics dessus.
    Rend (x, y, r) en px du capteur, ou None si on annule. lu : cercle mesure, a faire confirmer une fois par telescope ;
    valide sans aucun clic, il est rendu tel quel (01/01)."""
    f = g.flux
    nom = tr('Pointage du porte-oculaire')
    bureau = G.bureau()
    x, y, cote = bureau.vue()
    im = f.brute()
    h, w = im.shape[:2]
    milieu, demi = (w / 2, h / 2), min(w, h) / 2
    c = Cercle(cote, demi, 0.)
    b = (lu[0] - milieu[0], lu[1] - milieu[1], lu[2]) if lu else proposition(f, 'po', milieu)
    if b:
        c.proposer(*b)
    curseurs = G.F, G.E, G.GAIN, G.LUM
    avant = tuple(g.get(k) for k in curseurs)
    vu = getattr(f, 'focus_nets', None)
    vu = avant[0] if lu else vu.get('po') if isinstance(vu, dict) else None         # la ou les methodes le voient net
    nettetes = [min(900, max(100, vu + d)) for d in (0, 60, 120, -60, -120)] if vu else (640, 740, 840, 440, 540)
    n, aide_rapport = 0, SUIVI.deja('po')
    try:
        g.put(G.E, f.sombre(f.base()))          # image brute, a la pose de l'image d'ouverture (01/01) : aucun traitement
        g.put(G.F, nettetes[n])
        reglages = tuple(g.get(k) for k in curseurs)
        g.ui.placer(*bureau.droite)
        aide = tr('Porte-oculaire : clique quatre points sur son grand bord rond, en haut, en bas, à gauche et à droite. Clic droit pour annuler un point.')
        boutons = None
        visible = False
        while not G.ARRET.is_set():
            s, m = c.echelle, c.milieu
            mat = np.array([[s, 0, m - s*milieu[0]], [0, s, m - s*milieu[1]]])
            brute = f.brute()
            SUIVI.manuel('po', brute, reglages, (0,0), milieu, c)
            vue = cv2.warpAffine(brute, mat, (cote, cote))
            for u, v in c.provisoire():
                cv2.circle(vue, (round(m+u*s), round(m+v*s)), 5, (60, 220, 255), 2, cv2.LINE_AA)
            valide = c.fit is not None and (c.propose or len(c.points) >= 4) and 200 < c.fit[2] < demi
            if valide:
                u, v, r = c.fit
                cv2.circle(vue, (round(m+u*s), round(m+v*s)), round(r*s), (80, 255, 75), 1, cv2.LINE_AA)
            cv2.imshow(nom, vue)
            if not visible:
                cv2.moveWindow(nom, x, y)
                cv2.setMouseCallback(nom, c.souris)
                G.devant(nom)
                visible = True
            cv2.waitKey(15)
            if cv2.getWindowProperty(nom, cv2.WND_PROP_VISIBLE) == 0:
                return None
            if boutons != (len(c.points), valide):
                boutons = len(c.points), valide
                if valide:
                    g.ui.msg(CERCLE_PO if c.propose else tr('Le cercle vert suit-il le bord ? Sinon, ajoute un cinquième point ou clique à droite.'))
                    g.actions(ok='C’est bon', mesure='Autre netteté', non='Annuler')
                else:
                    g.ui.msg(aide)
                    g.actions(mesure='Autre netteté', non='Annuler', note='po', aide=aide_rapport)
            try:
                ev = g.events.get_nowait()
            except queue.Empty:
                ev = None
            if ev == 'stop':
                raise G.Arret()
            if ev == 'non':
                return None
            if ev == 'mesure':
                n, aide_rapport, boutons = (n + 1) % len(nettetes), True, None
                g.put(G.F, nettetes[n])
                reglages = tuple(g.get(k) for k in curseurs)
            if ev == 'ok' and valide:
                SUIVI.manuel('po', brute, reglages, (0,0), milieu, c, True)
                if lu and c.propose:
                    return lu
                u, v, r = c.fit
                g.ui.msg('Points reçus. Je vérifie le bord sur plusieurs images.')
                g.actions()
                return affiner_po(g, G, (float(milieu[0] + u), float(milieu[1] + v), float(r)))
        raise G.Arret()
    finally:
        SUIVI.fin_point()
        try:
            cv2.destroyWindow(nom)
            cv2.waitKey(1)
        except cv2.error:
            pass
        g.actions()
        for k, v in zip(curseurs, avant):
            g.put(k, v)
