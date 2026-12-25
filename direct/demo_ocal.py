"""Deux fenêtres sur mesures fictives. Aucun périphérique ni réglage de séance."""
import queue
import time

import cv2
import numpy as np

from disposition import bureau
from guidage import Panneau
from parcours_ocal import etapes
from telescope import marges

EXEMPLE = {'focale': 1200., 'diametre': 200.}
import reflet_ocal as RO
import langue
from langue import tr
import vue_vis as VV
from scene import SCENE

TITRE = 'OCAL   |   SIMULATION   -   aucune vis a tourner'
CENTRE = (500, 500)
AXES = {'A': (-1, 21), 'B': (18, -11), 'C': (-18, -10)}
SCENES = [
    ((9, -7), (-8, 7), None, 'Observe les espaces autour du secondaire dans le vert.'),
    ((9, -7), (-1, 1), None, 'Le disque clair doit rentrer dans le cercle rouge.'),
    ((1, -2), (-1, 1), None, 'Exemple de trois axes après le test A B C. Les valeurs sont fictives.'),
    ((1, -2), (-1, 1), (4, -3), 'Le reflet est encore décalé dans le bleu.'),
    ((1, -2), (-1, 1), (1, 0), 'Essaie la molette sur l’araignée à gauche, puis confirme.'),
    ((1, -2), (-1, 1), (1, 0), 'Contrôle final simulé réussi.'),
]


def dessiner(i):
    disque, bord, reflet, _ = SCENES[i]
    im = np.full((1000,1000,3), (72,66,61), np.uint8)
    for (x,y), r, couleur in [(bord,421,(30,25,20)), (disque,367,(196,191,180))]:
        cv2.circle(im, (500+x,500-y), r, couleur, -1, cv2.LINE_AA)
    cv2.line(im,(500,135),(500,865),(22,18,14),5)
    cv2.line(im,(135,500),(865,500),(22,18,14),5)
    cv2.circle(im,CENTRE,49,(40,35,30),-1)
    x,y = reflet or (0,0)
    cv2.circle(im,(500+x,500-y),23,(48,55,175),-1,cv2.LINE_AA)
    vx,vy,cote = bureau().vue(2 if reflet else 1)
    gauche = RO.Vue(CENTRE,421,367,cote)
    gauche.poser(im)
    if i == 2:
        vue = VV.dessiner(im,CENTRE,'secondaire','ABC',AXES,message='Exemple simulé  ·  Aucune vis à tourner')
        vue = cv2.resize(vue,(cote,cote),interpolation=cv2.INTER_AREA)
        return vx,vy,lambda:vue,None
    if reflet:
        droite = RO.gros_plan(im,CENTRE,(*CENTRE,49),23,cote)
        return vx,vy,lambda:np.hstack((gauche.image(),droite)),gauche.souris
    return vx,vy,gauche.image,None


def jouer(ui, delai=3.):
    i = 0
    SCENE.legender(tr(TITRE), 'Araignée et réticule', 'Reflet de l’OCAL')
    titre = tr(TITRE)                   # nom de la fenetre, garde jusqu'au bout
    try:
        while True:
            disque, bord, reflet, message = SCENES[i]
            ui.etapes([('Centre', '0,9 px', True)] + etapes(disque,bord,marges(EXEMPLE),reflet,i == 5))
            ui.msg('DÉMO  ·  ' + message)
            ui.vis([('Vis %s   %.0f px   vue' % (n,np.hypot(*a)),True) for n,a in AXES.items()] if i == 2 else [])
            ui.actions(**{4:dict(ok='Réticule aligné'),5:dict(ok='Rejouer')}.get(i,{}))
            vx,vy,image,souris = dessiner(i)
            cv2.imshow(titre,image())
            cv2.moveWindow(titre,vx,vy)
            cv2.setMouseCallback(titre,souris or (lambda *a: None))
            depart, langue_vue = time.monotonic(), langue.active()
            while True:
                if cv2.waitKey(40) == 27 or cv2.getWindowProperty(titre,cv2.WND_PROP_VISIBLE) < 1:
                    return
                if souris:
                    cv2.imshow(titre,image())
                try:
                    ev = ui.events.get_nowait()
                except queue.Empty:
                    ev = None
                if langue_vue != langue.active():       # l'exemple des axes est redessine dans l'autre langue
                    langue_vue = langue.active()
                    image, souris = dessiner(i)[2:]
                    cv2.imshow(titre, image())
                    cv2.setMouseCallback(titre, souris or (lambda *a: None))
                if ev == 'stop':
                    return
                if (i < 4 and time.monotonic()-depart >= delai) or (i >= 4 and ev == 'ok'):
                    i = (i+1) % len(SCENES)
                    break
    finally:
        cv2.destroyAllWindows()
        ui.fin()


if __name__ == '__main__':
    panneau = Panneau(queue.Queue(), demo=True)
    panneau.start()
    panneau.pret.wait(5)
    jouer(panneau)
    panneau.join(timeout=2)
