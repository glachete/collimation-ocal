"""Repères des vis OCAL. Lecture seule, aucune écriture des réglages."""
import math,sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
import systeme  # sous Linux, remplace ocalqt

CONFIG=__import__('donnees').fichier('reperes.json')
TITRES=('Repères OCAL','Guidage OCAL','Collimation OCAL','OCAL Collimation')

def charger():
    import json
    try:
        d=json.loads(CONFIG.read_text(encoding='utf8'))
        return bool(d.get('flip',False)),bool(d.get('known',True))
    except (OSError,ValueError): return False,True

def enregistrer(flip,known):
    import json
    CONFIG.write_text(json.dumps({'flip':flip,'known':known}),encoding='utf8')

def points(x,y,r,flip,angle):
    for name,degrees in [('A',0),('B',-120 if flip else 120),('C',120 if flip else -120)]:
        t=math.radians(degrees+angle)
        yield name,round(x+r*math.sin(t)),round(y-r*math.cos(t))

