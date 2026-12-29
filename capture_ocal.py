"""Une trame OCAL en mémoire. Aucun accès au bureau et aucun envoi ici."""
import base64
import io
import json
from PIL import Image
from langue import tr


def retenir(g, G, cible, im, phase, rayon=None, reglages=None):
    """Le flux OpenCV fournit une nouvelle image à chaque lecture. Aucun dessin dessus."""
    ui = getattr(g, 'ui', None)
    if ui is None or im is None or cible not in ('po', 'secondaire', 'primaire'):
        return
    try:
        x, y = g.flux.centre_image()
        focus, expo, gain, lum = reglages or (g.get(k) for k in (G.F, G.E, G.GAIN, G.LUM))
        meta = dict(cible=cible, phase=phase, centre_image=[float(x), float(y)],
                    taille=[im.shape[1], im.shape[0]], focus=int(focus),
                    exposition=int(expo), gain=int(gain), luminosite=int(lum))
        if rayon is not None:
            meta['rayon_px'] = round(float(rayon), 2)
        ui.trame_ocal = im, meta
    except (ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        return


def retenir_echec(g, G, cible, im):
    """Image du bord que le controle n'arrive pas a lire : gardee pour le rapport tant que ce bord n'est pas relu."""
    ui = getattr(g, 'ui', None)
    if ui is None or im is None:
        return
    avant = getattr(ui, 'trame_ocal', None)
    retenir(g, G, cible, im, 'controle')
    nouvelle = getattr(ui, 'trame_ocal', None)
    if nouvelle is not avant:
        ui.trame_echec, ui.trame_ocal = nouvelle, avant


def oublier_echec(g, cible):
    ui = getattr(g, 'ui', None)
    trame = getattr(ui, 'trame_echec', None)
    if isinstance(trame, tuple) and trame[1]['cible'] == cible:
        ui.trame_echec = None


def conserver_png(dossier, trame):
    # Même cadrage que la mesure, sans réticule ni redimensionnement supplémentaire.
    import tempfile
    from pathlib import Path
    dest = dossier / 'donnees' / 'captures'
    dest.mkdir(parents=True, exist_ok=True)
    im, meta = trame
    with tempfile.NamedTemporaryFile(dir=dest, prefix='OCAL-' + meta['cible'] + '-', suffix='.png', delete=False) as f:
        Image.fromarray(im[:, :, ::-1]).save(f, 'PNG', compress_level=2)
        return Path(f.name)


def preparer(texte, trame, limite):
    """JPEG sans métadonnées. Le JSON doit tenir en entier dans le champ du formulaire."""
    im, meta = trame
    image = Image.fromarray(im[:, :, ::-1])
    rapport = json.loads(texte)
    for cote, qualite in ((960, 85), (800, 78), (640, 72), (512, 64), (400, 55), (320, 45), (240, 40)):
        image.thumbnail((cote, cote), Image.Resampling.LANCZOS)
        tampon = io.BytesIO()
        image.save(tampon, 'JPEG', quality=qualite, optimize=True)
        jpeg = tampon.getvalue()
        rapport['capture_ocal'] = dict(meta, jpeg_base64=base64.b64encode(jpeg).decode('ascii'))
        complet = json.dumps(rapport, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(complet.encode('utf8')) <= limite:
            return complet, jpeg
    return None


def choisir(parent, texte, trame, limite):
    """Aperçu du JPEG réellement proposé. Fermer annule aussi le rapport."""
    import tkinter as tk
    from PIL import ImageTk
    proposition = preparer(texte, trame, limite)
    if not proposition:
        from tkinter import messagebox
        return texte if messagebox.askyesno(tr('Rapport OCAL'), tr('Image trop volumineuse. Envoyer les mesures seules ?'),
                                            parent=parent, default='no') else None
    complet, jpeg = proposition
    vue = Image.open(io.BytesIO(jpeg))
    vue.thumbnail((430, max(96, parent.winfo_screenheight()-345)))
    fen = tk.Toplevel(parent, bg='#101b2b')
    try:
        fen.title(tr('Rapport OCAL'))
        fen.transient(parent)
        fen.attributes('-topmost', True)
        photo = ImageTk.PhotoImage(vue, master=fen)
        tk.Label(fen, image=photo, bd=0).pack(padx=12, pady=10)
        tk.Label(fen, text=tr('Vérifie les reflets. En envoyant cet aperçu, tu gardes aussi le PNG sans perte dans donnees/captures. Le PNG reste sur ton PC.'),
                 wraplength=355, bg='#101b2b', fg='white', pady=6).pack()
        reponse = None
        def fin(valeur):
            nonlocal reponse
            reponse = valeur
            fen.destroy()
        for libelle, valeur in [(tr('Envoyer avec l’image'), complet), (tr('Mesures seules'), texte), (tr('Annuler'), None)]:
            tk.Button(fen, text=libelle, command=lambda v=valeur: fin(v), relief='flat', pady=6,
                      bg='#64e0c3' if valeur == complet else '#253957',
                      fg='#101b2b' if valeur == complet else 'white').pack(fill='x', padx=12, pady=4)
        fen.bind('<Escape>', lambda e: fin(None))
        fen.wait_visibility()
        fen.grab_set()
        fen.wait_window()
        return reponse
    finally:
        if fen.winfo_exists():
            fen.destroy()
