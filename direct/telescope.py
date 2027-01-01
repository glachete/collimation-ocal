"""Telescope utilise : focale F et diametre D (mm), d'ou les marges en pixels (demande de utilisateur, 16/12).

Echelle de l'OCAL : 1 px vu a la distance d vaut d x RAD_PX. C'est une constante de la camera (OCAL 4), pas du telescope :
un bord de 178 mm place a 1650 mm est lu a 367 px.
- Primaire : erreur d'axe admise au foyer 0,005 x (F/D)^3 mm, regle usuelle en planetaire. L'OCAL etant au foyer, son
  reflet se decale de deux fois l'erreur : 1 px = F x RAD_PX / 2 mm.
- Disque clair : tolerance de rotation, inversement proportionnelle a F/D.
- Position du secondaire : 5 px, decision de utilisateur, gardee telle quelle.
"""
import json
import re
import donnees

FICHIER = donnees.fichier('telescope.json')
NEUTRE = {'focale': 1200., 'diametre': 200.}     # affichage avant la saisie ; aucune mesure ne part de la (renseigne())
RAD_PX = 178. / 367. / 1650.
AFFINER = .4
VU = {'2': .9, '4': 1.05}       # primaire vu / calcule avec F et D, par modele d'OCAL (envois recus le 25/12) ; OCAL 3 jamais mesure
ECART_DIMENSIONS = .1
DISQUE = 23.2           # px x F/D : 5 px a f/4,6 (choix de utilisateur)
FIN = {'disque': 1., 'position': 1., 'primaire': .5}   # px : en dessous, la lecture ne dit plus rien de sur
MIN_PX, MAX_PX = 1., 10.        # bruit de mesure ; au-dela, rien a gagner a etre plus large


def verifier(focale, diametre):
    f, d = float(focale), float(diametre)
    if not (0 < d < 1e5 and 0 < f < 1e6):
        raise ValueError('Focale ou diamètre illisible.')
    return {'focale': f, 'diametre': d}


def plausible(t):
    """Sert a prevenir, jamais a bloquer (utilisateur, 20/12)."""
    f, d = t['focale'], t['diametre']
    return 50 <= d <= 1500 and 200 <= f <= 10000 and 2.5 <= f / d <= 15


def nombre(texte):
    """Le nombre ecrit par l'utilisateur, None s'il n'y en a pas exactement un. « 1 200 », « 1.200 » et « 1200 mm » valent 1200 :
    aucune cote en millimetres n'a trois decimales."""
    t = re.sub(r"(?<=\d)[\s\u00a0\u202f'’](?=\d{3}(?!\d))", '', texte)
    n = re.findall(r'\d+(?:[.,]\d+)?', t)
    if len(n) != 1:
        return None
    v = re.sub(r'[.,]', '', n[0]) if re.fullmatch(r'[1-9]\d{0,2}[.,]\d{3}', n[0]) else n[0].replace(',', '.')
    return float(v) if 0 < float(v) < 1e5 else None


def corrections(t):
    """[(raison, focale, diametre)] : ce que l'utilisateur a pu vouloir ecrire quand F et D paraissent incoherents, trois au plus.
    Rien n'est corrige sans son clic (rapports du 30/12 : F et D inverses, F/D ecrit dans D)."""
    f, d = t['focale'], t['diametre']
    if plausible(t) or f == d:
        return []
    if plausible({'focale': d, 'diametre': f}):
        return [('F et D inversés', d, f)]
    essais = [('D est le rapport F/D', f, f / d, 2.5 <= d <= 15), ('F est le rapport F/D', f * d, d, 2.5 <= f <= 15 and d <= 600),
              ('D est en pouces', f, d * 25.4, d <= 50), ('D est en centimètres', f, d * 10, 15 < d <= 150),
              ('F est en centimètres', f * 10, d, True), ('F et D sont en centimètres', f * 10, d * 10, True),
              ('Un zéro en trop dans F', f / 10, d, True), ('Un zéro en trop dans D', f, d / 10, True)]
    out = []
    for raison, a, b, possible in essais:
        a, b = float(round(a)), float(round(b))
        if possible and plausible({'focale': a, 'diametre': b}) and (a, b) not in [v[1:] for v in out]:
            out.append((raison, a, b))
    return out[:3]


def lire():
    try:
        t = json.loads(FICHIER.read_text(encoding='utf8'))
        v, n = verifier(t['focale'], t['diametre']), t.get('numero')
        return {**v, 'numero': n} if type(n) is int and 1 < n < 100 else v
    except (OSError, ValueError, KeyError, TypeError):
        return dict(NEUTRE)


def pour_calcul():
    """F et D pour les tailles de depart. Incoherents, ils feraient chercher hors de l'image (plantages du 30/12) : valeurs neutres."""
    t = lire()
    return t if plausible(t) else dict(NEUTRE)


def renseigne():
    return FICHIER.exists()


def ecrire(focale, diametre, numero=1):
    t = verifier(focale, diametre)
    if numero > 1:
        t['numero'] = numero
    donnees.ecrire(FICHIER, t)
    return t


def ecart_dimensions(primaire, famille, t=None):
    """Phrase si la taille mesuree du primaire (px) ne va pas avec F et D saisis, '' sinon. Sert a prevenir, jamais a bloquer."""
    if t is None and not renseigne() or not primaire or famille not in VU:
        return ''
    t = t or lire()
    prevu = t['diametre'] / 2 / (t['focale'] * RAD_PX) * VU[famille]
    if abs(primaire / prevu - 1) <= ECART_DIMENSIONS:
        return ''
    return 'La taille du primaire mesurée diffère de celle attendue avec D %g et F %g mm : vérifie ces dimensions. ' % (t['diametre'], t['focale'])


def cle(t=None):
    """Nom sous lequel tout ce qui est appris de ce telescope est garde. « -t2 » : le deuxieme de memes F et D (01/01/2027)."""
    t = t or lire()
    n = t.get('numero', 1)
    return '%.0f-%.0f' % (t['diametre'], t['focale']) + ('-t%d' % n if n > 1 else '')


def dimensions(k):
    """(diametre, focale) d'une cle."""
    return tuple(float(v) for v in k.split('-')[:2])


def numero(t, choisi, ajout, texte):
    """Numero du telescope saisi parmi ceux de memes F et D. choisi : cle prise dans la liste. ajout : « Ajouter un telescope »,
    le meme nom designe le meme telescope, un autre nom en fait un nouveau ; sans nom, rien ne les distingue."""
    base = cle({'focale': t['focale'], 'diametre': t['diametre']})
    memes = [k for k in connus() if k == base or k.startswith(base + '-t')]
    rang = lambda k: int(k[len(base) + 2:] or 1)
    if not ajout:
        return rang(choisi) if choisi in memes else 1
    texte = ' '.join(texte.split())[:30]
    if not texte or not memes:
        return 1
    pareil = next((k for k in memes if nom(k) == texte), None)
    return rang(pareil) if pareil else next(n for n in range(1, 100) if n not in set(map(rang, memes)))


CLE = r'\d+-\d+(?:-t\d{1,2})?'


def _noms():
    d = donnees.lire(FICHIER.with_name('telescopes.json'), {})
    return {k: v for k, v in d.items() if re.fullmatch(CLE, k) and isinstance(v, str)} if isinstance(d, dict) else {}


def nom(k=None):
    """Nom donne par l'utilisateur, '' sinon. Jamais ecrit dans le journal ni dans un rapport."""
    return _noms().get(k or cle(), '')


def garder(k, texte, ancien=None):
    """Range le telescope k dans la liste sous ce nom. ancien : cle corrigee, oubliee si rien n'a ete appris avec elle."""
    d = _noms()
    if ancien and ancien != k and ancien not in appris():
        d.pop(ancien, None)
    d[k] = ' '.join(texte.split())[:30] or d.get(k, '')
    donnees.ecrire(FICHIER.with_name('telescopes.json'), d)


def appris():
    """{cle: (diametre, focale)} des telescopes dont quelque chose a ete appris ici."""
    out = {}
    for nom in ('tailles.json', 'vis_collimation.json'):
        d = donnees.lire(donnees.fichier(nom), {})
        for k in d if isinstance(d, dict) else ():
            m = re.fullmatch('(' + CLE + r')(-ocal\d+)?', k)
            if m and all(dimensions(m[1])) and d[k]:
                out[m[1]] = dimensions(m[1])
    return out


def connus():
    """Les telescopes de la liste : appris, enregistres, et celui en cours."""
    out = {k: dimensions(k) for k in _noms()}
    out.update(appris())
    if renseigne():
        t = lire()
        out[cle(t)] = t['diametre'], t['focale']
    return dict(sorted(out.items(), key=lambda i: i[1]))


def marges(t=None):
    """{'primaire', 'disque', 'position'} en px."""
    t = t or lire()
    f, n = t['focale'], t['focale'] / t['diametre']
    borne = lambda v: round(min(MAX_PX, max(MIN_PX, v)), 1)
    # 'disque' valide ; AFFINER x 'disque' est ce que le programme vise (utilisateur, 19/12 : 5 px acceptes, 2 vises)
    return {'primaire': borne(.005 * n**3 / (f * RAD_PX / 2)), 'disque': borne(DISQUE / n), 'position': 5.}
