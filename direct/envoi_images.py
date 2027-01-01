"""Envoi du journal et des images, découpés, dans le formulaire Google « Diagnostic OCAL » de utilisateur. Sans compte.
Un envoi coupé reprend où il en était."""
import base64
import hashlib
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

FORMULAIRE = 'https://docs.google.com/forms/d/e/1FAIpQLSdd_cfKgzNt0FAKOKs59_nv6kVCn9a09RgtYFvffx4mly9L2g/formResponse'
CHAMP = 'entry.1475528652'
TAILLE = 29900                 # au-delà de 30 000 caractères par message, Google refuse (mesuré le 24/12)
ENSEMBLE = 4


def _certificats():
    """Le Python de python.org sur Mac arrive sans certificats : ceux de certifi, s'il est là."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        return None


def poster(texte):
    corps = urllib.parse.urlencode({CHAMP: texte}).encode()
    with urllib.request.urlopen(urllib.request.Request(FORMULAIRE, corps), timeout=60, context=_certificats()) as r:
        return r.status == 200 and '/formResponse' in r.url


def morceaux(z):
    """Chaque morceau se suffit : nom de l'envoi, rang, total, empreinte, données."""
    d = z.read_bytes()
    t = base64.urlsafe_b64encode(d).decode()
    ident, n = hashlib.sha256(d).hexdigest()[:10], TAILLE - 100
    total = -(-len(t) // n)
    return ident, ['OCALDIAG1|%s|%d|%d|%s|%s' % (ident, i, total, hashlib.sha256(t[i * n:(i + 1) * n].encode()).hexdigest()[:8],
                                                  t[i * n:(i + 1) * n]) for i in range(total)]


def recomposer(cellules):
    """Inverse de morceaux : {identifiant: octets du ZIP, ou liste des rangs manquants}."""
    par = {}
    for c in cellules:
        if isinstance(c, str) and c.startswith('OCALDIAG1|'):
            _, ident, i, total, h, t = c.split('|', 5)
            if hashlib.sha256(t.encode()).hexdigest()[:8] == h:
                par.setdefault((ident, int(total)), {})[int(i)] = t
    out = {}
    for (ident, total), m in par.items():
        manque = [i for i in range(total) if i not in m]
        out[ident] = manque or base64.urlsafe_b64decode(''.join(m[i] for i in range(total)))
    return out


def _essayer(texte):
    try:
        return poster(texte)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print('Envoi', exc)
        return False


def envoyer(z, dire, stop=lambda: None, attente=3.):
    """True si tout est parti. False si Internet manque ou si Google refuse : relancer reprend la suite."""
    ident, m = morceaux(z)
    memoire = z.with_suffix('.envoi.json')
    try:
        fait = json.loads(memoire.read_text(encoding='utf8'))
        fait = set(fait['fait']) if fait['ident'] == ident else set()
    except (OSError, ValueError, KeyError):
        fait = set()
    rates = 0
    with ThreadPoolExecutor(ENSEMBLE) as equipe:
        while len(fait) < len(m):
            stop()
            dire('Envoi des images et du journal : %d %%. Laisse la fenêtre ouverte.' % (100 * len(fait) / len(m)), len(fait) / len(m))
            lot = [i for i in range(len(m)) if i not in fait][:ENSEMBLE * 2]
            partis = [i for i, ok in zip(lot, equipe.map(_essayer, [m[i] for i in lot])) if ok]
            fait.update(partis)
            memoire.write_text(json.dumps(dict(ident=ident, fait=sorted(fait))), encoding='utf8')
            rates = 0 if partis else rates + 1
            if rates == 4:
                return False
            if len(partis) < len(lot):
                time.sleep(attente * (rates + 1))
    dire('Envoi terminé', 1.)
    return True
