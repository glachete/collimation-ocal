# -*- coding: utf-8 -*-
"""Pilotage d'OcalQt (collimateur electronique OCAL) : curseurs, cases a cocher, boutons, et capture de l'image.

Chaque reglage est designe par "section/libelle", comme dans l'interface :
  "Camera Parameters/Focus"    mise au point motorisee (100..900 pour la camera)
  "Camera Parameters/Exposure" exposition (-13..-1 : puissance de 2 en secondes, -7 = 1/128 s)
  "Center Settings/X", "/Y"    decalage du centre de tous les cercles (-20..20)
  "Circle 1 Settings/Radius"   rayon du cercle exterieur (pixels du capteur 4000 x 3000)
On regle le champ numerique (et non le curseur) : il est dans la vraie unite.

  python ocalqt.py liste                 tous les reglages et leurs valeurs
  python ocalqt.py lire "Camera Parameters/Focus"
  python ocalqt.py regler "Camera Parameters/Focus" 600
  python ocalqt.py capture image.png     image affichee (meme si la fenetre est cachee)
"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes
import numpy as np
import uiautomation as auto

import installation
auto.SetGlobalSearchTimeout(2)


def fenetre(lancer=True):
    w = auto.WindowControl(searchDepth=1, Name="OCAL")
    if w.Exists(0.5):
        return w
    if not lancer:
        return None
    exe = installation.ocalqt()
    if exe is None:
        raise RuntimeError("OcalQt est introuvable sur ce PC : lance « Installer Collimation ».")
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    if not w.Exists(20):
        raise RuntimeError("OcalQt ne s'ouvre pas")
    return w


def _walk(c, depth=0):
    yield c, depth
    for ch in c.GetChildren():
        yield from _walk(ch, depth + 1)


def reglages(w=None):
    """{ "section/libelle": controle } pour les champs numeriques, cases a cocher et boutons."""
    w = w or fenetre()
    out, vus = {}, {}
    for c, _ in _walk(w):
        t = c.ControlTypeName
        if t not in ("SpinnerControl", "CheckBoxControl", "ButtonControl", "ComboBoxControl"):
            continue
        if t == "SpinnerControl":
            g = c.GetParentControl(); s = g.GetParentControl() if g else None
            k = "%s/%s" % (s.Name if s else "?", g.Name if g else "?")
        else:
            s = c.GetParentControl()
            while s and s.ControlTypeName == "GroupControl" and not s.Name:
                s = s.GetParentControl()
            k = "%s/%s" % (s.Name if s else "?", c.Name)
        n = vus.get(k, 0); vus[k] = n + 1
        out[k if n == 0 else "%s#%d" % (k, n)] = c
    return out


def lire(nom, r=None):
    c = (r or reglages())[nom]
    if c.ControlTypeName == "SpinnerControl":
        return c.GetRangeValuePattern().Value
    if c.ControlTypeName == "CheckBoxControl":
        return c.GetTogglePattern().ToggleState == 1
    return c.Name


def regler(nom, valeur, r=None, attente=0.3):
    c = (r or reglages())[nom]
    if c.ControlTypeName == "SpinnerControl":
        p = c.GetRangeValuePattern()
        v = max(p.Minimum, min(p.Maximum, float(valeur)))
        p.SetValue(v)
    elif c.ControlTypeName == "CheckBoxControl":
        if (c.GetTogglePattern().ToggleState == 1) != bool(valeur):
            c.GetTogglePattern().Toggle()
    elif c.ControlTypeName == "ButtonControl":
        c.GetInvokePattern().Invoke()
    time.sleep(attente)
    return lire(nom, r) if c.ControlTypeName != "ButtonControl" else None


# --- Capture de la zone d'image, meme si la fenetre est recouverte (PrintWindow) -----------------
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.SetProcessDPIAware()
H = ctypes.c_void_p
user32.GetWindowDC.restype = H; user32.GetWindowDC.argtypes = [H]
user32.ReleaseDC.argtypes = [H, H]
user32.PrintWindow.argtypes = [H, H, wintypes.UINT]
user32.GetWindowRect.argtypes = [H, ctypes.POINTER(wintypes.RECT)]
gdi32.CreateCompatibleDC.restype = H; gdi32.CreateCompatibleDC.argtypes = [H]
gdi32.CreateCompatibleBitmap.restype = H; gdi32.CreateCompatibleBitmap.argtypes = [H, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = H; gdi32.SelectObject.argtypes = [H, H]
gdi32.DeleteObject.argtypes = [H]; gdi32.DeleteDC.argtypes = [H]
gdi32.GetDIBits.argtypes = [H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def _printwindow(hwnd):
    r = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd); mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h); gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)                      # 2 = PW_RENDERFULLCONTENT
    bi = BITMAPINFOHEADER(); bi.biSize = ctypes.sizeof(bi); bi.biWidth = w; bi.biHeight = -h
    bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(hwnd, hdc)
    img = np.frombuffer(buf, np.uint8).reshape(h, w, 4)[:, :, :3].copy()   # BGR
    return img, (r.left, r.top)


def image(w=None, plein_ecran=True):
    """Image affichee par OcalQt (BGR), avec ses cercles dessines par-dessus."""
    w = w or fenetre()
    # Garder le plein écran pour les anciens outils. Le panneau visuel mesure
    # sa propre échelle sur le cercle vert et utilise la zone de gauche.
    if plein_ecran and not user32.IsZoomed(H(w.NativeWindowHandle)):
        w.Maximize(); time.sleep(.8)
    view = w.Control(searchDepth=4, AutomationId="QApplication.MainWindow.AppRoot.QWidget.ImageView")
    img, (x0, y0) = _printwindow(w.NativeWindowHandle)
    b = view.BoundingRectangle
    return img[b.top - y0:b.bottom - y0, b.left - x0:b.right - x0]


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "liste":
        r = reglages()
        for k in r:
            try: print("%-45s %s" % (k, lire(k, r)))
            except Exception as e: print("%-45s ?" % k)
    elif a and a[0] == "lire":
        print(lire(a[1]))
    elif a and a[0] == "regler":
        print(regler(a[1], a[2]))
    elif a and a[0] == "capture":
        import cv2
        im = image(); cv2.imwrite(a[1], im); print(im.shape)
    else:
        print(__doc__)
