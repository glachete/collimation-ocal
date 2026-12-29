"""Ecart d'un reflet selon chacune des trois vis d'un miroir (demande de utilisateur, 16/12).

Meme modele pour le secondaire (A, B, C) et le primaire (1, 2, 3). Pour chaque vis on connait la direction dans
laquelle le reflet part quand on la tourne dans le sens horaire. L'ecart affiche est la part du decalage portee par
cette direction. Reperes : px capteur, x > 0 a droite, y > 0 en HAUT.
Les vis ne sont pas independantes : en ramener deux a zero ramene aussi la troisieme.
"""
import json
import re
import time
from pathlib import Path
import donnees

import numpy as np

import parcours_ocal as PO
import telescope

FICHIER = donnees.fichier('vis_collimation.json')      # directions apprises
NOMS = {'secondaire': 'ABC', 'primaire': '123'}
# Aucune direction par defaut : chaque telescope passe par le test vis par vis, meme un tube du meme modele (22/12).
# Convention des consignes de parcours_ocal : (axe lu, signe) pour lesquels « horaire » se dit sans inversion.
CONVENTION = {'A': (1, 1), 'B': (0, 1), 'C': (0, -1)}
BOUGE = 3.0         # deplacement minimal (px) pour apprendre une direction
# Mouvement demande pendant le test : 5 px au primaire donnaient des axes faux de 50 degres (essai reel, 17/12).
VISE = {'secondaire': 6, 'primaire': 15}
MINI = {'secondaire': 5, 'primaire': 10}


GESTES = {'C': {'B': -1, 'C': 1}, 'A': {'B': -1, 'C': -1, 'A': 1}}      # test du secondaire : -1 desserrer, +1 serrer
NETTE = .2          # une autre vis doit etre plus verticale que A d'au moins cela pour prendre son role
DROIT = 30.         # ecart maximal (degres) entre les deux gestes et l'angle droit


def amplitude(disque, tache):
    """Mouvement a demander au primaire (vise, mini) : le reflet doit rester entier dans le disque sombre, plus ou moins grand
    selon le telescope et deja plus ou moins decale (22/12). Jamais moins de 6 px, sinon les axes sont faux."""
    place = .86 * disque[2] - tache[2] - np.hypot(tache[0] - disque[0], tache[1] - disque[1])
    v = float(min(VISE['primaire'], max(6., place)))
    return v, v * MINI['primaire'] / VISE['primaire']


def _echange(axes):
    """Noms choisis par l'utilisateur (utilisateur, 27/12) : la vis qui monte et descend le reflet tient le role A du manuel
    (p. 16 et 19), quel que soit son nom. {role: nom} et {nom: role} a la fois : A et cette vis changent de place."""
    haut = max('ABC', key=lambda n: abs(axes[n][1]))
    return {'A': haut, haut: 'A'} if abs(axes[haut][1]) - abs(axes['A'][1]) > NETTE else {}


class TroisVis:
    """axes et pas sont ranges par role ; le fichier et la fenetre portent les noms de l'utilisateur."""
    echange = {}

    def __init__(self, miroir, fichier=None):
        self.scope = telescope.cle()
        self.pas = {}               # px parcourus pendant le test, pour un huitieme de tour
        self.appris = False         # True : directions mesurees par le test sur ce telescope
        self.miroir, self.noms, self.fichier = miroir, NOMS[miroir], Path(fichier or FICHIER)
        try:
            lu = json.loads(self.fichier.read_text(encoding='utf8'))[self.scope][miroir]
            self._ranger({n: self._unite(lu['axes'][n]) for n in self.noms}, lu.get('pas', {}))
            self.appris = True
        except (OSError, ValueError, KeyError, TypeError):
            self.axes = None

    def _ranger(self, axes, pas):
        """axes, pas : par nom de l'utilisateur."""
        self.echange = _echange(axes) if self.miroir == 'secondaire' else {}
        self.axes = {n: axes[self.nom(n)] for n in self.noms}
        self.pas = {n: pas[self.nom(n)] for n in self.noms if self.nom(n) in pas}

    def nom(self, n):
        """Du role au nom choisi, ou l'inverse."""
        return self.echange.get(n, n)

    @staticmethod
    def _unite(v):
        v = np.asarray(v, float)
        n = np.linalg.norm(v)
        if v.shape != (2,) or not np.isfinite(n) or n < .01:
            raise ValueError('Direction de vis invalide')
        return v / n

    def ecarts(self, xy):
        """{vis: (px, sens)} ; sens +1 = horaire, -1 = antihoraire, pour ramener le reflet au centre."""
        out = {}
        for n in self.noms:
            v = float(self.axes[n] @ np.asarray(xy, float))
            out[n] = abs(v), (-1 if v > 0 else 1)
        return out

    def bon(self, xy, tol):
        return all(px <= tol for px, _ in self.ecarts(xy).values())

    def apprendre(self, axes):
        """Retient trois directions. Refuse (False) si elles ne permettent pas d'aller partout."""
        pas = {n: round(float(np.linalg.norm(axes[n])), 1) for n in self.noms}
        axes = {n: self._unite(axes[n]) for n in self.noms}
        angles = np.sort([np.arctan2(a[1], a[0]) for a in axes.values()])
        trous = np.diff(np.append(angles, angles[0] + 2 * np.pi))
        if np.degrees(trous.min()) < 40 or np.degrees(trous.max()) > 200:       # theorie : 120 degres
            return False
        axes, pas = ({self.nom(n): v for n, v in x.items()} for x in (axes, pas))        # sous les noms de l'utilisateur
        self._ranger(axes, pas)
        self.appris = True
        try:
            tout = json.loads(self.fichier.read_text(encoding='utf8'))
        except (OSError, ValueError):
            tout = {}
        tout.setdefault(self.scope, {})[self.miroir] = {'pas': pas, 'axes': {n: [round(float(c), 4) for c in a] for n, a in axes.items()},
                             'date': time.strftime('%Y-%m-%d %H:%M')}
        self.fichier.write_text(json.dumps(tout, indent=1), encoding='utf8')
        return True


LETTRES = re.compile(r"A B C|A, B et C|(?<!\w)([ABC])( et | )([ABC])(?![\w'’])|(?<!\w)[ABC](?![\w'’])")


def nommer(texte, cle=None):
    """Texte du programme (roles A, B, C) dans les noms choisis pour ce telescope. Fait au moment d'afficher."""
    e = _noms(cle or telescope.cle())
    if not e or not texte:
        return texte

    def mot(m):
        if m[1]:
            a, b = sorted(e.get(x, x) for x in (m[1], m[3]))
            return a + m[2] + b
        return e.get(m[0], m[0])
    return LETTRES.sub(mot, texte)


def rappel(cle):
    """Phrase de la liste des tubes. « Rien a reapprendre » seulement si les deux jeux de vis sont la."""
    lu = donnees.lire(FICHIER, {})
    lu = lu.get(cle) if isinstance(lu, dict) else None
    tout = isinstance(lu, dict) and lu.get('secondaire') and lu.get('primaire')
    return 'Tube déjà enregistré : rien à réapprendre.' if tout else 'Tube déjà enregistré.'


def _lire_axes(cle):
    try:
        lu = donnees.lire(FICHIER, {})[cle]['secondaire']['axes']
        return {n: TroisVis._unite(lu[n]) for n in 'ABC'}
    except (KeyError, TypeError, ValueError):
        return None


def _noms(cle):
    axes = _lire_axes(cle)
    return _echange(axes) if axes else {}


def nommer_lignes(lignes):
    """Lignes d'une fenetre, dans l'ordre des noms choisis."""
    if not _noms(telescope.cle()):
        return list(lignes)
    out = [tuple(nommer(x) if isinstance(x, str) else x for x in l) for l in lignes]
    return sorted(out, key=lambda l: l[0][:5]) if all(l[0].startswith('Vis ') for l in out) else out


def places(flip, connu):
    """(flip, connu, {role: nom}) des lettres autour du secondaire. Le reflet part du cote de la vis, dans le meme sens
    pour les trois : une fois le test fait, on sait donc si B est a droite ou a gauche de l'image."""
    axes = _lire_axes(telescope.cle())
    if not axes:
        return flip, connu, {}
    e = _echange(axes)
    a, b, c = (axes[e.get(n, n)] for n in 'ABC')
    cote = np.sign(a[1]) * (b[0] - c[0])
    return (bool(cote < 0), True, e) if abs(cote) > NET else (flip, connu, e)


def roles(vis):
    """Ce que fait chaque vis tournee dans le sens horaire, en clair."""
    cotes = ('à droite', 'en haut à droite', 'en haut', 'en haut à gauche', 'à gauche', 'en bas à gauche', 'en bas',
             'en bas à droite')
    out = []
    for n in vis.noms:
        a = vis.axes[n]
        c = cotes[round(np.degrees(np.arctan2(a[1], a[0])) / 45) % 8]
        out.append('Vis %s horaire : %s' % (n, c) + (' (%.0f px)' % vis.pas[n] if n in vis.pas else ''))
    return out


class Lecon:
    """Apprentissage : utilisateur tourne chaque vis une fois dans le sens horaire, on regarde ou part le reflet."""
    paires = False

    def __init__(self, vis, retour=False, seules=None):
        """retour : chaque vis est remise en place avant la suivante, sinon elles se mettent en tension (utilisateur, 17/12).
        seules : refaire ces vis-la seulement, les autres gardent leur axe appris (utilisateur, 17/12)."""
        self.vis, self.reste, self.axes, self.avant = vis, list(seules or vis.noms), {}, None
        self.seules = list(seules) if seules else None
        if seules:
            self.axes = {n: vis.axes[n] * vis.pas.get(n, 1.) for n in vis.noms if n not in seules}
        self.retour, self.revenir, self.reste_px = retour, None, 0.
        self.signe = 1              # +1 : vis serree a l'aller, -1 : desserree (plus facile en vrai, utilisateur, 20/12)

    @property
    def nom(self):
        return self.revenir or (self.reste[0] if self.reste else None)

    def etat_retour(self, xy):
        """Même critère sur la vue en direct et sur la médiane après le geste."""
        axe = self.signe * self.axes[self.revenir]
        distance = np.linalg.norm(axe)
        d = np.asarray(xy, float) - self.avant
        limite = .60 * distance
        if np.linalg.norm(d) <= limite:
            return 'proche'
        projection = float(d @ axe) / distance
        if np.linalg.norm(d - projection * axe / distance) > limite:
            return 'hors_axe'
        return 'pas_revenue' if projection > 0 else 'depassee'

    def mesurer(self, xy):
        """Position apres un clic OK. Rend 'depart', 'muette', 'retour', 'pas_revenue', 'depassee', 'hors_axe', 'suivante', 'finie' ou 'refusee'."""
        xy = np.asarray(xy, float)
        if self.avant is None:
            self.avant = xy.copy()
            return 'depart'
        d = xy - self.avant
        if self.revenir:
            self.reste_px = float(np.linalg.norm(d))
            etat = self.etat_retour(xy)
            if etat != 'proche':
                return etat
            # La direction vient de l'aller. Le retour réel sert de départ à la vis suivante.
            self.revenir, self.avant = None, xy.copy()
            return self._suite()
        if np.linalg.norm(d) < BOUGE:
            return 'muette'
        n = self.reste.pop(0)
        self.axes[n] = self.signe * d                   # toujours garde dans le sens horaire
        if self.retour:
            self.revenir = n                            # avant ne bouge pas : c'est la position a retrouver
            return 'retour'
        self.avant = xy.copy()
        return self._suite()

    def _suite(self):
        if self.reste:
            return 'suivante'
        return 'finie' if self.vis.apprendre(self.axes) else 'refusee'


class LeconPaires(Lecon):
    """Secondaire : ce qu'on desserre d'un cote est resserre de l'autre, le miroir reste tenu sans contrainte (utilisateur, 26/12).
    Deux gestes : C contre B, puis A contre B et C. Manuel p. 19 : B et C pour la gauche et la droite, A pour la hauteur.
    La direction de A et la ligne B-C sont mesurees ; l'inclinaison de B et C vient de leurs places a 120 degres autour du support."""
    paires = True

    def __init__(self, vis, retour=False, seules=None):
        seules = ['A' if 'A' in seules else 'C'] if seules else None
        super().__init__(vis, retour, seules)
        self.reste, self.ecart_angle = list(seules or 'CA'), None
        if seules == ['A']:             # la ligne B-C deja connue reste
            ligne = vis._unite(self.axes['C'] - self.axes['B']) * vis.pas.get('C', 1.)
            self.axes = {'B': -ligne, 'C': ligne}
        elif seules:
            self.axes = {'A': self.axes['A']}

    @property
    def roles(self):
        """{vis: +1 a serrer / -1 a desserrer} pour le geste en cours ; celles a desserrer viennent en premier."""
        s = self.signe * (-1 if self.revenir else 1)
        r = {n: s * v for n, v in GESTES[self.nom].items()} if self.nom else {}
        return dict(sorted(r.items(), key=lambda i: i[1]))

    def _suite(self):
        if 'C' in self.axes:
            self.axes['B'] = -self.axes['C']
        if self.reste:
            return 'suivante'
        haut, ligne = (self.vis._unite(self.axes[n]) for n in 'AC')
        self.ecart_angle = float(np.degrees(np.arcsin(min(1., abs(haut @ ligne)))))
        if self.ecart_angle > DROIT:    # vis dosees trop differemment, ou autre vis tournee : on recommence
            return 'refusee'
        a, l = np.linalg.norm(self.axes['A']), np.linalg.norm(self.axes['C'])
        axes = {'A': haut * a, 'B': self.vis._unite(-.5 * haut - .866 * ligne) * l, 'C': self.vis._unite(-.5 * haut + .866 * ligne) * l}
        if not self.vis.apprendre(axes):
            return 'refusee'
        self.axes = axes
        return 'finie'


def lecon(vis, retour=False, seules=None):
    """Le test qui convient au miroir."""
    return (LeconPaires if vis.miroir == 'secondaire' else Lecon)(vis, retour, seules)


def geste(roles):
    """Le geste en clair, toujours en desserrant d'abord."""
    moins = ' et '.join(sorted(n for n, r in roles.items() if r < 0))
    plus = ' et '.join(sorted(n for n, r in roles.items() if r > 0))
    return 'Desserre un peu %s, puis serre %s d’autant' % (moins, plus)


def consigne_paire(lecon, vise=None, etat=None):
    """etat : None a l'aller, sinon « proche », « pas_revenue » ou « depassee » au retour."""
    if not lecon.revenir:
        return geste(lecon.roles) + (', jusqu’à %d px. Lâche, puis clique sur ce que tu as fait.' % round(vise) if vise else
                                     '. Lâche, puis clique sur Mesurer.')
    if etat == 'depassee':
        return 'Trop loin. %s, très peu, puis clique sur Mesurer.' % geste({n: -r for n, r in lecon.roles.items()})
    if etat == 'pas_revenue':
        return 'Pas encore revenu. %s, puis clique sur Mesurer.' % geste(lecon.roles)
    return 'Retour au départ. %s. À peu près suffit. Lâche, puis clique sur Mesurer.' % geste(lecon.roles)


def lignes_lecon(lecon):
    """Pendant le test : ce qu'a deplace chaque vis deja tournee, et laquelle tourner."""
    if lecon.paires:
        roles = lecon.roles if lecon.avant is not None else {}
        return [('Vis %s   —   %s' % (n, '↻ serre' if roles[n] > 0 else '↺ desserre'), None) if n in roles else
                ('Vis %s   %.0f px   vue' % (n, np.linalg.norm(lecon.axes[n])), True) if n in lecon.axes else
                ('Vis %s   —' % n, None) for n in lecon.vis.noms]
    return [('Vis %s   %.0f px   %s' % (n, np.linalg.norm(lecon.axes[n]), 'à remettre' if n == lecon.revenir else 'vue'),
             None if n == lecon.revenir else True) if n in lecon.axes else
            ('Vis %s   —' % n + ('   à tourner' if lecon.avant is not None and n == lecon.nom else ''), None)
            for n in lecon.vis.noms]


FLECHE = {1: '↻', -1: '↺'}
SENS = {1: 'horaire', -1: 'antihoraire'}


def _carte(n, v, tol, sens=0):
    """« Vis A · max 5   4,9 px   ↻ horaire » : l'ecart de la vis, sa tolerance, le sens s'il reste a tourner."""
    return 'Vis %s · max %s   %s px' % (n, PO.px(tol), PO.px(v)) + ('   %s %s' % (FLECHE[sens], SENS[sens]) if sens else '')


def lignes(vis, xy, tol, tous_bons=False):
    """Lignes du panneau : (texte, True vert / False rouge / None gris)."""
    if xy is None or vis.axes is None:
        return [('Vis %s   —' % n, None) for n in vis.noms]
    if tous_bons:
        # vert, mais le sens reste affiche sur la vis la plus loin : on peut affiner (utilisateur, 19/12)
        e = vis.ecarts(xy)
        pire = max(e, key=lambda n: e[n][0])
        return [(_carte(n, px, tol, s if n == pire and px > telescope.FIN['primaire'] else 0), True) for n, (px, s) in e.items()]
    out = []
    tous = vis.ecarts(xy)
    if all(px <= tol for px, _ in tous.values()):       # reflet hors tolerance : jamais trois feux verts (Codex, 17/12)
        pire = max(tous, key=lambda n: tous[n][0])
        # chaque vis est dans sa tolerance, pas leur somme : encore un peu sur la plus loin, sans rouge contradictoire
        return [(_carte(n, px, tol, s if n == pire else 0), None) for n, (px, s) in tous.items()]
    for n, (px, sens) in tous.items():
        bon = px <= tol
        out.append((_carte(n, px, tol, 0 if bon else sens), bon))
    return out


NET = .25           # part minimale de la direction dans l'axe utile pour en tirer un sens


def sens_abc(vis):
    """{vis: -1} si le test l'a montree inverse de CONVENTION, {vis: 0} si son sens est incertain. A se juge en hauteur,
    B et C en largeur. B et C doivent tirer le disque en sens opposes ; sinon aucun des deux n'est conseille (Codex)."""
    if vis.axes is None:
        return {n: 0 for n in 'ABC'}
    out = {}
    for n, (k, signe) in CONVENTION.items():
        v = vis.axes[n][k]
        out[n] = 0 if abs(v) < NET else int(np.sign(v * signe))
    if out['B'] != out['C']:
        out['B'] = out['C'] = 0
    return {n: s for n, s in out.items() if s != 1}


def lignes_abc(vis, gestes, fini, ecarts, marges, haut=None, tous=None):
    """Secondaire : ecart et tolerance de chaque vis. Rouge : vis du geste en cours, hors tolerance. Vert avec un sens :
    tout est dans la tolerance, on peut affiner. Les autres restent neutres tant que tout n'est pas bon.
    Ordre du manuel (p. 19 et 20) : B et C, rotation, A, hauteur (29/12). haut : ecart signe de la hauteur ; rouge seulement
    quand son tour vient, sans sens pour la vis centrale. tous : sens des autres cases, entre parentheses, affiche en gris."""
    out = []
    for n in ('B', 'C', 'support', 'A'):
        tol, sens = marges['position' if n in 'BC' else 'disque'], gestes[n][1] if n in gestes else 0
        texte = _carte(n, ecarts[n], tol, sens)
        fait = fini and ecarts[n] <= tol             # un reglage passe reste neutre
        if not sens and not fait and (tous or {}).get(n):
            texte += '   (%s %s)' % (FLECHE[tous[n]], SENS[tous[n]])
        out.append((texte.replace('Vis support', 'Rotation'), True if fait else False if sens and ecarts[n] > tol else None))
    if haut is not None:
        tol = marges['position']
        bon = abs(haut) <= tol
        out.append(('Hauteur · max %s   %s px' % (PO.px(tol), PO.px(haut)) + ('' if bon else '   ' + PO.sens_hauteur(haut)),
                    bon if fini else None))
    return out


def lignes_secondaire(vis, disque, bord, marges):
    """Panneau du secondaire, a lire de haut en bas : on corrige la premiere ligne rouge.
    disque = (x, y) du reflet du primaire ; bord = (x, y) du bord du secondaire ; None si illisible."""
    def ligne(nom, v, tol, sens):
        bon = abs(v) <= tol
        return '%s   %.0f px' % (nom, abs(v)) + ('' if bon else '   ' + sens[v < 0]), bon

    if bord is None:
        out = [('Position   —', None), ('Hauteur   —', None)]
    else:
        out = [ligne('Position', bord[0], marges['position'], ('trop à droite', 'trop à gauche'))]
        texte, bon = ligne('Hauteur', bord[1], marges['position'], ('trop haut', 'trop bas'))
        out.append((texte, bon or None))        # gris : a surveiller, la vis centrale n'est jamais demandee
    if disque is None or bord is None:
        out.append(('Rotation   —', None))
    elif not out[0][1]:
        out.append(('Rotation   après la position', None))      # B et C deplacent aussi le disque
    else:
        out.append(ligne('Rotation', disque[0], marges['disque'], ('↺ antihoraire', '↻ horaire')))
    return out + lignes(vis, disque, marges['disque'])
