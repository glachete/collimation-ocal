"""Centrage de l'OCAL controle par rotation : 0, 90, 180, 270 degres et retour (essai du 13/12, demande de utilisateur du 18/12,
propose une fois par telescope).

On tourne l'OCAL dans le porte-oculaire et on mesure le bord du porte-oculaire a chaque position. Le centre vu decrit un
petit cercle autour de l'axe de rotation : c = C + R(angle)(c0 - C). C doit tomber sur le Center Code. Le retour a la
position de depart donne la fidelite de la mise en place. Rien n'est corrige : c'est un controle."""
import cv2
import numpy as np

import donnees
import tailles

FICHIER = donnees.fichier('rotation.json')
TOURS = 4                   # quarts de tour apres la position de depart
MARGE = 5.                  # px, marge de travail de utilisateur ; 2,7 px mesures sur son OCAL le 13/12
FERMETURE = 3.              # px ; 0,7 a 1,2 px mesures le 13/12 en remettant l'OCAL en place
TOL_ANGLE = 25.             # degres, un quart de tour a la main
REFUS = 3                   # refus de suite avant de proposer de passer (utilisateur, 01/01)
IMMOBILE = 10.              # degres ; au-dessous, l'OCAL n'a pas ete tourne
PAS_TOURNE = 'L’OCAL n’a pas tourné.'
REPRENDRE = 'Sens inverse ou geste trop grand : on reprend du début.'


def fait():
    d = donnees.lire(FICHIER, {})
    return d.get(tailles.cle()) if isinstance(d, dict) else None


def garder(bilan):
    d = donnees.lire(FICHIER, {})
    d = d if isinstance(d, dict) else {}
    d[tailles.cle()] = bilan
    donnees.ecrire(FICHIER, d)


def _anneau(im, centre, rayon):
    """Image deroulee en angle, hors reflet central, contraste centre par couronne."""
    g = im.astype('f')
    g = cv2.GaussianBlur(g.mean(axis=2) if g.ndim == 3 else g, (0, 0), max(.8, rayon / 170))
    p = cv2.warpPolar(g, (200, 720), tuple(map(float, centre)), float(rayon * .95), cv2.INTER_LINEAR)[:, 50:]
    p = np.log1p(np.maximum(p, 0))
    return p - p.mean(axis=0)


def angle(avant, apres, rayon):
    """Rotation de l'image entre deux (image, centre) : (degres entre -180 et 180, ressemblance de 0 a 1)."""
    a, b = (_anneau(im, c, rayon) for im, c in (avant, apres))
    c = np.fft.irfft(np.conj(np.fft.rfft(a, axis=0)) * np.fft.rfft(b, axis=0), n=720, axis=0).sum(axis=1)
    c /= np.sqrt((a**2).sum() * (b**2).sum()) + 1e-9
    k = int(c.argmax())
    g, m, d = c[k - 1], c[k], c[(k + 1) % 720]
    v = (k + .5 * (g - d) / min(g - 2 * m + d, -1e-9)) / 2
    return float((v + 180) % 360 - 180), float(m)


def quart_de_tour(precedent, total, k, sens):
    """Phrase si le geste n'est pas le k-ieme quart de tour attendu, sinon None. total : angle depuis le depart.
    Elle dit ce qui reste a tourner : un quart de tour de plus garderait la meme erreur (01/01). Un angle se lit a un tour
    pres : sens inverse ou geste trop grand, on ne devine pas, REPRENDRE depuis la position de depart (Codex, 01/01)."""
    reste = (90 * k - sens * total + 180) % 360 - 180      # > 0 : pas assez tourne
    if abs(reste) <= TOL_ANGLE:
        return None
    pas = sens * ((total - precedent + 180) % 360 - 180)
    if abs(pas) < IMMOBILE:
        return PAS_TOURNE
    if pas < 0 or not -45 <= reste <= 110:
        return REPRENDRE
    return 'Rotation vue : %d°. ' % round(pas) + (
        'Tourne encore d’environ %d°, dans le même sens.' if reste > 0 else 'Reviens en arrière d’environ %d°.') % round(abs(reste))


def axe(centres, angles):
    """Axe de rotation vu sur le capteur, residu (px). centres : positions mesurees ; angles en degres."""
    A, b = [], []
    for (x, y), t in zip(centres, np.deg2rad(angles)):
        R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
        A.append(np.hstack((np.eye(2) - R, R)))
        b.append((x, y))
    A, b = np.vstack(A), np.ravel(b)
    q = np.linalg.lstsq(A, b, rcond=None)[0]
    return tuple(map(float, q[:2])), float(np.sqrt(np.mean((A @ q - b)**2)))


def bilan(centres, angles, code):
    c, residu = axe(centres, angles)
    d = float(np.hypot(c[0] - code[0], c[1] - code[1]))
    f = float(np.hypot(*np.subtract(centres[-1], centres[0])))
    return {'ecart': round(d, 2), 'fermeture': round(f, 2), 'residu': round(residu, 2),
            'axe': [round(v, 2) for v in c], 'ok': bool(d <= MARGE and f <= FERMETURE), 'fiable': bool(f <= FERMETURE)}


def phrase(b):
    n = ('%.1f' % b['ecart']).replace('.', ',')
    if not b['fiable']:
        return 'L’OCAL ne revient pas à sa place (%s px). Enfonce-le et serre-le toujours pareil, puis refais le test.' % (
            '%.1f' % b['fermeture']).replace('.', ',')
    if b['ok']:
        return 'Centrage confirmé : %s px entre l’axe de rotation et le Center Code.' % n
    return 'Écart de %s px avec le Center Code. Vérifie qu’il correspond à ton OCAL. Je ne change rien.' % n
