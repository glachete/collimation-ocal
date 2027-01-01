"""Trois lignes dans le panneau : « Je mesure », « Je vois », « Doute » (utilisateur, 01/01/2027).

Tout est tire du journal : il recoit deja chaque mesure. Rien n'est calcule ni decide ici, et aucune mesure ne depend de ce
fichier. Une ligne de journal inconnue ne change rien. « Doute » reste jusqu'a la mesure suivante qui le leve."""
import re

N = r'\s*([-+]?\d+(?:\.\d*)?(?:e[-+]?\d+)?)'
BORDS = {'po': 'Porte-oculaire', 'secondaire': 'Secondaire', 'secondaire_tissu': 'Secondaire', 'primaire': 'Primaire',
         'noir': 'Secondaire', 'disque': 'Primaire'}
B = r'(po|secondaire_tissu|secondaire|primaire)'
REFLET, ARAIGNEE = 'Reflet de l’OCAL', 'Branches de l’araignée'
ENCORE = 'recherche en cours'


def px(v):
    return '%d' % round(float(v))


class Direct:
    def __init__(self):
        self.sujet = self.vois = self.doute = ''
        self.foyer = None
        self.lus = {}                   # cible -> rayons lus par les methodes

    def vider(self):
        self.__init__()

    def voir(self, sujet, vois, doute=''):
        self.sujet, self.vois, self.doute = sujet, vois, doute

    def focus(self, v):
        self.foyer = int(v)

    def lignes(self):
        """(je mesure, je vois, doute) ; None tant que rien n'est mesure."""
        if not self.sujet:
            return None
        s = self.sujet
        if self.foyer is not None and s in (*BORDS.values(), REFLET, 'Les trois bords'):
            s = '%s, mise au point %d' % (s, self.foyer)
        return s, self.vois, self.doute

    def noter(self, texte):
        """Appele par le journal : ne doit jamais gener une mesure."""
        try:
            for motif, agir in REGLES:
                m = motif.match(texte)
                if m:
                    agir(self, *m.groups())
                    return
        except Exception:
            pass

    def methode(self, cible, rayon):
        r = self.lus.setdefault(cible, [])
        r.append(float(rayon))
        ecart = max(r) / min(r) - 1
        self.voir('Les trois bords', '%s à %s px, lecture %d' % (BORDS[cible].lower(), px(rayon), len(r)),
                  '%s : %s ou %s px selon la méthode' % (BORDS[cible], px(min(r)), px(max(r))) if ecart > .02 else '')

    def apprendre(self, *_):
        self.lus = {}
        self.voir('Les trois bords', ENCORE)

    def champ(self, n, retenu, montre):
        seul = retenu.strip() != 'None'
        self.voir('Porte-oculaire', '%s cercles sur tout le champ' % n,
                  '' if seul else 'plusieurs bords possibles' if montre.strip() != 'None' else 'aucun bord assez net')

    def lumiere(self, niveau):
        self.voir('Lumière', 'fond clair à %s sur 255' % niveau, 'peu de lumière' if int(niveau) < 110 else '')

    def reflet(self, rayon):
        self.voir(REFLET, *(('pas encore net', 'reflet non trouvé') if rayon == 'None' else ('net, rayon %s px' % px(rayon), '')))


def _regles():
    bord = lambda vois, doute='': lambda d, c, *g: d.voir(BORDS[c], vois % tuple(map(px, g)) if g else vois, doute)
    return [(re.compile(m, re.S), a) for m, a in (
        # seance qui commence ou finit, camera perdue : plus rien n'est mesure
        (r'Camera liberee|Session terminee|Arret|Demarrage |Traceback', Direct.vider),
        # lumiere
        (r'Lumiere : .*fond clair (\d+)/255', Direct.lumiere),
        # porte-oculaire
        (r'Porte-oculaire sur tout le champ (\d+) cercles, retenu (.+?) a montrer (.+)', Direct.champ),
        (r'Porte-oculaire : centre capteur .*rayon' + N, lambda d, r: d.voir('Porte-oculaire', 'bord net, rayon %s px' % px(r))),
        (r'Porte-oculaire pas vu au centre', lambda d: d.voir('Porte-oculaire', 'rien à sa place habituelle', 'je cherche sur tout le champ')),
        (r'Porte-oculaire à montrer', lambda d: d.voir('Porte-oculaire', d.vois, 'bord à montrer à la main')),
        (r'Porte-oculaire bruité', lambda d: d.voir('Porte-oculaire', d.vois, 'les images ne sont pas d’accord')),
        (r'Porte-oculaire montre a l\'utilisateur', lambda d: d.voir('Porte-oculaire', 'cercle confirmé')),
        (r'Porte-oculaire pointe', lambda d: d.voir('Porte-oculaire', 'cercle montré à la main')),
        (r'Controle rapide PO \S+ valide', lambda d: d.voir('Porte-oculaire', 'mise au point gardée, encore bonne')),
        (r'Controle rapide PO \S+ incertain', lambda d: d.voir('Porte-oculaire', ENCORE, 'mise au point gardée incertaine')),
        # apprentissage
        (r'Premiere fois avec|Second essai pour', Direct.apprendre),
        (r'Bord ' + B + r' \w+ \[' + N + ',' + N + ',' + N, lambda d, c, x, y, r: d.methode(c, r)),
        # un bord
        (r'Recherche ' + B + r' plage', bord(ENCORE)),
        (r'Balayage initial ' + B + r'.*pic None', bord('aucune image nette pour l’instant', 'mise au point à trouver')),
        (r'Étapes OCAL ' + B + r' .*GD HB R \[' + N + N + N, lambda d, c, x, y, r: bord('bord net, rayon %s px')(d, c, r)),
        (r'Stable (secondaire|primaire) gd' + N + ' hb' + N + ' r' + N, lambda d, c, x, y, r: bord('bord stable, rayon %s px')(d, c, r)),
        (r'Instable ' + B, lambda d, c, *_: d.voir(BORDS[c], 'le bord bouge encore', 'ne touche plus à rien')),
        (r'Refus ' + B + ' ', bord('bord pas lu avec certitude', 'je cherche autrement')),
        (r'Relevé écran \{\'(noir|disque)\': \[' + N + ',' + N + ',' + N, lambda d, c, x, y, r: bord('bord suivi, rayon %s px')(d, c, r)),
        (r'Bord du secondaire perdu', lambda d: d.voir('Secondaire', 'bord perdu', 'je le relis sur la caméra')),
        (r'Meme bord lu deux fois', lambda d: d.voir('Secondaire et primaire', 'deux cercles presque identiques', 'même bord lu deux fois')),
        (r'Images manquees (\d+)', lambda d, n: d.voir(d.sujet, d.vois, 'l’OCAL a sauté %s images' % n if int(n) > 1 else d.doute)),
        # fin de la preparation, controle final
        (r'Prêt, cercles vert et rouge' + N + N, lambda d, a, b: d.voir('Rien pour l’instant', 'secondaire %s px, primaire %s px' % (px(a), px(b)))),
        (r'Controle final des bords .*True$', lambda d: d.voir('Contrôle final', 'les deux bords sont à leur place')),
        (r'Controle final des bords .*False$', lambda d: d.voir('Contrôle final', 'les deux bords sont lus', 'un bord a bougé')),
        (r'Hauteur du secondaire' + N, lambda d, h: d.voir('Hauteur du secondaire', 'écart de %s px' % ('%.1f' % abs(float(h))).replace('.', ','))),
        # reflet et araignee
        (r'Reflet : focus .*rayon' + N, Direct.reflet),
        (r'Reflet : focus .*rayon (None)', Direct.reflet),
        (r'Reflet au depart : recherche|Reflet : pose', lambda d: d.voir(REFLET, ENCORE)),
        (r'Reflet au depart : disque non vu|Reflet au depart non vu', lambda d: d.voir(REFLET, 'pas vu au départ', 'je le chercherai à l’étape 4')),
        (r'Reflet confirmé', lambda d: d.voir(REFLET, 'net, mise au point gardée')),
        (r'Reflet trop bruite' + N, lambda d, b: d.voir(REFLET, 'il bouge de %s px' % b.replace('.', ','), 'j’attends qu’il se calme')),
        (r'Reflet : lumiere changee', lambda d: d.voir(REFLET, 'je refais l’image', 'la lumière a changé')),
        (r'Reflet : lumiere non verifiable', lambda d: d.voir(REFLET, d.vois if d.sujet == REFLET else '', 'impossible de vérifier que la lumière ne gêne pas')),
        (r'Camera : images perdues', lambda d: d.voir(d.sujet or 'Caméra', 'je rouvre la caméra', 'l’OCAL n’envoie plus d’images')),
        (r'Camera rouverte', lambda d: d.voir(d.sujet, ENCORE)),
        (r'Reflet : lumiere genante', lambda d: d.voir(REFLET, 'reflet voilé', 'la lumière gêne la lecture')),
        (r'Lumiere changee pendant la recherche', lambda d: d.voir(d.sujet or 'Lumière', 'j’attends une lumière stable', 'la lumière a changé')),
        (r'Lumiere stable, reprise', lambda d: d.voir(d.sujet, ENCORE)),
        (r'Araignee (\d+) branches.*croisement' + N + N,
         lambda d, n, x, y: d.voir(ARAIGNEE, '%s branches, croisement à %s px' % (n, ('%.1f' % (float(x) ** 2 + float(y) ** 2) ** .5).replace('.', ',')))),
        (r'Araignee illisible', lambda d: d.voir(ARAIGNEE, 'branches pas assez nettes', 'réticule à vérifier à l’œil')),
        # vis
        (r'Vis en direct \w+ (\w+) \[.*tremblement' + N,
         lambda d, v, t: d.voir('Geste de la vis %s' % v, 'image stable à %s px près' % t.replace('.', ','))),
        (r'Rotation \d+ angle' + N + r'.*ok$', lambda d, a: d.voir('Rotation de l’OCAL', 'tourné de %s degrés' % (round(float(a)) % 360))),
        (r'Rotation : bord illisible|Rotation \d+ angle', lambda d: d.voir('Rotation de l’OCAL', 'mesure refusée', 'à refaire')),
    )]


REGLES = _regles()
DIRECT = Direct()
