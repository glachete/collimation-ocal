# -*- coding: utf-8 -*-
"""Proprietes reelles de la camera, lues directement dans le pilote DirectShow (IAMVideoProcAmp, IAMCameraControl) :
plage, pas, valeur par defaut, mode automatique possible, valeur et mode actuels. Ecriture possible, avec relecture.

  python proprietes.py            liste (lecture seule)
"""
import ctypes, sys
from ctypes import HRESULT, POINTER, byref, c_long, c_ulong, c_void_p
import comtypes
from comtypes import GUID, IUnknown, COMMETHOD
from comtypes.automation import VARIANT

CLSID_SystemDeviceEnum = GUID("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")
CLSID_VideoInputDeviceCategory = GUID("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")


class IPropertyBag(IUnknown):
    _iid_ = GUID("{55272A00-42CB-11CE-8135-00AA004BB851}")
    _methods_ = [COMMETHOD([], HRESULT, "Read", (["in"], ctypes.c_wchar_p, "name"), (["in", "out"], POINTER(VARIANT), "var"),
                           (["in"], c_void_p, "log")),
                 COMMETHOD([], HRESULT, "Write", (["in"], ctypes.c_wchar_p, "name"), (["in"], POINTER(VARIANT), "var"))]


class IMoniker(IUnknown):
    _iid_ = GUID("{0000000F-0000-0000-C000-000000000046}")
    _methods_ = [COMMETHOD([], HRESULT, "GetClassID", (["out"], POINTER(GUID), "c")),
                 COMMETHOD([], HRESULT, "IsDirty"),
                 COMMETHOD([], HRESULT, "Load", (["in"], c_void_p, "s")),
                 COMMETHOD([], HRESULT, "Save", (["in"], c_void_p, "s"), (["in"], c_long, "d")),
                 COMMETHOD([], HRESULT, "GetSizeMax", (["out"], POINTER(ctypes.c_ulonglong), "n")),
                 COMMETHOD([], HRESULT, "BindToObject", (["in"], c_void_p, "bc"), (["in"], c_void_p, "left"),
                           (["in"], POINTER(GUID), "riid"), (["out"], POINTER(POINTER(IUnknown)), "obj")),
                 COMMETHOD([], HRESULT, "BindToStorage", (["in"], c_void_p, "bc"), (["in"], c_void_p, "left"),
                           (["in"], POINTER(GUID), "riid"), (["out"], POINTER(POINTER(IUnknown)), "obj"))]


class IEnumMoniker(IUnknown):
    _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
    _methods_ = [COMMETHOD([], HRESULT, "Next", (["in"], c_ulong, "n"), (["out"], POINTER(POINTER(IMoniker)), "m"),
                           (["out"], POINTER(c_ulong), "got"))]


class ICreateDevEnum(IUnknown):
    _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
    _methods_ = [COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], POINTER(GUID), "cat"),
                           (["out"], POINTER(POINTER(IEnumMoniker)), "e"), (["in"], c_ulong, "flags"))]


def _amprop(nom, iid):
    return type(nom, (IUnknown,), {"_iid_": GUID(iid), "_methods_": [
        COMMETHOD([], HRESULT, "GetRange", (["in"], c_long, "p"), (["out"], POINTER(c_long), "mn"), (["out"], POINTER(c_long), "mx"),
                  (["out"], POINTER(c_long), "pas"), (["out"], POINTER(c_long), "defaut"), (["out"], POINTER(c_long), "caps")),
        COMMETHOD([], HRESULT, "Set", (["in"], c_long, "p"), (["in"], c_long, "v"), (["in"], c_long, "flags")),
        COMMETHOD([], HRESULT, "Get", (["in"], c_long, "p"), (["out"], POINTER(c_long), "v"), (["out"], POINTER(c_long), "flags"))]})


IAMVideoProcAmp = _amprop("IAMVideoProcAmp", "{C6E13360-30AC-11d0-A18C-00A0C9118956}")
IAMCameraControl = _amprop("IAMCameraControl", "{C6E13370-30AC-11d0-A18C-00A0C9118956}")
PROCAMP = ["Brightness", "Contrast", "Hue", "Saturation", "Sharpness", "Gamma", "ColorEnable", "WhiteBalance",
           "BacklightCompensation", "Gain"]
CAMCTRL = ["Pan", "Tilt", "Roll", "Zoom", "Exposure", "Iris", "Focus"]
AUTO, MANUEL = 1, 2


def peripheriques():
    """[(index DirectShow, nom, IUnknown du filtre)] dans l'ordre utilise par OpenCV (CAP_DSHOW)."""
    comtypes.CoInitialize()
    de = comtypes.CoCreateInstance(CLSID_SystemDeviceEnum, interface=ICreateDevEnum)
    en = de.CreateClassEnumerator(byref(CLSID_VideoInputDeviceCategory), 0)
    res, i = [], 0
    while True:
        try:
            m, got = en.Next(1)
        except comtypes.COMError:
            break
        if not got:
            break
        bag = m.BindToStorage(None, None, byref(IPropertyBag._iid_)).QueryInterface(IPropertyBag)
        nom = bag.Read("FriendlyName", VARIANT(), None)
        nom = getattr(nom, "value", nom)
        try:
            filtre = m.BindToObject(None, None, byref(IUnknown._iid_))
        except comtypes.COMError as exc:           # OCAL debranche ou rebranche a cet instant (01/01)
            raise RuntimeError('Camera indisponible pendant le branchement : %s' % nom) from exc
        res.append((i, nom, filtre)); i += 1
    return res


def noms():
    """Noms des cameras branchees, sans en ouvrir aucune."""
    comtypes.CoInitialize()
    de = comtypes.CoCreateInstance(CLSID_SystemDeviceEnum, interface=ICreateDevEnum)
    en = de.CreateClassEnumerator(byref(CLSID_VideoInputDeviceCategory), 0)
    res = []
    while en:
        try:
            m, got = en.Next(1)
        except comtypes.COMError:
            break
        if not got:
            break
        bag = m.BindToStorage(None, None, byref(IPropertyBag._iid_)).QueryInterface(IPropertyBag)
        n = bag.Read("FriendlyName", VARIANT(), None)
        res.append(getattr(n, "value", n))
    return res


class Proprietes:
    def __init__(self, nom="ocal4.1"):
        for i, n, f in peripheriques():
            if n == nom:
                self.index, self.filtre = i, f
                break
        else:
            raise RuntimeError("camera %s introuvable" % nom)
        self.amp = self.filtre.QueryInterface(IAMVideoProcAmp)
        self.ctl = self.filtre.QueryInterface(IAMCameraControl)

    def _ou(self, nom):
        return (self.amp, PROCAMP.index(nom)) if nom in PROCAMP else (self.ctl, CAMCTRL.index(nom))

    def plage(self, nom):
        itf, p = self._ou(nom)
        mn, mx, pas, d, caps = itf.GetRange(p)
        return {"min": mn, "max": mx, "pas": pas, "defaut": d, "auto_possible": bool(caps & AUTO), "manuel_possible": bool(caps & MANUEL)}

    def lire(self, nom):
        itf, p = self._ou(nom)
        v, fl = itf.Get(p)
        return v, ("auto" if fl & AUTO else "manuel")

    def ecrire(self, nom, valeur=None, auto=False):
        itf, p = self._ou(nom)
        if valeur is None:
            valeur = self.lire(nom)[0]
        itf.Set(p, int(valeur), AUTO if auto else MANUEL)
        return self.lire(nom)

    def tout(self):
        res = {}
        for nom in PROCAMP + CAMCTRL:
            try:
                d = self.plage(nom)
            except comtypes.COMError:
                continue                        # propriete non geree par la camera
            try:
                d["valeur"], d["mode"] = self.lire(nom)
            except comtypes.COMError as e:
                d["valeur"], d["mode"] = None, "illisible"
            res[nom] = d
        return res


if __name__ == "__main__":
    for i, n, _ in peripheriques():
        print("peripherique DirectShow %d : %s" % (i, n))
    p = Proprietes()
    print("\nocal4.1 = index %d" % p.index)
    print("%-22s %7s %7s %5s %7s  %-6s %-6s %8s %s" % ("propriete", "min", "max", "pas", "defaut", "auto?", "manu?", "valeur", "mode"))
    for k, d in p.tout().items():
        print("%-22s %7d %7d %5d %7d  %-6s %-6s %8s %s" % (k, d["min"], d["max"], d["pas"], d["defaut"], d["auto_possible"],
                                                     d["manuel_possible"], d["valeur"], d["mode"]))
