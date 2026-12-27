"""Repères des vis OCAL. Lecture seule, aucune écriture des réglages."""
import math,sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
import systeme  # sous Linux, remplace ocalqt
import ocalqt as o
import trois_vis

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

def run():
    import win32gui as gui
    root=tk.Tk();root.withdraw();root.title('Repères OCAL')
    w=o.fenetre(False)
    if not w:
        messagebox.showinfo('Repères OCAL','Ouvre OcalQt puis relance les repères.');return
    hwnd=w.NativeWindowHandle
    view=w.Control(searchDepth=4,AutomationId='QApplication.MainWindow.AppRoot.QWidget.ImageView')
    regs=o.reglages(w)
    root.attributes('-topmost',True);root.resizable(False,False)
    f0,k0=charger()
    flip=tk.BooleanVar(value=f0);known=tk.BooleanVar(value=k0);angle=tk.IntVar(value=0)
    def swap():
        flip.set(not flip.get());known.set(False);enregistrer(flip.get(),known.get())
    labels={}
    for k,color in zip('ABC',['#ffdf67','#63e6ff','#f3a5ff']):
        win=tk.Toplevel(root);win.withdraw();win.overrideredirect(True);win.attributes('-topmost',True)
        label=tk.Label(win,bg='#101b2c',fg=color,font=('Segoe UI',15,'bold'),padx=6,pady=0,highlightthickness=1,highlightbackground=color)
        label.pack()
        labels[k]=(win,label)
    tk.Button(root,text='Inverser B / C',command=swap).pack(side='left')
    tk.Checkbutton(root,text='Sens confirmé',variable=known,command=lambda:enregistrer(flip.get(),known.get())).pack(side='left')
    tk.Button(root,text='Fermer',command=root.destroy).pack(side='left')
    root.update_idletasks()
    b=view.BoundingRectangle
    root.geometry('%+d%+d'%(b.left+35,b.bottom-root.winfo_reqheight()-48))
    def tick():
        if not gui.IsWindow(hwnd):root.destroy();return
        fg=gui.GetForegroundWindow()
        visible=not gui.IsIconic(hwnd) and gui.IsWindowVisible(hwnd) and (fg==hwnd or gui.GetWindowText(fg) in TITRES)
        if not visible:
            for win,_ in labels.values():win.withdraw()
            root.attributes('-topmost',False)
        else:
            root.attributes('-topmost',True)
            b=view.BoundingRectangle
            width,height=b.right-b.left,b.bottom-b.top
            zoom=o.lire('Camera Parameters/Zoom',regs)
            radius=max(60,min(height*.34,width*.30,min(width/4000,height/3000)*zoom*167))
            f,c,noms=trois_vis.places(flip.get(),known.get())
            for k,x,y in points(b.left+width/2,b.top+height/2+radius*.09,radius,f,angle.get()):
                win,label=labels[k];label.config(text=noms.get(k,k)+(' ?' if k!='A' and not c else ''))
                win.update_idletasks()
                win.geometry('%+d%+d'%(x-win.winfo_reqwidth()//2,y-win.winfo_reqheight()//2))
                win.deiconify()
        root.after(450,tick)
    root.bind('<Escape>',lambda e:root.destroy())
    tick();root.mainloop()
if __name__=='__main__':
    try:run()
    except Exception as exc:messagebox.showerror('Repères OCAL',str(exc))
