"""Logique du guidage dans l'ordre prescrit par OCAL (manuel OCAL 4.0, chapitre 3, p. 15 a 22).

Module pur, sans camera, voix ni OcalQt : il decide quel geste demander et quand dire stop.
Il est utilise par guidage.py et teste par tests/test_etapes_ocal.py.

Mesure utilisee ici :
    {'primaire': (gd, hb, r) ou None, 'secondaire': (gd, hb, r) ou None}
en px capteur, par rapport au centre des cercles d'OcalQt, dans le repere OCAL :
    gd > 0 : le contour est decale vers la droite ;
    hb > 0 : le contour est decale vers le HAUT (le haut = la branche d'araignee qui tient le secondaire).
mesure_ocal.py (Codex) mesure une seule cible par passage (l'autre vaut None) avec y positif vers le BAS :
guidage.py change le signe avant d'appeler ce module. Une cible a None est simplement ignoree.

Roles des gestes selon OCAL (p. 19) :
    vis A (face au porte-oculaire)  -> haut/bas du primaire (cercle rouge)
    rotation du secondaire           -> gauche/droite du primaire (cercle rouge)
    vis B et C                       -> gauche/droite du secondaire (cercle vert) ; JAMAIS pour le primaire
    vis centrale                     -> hauteur du secondaire, etape 3 : JAMAIS demandee ici. guidage.verifier_hauteur la
                                        compare a chaque seance a son repere et previent si elle a bouge (utilisateur, 15/12).
"""
import json
import statistics

TOL = 1.0   # px capteur : la cible visee pendant un geste (moment du « Stop »)
# Ecart accepte, main retiree, pour les etapes 1 et 2 (reflet du primaire et cotes du secondaire). Decision de utilisateur,
# 16/12 : 5 px, soit environ 0,5 mm au secondaire ; un simple resserrage deplace deja 3 px. L'etape 4 n'est pas concernee.
MARGE = 5.0
# Controle final : un bord n'est declare deplace qu'au-dela de MARGE plus le bruit de mesure (~0,3 px),
# sinon une valeur limite (0,98 accepte puis 1,01 refuse) relancerait tout le reglage pour rien.
TOL_CONTROLE = MARGE + 0.3

# geste -> (miroir mesure, axe 0 = gauche/droite 1 = haut/bas, etape OCAL)
GESTES = {
    'A': ('primaire', 1, 1),
    'rotation': ('primaire', 0, 1),
    'B': ('secondaire', 0, 1),
    'C': ('secondaire', 0, 1),
}
# Ordre du manuel : A (haut/bas du primaire), rotation (gauche/droite du primaire), B/C (bords gauche/droit
# du secondaire) ; apres chaque geste on repart du debut (etape 2 : retouches).
ORDRE = [('primaire', 1, ('A',)), ('primaire', 0, ('rotation',)),
         ('secondaire', 0, ('B', 'C'))]
# Etape 2 (retouches, une fois B/C utilisees) : la rotation d'abord, puis A (manuel p. 19).
ORDRE_ETAPE2 = [ORDRE[1], ORDRE[0]] + ORDRE[2:]

# ---------- Phrases ----------
# Toutes les phrases sont tirees d'une liste finie (aucun chiffre lu a voix haute) : elles sont enregistrees
# une fois avec la voix naturelle, puis rejouees au telescope, meme sans Internet. Les valeurs en pixels
# s'affichent sur le panneau.
MIROIR = {'primaire': 'du primaire', 'secondaire': 'du secondaire'}
COTE = {0: ('à droite', 'à gauche'), 1: ('haut', 'bas')}
AMPLEUR = ((2.0, 'un peu trop'), (5.0, 'trop'), (float('inf'), 'beaucoup trop'))
SENS = {1: 'sens horaire', -1: 'sens antihoraire'}
ETAPE = {1: "Première étape.", 2: "Deuxième étape : on retouche le primaire."}   # en toutes lettres : « Étape 1 d'OCAL » sortait d'un trait
RAPPEL_ROTATION = ("Desserre le support juste assez pour tourner le secondaire, sans changer sa hauteur. "
                   "Le sens se lit vu de l'avant du tube.")
INVERSE = "Inverse !"          # 1,9 s de fichier ; « Mauvais sens ! Inverse. » en faisait 3,6
LENT = "La dernière fois, ça a dépassé : tourne très lentement."


def situation(miroir, axe, v):
    mot = next(m for s, m in AMPLEUR if abs(v) < s)
    return 'Le bord %s est %s %s.' % (MIROIR[miroir], mot, COTE[axe][0 if v > 0 else 1])


def consigne_courte(g, sens):
    """Le signal de depart, le plus court possible : on tourne des qu'on l'entend, le guidage dit stop."""
    # « Visse » : la voix lit « Vis A » comme « vi A » (essais de utilisateur du 15/12)
    objet = {'rotation': 'Secondaire'}.get(g, 'Visse %s' % g)
    return '%s, %s.' % (objet, SENS[sens].replace('sens ', ''))   # « Vis A, horaire. » : 2,6 s


def stop_phrase(g):
    return 'Stop !'             # lacher est dit dans l'explication ; « Stop. Lâche la vis. » faisait 3,5 s


def intro(g, v, lent=False, etape=None, rappel=True):
    """Ce qui precede le signal de depart (dit en entier, mesure suspendue). etape : numero a annoncer,
    ou None s'il ne change pas."""
    phrases = [ETAPE[etape]] if etape else []    # pas de « le bord est trop bas » : on donne directement le geste
    if g == 'rotation' and rappel:
        phrases.append(RAPPEL_ROTATION)
    if lent:
        phrases.append(LENT)
    return phrases


def consigne_longue(g, sens, v, lent=False, etape=None, rappel=True):
    """Annonce complete d'un geste : introduction puis signal de depart."""
    return intro(g, v, lent, etape, rappel) + [consigne_courte(g, sens)]


def toutes_phrases():
    """Tout ce que ce module peut faire dire."""
    p = set(ETAPE.values()) | {RAPPEL_ROTATION, LENT, INVERSE}
    for g in GESTES:
        for s in (1, -1):
            p.add(consigne_courte(g, s))
        p.add(stop_phrase(g))
    return sorted(p)


def composante(m, g):
    miroir, axe, _ = GESTES[g]
    return m[miroir][axe]


def bilan(m):
    """Somme des ecarts absolus que les gestes peuvent corriger (la hauteur du secondaire n'en est pas)."""
    return sum(abs(m[mi][ax]) for mi, ax, _ in ORDRE if m.get(mi) is not None)


class Strategie:
    """Choisit le prochain geste dans l'ordre OCAL et apprend le sens de chaque geste.

    signes[g] = +1 si tourner g dans le sens horaire fait AUGMENTER sa composante, -1 sinon, absent si inconnu.
    """

    def __init__(self, signes=None, tol=TOL, marge=None):
        self.signes = dict(signes or {})
        self.tol = tol
        self.marge = max(tol, MARGE) if marge is None else marge
        self.bilans = []
        self.peu_efficace = set()
        self.lent = set()       # gestes qui ont depasse la cible : demander d'aller plus lentement
        self.faits = set()      # gestes deja demandes pendant la seance

    def choisir(self, gestes):
        if len(gestes) == 1:
            return gestes[0]
        # B ou C : on prend celle dont le sens est connu et qui n'a pas ete jugee peu efficace.
        candidats = [g for g in gestes if g not in self.peu_efficace] or list(gestes)
        connus = [g for g in candidats if g in self.signes]
        return (connus or candidats)[0]

    def prochain(self, m):
        """Rend None si tout est dans la tolerance, sinon (geste, sens, valeur de la composante)."""
        for miroir, axe, gestes in (ORDRE_ETAPE2 if self.faits & {'B', 'C'} else ORDRE):
            if m.get(miroir) is None:   # cible non mesuree dans ce passage
                continue
            v = m[miroir][axe]
            if abs(v) > self.marge:
                g = self.choisir(gestes)
                s = self.signes.get(g)
                sens = 1 if s is None else (-1 if v * s > 0 else 1)
                return g, sens, v
        return None

    def etape(self, g):
        """Etape OCAL du geste : A et rotation passent a l'etape 2 (retouches) une fois B/C utilisees."""
        if g in ('A', 'rotation') and self.faits & {'B', 'C'}:
            return 2
        return GESTES[g][2]

    def apprendre(self, g, sens, v0, v1, seuil=0.8):
        """Apres une mesure stable main retiree : sens du geste, et efficacite pour B/C."""
        self.faits.add(g)
        dv = v1 - v0
        if v0 * v1 < 0 and abs(v1) > self.tol:
            self.lent.add(g)
        elif abs(v1) < abs(v0):
            self.lent.discard(g)
        if abs(dv) >= seuil:
            self.signes[g] = (1 if dv > 0 else -1) * sens
            self.peu_efficace.discard(g)
            return True
        if g in ('B', 'C'):
            self.peu_efficace.add(g)
        return False

    def mauvais_sens(self, g, sens, v0):
        """Le geste `sens` a eloigne la composante de zero pendant le suivi : son effet est connu tout de suite,
        sans attendre la mesure stable (le recul est trop court pour apprendre())."""
        self.signes[g] = (1 if v0 > 0 else -1) * sens
        self.peu_efficace.discard(g)

    def bloque(self, m, fenetre=8):
        """Vrai si les `fenetre` derniers gestes n'ont pas ameliore de 10 % le meilleur ecart total
        obtenu avant eux (les couplages font remonter l'ecart par moments : on juge sur le meilleur)."""
        self.bilans.append(bilan(m))
        if len(self.bilans) <= fenetre:
            return False
        return min(self.bilans[-fenetre:]) > 0.9 * min(self.bilans[:-fenetre])

    def etat(self):
        return {'signes': self.signes}

    @classmethod
    def charger(cls, chemin, tol=TOL):
        try:
            d = json.loads(open(chemin, encoding='utf8').read())
            return cls(d.get('signes', {}), tol)
        except (OSError, ValueError):
            return cls(None, tol)

    def enregistrer(self, chemin):
        with open(chemin, 'w', encoding='utf8') as f:
            json.dump(self.etat(), f, indent=1)


class Suivi:
    """Suivi d'une composante pendant que utilisateur tourne. On ajoute les mesures une a une.

    ajouter(t, v) rend (verdict, reste) avec verdict parmi :
      'ok'        : dire stop maintenant (cible atteinte, en anticipant le temps de reaction) ;
      'sens'      : la composante s'eloigne de zero, dire stop, mauvais sens ;
      'doucement' : on approche ;
      'continue'  : encore loin.
    """

    def __init__(self, v0, arret=0.5, seuil_sens=0.7, anticipation=1.2, secondaire=False):
        self.secondaire = secondaire
        self.v0 = v0
        self.dir = -1 if v0 > 0 else 1      # sens de variation souhaite
        self.arret = arret
        self.anticipation = anticipation   # s : latence mesure + debut de la voix (0,6 s) + reaction
        self.seuil_sens = max(seuil_sens, 0.1 * abs(v0))   # mauvais sens vu des 0,7 px de recul
        self.hist = []

    def ajouter(self, t, v):
        self.hist.append((t, v))
        vm = statistics.median(h[1] for h in self.hist[-3:])
        progres = (vm - self.v0) * self.dir
        reste = abs(self.v0) - progres
        if progres < -self.seuil_sens and len(self.hist) >= 3:   # trois images au moins : pas sur un pic isole
            return 'sens', reste
        recents = [h for h in self.hist if t - h[0] < 1.5]
        vitesse = 0.0
        # Un saut isolé du rayon libre peut simuler une vitesse élevée.
        # Confirmer le progrès sans retarder un franchissement de zéro.
        if self.secondaire and reste > 0 and progres < (.85 if len(self.hist)==1 else .55):
            return ('doucement' if reste <= 2.5 else 'continue'), reste
        if len(recents) >= 3:
            vitesse = max(0.0, (recents[-1][1] - recents[0][1]) * self.dir / max(.2, recents[-1][0] - recents[0][0]))
        if reste <= max(self.arret, self.anticipation * vitesse):
            return 'ok', reste
        return ('doucement' if reste <= 2.5 else 'continue'), reste
