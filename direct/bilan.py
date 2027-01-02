"""Bilan automatique d'une seance (29/12) : contribution volontaire, « Non » par defaut, choix modifiable dans la page « i ».

Il ecoute les lignes du journal et n'en garde que des nombres et des mots prevus ici : aucune ligne, aucun texte libre recopie.
Rien n'est ecrit sur le disque, a part le choix. Sans Internet, le bilan est perdu : ni file d'attente, ni second essai.
Meme formulaire que « Signaler un probleme » ; schema et origine le distinguent des signalements."""
import json
import re
import sys
import threading
import time
import uuid
from collections import Counter

import diagnostic
import donnees
import envoi
import langue
import telescope

SCHEMA = 'ocal.bilan.1'
FICHIER = donnees.fichier('bilans.json')
MODE = 'direct' if hasattr(diagnostic, 'EDITION') else 'ocalqt'
# Version du texte accepte : un « Oui » donne a un texte plus ancien est redemande (31/12, 02/01). PC direct : 4, images des soucis.
TEXTE = 4 if MODE == 'direct' else 3
ETAPES = 60                     # au-dela, celles du milieu deviennent « etapes_omises » : la derniere reste la vraie
LISTE = 40                      # changements de lumiere, gestes : les premiers et les derniers
BORDS = ('po', 'secondaire', 'primaire')
N = r'([+-]?\d{1,4}(?:\.\d{0,20})?(?:e[+-]?\d{1,2})?)'
F64 = r'(?:np\.float64\()?%s\)?' % N

PHASES = tuple((re.compile(m), nom) for m, nom in (
    (r'Demarrage ', 'ouverture'),
    (r"Degrossir a l'oeil", 'degrossissage'),
    (r'Degrossissage fini|Panneau Centrage et mises au point en cours, 1', 'porte_oculaire'),
    (r'Premiere fois avec ce telescope', 'apprentissage'),
    (r'Panneau Centrage et mises au point en cours, 2', 'focus_secondaire'),
    (r'Panneau Centrage et mises au point en cours, 3', 'focus_primaire'),
    (r'Reflet au depart : recherche', 'focus_reflet'),
    (r'Accueil ouvert$', 'attente'),
    (r'Accueil abc$', 'test_abc'), (r'Accueil 123$', 'test_123'), (r'Accueil ok$', 'secondaire'),
    (r'Panneau Le secondaire est réglé', 'primaire'),
    (r'Panneau Contrôle final', 'controle_final'),
    (r'Controle final des bords .* False$', 'secondaire')))
RECHERCHE = re.compile(r'(?:Recherche|Balayage initial) (po|secondaire|primaire)\b')
REFUS = re.compile(r'Refus (po|secondaire|primaire)\b')
LUMIERES = (
    ('base', re.compile(r'Lumiere : pose de base (-?\d{1,2}) gain (\d{1,4}) luminosite (\d{1,4})')),
    ('bord', re.compile(r'Lumière sur le bord .*première pose \((-?\d{1,2}), (\d{1,4}), (\d{1,4})\)')),
    ('reflet', re.compile(r'Reflet : pose \((-?\d{1,2}), (\d{1,4}), (\d{1,4})\)')),
    ('affichage', re.compile(r'Affichage OcalQt : exposition (-?\d{1,2})')))
CHANGEE = re.compile(r'Reflet : lumiere changee|Lumière modifiée')
GESTES = tuple((re.compile(m), nom) for m, nom in (
    (r'(?:Evenement|Accueil) (ok|non|mesure|passer|repete|abc|123|stop)$', 'bouton'),
    (r'Porte-oculaire pointe a la main', 'pointage_po'),
    (r'(?:Pointage du rayon|Cercle montré gardé tel quel) (secondaire|primaire)\b', 'pointage'),
    (r'Bord remontre (secondaire|primaire)\b', 'remontrer'),
    (r'Hauteur a corriger .*(ok|non)$', 'hauteur')))
COMPTES = tuple((re.compile(m), nom) for m, nom in (
    (r'Reflet trop bruite', 'reflet_bruite'), (r'Bord du secondaire perdu', 'bord_perdu'), (r'Reference impossible', 'reference_impossible'),
    (r'Porte-oculaire pas vu au centre attendu', 'po_cherche_partout'), (r'Reflet au depart .*non vu', 'reflet_non_vu_au_depart'),
    (r'Rotation : bord illisible', 'rotation_illisible'), (r'Porte-oculaire non relu au reglage de la seance', 'rotation_relue'),
    (r'Meme bord lu deux fois', 'meme_bord'), (r'Meme bord remontre$', 'meme_bord_remontre'), (r'Meme bord valide$', 'meme_bord_valide'),
    (r'Controle final des bords .* False$', 'controle_final_refuse'), (r'Controle rapide PO \d+ incertain', 'po_relu')))
REFLET = re.compile(r'Etape 4 reflet stable \(%s, %s\) reticule (aligne|force|confirme)' % (F64, F64))
FOCUS_REFLET = re.compile(r'Reflet : focus (\d{1,4}) .*rayon %s' % F64)
ARAIGNEE = re.compile(r'Araignee (\d) branches, tournee de %s, croisement %s %s' % (N, N, N))
HAUTEUR = re.compile(r'Hauteur du secondaire %s px' % N)
TEST = re.compile(r'Test des vis (abc|123) (appris|annule|stop)')
ROTATION = tuple((re.compile(m), nom) for m, nom in (
    (r'Test de rotation reussi$', 'reussi'), (r'Test de rotation non confirme$', 'non_confirme'), (r'Controle par rotation annule$', 'passe'),
    (r'Controle par rotation remis a plus tard$', 'plus_tard'), (r'Controle par rotation impossible', 'impossible')))
ROTATION_REFUS = re.compile(r'Rotation \d angle .*(?<! ok)$')
ABSENT = re.compile(r'OCAL absent (aucune_camera|camera_non_reconnue|liste_illisible)$')
VU = re.compile(r'OCAL vu, famille ([234])$')
FINI = re.compile(r'Panneau Réglage (validé|terminé)')
REPRISE = 'Recommencer'
TUBE = re.compile(r'Demarrage ouverture de la camera|Telescope choisi a l')


def accord():
    """True, False, ou None tant que la question n'a pas eu de reponse."""
    d = donnees.lire(FICHIER)
    v = d.get('accord') if isinstance(d, dict) else None
    # PC direct, texte 4 : la question est reposee a tout le monde, « Non » compris (utilisateur, 02/01/2027).
    if (v is True or MODE == 'direct') and isinstance(v, bool) and d.get('texte') != TEXTE:
        return None
    return v if isinstance(v, bool) else None


def choisir(oui):
    donnees.ecrire(FICHIER, {'accord': oui is True, 'texte': TEXTE})
    if oui is not True:
        fermer()


class Bilan:
    def __init__(self, horloge=time.monotonic, fixe=None):
        self.horloge, self.fixe, self.fin = horloge, dict(fixe or {}), False
        self.id, self.debut = uuid.uuid4().hex, horloge()
        self.phases, self.bords, self.comptes, self.noms = [['ouverture', 0.]], {}, Counter(), {'ouverture'}
        self.lumieres, self.gestes, self.vu, self.erreur, self.lieu = [], [], {}, None, ''
        self.tube = None                # celui de cette tentative, meme si un autre est choisi avant qu'elle soit close

    def t(self):
        return round(max(0., self.horloge() - self.debut), 1)

    @staticmethod
    def ajouter(liste, valeur):
        if len(liste) >= LISTE:
            del liste[LISTE // 2]
        liste.append(valeur)

    def bord(self, nom):
        return self.bords.setdefault(nom, {'recherches': 0, 'refus': 0, 'instables': 0, 'illisibles': 0, 'references': []})

    def noter(self, texte):
        """Une ligne du journal, sans l'heure. Rend le resultat si elle termine la seance."""
        if self.fin:
            return None
        if texte.startswith('Traceback (most recent call last)'):
            return self.exception(texte)
        texte = texte.split('\n', 1)[0]
        for motif, nom in PHASES:
            if motif.match(texte):
                if self.phases[-1][0] != nom:
                    self.phases.append([nom, self.t()])
                    self.noms.add(nom)
                    if len(self.phases) > ETAPES:
                        self.phases[ETAPES // 2][0] = 'etapes_omises'
                        del self.phases[ETAPES // 2 + 1]
                break
        for motif, nom in COMPTES:
            if motif.match(texte):
                self.comptes[nom] += 1
        for nom, motif in LUMIERES:
            m = motif.match(texte)
            if m:
                self.ajouter(self.lumieres, [self.t(), nom, *map(int, m.groups())])
        if CHANGEE.match(texte):
            self.comptes['lumiere_changee'] += 1
        for motif, nom in GESTES:
            m = motif.match(texte)
            if m:
                self.ajouter(self.gestes, [self.t(), nom, *m.groups()])
        if texte.startswith('Reglage laisse '):
            for nom, mots in (('BC', ("'B'", "'C'")), ('rotation', ("'support'",)), ('A', ("'A'",))):
                if any(m in texte.split(' disque ')[0] for m in mots):
                    self.vu.setdefault('laisses', []).append(nom)
        elif texte.startswith('Hauteur laissee'):
            self.vu.setdefault('laisses', []).append('hauteur')
        self.mesures(texte)
        if FINI.match(texte):
            return 'terminee' if FINI.match(texte)[1] == 'validé' else 'terminee_avec_reserves'
        m = diagnostic.ARRET.fullmatch(texte)
        if m and diagnostic.du_programme(m[1]):
            self.lieu = '%s ligne %s, %s' % m.groups()
        if texte.startswith('Arret ') and texte != 'Arret demande':
            self.erreur = {'type': 'arret_du_programme'}
            if self.lieu:
                self.erreur['lieu'] = self.lieu
            if langue.connu(texte[6:]):                 # une phrase du programme, jamais un texte de l'ordinateur
                self.erreur['message'] = texte[6:].strip()
            return 'erreur'
        return None

    def mesures(self, texte):
        m = RECHERCHE.match(texte)
        if m:
            self.bord(m[1])['recherches'] += 1
        m = REFUS.match(texte)
        if m:
            self.bord(m[1])['refus'] += 1
        m = diagnostic.BORD.fullmatch(texte)
        if m:
            refs = self.bord(m[1])['references']
            refs.append(dict(t=self.t(), focus=int(m[2]), exposition=int(m[3]), x_px=round(float(m[4]), 2),
                             y_px=round(float(m[5]), 2), rayon_px=round(float(m[6]), 2)))
            del refs[1:-4]
        m = diagnostic.STABLE.fullmatch(texte)
        if m:
            p = dict(t=self.t(), x_px=float(m[2]), y_px=float(m[3]), rayon_px=float(m[4]))
            b = self.bord(m[1])
            b.setdefault('avant', p)
            b['apres'] = p
        m = diagnostic.INSTABLE.fullmatch(texte)
        if m:
            self.bord(m[1])['instables'] += 1
        m = diagnostic.MAL_LU.fullmatch(texte)
        if m:
            self.bord(m[1])['illisibles'] += 1
        m = REFLET.match(texte)
        if m:
            self.vu['reflet'] = dict(x_px=round(float(m[1]), 2), y_px=round(float(m[2]), 2), reticule=m[3])
        m = FOCUS_REFLET.match(texte)
        if m:
            self.vu['focus_reflet'] = dict(t=self.t(), focus=int(m[1]), rayon_px=round(float(m[2]), 1))
        m = ARAIGNEE.match(texte)
        if m:
            self.vu['araignee'] = dict(branches=int(m[1]), rotation=float(m[2]), x_px=float(m[3]), y_px=float(m[4]))
        m = HAUTEUR.match(texte)
        if m:
            self.vu['hauteur_px'] = float(m[1])
        m = TEST.match(texte)
        if m:
            self.vu.setdefault('tests', {})[m[1]] = m[2]
        for motif, nom in ROTATION:
            if motif.match(texte):
                self.vu['rotation_ocal'] = nom
        if ROTATION_REFUS.match(texte):
            self.comptes['rotation_refusee'] += 1
        m = ABSENT.match(texte)
        if m:
            self.fixe.update(ocal_absent=m[1], ocal_reconnu='non')     # etat courant : vu puis debranche = absent
        m = VU.match(texte)
        if m:
            self.fixe.update(ocal_reconnu=m[1])
            self.fixe.pop('ocal_absent', None)
        if diagnostic.IMAGE.match(texte):        # camera ouverte : elle a ete trouvee
            self.fixe.pop('ocal_absent', None)
        m = diagnostic.MATERIEL.fullmatch(texte)
        if m:
            self.fixe.update(version=m[1], ocal_choisi=m[2], ocal_reconnu=m[3])
            if m[3] != 'non':
                self.fixe.pop('ocal_absent', None)
        m = diagnostic.SYSTEME.fullmatch(texte)
        if m:
            self.fixe['systeme'] = m[1]
        m = diagnostic.IMAGE.match(texte)
        if m:
            self.fixe['image'] = [int(m[1]), int(m[2])]
        m = diagnostic.CAPTURE.fullmatch(texte)
        if m:
            self.fixe['secondes_par_image'] = float(m[3])

    def exception(self, texte):
        self.erreur = {'type': 'exception'}
        for ligne in texte.splitlines():
            m = diagnostic.LIEU.match(ligne)
            if m and diagnostic.du_programme(m[1]):      # fichiers du programme seulement
                self.erreur['lieu'] = '%s ligne %s, %s' % m.groups()
            if ligne.split(':', 1)[0] in diagnostic.ERREURS:
                self.erreur['type'] = ligne.split(':', 1)[0]
        return 'erreur'

    def clore(self, resultat):
        """Le JSON, une seule fois ; None ensuite."""
        if self.fin:
            return None
        self.fin = True
        fin = self.t()
        if resultat == 'arretee' and 'secondaire' not in self.noms and self.vu.get('tests'):
            resultat = 'test_seul'
        t = self.tube or (telescope.lire() if telescope.renseigne() else None)
        etapes = [[n, d, round(f - d, 1)] for (n, d), f in zip(self.phases, [p[1] for p in self.phases[1:]] + [fin])]
        materiel = {k: v for k, v in self.fixe.items() if k not in ('version', 'systeme')}
        if t:
            materiel.update(focale=round(t['focale']), diametre=round(t['diametre']))
        s = dict(resultat=resultat, etape_fin=self.phases[-1][0], duree_s=fin, etapes=etapes, bords=self.bords, lumieres=self.lumieres,
                 interventions=self.gestes, compteurs=dict(self.comptes), **self.vu)
        if t:
            s['tolerances_px'] = telescope.marges(t)
        if self.erreur:
            s['erreur'] = self.erreur
        d = dict(schema=SCHEMA, origine='automatique', id=self.id, version=self.fixe.get('version', diagnostic.VERSION),
                 systeme=self.fixe.get('systeme', 'inconnu'), mode=MODE, materiel=materiel, seance=s)
        texte = json.dumps(d, ensure_ascii=False, allow_nan=False)
        if len(texte) > envoi.MAXI:                      # jamais de JSON coupe
            s['lumieres'], s['interventions'], s['raccourci'] = [], [], True
            texte = json.dumps(d, ensure_ascii=False, allow_nan=False)
        return texte


_verrou, _cours, _fil, etat = threading.RLock(), None, None, None       # etat : None, 'envoye', 'hors_ligne', 'refuse'


def ouvrir():
    """Appele par le lancement seulement : ni les tests ni la demonstration n'ouvrent de bilan. Un « Non » ne note rien."""
    global _cours
    with _verrou:
        _cours = None if accord() is False or not envoi.actif() else Bilan()


def fermer():
    global _cours
    with _verrou:
        _cours = None


def noter(texte):
    """Appele par le journal : ne doit jamais gener une mesure."""
    global _cours
    try:
        with _verrou:
            b = _cours
            if b is None:
                return
            if texte.startswith(REPRISE):                # nouvel essai, nouveau numero ; le precedent n'est envoye qu'une fois
                _partir(b.clore('relancee'))
                b = _cours = Bilan(fixe=b.fixe)
            elif b.fin:
                return
            elif TUBE.match(texte) and telescope.renseigne():
                b.tube = dict(telescope.lire())
            resultat = b.noter(texte)
            if resultat:
                _partir(b.clore(resultat))
    except Exception:
        fermer()


def images_permises():
    """Numero de la seance si les images des soucis peuvent partir (PC direct) : seance reelle en cours et « Oui » au texte actuel."""
    with _verrou:
        return _cours.id if MODE == 'direct' and _cours is not None and accord() is True else None


def finir(arret, attendre=4.):
    """Fenetre fermee et camera rendue : la seance non terminee est close ici. Attend l'envoi un court instant, sans insister."""
    try:
        with _verrou:
            if _cours is not None and not _cours.fin:
                _partir(_cours.clore('arretee' if arret else 'interrompue'))
        if _fil is not None:
            _fil.join(attendre)
    except Exception:
        pass
    fermer()


def _partir(texte):
    global _fil
    if texte is None or accord() is not True:           # accord relu au moment d'envoyer
        return

    def partir():
        global etat
        try:
            etat = envoi.envoyer(texte)
        except Exception:
            etat = 'refuse'
    _fil = threading.Thread(target=partir, daemon=True)
    _fil.start()


def ligne():
    """Pour la page « i »."""
    if not accord():
        return 'désactivés'
    return {'envoye': 'activés · dernier bilan envoyé', 'hors_ligne': 'activés · hors ligne, bilan abandonné',
            'refuse': 'activés · dernier bilan non reçu'}.get(etat, 'activés')
