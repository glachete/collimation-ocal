"""Collimation visuelle OCAL, manuel OCAL 4.0, chap. 3. Ancien guidage avec --pas-a-pas.

Mesures directes, sauf pendant le réglage visuel du secondaire dans OcalQt. Etape 4 dans la fenetre « OCAL en direct » (reflet_ocal.py). Fond clair : plafond blanc a la maison, ciel sur le terrain.

Deroule : fond clair -> trois references (porte-oculaire, secondaire, primaire), verrouillees pour la seance
-> etapes 1 a 3 en deux passages (primaire : vis A puis rotation ; secondaire : vis B/C),
repetes jusqu'a ce que le secondaire soit bon juste apres le primaire -> hauteur du secondaire
mesuree et comparee au repere (jamais de vis centrale demandee) -> etape 4 a la main
avec le reflet de l'OCAL en gros plan -> controle final des deux bords, sans geste.

Ordre et roles des gestes : etapes_ocal.py. Mesure : mesure_ocal.py (Codex).
Ne touche jamais au Center Code ni a Save Parameters. X/Y : le centre valide est repris tel quel ; un nouveau
centre n'est pris qu'avec l'accord de utilisateur, si le porte-oculaire s'en est ecarte de plus de 2 px.
Toutes les phrases viennent d'une liste finie (PHRASES + etapes_ocal) : voix naturelle en cache, meme hors ligne.
"""
from pathlib import Path
from collections import deque
from contextlib import contextmanager
import hashlib, json, queue, re, subprocess, sys, threading, time, traceback, webbrowser

import numpy as np
import bilan
import donnees
import langue
import capture_ocal
import diag_cible
from langue import tr
import center_code as CC
import systeme as SY        # avant ocalqt : sous Linux il le remplace
import ocalvue as o
from disposition import bureau
import echecs as ECH
import etapes_ocal as EO
import flux_ocal as FX
import araignee_ocal as AR
import reflet_ocal as RO
import reprise
from en_direct import DIRECT
import telescope
import ocal_modele as MO
import trois_vis as TV
import tutoriel
import tailles
import rotation_ocal as RT
import maj
import diagnostic
import envoi
import parcours_ocal as PO
from scene import SCENE, deux_bords

BASE = Path(__file__).resolve().parent
JOURNAL = donnees.fichier('guidage.log')
GESTES_OCAL = donnees.fichier('gestes_ocal.json')   # sens appris de chaque geste (etat de seance, hors git)
FOCUS_PRIM = donnees.fichier('focus_primaire.json')
SAY = BASE.parent / 'say.ps1'
VOIX = 'fr-FR-EloiseNeural'     # choisie par utilisateur le 15/12 (Denise : 'fr-FR-DeniseNeural')
VITESSE = '-8%'    # un peu plus lent que la normale, pour comprendre depuis le tube
SEUIL_CONF = 0.55  # confiance minimale pour un mot entendu (vrais OK de utilisateur : 0,57 a 0,95)
DROIT = 'Les deux mouvements ne sont pas à angle droit, on recommence. '
SEUIL_OK_LACHE = 0.4  # « clique OK » une fois la vis lachee : un OK mal entendu y est sans risque
SEUIL_STOP = 0.7   # plus exigeant pour arreter, pour eviter un arret sur un bruit

CP = 'Camera Parameters/'
F, E, Z = CP + 'Focus', CP + 'Exposure', CP + 'Zoom'
GAIN, LUM, AF, AE = CP + 'Gain', CP + 'Brightness', CP + 'Auto Focus', CP + 'Auto Exposure'
X, Y, R = 'Center Settings/X', 'Center Settings/Y', 'Circle 1 Settings/Radius'
OFF = 'Center Settings/Enable Center Offset'
EO_PO = 672         # marque « le vert designe le porte-oculaire, secondaire pas encore mesure » ; jamais une taille
R2 = 'Circle 2 Settings/Radius'
HAUTEUR = donnees.fichier('hauteur_secondaire.json')   # repere de la hauteur apparente du secondaire (hors git)
TOL_HAUTEUR = 2.0  # ecart admis avec ce repere (px) : bruit et pose 0,7 px, porte-oculaire a 3 mm pres environ 1 px
PAS_BC = 1.5       # B/C : progres maximal du secondaire (px) avant de recentrer l'image du primaire, qui part
                   # environ dix fois plus vite (16/12 : 1,6 px contre 22) et viendrait couvrir le bord mesure
CYCLES = 12        # allers-retours primaire / secondaire au plus
TOL_REPERE = 4.0   # hauteur du secondaire d'une seance a l'autre : 3 px d'ecart le 16/12 sans y toucher
TOL_PO = 2.0       # ecart admis entre le centre valide et le porte-oculaire mesure (px)
ZOOM_OEIL = 3.4     # zoom d'OcalQt pendant le reglage a l'oeil : le secondaire remplit l'ecran (16/12)
MICRO = '--pas-a-pas' in sys.argv and '--micro' in sys.argv   # 16/12, utilisateur : repondre au clic, micro ferme (il y a du monde autour)
# Demande de l'utilisateur, 29/12 : dire que l'OCAL a fini, et la suite.
SUITE_ETOILE = ' La collimation à l’OCAL est terminée. Fais maintenant la collimation sur étoile. Tu peux cliquer sur Stop.'
OVER = ['Circle %d Settings/Enable' % i for i in (1, 2, 3)] + ['Reticle Settings/Enable']

MOTS = {'passe': 'passe', 'OK': 'ok', 'okay': 'ok', 'oké': 'ok', 'oui': 'ok', 'non': 'non', 'répète': 'repete',
        'stop': 'stop', 'arrête': 'stop'}
# Mots reconnus mais sans effet : le micro y range une partie des bruits au lieu de les prendre pour un oui
# ou un non (matin du 15/12 : une vingtaine de faux mots en 90 secondes).
LEURRES = ("d'accord", "c'est bon", "c'est fait", 'vas-y', 'mesure')

SUITE = 3               # images de suite avant de croire qu'une vis a bouge
IMMOBILE, GESTE = 2., 5.        # px : en dessous rien n'a bouge ; au-dela c'est un vrai geste, meme apres un controle pour rien
# Bord que le controle n'arrive pas a lire : le nommer.
NON_LUS = {
    ('primaire',): 'Le contrôle ne lit pas le bord du primaire. Dégage le champ, puis clique sur Contrôler.',
    ('secondaire',): 'Le contrôle ne lit pas le bord du secondaire. Dégage le champ, puis clique sur Contrôler.',
    ('primaire', 'secondaire'): 'Le contrôle ne lit pas les deux bords. Dégage le champ, puis clique sur Contrôler.'}
TENUE = 2.              # s : un bord perdu moins longtemps ne change rien a l'affichage
PHRASES = {
    'rot_prete': "Rotation. Ne touche pas à la vis centrale.",
    'rot_appuis': "Prends ton temps. Tiens le support, puis libère juste la pression des appuis. Je te donne le sens quand "
                  "le miroir est libre. Rien à cliquer.",
    'rot_plus': "Vu de face, horaire, très lentement.",
    'rot_moins': "Vu de face, antihoraire, très lentement.",
    'rot_repose': "Garde la position. Rétablis les trois appuis, retire la main, puis clique OK.",
    'rot_ok': "Alignement horizontal validé.",
    'rot_pause': "Arrêt. Vérifie les appuis.",
    'rot_valider': "Trois vis en appui ? Clique OK, sinon stop.",
    'accueil': "Fond clair, jamais le Soleil.",
    'focus_po': "Première référence : le bord du porte-oculaire. Ne touche à rien.",
    'bon_po': "Porte-oculaire mesuré : c'est mon centre.",
    'explication': "Pendant les réglages, tu ne dis rien. Dès que je donne la vis et le sens, tourne doucement. "
                   "À stop, lâche. Si je dis inverse, repars dans l'autre sens.",
    'focus_primaire': "Troisième référence : le bord du primaire.",
    'focus_secondaire': "Deuxième référence : le bord du secondaire.",
    'mesure_primaire': "Je mesure le bord du primaire.",
    'mesure_secondaire': "Je mesure le bord du secondaire.",
    'bon_primaire': "Le bord du primaire est centré.",
    'bon_secondaire': "Le bord du secondaire est centré à gauche et à droite.",
    'recontrole': "Je recontrôle le primaire, puisque le secondaire a bougé.",
    'remesure': "Je remesure.",
    'instable': "La mesure bouge encore. Ne touche plus au télescope.",
    'instable_primaire': "La lecture du bord du primaire bouge encore. Ne touche plus au télescope.",
    'instable_secondaire': "La lecture du bord du secondaire bouge encore. Ne touche plus au télescope.",
    'perdu': "Stop. Je ne vois plus le bord : écarte un peu la main.",
    'cache': "Écarte un peu la main, je ne vois plus assez le bord.",
    'temps': "Je ne vois pas de mouvement. Je remesure.",
    'lache_ok': "Lâche la vis, puis clique OK.",
    'continue': "Continue.",
    'doucement': "Doucement.",
    'bloque': "Les réglages ne convergent plus. On s'arrête là : ne touche plus aux vis, et regarde le journal "
              "avec Claude.",
    'trop': "Trop de gestes pour cette fois. On s'arrête là.",
    'cercles': "Le secondaire est réglé. Je cherche le reflet de l'OCAL dans le primaire. Ne touche à rien.",
    'po_decale': "Le porte-oculaire n'est plus sur le centre validé. Clique OK pour prendre le nouveau centre, ou non pour "
                 "arrêter.",
    'hauteur_repere': "Je garde la hauteur actuelle du secondaire comme repère. Je la vérifierai à chaque séance.",
    'hauteur_ok': "Hauteur du secondaire vérifiée : elle n'a pas bougé.",
    'hauteur_bouge': "Attention : la hauteur du secondaire a changé. Vérifie d'abord que le porte-oculaire est à son "
                     "repère. Clique OK pour prendre cette hauteur comme nouveau repère, ou non pour arrêter.",
    'etape4': "Quatrième étape, avec les vis du primaire. Dans le gros plan, amène la tache rouge de l'OCAL au centre "
              "du cercle bleu. Ne tiens pas compte de la pastille. À gauche, le réticule doit suivre l'araignée. "
              "Clique OK quand c'est bon.",
    'reflet_absent': "Je ne trouve pas bien le reflet de l'OCAL. Je te montre ma meilleure image : règle à l'œil, "
                     "ou clique Stop. Clique OK quand c'est bon.",
    'oeil': "À toi, à l'œil dans OcalQt. Le bord du secondaire dans le vert, le disque clair dans le rouge. "
            "Corrige la première ligne rouge de la petite fenêtre, puis la suivante. Clique OK quand c'est vert.",
    'oeil_encore': "Ce n'est pas encore dans la marge. Corrige les vis en rouge, puis clique OK.",
    'oeil_loin': "Je ne mesure pas bien un des bords. Regarde dans OcalQt : le fond clair doit être uniforme, et les "
                 "miroirs à peu près centrés. Puis clique OK.",
    'lecon': "J'apprends les trois vis. Ne touche à rien, et clique OK.",
    'lecon_1': "Première vis : un huitième de tour, sens horaire, sans forcer. Lâche, puis clique OK.",
    'lecon_2': "Deuxième vis : un huitième de tour, sens horaire, sans forcer. Lâche, puis clique OK.",
    'lecon_3': "Troisième vis : un huitième de tour, sens horaire, sans forcer. Lâche, puis clique OK.",
    'lecon_retour': "Première vis : remets-la en place, un huitième de tour antihoraire. Lâche, puis clique OK.",
    'lecon_reste': "Première vis : pas encore revenue. Tourne encore un peu, sens antihoraire, puis clique OK.",
    'lecon_trop': "Première vis : trop loin. Reviens un peu, sens horaire, puis clique OK.",
    'lecon_muette': "Je n'ai pas vu assez de mouvement. Tourne encore un peu la même vis, puis clique OK.",
    'lecon_refusee': "Les trois directions ne sont pas cohérentes. On recommence avec la première vis.",
    'lecon_finie': "C'est appris. Suis la petite fenêtre : tout doit passer au vert, puis clique OK.",
    'etape4_vis': "Au primaire. Suis la petite fenêtre : la tache rouge va au centre du cercle bleu. "
                  "Quand tout est vert, clique OK.",
    'controle_primaire': "Contrôle final automatique, 1 sur 2 : primaire. L’image peut s’assombrir. Ne touche à rien.",
    'controle_secondaire': "Contrôle final automatique, 2 sur 2 : secondaire. L’image peut s’assombrir. Ne touche à rien.",
    'derive_primaire': "Le bord du primaire n'est plus centré. On reprend les étapes 1 et 2.",
    'derive_secondaire': "Le bord du secondaire n'est plus centré. On reprend les étapes 1 et 2.",
    'fin': "Les deux bords sont dans la tolérance. Le contrôle est terminé. Bonne séance !",
    'abandon': "Les bords ne restent pas centrés. On s'arrête là pour cette fois.",
    'impossible': "Je n'arrive pas à mesurer. Ne touche plus aux vis, et regarde le message sur le panneau.",
    'absent': "La mesure des étapes OCAL n'est pas installée. Je ne te demande aucun geste.",
    'arret': "Guidage arrêté.",
    'probleme': "Le guidage s'est arrêté sur une erreur. Regarde le message sur le panneau.",
}


def vocabulaire():
    return sorted(set(PHRASES.values()) | set(EO.toutes_phrases()))


# Signal d'arret independant de la file d'evenements, verifie pendant les mesures.
ARRET = threading.Event()
horloge = time.monotonic        # remplacee par une horloge simulee dans les tests


BOUGE = 'L’OCAL a bougé : je recommence depuis le début.'


class LumiereChangee(Exception):
    """La trame est impropre au suivi, même si le bord est visible."""


class Arret(Exception):
    pass


class Relancer(Exception):
    """Les references ne valent plus : la seance repart de zero toute seule, sans rien fermer (01/01)."""


class OcalBouge(Relancer):
    """L'OCAL n'est pas a sa place : deux fois de suite, on s'arrete et on le dit."""


DEMARRAGE = 4.          # s laissees a un OCAL branche apres le lancement, avant de l'ouvrir


def signaler(events, ev):
    if ev == 'stop':
        ARRET.set()
    events.put(ev)


def log(*a):
    texte = ' '.join(str(x) for x in a)
    line = time.strftime('%H:%M:%S ') + texte
    bilan.noter(texte)
    DIRECT.noter(texte)
    diag_cible.SUIVI.noter(*a)
    try:                        # disque plein ou fichier bloque : la collimation continue sans cette ligne
        with open(JOURNAL, 'a', encoding='utf8') as f:
            f.write(line + '\n')
    except OSError:
        pass
    try:
        print(line)
    except Exception:
        pass


def devant(nom):
    """Vue en direct toujours au premier plan : elle s'ouvrait derriere les autres fenetres (utilisateur, 17/12)."""
    import cv2
    try:
        cv2.setWindowProperty(nom, cv2.WND_PROP_TOPMOST, 1)
        log('Fenetre', nom, 'au premier plan', cv2.getWindowProperty(nom, cv2.WND_PROP_TOPMOST))
    except cv2.error as exc:
        log('Fenetre', nom, 'premier plan refuse', exc)


def zoom_oeil(vert):
    """Le secondaire entier dans la vue, quelle que soit sa taille : le grossissement de reference va jusqu'a 421 px."""
    return min(ZOOM_OEIL, np.floor(10 * ZOOM_OEIL * tailles.REFERENCE['secondaire'] / max(vert, 1)) / 10)


def lire_focus_primaire():
    """Dernier focus net sur le primaire (point de depart de mesure_ocal)."""
    try:
        d = json.loads(FOCUS_PRIM.read_text(encoding='utf8'))
        return int(d['focus']), int(d['exposition'])
    except (OSError, ValueError, KeyError, TypeError):
        return 280, -2


# ---------- Voix et oreille ----------

class Voix:
    """Phrases enregistrees une fois par say.ps1 (voix neuronale, cache mp3 du dossier « voix »), puis jouees
    par lecteur_voix.ps1 : le meme lecteur que say.ps1 (MediaPlayer), lance une seule fois pour la seance.
    Le lecteur MCI de Windows, utilise avant, se bloquait ou restait muet (essais du 15/12)."""

    def __init__(self):
        self.proc, self.lock, self.reponses = None, threading.Lock(), queue.Queue()

    def demarrer(self):
        if self.proc is not None:
            return self.proc.poll() is None
        try:
            self.proc = subprocess.Popen(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(BASE / 'lecteur_voix.ps1')],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding='utf-8', bufsize=1, creationflags=0x08000000)
            threading.Thread(target=self._lire, daemon=True).start()
            if self.reponses.get(timeout=20) == 'PRET':
                return True
        except Exception as exc:
            log('Lecteur de voix', exc)
        log('Lecteur de voix indisponible')
        return False

    def _lire(self):
        for ligne in self.proc.stdout:
            self.reponses.put(ligne.strip())

    def commande(self, cmd, delai=3.0):
        with self.lock:
            if not self.demarrer():
                return False
            try:
                while not self.reponses.empty():
                    self.reponses.get_nowait()
                self.proc.stdin.write(cmd + '\n')
                self.proc.stdin.flush()
                r = self.reponses.get(timeout=delai)
            except Exception as exc:
                log('Lecteur de voix', cmd[:5], exc)
                return False
        if not r.startswith('OK'):
            log('Lecteur de voix', cmd, r)
        return r.startswith('OK')

    def charger(self, phrases):
        """Ouvre les phrases a l'avance : la lecture est ensuite immediate (Stop, Inverse !)."""
        for text in phrases:
            if self.fichier(text).exists():
                self.commande('LOAD %s' % self.fichier(text))

    @staticmethod
    def fichier(text):
        cle = hashlib.sha1(f'{VOIX}|{VITESSE}|{text}'.encode('utf-8')).hexdigest()
        return (SAY.parent / 'voix' / (cle + '.mp3')).resolve()

    def enregistrer(self, text):
        try:
            subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(SAY),
                            '-Text', text, '-Voice', VOIX, '-Speed', VITESSE, '-CacheOnly'],
                           capture_output=True, timeout=60, creationflags=0x08000000)
        except Exception as exc:
            log('Enregistrement voix', exc)
        return self.fichier(text).exists()

    def preparer(self, phrases):
        manquent = [t for t in phrases if not self.fichier(t).exists()]
        for t in manquent:
            self.enregistrer(t)
        return [t for t in manquent if not self.fichier(t).exists()]

    def jouer(self, text):
        """Lance la phrase et rend sa duree (s), sans attendre la fin. Jamais d'enregistrement ici
        (hors ligne au telescope) : une phrase absente passe a la voix Windows, et le journal le dit."""
        if SY.LINUX or SY.MAC:      # pas de voix : tout est ecrit dans la fenetre
            return 0.
        f = self.fichier(text)
        if f.exists() and self.commande('PLAY %s' % f):
            return f.stat().st_size / 6000          # MP3 a 48 kbit/s : duree exacte du fichier
        log('VOIX DE SECOURS (Windows)', repr(text))
        try:
            import win32com.client
            if not hasattr(self, 'sapi'):
                self.sapi = win32com.client.Dispatch('SAPI.SpVoice')
            self.sapi.Speak(text, 3)
        except Exception as exc:
            log('Voix de secours', exc)
        return 0.25 + 0.07 * len(text)

    def fermer(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(3)
            except Exception:
                self.proc.kill()


class Oreille:
    def __init__(self, events):
        self.events = events
        self.muet = float('inf')
        self.passer = threading.Event()
        self.seuil_ok = SEUIL_CONF
        self.p = None
        self.ouvrir()

    def ouvrir(self):
        if self.p is not None or not MICRO:
            return
        try:
            self.p = subprocess.Popen(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(BASE / 'ecoute.ps1'),
                 '-Mots', ';'.join([*MOTS, *LEURRES])],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding='utf-8', creationflags=0x08000000)
            threading.Thread(target=self.lire, args=(self.p,), daemon=True).start()
        except Exception as exc:
            log('Ecoute indisponible', exc)

    def lire(self, proc):
        for line in proc.stdout:
            if proc is not self.p:
                return
            mot, _, conf = line.strip().rpartition('|')
            try:
                conf = float(conf)
            except ValueError:
                continue
            if mot == 'passe':
                if conf >= SEUIL_CONF and proc is self.p:
                    self.passer.set()
                continue
            seuil = {'stop': SEUIL_STOP, 'ok': self.seuil_ok}.get(MOTS.get(mot), SEUIL_CONF)
            ignore = time.monotonic() < self.muet or conf < seuil or mot not in MOTS
            log('Entendu', repr(mot), conf, '(ignore)' if ignore else '')
            if not ignore and proc is self.p:
                signaler(self.events, MOTS[mot])

    def fermer(self):
        proc, self.p = self.p, None
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)


PREFERENCES = donnees.fichier('preferences.json')      # hors git


def info_masquee():
    try:
        return bool(json.loads(PREFERENCES.read_text(encoding='utf8'))['info_masquee'])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def masquer_info(oui):
    d = donnees.lire(PREFERENCES)           # garder aussi la langue choisie
    donnees.ecrire(PREFERENCES, {**(d if isinstance(d, dict) else {}), 'info_masquee': bool(oui)})


def tutoriel_a_montrer():
    """Une seule fois, et seulement si aucune vis n'est encore apprise (utilisateur, 31/12). Ensuite : page « i »."""
    d = donnees.lire(PREFERENCES)
    return tutoriel.disponible() and not (isinstance(d, dict) and d.get('tutoriel_vu')) and not TV.TroisVis('secondaire').appris


def materiel(camera, famille):
    """Lignes « Ton matériel » du mode d'emploi."""
    t, m = telescope.lire(), telescope.marges()
    v = lambda x: ('%.1f' % x).replace('.', ',').replace(',0', '')
    k = MO.facteur(famille)
    lignes = [('Télescope', 'F %g · D %g · f/%s' % (t['focale'], t['diametre'], v(t['focale'] / t['diametre']))),
              ('OCAL', MO.CHOIX[famille] + (' (branché : %s)' % camera if camera else ' (non branché)')),
              ('Center Code', '%.12g / %.12g' % CC.attendu(camera or MO.nom) if CC.attendu(camera or MO.nom) else 'à saisir dans Matériel'),
              ('Tolérances', TV.nommer('Vis B C %s px · vis A %s px · vis 1 2 3 %s px') % tuple(v(m[n]) for n in ('position', 'disque', 'primaire')))]
    if famille != '4':
        lignes += [('Sur ton image', 'soit %s, %s et %s px de ce modèle' % tuple(v(m[n] * k) for n in ('position', 'disque', 'primaire'))),
                   ('À savoir', 'Modèle jamais essayé : échelle à vérifier, fais d’abord un passage sans toucher aux vis')]
    return lignes


class Panneau(threading.Thread):
    """Petit panneau toujours visible : ecart en pixels, phrase en cours, boutons de secours."""

    def __init__(self, events, demo=False):
        self.demo = demo
        super().__init__(daemon=True)
        self.clic_ok = threading.Event()
        self.reponse, self.dernier_clic = 'ok', -9.
        self.events, self.q, self.pret = events, queue.Queue(), threading.Event()

    def clic(self, ev):
        """Un bouton coupe la phrase en cours. Un double clic ne compte qu'une fois ; Stop passe toujours."""
        t = time.monotonic()
        if ev != 'stop' and t - self.dernier_clic < .6:
            return
        self.dernier_clic = t
        if ev == 'stop':
            self.msg('Je ferme Collimation et OcalQt…')
        if ev in ('ok', 'non'):
            self.reponse = ev
            self.clic_ok.set()
        signaler(self.events, ev)

    def run(self):
        if '--pas-a-pas' in sys.argv:
            return self.run_ancien()
        try:
            self.run_visuel()
        finally:
            # Libérer les références Tk depuis le thread qui a créé l'interface.
            import gc
            self.root = self.page = self.page_maj = self.page_bilans = self.page_tuto = None
            gc.collect()

    def run_visuel(self):
        import tkinter as tk
        import panneau_ocal
        root = tk.Tk()
        self.root = root
        root.bind('<<ArreterOCAL>>', lambda ev: self.agir('stop'))
        root.title(tr('Aperçu OCAL · Simulation' if self.demo else 'OCAL · Autonome EXP 4'))
        try:
            root.iconbitmap(default=str(BASE / 'icones' / 'collimation.ico'))
        except tk.TclError:
            pass

        def sous_titre():
            t = telescope.lire()
            return telescope.nom()[:18] or 'F %g · D %g' % (t['focale'], t['diametre'])

        def autre_langue():
            langue.basculer()
            log('Langue', langue.active())
            root.title(tr('Aperçu OCAL · Simulation' if self.demo else 'OCAL · Autonome EXP 4'))
            d = getattr(root, 'reglages_ocal', None)
            if d is not None and d.winfo_exists():      # formulaire : rouvert dans la nouvelle langue
                d.destroy()
                self.telescope(root)

        # La croix de la fenetre vaut Stop.
        f = panneau_ocal.Fenetre(root, [('Centre', '—', None)] + PO.etapes(None, None, telescope.marges()),
                                 lambda ev: self.telescope(root) if ev == 'telescope' else self.info(root) if ev == 'info'
                                 else autre_langue() if ev == 'langue'
                                 else self.agir(ev), self.demo, sous_titre, cadre=root)
        SCENE.installer(root, f, lambda: o.fenetre(False))
        # A partir d'ici cv2 dessine dans la scene : quoi qu'il arrive ensuite, il faut le rendre.
        try:
            self.afficher(root, f)
        finally:
            SCENE.retirer()

    def afficher(self, root, f):
        import panneau_ocal
        root.protocol('WM_DELETE_WINDOW', lambda: self.clic('stop'))
        SCENE.agrandir()

        def peindre():
            nonlocal panne
            try:
                SCENE.dessiner()
            except Exception as exc:            # l'affichage ne doit jamais arreter une mesure
                if panne != str(exc):
                    panne = str(exc)
                    log('Affichage indisponible', type(exc).__name__, panne)
            root.after(40, peindre)

        panne = None
        afficher_aide = not self.demo and not info_masquee()
        demander = not self.demo and bilan.accord() is None
        montrer_tuto = not self.demo and tutoriel_a_montrer()
        ouverte = lambda p: p is not None and p.f.winfo_exists()
        tour = 0
        if not self.demo:
            neuf = maj.a_presenter(telescope.FICHIER.exists() or tailles.FICHIER.exists())
            if neuf:
                self.page_nouveautes = panneau_ocal.Maj(root, maj.VERSION, None, nouveautes=neuf)
            maj.surveiller(lambda v: self.q.put(('maj', v)))

        def poll():
            nonlocal afficher_aide, demander, montrer_tuto, tour
            try:
                while True:
                    genre, val = self.q.get_nowait()
                    if genre == 'fin':
                        root.destroy()
                        return
                    if genre == 'etapes':
                        n = len(f.etapes) - len(val)            # avant la mesure du centre, sa ligne manque
                        f.etapes = f.etapes[:n] + list(val)
                    elif genre == 'vis':
                        f.vis = val
                    elif genre == 'msg':
                        f.message = val
                    elif genre == 'actions':
                        f.boutons = {**val, 'stop': 'Stop'} if val.get('ok') != 'Fermer' else dict(val)
                    elif genre == 'signaler':
                        self.info(root)
                        self.page.cliquer('signaler')
                    elif genre == 'maj':
                        self.page_maj = panneau_ocal.Maj(root, val, maj.VERSION, lambda ev: webbrowser.open(maj.PAGE), maj.en_ligne)
                        log('Nouvelle version disponible', val)
                    # 'place' : le panneau a sa colonne, rien a deplacer
            except queue.Empty:
                pass
            tour += 1
            if not tour % 5 and not self.demo:          # deux fois par seconde au plus : lisible, et la mesure garde le processeur
                f.direct = DIRECT.lignes()
            f.dessiner()
            if demander and not ouverte(getattr(self, 'page_nouveautes', None)):       # une fenetre a la fois
                demander = False
                self.bilans(root)
            if montrer_tuto and not demander and not ouverte(self.page_bilans) and not ouverte(getattr(self, 'page_nouveautes', None)):
                montrer_tuto = False
                self.tutoriel(root)
            if afficher_aide and 'abc' in f.boutons and not ouverte(self.page_bilans) and not ouverte(self.page_tuto):
                afficher_aide = False
                self.info(root)
            root.after(100, poll)

        root.update()
        poll()
        peindre()
        self.pret.set()
        root.mainloop()

    def run_ancien(self):
        """Panneau du guidage pas a pas (--pas-a-pas)."""
        import tkinter as tk
        bg = '#101b2c'
        root = tk.Tk()
        root.title('Aperçu OCAL · Simulation' if self.demo else 'OCAL · Autonome EXP 4')
        root.attributes('-topmost', True)
        root.resizable(False, False)
        root.configure(bg=bg)
        simple = '--pas-a-pas' not in sys.argv
        lignes = []
        if simple:
            for titre, val, _ in [('Centre · porte-oculaire', '—', None)] + PO.etapes(None, None, telescope.marges()):
                ligne = tk.Frame(root, bg=bg)
                ligne.pack(fill='x', padx=10, pady=3)
                tk.Label(ligne, text=titre, bg=bg, fg='white', font=('Segoe UI', 14)).pack(side='left', padx=(0, 18))
                statut = tk.Label(ligne, text=val, bg=bg, fg='#a6b6c8', font=('Segoe UI', 16, 'bold'))
                statut.pack(side='right')
                lignes.append(statut)
        dist = tk.Label(root, text='—', font=('Segoe UI', 12 if simple else 26, 'bold'), fg='#63e6ff', bg=bg)
        if not simple:
            dist.pack(fill='x')
        vis = [tk.Label(root, text='', font=('Segoe UI', 20 if simple else 22, 'bold'), anchor='w', bg=bg, padx=14) for _ in range(7)]
        msg = tk.Label(root, text='', wraplength=480 if simple else 380, justify='left', font=('Segoe UI', 14 if simple else 11),
                       fg='white', bg=bg, padx=8, pady=6)
        msg.pack(fill='x')
        f = tk.Frame(root, bg=bg)
        f.pack(fill='x')
        def cliquer(ev):
            self.clic(ev)

        boutons = {}
        choix = [('OK','ok'), ('Non','non'), ('Test vis','mesure'), ('Stop','stop')] if simple else [
            ('OK','ok'), ('Non','non'), ('Répète','repete'), ('Mesure','mesure'), ('Stop','stop')]
        for t, ev in choix:
            btn = tk.Button(f, text=t, width=8, command=lambda e=ev: cliquer(e))
            boutons[ev] = btn
            btn.pack(side='left', padx=3, pady=5)
            if simple and ev != 'stop':
                btn.pack_forget()
        if not self.demo:
            tk.Button(root, text='Télescope…', command=lambda: self.telescope(root), relief='flat', fg='#9fb3c8', bg=bg,
                  activebackground=bg).pack(anchor='w', padx=6, pady=(0, 4))
        root.protocol('WM_DELETE_WINDOW', lambda: signaler(self.events, 'stop'))
        root.geometry('+30+30')

        def poll():
            try:
                while True:
                    kind, val = self.q.get_nowait()
                    if kind == 'fin':
                        root.destroy()
                        return
                    if kind == 'etapes':
                        for w, (_, valeur, ok) in zip(lignes[-len(val):], val):
                            couleur = {True:'#4be37a',False:'#ff7979',None:'#b7c5d5'}[ok]
                            w.config(text=('✓  ' if ok else '') + valeur, fg=couleur)
                    elif kind == 'actions':
                        for ev, btn in boutons.items():
                            if ev == 'stop':
                                continue
                            btn.pack_forget()
                            if ev in val:
                                btn.config(text=val[ev], width=0, padx=8)
                                btn.pack(side='left', before=boutons['stop'], padx=3, pady=5)
                    elif kind == 'place':
                        root.update_idletasks()
                        x, y = val
                        root.geometry('+%d+%d' % (max(0, min(x, root.winfo_screenwidth()-root.winfo_reqwidth()-16)),
                                                  max(0, min(y, root.winfo_screenheight()-root.winfo_reqheight()-100))))
                    elif kind == 'vis':         # rouge hors tolerance, vert quand c'est bon (utilisateur, 16/12)
                        if not simple:
                            (dist.pack_forget if val else lambda: dist.pack(fill='x', before=msg))()
                        for i, w in enumerate(vis):
                            if i < len(val):
                                w.config(text=val[i][0], fg={True: '#4be37a', False: '#ff5b5b', None: '#8a97a8'}[val[i][1]])
                                w.pack(fill='x', before=msg)
                            else:
                                w.pack_forget()
                    else:
                        (msg if kind == 'msg' else dist).config(text=val)
            except queue.Empty:
                pass
            root.after(100, poll)

        poll()
        self.pret.set()
        root.mainloop()

    page = page_bilans = page_tuto = None

    def tutoriel(self, root, scene=0):
        if self.page_tuto and self.page_tuto.f.winfo_exists():
            return
        d = donnees.lire(PREFERENCES)
        donnees.ecrire(PREFERENCES, {**(d if isinstance(d, dict) else {}), 'tutoriel_vu': True})
        self.page_tuto = tutoriel.Tutoriel(root, scene)

    def bilans(self, root):
        """Question des bilans automatiques : au premier lancement, puis depuis la page « i ». Fermer la fenetre vaut « Non »."""
        import panneau_ocal
        if self.page_bilans and self.page_bilans.f.winfo_exists():
            self.page_bilans.f.lift()
            return
        self.page_bilans = panneau_ocal.Accord(root, bilan.accord, bilan.choisir)

    def agir(self, ev):
        """Un bouton de la collimation ferme le mode d'emploi, qui cachait l'image d'OcalQt (17/12)."""
        if self.page and self.page.f.winfo_exists():
            self.page.f.destroy()
        if self.page_tuto and self.page_tuto.f.winfo_exists():
            self.page_tuto.f.destroy()
        fenetre = getattr(self.root, 'reglages_ocal', None)
        if fenetre is not None and fenetre.winfo_exists():
            fenetre.destroy()
        self.clic(ev)

    def signaler(self=None):
        """Prepare le diagnostic et l'envoie, seulement sur ce clic. Sans envoi possible, il est montre dans son dossier.
        Rend la phrase a afficher ; la suite de l'envoi la remplace."""
        verrou = diag_cible.EN_COURS              # du clic a la fin des deux envois : un double clic ne renvoie rien
        if not verrou.acquire(False):
            return 'Envoi déjà en cours.'
        try:
            f = diagnostic.exporter()
        except (OSError, ValueError):
            verrou.release()
            return 'Aucune séance à signaler : lance d’abord la collimation.'
        if envoi.actif() and self is not None:
            trame = getattr(self, 'trame_echec', None) or getattr(self, 'trame_ocal', None)
            lot = None
            try:
                texte = f.read_text(encoding='utf8')
                lot = diag_cible.SUIVI.lot(maj.VERSION, MO.famille, telescope.lire(), trame)
                if lot[1]:
                    choix = diag_cible.confirmer(self.page.f, lot)
                    if choix is None:
                        verrou.release()
                        return 'Envoi annulé.'
                    if choix == 'images':       # une petite image dans le rapport : elle arrive meme si la suite est coupee
                        petit = capture_ocal.preparer(texte, trame or lot[1][-1], envoi.MAXI)
                        if petit:
                            texte = petit[0]
                            f.write_text(texte, encoding='utf8')
                    else:
                        lot = None
                else:
                    lot = None
            except Exception as exc:
                log('Aperçu impossible', type(exc).__name__)
                verrou.release()
                return 'Aperçu indisponible. Rien envoyé.'
            def dire(phrase):
                if self.page:
                    self.page.rapport = phrase
            def partir():
                try:
                    envoyer()
                finally:
                    verrou.release()
            def envoyer():
                try:
                    etat = envoi.envoyer(texte)
                except Exception as exc:
                    log('Envoi du diagnostic', type(exc).__name__)
                    etat = 'refuse'
                log('Envoi du diagnostic', etat)
                if etat == 'refuse':
                    SY.montrer_fichier(f)
                if etat == 'envoye' and lot:
                    return dire(diag_cible.joindre(lot, dire))
                dire({'envoye': 'Rapport envoyé. Merci !',
                      'hors_ligne': 'Pas d’Internet. Connecte-toi, puis clique de nouveau pour envoyer le rapport.',
                      'refuse': 'L’envoi n’a pas marché. Envoie Diagnostic-OCAL.json à la personne qui t’a partagé le programme.'}[etat])
            threading.Thread(target=partir, daemon=True).start()
            return 'Envoi du rapport…'
        verrou.release()
        SY.montrer_fichier(f)
        return 'Diagnostic-OCAL.json est prêt. Envoie-le à la personne qui t’a partagé le programme.'

    def info(self, root):
        """Mode d'emploi : au premier lancement, puis avec le petit « i » (utilisateur, 17/12)."""
        import panneau_ocal
        d = getattr(root, 'reglages_ocal', None)
        if d is not None and d.winfo_exists():
            d.lift()
            return
        if self.page and self.page.f.winfo_exists():
            self.page.f.lift()
            return self.page
        vue = [MO.detecter()]

        def clic(ev):
            if ev == 'signaler':
                return self.signaler()
            if ev == 'bilans':
                return self.bilans(root)
            if str(ev).startswith('tutoriel:'):
                root.after(1, self.page.f.destroy)      # une fenetre a la fois
                return self.tutoriel(root, int(ev[9:]))
            if ev == 'telescope':
                d = self.telescope(root)[0]
                def retour(e):
                    if e.widget == d and self.page.f.winfo_exists():
                        vue[0] = MO.detecter()
                d.bind('<Destroy>', retour, add='+')
            else:
                masquer_info(not info_masquee())
        self.page = panneau_ocal.Info(root, lambda: materiel(*vue[0]), info_masquee, clic, bilan.ligne)
        root.aide_ocal = self.page.f
        return self.page

    @staticmethod
    def telescope(root):
        """Focale, diametre et modele d'OCAL ; les marges sont recalculees pendant la saisie, prises en compte aussitot."""
        import tkinter as tk
        bg, t = '#0f1a36', telescope.lire()
        ancien = getattr(root, 'reglages_ocal', None)
        if ancien is not None and ancien.winfo_exists():
            ancien.lift()
            return root.formulaire_ocal
        aide = getattr(root, 'aide_ocal', None)
        if aide is not None and aide.winfo_exists():
            aide.withdraw()
        d = root.reglages_ocal = tk.Toplevel(root, bg=bg, padx=26, pady=20)
        def reafficher(e):
            if e.widget == d and aide is not None and aide.winfo_exists():
                aide.deiconify()
        d.bind('<Destroy>', reafficher, add='+')
        d.title(tr('Télescope et OCAL'))
        d.attributes('-topmost', True)
        champs = {}
        for i, (nom, k) in enumerate((('Focale F (mm)', 'focale'), ('Diamètre D (mm)', 'diametre'))):
            tk.Label(d, text=tr(nom), fg='#eef3ff', bg=bg, font=('Segoe UI', -21)).grid(row=i + 2, column=0, sticky='w', pady=7)
            champs[k] = tk.StringVar(value='%g' % t[k] if telescope.renseigne() else '')      # jamais le telescope d'un autre
            tk.Entry(d, textvariable=champs[k], width=7, font=('Segoe UI Semibold', -23), justify='center', bg='#1c2a4e', fg='#eef3ff',
                     insertbackground='#63e6ff', relief='flat', highlightthickness=2, highlightbackground='#3a5082',
                     highlightcolor='#63e6ff').grid(row=i + 2, column=1, padx=(18, 0), pady=4, ipady=5, sticky='w')
        bilan = tk.Label(d, fg='#a9b8dc', bg=bg, justify='left', font=('Segoe UI', -20))
        bilan.grid(row=8, column=0, columnspan=3, sticky='w', pady=6)
        bouton = tk.Button(d, text=tr('Enregistrer'), relief='flat', bd=0, bg='#63e6ff', activebackground='#9aeeff', fg='#090f22',
                           font=('Segoe UI Semibold', -20), padx=24, pady=8, cursor='hand2')
        bouton.grid(row=10, column=0, columnspan=3)
        tk.Label(d, text=tr('En millimètres, sans Barlow ni réducteur.'), fg='#a9b8dc', bg=bg, justify='left', wraplength=210,
                 font=('Segoe UI', -18)).grid(row=2, column=2, rowspan=2, padx=(14, 0), sticky='w')
        aides = tk.Frame(d, bg=bg)              # corrections proposees : elles remplissent les cases, rien n'est enregistre
        aides.grid(row=9, column=0, columnspan=3, sticky='w')
        vues = MO.detecter()[0]
        # Center Code : lu dans OcalQt, saisi ici seulement si on change d'OCAL (utilisateur, 18/12)
        camera, code = vues or MO.nom, CC.attendu(vues or MO.nom)
        famille = MO.NOMS.get(camera.strip().lower(), '4')
        ocals = CC.ocals()
        # OCAL en service : celui du Center Code ; aucun code encore, le seul enregistre de ce modele est propose
        meme = [i for i, x in enumerate(ocals) if (x['code'] == code if code else x['modele'] == famille)]
        choisi = {'ocal': meme[0] if meme and (code or len(meme) == 1) else None, 'neuf': False}
        implicite = None
        if code and choisi['ocal'] is None:         # Center Code deja connu, pas encore dans la liste
            ocals.append({'nom': '', 'modele': MO.choix(), 'code': code})
            implicite = choisi['ocal'] = len(ocals) - 1
        depart = ocals[choisi['ocal']] if choisi['ocal'] is not None else {'nom': '', 'modele': MO.choix(), 'code': code}
        tk.Label(d, text='Center Code', fg='#eef3ff', bg=bg, font=('Segoe UI', -21)).grid(row=7, column=0, sticky='w', pady=7)
        champs['code'] = tk.StringVar(value='%.12g / %.12g' % depart['code'] if depart['code'] else '')
        tk.Entry(d, textvariable=champs['code'], width=21, font=('Segoe UI Semibold', -21), justify='center', bg='#1c2a4e',
                 fg='#eef3ff', insertbackground='#63e6ff', relief='flat', highlightthickness=2, highlightbackground='#3a5082',
                 highlightcolor='#63e6ff').grid(row=7, column=1, padx=(18, 0), pady=4, ipady=5, sticky='w')
        modele = tk.StringVar(value=MO.CHOIX.get(depart['modele'], MO.CHOIX['auto']))
        tk.Label(d, text=tr('Modèle d’OCAL'), fg='#eef3ff', bg=bg, font=('Segoe UI', -21)).grid(row=6, column=0, sticky='w', pady=7)
        affiche = tk.StringVar(value=tr(modele.get()) + '   ▾')
        modele.trace_add('write', lambda *_: affiche.set(tr(modele.get()) + '   ▾'))
        liste = tk.Menubutton(d, textvariable=affiche, relief='flat', bd=0, bg='#1c2a4e', fg='#eef3ff', activebackground='#26345a',
                              activeforeground='#63e6ff', font=('Segoe UI Semibold', -19), padx=14, pady=8, cursor='hand2',
                              highlightthickness=2, highlightbackground='#3a5082', width=25)
        menu = tk.Menu(liste, tearoff=0, bg='#1c2a4e', fg='#eef3ff', activebackground='#63e6ff', activeforeground='#090f22',
                       relief='flat', bd=0, font=('Segoe UI', -19))
        for texte in MO.CHOIX.values():
            menu.add_command(label=tr(texte), command=lambda t=texte: modele.set(t))
        liste['menu'] = menu
        liste.grid(row=6, column=1, padx=(18, 0), sticky='w')
        # Deux listes, telescopes et OCAL : choisir rappelle tout, « Ajouter » vide les champs (utilisateur, 29/12)
        tubes, ajout = telescope.connus(), {'telescope': False, 'cle': None}
        libelle = lambda k: 'F %g · D %g' % tubes[k][::-1]

        def rangee(ligne, titre, texte_ajout, ajouter, entrees):
            tk.Label(d, text=tr(titre), fg='#63e6ff', bg=bg, font=('Segoe UI Semibold', -22)).grid(row=ligne, column=0, sticky='w', pady=(14, 7))
            montre = tk.StringVar()
            b = tk.Menubutton(d, textvariable=montre, relief='flat', bd=0, bg='#1c2a4e', fg='#eef3ff', activebackground='#26345a',
                              activeforeground='#63e6ff', font=('Segoe UI Semibold', -19), padx=14, pady=8, cursor='hand2',
                              highlightthickness=2, highlightbackground='#3a5082', width=25)
            mm = tk.Menu(b, tearoff=0, bg='#1c2a4e', fg='#eef3ff', activebackground='#63e6ff', activeforeground='#090f22',
                         relief='flat', bd=0, font=('Segoe UI', -19))
            for texte, action in entrees:
                mm.add_command(label=texte, command=action)
            b['menu'] = mm
            b.grid(row=ligne, column=1, padx=(18, 0), pady=(14, 7), sticky='w')
            tk.Button(d, text=tr(texte_ajout), command=ajouter, relief='flat', bd=0, bg='#26345a', fg='#63e6ff', activebackground='#3a5082',
                      activeforeground='#9aeeff', font=('Segoe UI Semibold', -18), padx=14, pady=8, cursor='hand2'
                      ).grid(row=ligne, column=2, padx=(14, 0), pady=(14, 7), sticky='we')
            champ = tk.StringVar()
            tk.Label(d, text=tr('Nom'), fg='#eef3ff', bg=bg, font=('Segoe UI', -21)).grid(row=ligne + 1, column=0, sticky='w', pady=7)
            e = tk.Entry(d, textvariable=champ, width=21, font=('Segoe UI Semibold', -21), justify='center', bg='#1c2a4e', fg='#eef3ff',
                         insertbackground='#63e6ff', relief='flat', highlightthickness=2, highlightbackground='#3a5082', highlightcolor='#63e6ff')
            e.grid(row=ligne + 1, column=1, padx=(18, 0), pady=4, ipady=5, sticky='w')
            return montre, champ, e, mm

        def prendre_telescope(k):
            ajout.update(telescope=False, cle=k)
            champs['focale'].set('%g' % tubes[k][1])
            champs['diametre'].set('%g' % tubes[k][0])
            champs['nom'].set(telescope.nom(k))
            montre_t.set((telescope.nom(k) or libelle(k)) + '   ▾')

        def ajouter_telescope():
            ajout.update(telescope=True, cle=None)
            for k in ('nom', 'focale', 'diametre'):
                champs[k].set('')
            montre_t.set(tr('Nouveau télescope') + '   ▾')
            saisie_t.focus_set()

        def nom_ocal(x):
            return x['nom'] or 'OCAL  ·  %.12g / %.12g' % x['code']

        def prendre_ocal(i):
            choisi.update(ocal=i, neuf=False)
            champs['nom_ocal'].set(ocals[i]['nom'])
            champs['code'].set('%.12g / %.12g' % ocals[i]['code'])
            modele.set(MO.CHOIX.get(ocals[i]['modele'], MO.CHOIX['auto']))
            montre_o.set(nom_ocal(ocals[i]) + '   ▾')

        def ajouter_ocal():
            choisi.update(ocal=None, neuf=True)
            champs['nom_ocal'].set('')
            champs['code'].set('')
            modele.set(MO.CHOIX['auto'])
            montre_o.set(tr('Nouvel OCAL') + '   ▾')
            saisie_o.focus_set()

        montre_t, champs['nom'], saisie_t, d.tubes_ocal = rangee(0, 'Télescope', 'Ajouter un télescope', ajouter_telescope, [
            (telescope.nom(k) + '  ·  ' + libelle(k) if telescope.nom(k) else libelle(k), lambda k=k: prendre_telescope(k)) for k in tubes])
        montre_o, champs['nom_ocal'], saisie_o, d.ocals_ocal = rangee(4, 'OCAL', 'Ajouter un OCAL', ajouter_ocal, [
            (x['nom'] + '  ·  %.12g / %.12g' % x['code'] if x['nom'] else nom_ocal(x), lambda i=i: prendre_ocal(i)) for i, x in enumerate(ocals)])
        en_cours = ajout['cle'] = telescope.cle(t) if telescope.renseigne() else None
        champs['nom'].set(telescope.nom(en_cours) if en_cours else '')
        champs['nom_ocal'].set(depart['nom'])
        montre_t.set((telescope.nom(en_cours) or libelle(en_cours) if en_cours else tr('Nouveau télescope')) + '   ▾')
        montre_o.set((nom_ocal(depart) if depart['code'] else tr('Nouvel OCAL')) + '   ▾')

        def voulu():
            return next(k for k, t in MO.CHOIX.items() if t == modele.get())

        def valeurs():
            """(valeurs, lisibles) ; un champ illisible garde son ancienne valeur : rien n'empeche d'enregistrer."""
            n = {k: telescope.nombre(champs[k].get()) for k in ('focale', 'diametre')}
            v = {k: t[k] if v is None else v for k, v in n.items()}
            return {**v, 'numero': telescope.numero(v, ajout['cle'], ajout['telescope'], champs['nom'].get())}, None not in n.values()

        def code_saisi():
            if not champs['code'].get().strip():
                return None                     # vide : celui d'OcalQt sera demande a l'ouverture
            return CC.verifier(*CC.lire(champs['code'].get()))

        def proposer(liste):
            for b in aides.winfo_children():
                b.destroy()
            for i, (texte, valeurs_justes) in enumerate(liste):
                def remplir(v=valeurs_justes):
                    for k, x in v.items():
                        champs[k].set(x)
                tk.Button(aides, text=tr(texte), command=remplir, relief='flat', bd=0, bg='#26345a', fg='#ffc861', activebackground='#3a5082',
                          activeforeground='#ffdb96', font=('Segoe UI Semibold', -18), padx=14, pady=7, cursor='hand2'
                          ).grid(row=i // 2, column=i % 2, sticky='w', padx=(0, 10), pady=(0, 8))

        def maj(*_):
            # Des alertes, jamais de blocage : « Enregistrer » reste toujours actif (utilisateur, 20/12)
            v, lisibles = valeurs()
            try:
                c, refus = code_saisi(), False
            except ValueError:
                c, refus = None, True
            m = telescope.marges(v)
            f = MO.reconnaitre([vues] if vues else [], voulu())[1]
            texte = ('F/D = %.1f\nVis 1 2 3 : %.1f px\nVis A : %.1f px\nVis B C : %.0f px'
                     % (v['focale'] / v['diametre'], m['primaire'], m['disque'], m['position'])).replace('.', ',')
            if not lisibles and (ajout['telescope'] or not telescope.renseigne()) or not telescope.plausible(v):
                texte = ''                      # rien de l'ancien telescope, ni tolerance tiree de valeurs fausses
            texte = (texte + '\nImage : %d × %d px' % MO.TAILLES[f]).lstrip()
            if vues:
                texte += '\nOCAL branché reconnu : %s' % vues
                if voulu() not in ('auto', f):
                    texte += '\nCe n’est pas le modèle choisi : le programme garde celui branché.'
            if c and c != code and not SY.AUTONOME:
                texte += '\nCenter Code comparé à OcalQt à la prochaine ouverture.'
            alertes, corrige = [], []
            if not lisibles:
                alertes.append('Focale ou diamètre illisible : l’ancienne valeur est gardée.' if telescope.renseigne() and not ajout['telescope'] else
                               'Écris la focale et le diamètre de ton télescope, en millimètres.')
            elif not telescope.plausible(v):
                justes = telescope.corrections(v)
                alertes.append('F et D semblent inversés.' if justes and justes[0][0] == 'F et D inversés' else
                               'La focale ou le diamètre paraît incohérent. Vérifie les millimètres.')
                if not justes:
                    alertes.append('D est le diamètre du miroir primaire.')
                corrige += [('%s : F %g · D %g' % (r, a, b), {'focale': '%g' % a, 'diametre': '%g' % b}) for r, a, b in justes]
            if SY.AUTONOME and (refus or not champs['code'].get().strip()):
                alertes.append('Saisis le code constructeur de ton exemplaire.')
            elif refus:
                alertes.append('Center Code illisible : écris les deux nombres d’OcalQt.')
            elif c and CC.conseil(c, f, MO.TAILLES):
                phrase, juste = CC.conseil(c, f, MO.TAILLES)
                alertes.append(phrase)
                if juste:
                    corrige.append(('Center Code : %.12g / %.12g' % juste, {'code': '%.12g / %.12g' % juste}))
            proposer(corrige)
            if alertes and (lisibles or telescope.renseigne() and not ajout['telescope']):
                alertes.append('Tu peux enregistrer quand même.')
            texte = TV.nommer(texte, telescope.cle(v))
            if telescope.cle(v) in telescope.connus() and telescope.cle(v) != telescope.cle(t):
                texte += '\n' + TV.rappel(telescope.cle(v))
                if ajout['telescope']:
                    texte += '\nDeux télescopes de mêmes F et D ? Donne à celui-ci un autre nom.'
            elif ajout['telescope'] and v['numero'] > 1:
                texte += '\nMêmes F et D qu’un autre télescope : celui-ci sera gardé à part.'
            bilan.config(text=tr('\n'.join([texte] + alertes)), fg='#ffc861' if alertes else '#a9b8dc')

        def enregistrer():
            try:
                if not code_saisi(): raise ValueError()
            except ValueError:
                bilan.config(text=tr("Center Code requis. Exemple de format : X Y"), fg="#ffc861")
                return
            v, lisibles = valeurs()
            if not lisibles and (ajout['telescope'] or not telescope.renseigne()):
                return                          # nouveau telescope sans F ou D : rien a garder
            if en_cours and ajout['cle'] != en_cours:        # celui en service reste dans la liste quand on en choisit un autre
                telescope.garder(en_cours, '')
            if implicite is not None and choisi['ocal'] != implicite:
                CC.garder_ocal(None, '', ocals[implicite]['modele'], code)
            telescope.ecrire(v['focale'], v['diametre'], v['numero'])
            telescope.garder(telescope.cle(v), champs['nom'].get(), ajout['cle'])
            MO.choisir(voulu())
            try:
                c = code_saisi()
            except ValueError:
                c = None
            if c:
                CC.garder_ocal(choisi['ocal'], champs['nom_ocal'].get(), voulu(), c)
            if c and c != code and voulu() in ('auto', famille):       # OCAL d'un autre modele : son code attend qu'il soit branche
                CC.saisir(camera, *c)
            log('Telescope', v, telescope.marges(v))
            noter_materiel()
            d.destroy()
        bouton.config(command=enregistrer)
        import panneau_ocal
        panneau_ocal.barre_sombre(d)
        for c in (*champs.values(), modele):
            c.trace_add('write', maj)
        maj()
        root.formulaire_ocal = d, champs, bilan, enregistrer
        d.update_idletasks()
        x, y, largeur, _ = bureau().gauche
        d.geometry('+%d+%d' % (x + max(0, (largeur-d.winfo_reqwidth())//2), y))
        d.bind('<Escape>', lambda e: d.destroy())
        return root.formulaire_ocal

    def msg(self, t):
        self.q.put(('msg', TV.nommer(t)))

    def dist(self, t):
        self.q.put(('dist', t))

    def vis(self, lignes):
        """Une ligne par vis : [(texte, True vert / False rouge / None gris)]. Liste vide : affichage normal."""
        self.q.put(('vis', TV.nommer_lignes(lignes)))

    def etapes(self, lignes):
        self.q.put(('etapes', TV.nommer_lignes(lignes)))

    def actions(self, **boutons):
        self.q.put(('actions', boutons))

    def placer(self, x, y):
        self.q.put(('place', (int(x), int(y))))

    def fin(self):
        self.q.put(('fin', None))


# ---------- Guidage ----------

class Guide:
    def __init__(self, events, ui):
        self.events, self.ui = events, ui
        self.oreille = Oreille(events)
        self.voix = Voix()
        # phrases de geste d'abord (Stop, Inverse, signaux de depart : lecture immediate), le reste ensuite ;
        # chaque ouverture prend environ 1 s, en arriere-plan
        urgentes = EO.toutes_phrases() + [PHRASES[k] for k in ('doucement', 'continue', 'perdu')]
        if not self.par_vis:
            threading.Thread(target=self.voix.charger, daemon=True,
                             args=(urgentes + [p for p in vocabulaire() if p not in urgentes],)).start()
        self.w = None  # attendre le choix à l’accueil avant de lancer OcalQt
        self.derniere = ''

    # -- OcalQt
    flux = None             # source directe (flux_ocal.Flux) pendant les mesures, None quand OcalQt a la camera

    def get(self, k):
        if self.flux:
            return self.flux.get(k) if k in FX.CURSEURS else self.virtuel.get(k)
        return self.lire_ocalqt(k)

    # -- Autre modele d'OCAL : OcalQt parle en px et curseurs de ce modele, le programme en unites d'OCAL 4
    def reel_ocalqt(self, k):
        p = self.r[k].GetRangeValuePattern()
        a, b, nom = p.Minimum, p.Maximum, FX.NOMS[k]
        d = (getattr(getattr(self, 'source', None), 'reels', None) or {}).get(k)
        return {'min': a, 'max': b, 'defaut': d['defaut'] if d else (a + b) / 2 if nom == 'Brightness' else a}

    def lire_ocalqt(self, k):
        v = o.lire(k, self.r)
        if MO.famille == '4' or isinstance(v, (bool, str)):
            return v
        ecrit = getattr(self, 'ecrits', {}).get(k)
        if ecrit and ecrit[0] == v:
            return ecrit[1]
        if k in (R, R2):                # X, Y et Center Code : px propres a cet OCAL, tels qu'OcalQt les affiche
            return v / MO.facteur()
        return MO.de_camera(FX.NOMS[k], v, self.reel_ocalqt(k)) if k in FX.NOMS else v

    def ecrire_ocalqt(self, k, v):
        if MO.famille == '4' or isinstance(v, bool) or not (k in FX.NOMS or k in (R, R2)):
            return o.regler(k, v, self.r, attente=.09) == v
        brut = round(v * MO.facteur()) if k in (R, R2) else MO.vers_camera(FX.NOMS[k], v, self.reel_ocalqt(k))
        self.ecrits = {**getattr(self, 'ecrits', {}), k: (brut, v)}
        return o.regler(k, brut, self.r, attente=.09) == brut

    def put(self, k, v):
        if self.flux:
            if k in FX.CURSEURS:
                self.flux.put(k, v)
            else:
                self.virtuel[k] = v
        elif self.get(k) != v and not self.ecrire_ocalqt(k, v):
            if k not in (X, Y):
                raise RuntimeError('Réglage refusé : ' + k)
            log('OcalQt limite', k, 'demande', v, 'obtenu', self.get(k))        # cercles decales, mesures justes : on continue

    def prendre_flux(self):
        """Prend la camera a OcalQt. Centre, contextes et references de la seance sont conserves."""
        if self.flux:
            return
        if not hasattr(self, 'source'):
            self.source, self.virtuel = FX.Flux(log), {X: 0, Y: 0, OFF: True, R: EO_PO, R2: 0, Z: 1}
            self.virtuel.update({k: False for k in OVER + [AF, AE]})
        if isinstance(getattr(self, 'w', None), o.Fenetre):
            self.ranger_ocalqt(True)
            self.w.suspendre()
            try:
                self.source.ouvrir(self.w)
            except Exception:
                self.source.fermer()
                raise
            self.flux, self.derniere_image = self.source, None
            return
        if self.r['Camera/Close'].IsEnabled:
            o.regler('Camera/Close', None, self.r, attente=2.0)
        try:
            self.source.ouvrir()
        except Exception:
            self.source.fermer()
            self.ouvrir_camera()
            raise
        self.flux, self.derniere_image = self.source, None
        self.ranger_ocalqt(True)

    def ranger_ocalqt(self, reduire):
        """OcalQt reduit quand il n'a pas la camera : il cachait la vue en direct (utilisateur, 17/12)."""
        if SY.AUTONOME:
            self.w.ranger(reduire, bureau().gauche)
            return
        try:
            import win32gui
            h = self.w.NativeWindowHandle
            if reduire or not self.par_vis:
                win32gui.ShowWindow(h, 6 if reduire else 3)
                return
            win32gui.ShowWindow(h, 9)
            x, y, w, hauteur = bureau().gauche
            win32gui.MoveWindow(h, x, y, w, hauteur, True)
            self.ui.placer(*bureau().droite)
        except Exception as exc:
            log('Fenetre OcalQt', exc)

    def rendre_flux(self):
        """Rend la camera a OcalQt et rouvre son affichage."""
        if not self.flux:
            return
        self.flux.fermer()
        self.flux, self.derniere_image = None, None
        try:
            import cv2
            cv2.destroyAllWindows()
        except Exception as exc:
            log('Affichage du flux', exc)
        if isinstance(getattr(self, 'w', None), o.Fenetre):
            self.w.reprendre()
            self.ranger_ocalqt(False)
            return
        self.ranger_ocalqt(False)
        time.sleep(.5)
        try:
            self.ouvrir_camera()
        except Exception as exc:
            if self.w.Exists(0.5):
                raise
            log("OcalQt a été fermé : la caméra reste libre", exc)

    def ouvrir_camera(self):
        MO.actualiser()
        self.code_seance = CC.attendu(MO.nom)
        self.reperes_du_telescope()
        if self.r['Camera/Close'].IsEnabled:
            return
        self.brancher_camera()

    def reperes_du_telescope(self, change=False):
        self.cle_seance = telescope.cle()
        if tailles.suffixe() or change:         # reperes propres a ce telescope et a cet OCAL, jamais melanges
            import auto_po
            global HAUTEUR
            auto_po.CACHE = donnees.fichier('dernier_centrage%s.json' % tailles.suffixe())
            HAUTEUR = donnees.fichier('hauteur_secondaire%s.json' % tailles.suffixe())

    def brancher_camera(self):
        o.regler('Camera/Open', None, self.r, attente=3)
        for _ in range(24):
            if self.r['Camera/Close'].IsEnabled:
                if isinstance(getattr(self, 'w', None), o.Fenetre):
                    o._suivante(self.w, 6.)
                else:
                    time.sleep(1)
                self.r = o.reglages(self.w)
                return
            if SY.AUTONOME and getattr(self.w, 'erreur', None):
                raise self.w.erreur
            time.sleep(.5)
        raise RuntimeError("La caméra de l'OCAL ne s'ouvre pas : vérifie le câble USB.")

    def verifier(self):
        if not self.flux or self.flux.centre is None:
            raise ValueError("Le porte-oculaire n'a pas été mesuré")

    # -- Voix
    def dire(self, *phrases, garder=True):
        """Dit une ou plusieurs phrases du vocabulaire, en attendant la fin ; l'oreille est coupee pendant."""
        if garder:
            self.derniere = phrases
        self.acquitte = False
        for text in phrases:
            log('DIT', text)
            clic = getattr(self.ui, 'clic_ok', None)
            if clic is not None:
                clic.clear()
            passer = getattr(self.oreille, 'passer', None)
            if passer is not None:
                passer.clear()
            self.ui.msg(text)
            self.oreille.muet = float('inf')
            reste = getattr(self, 'fin_parole', 0) - horloge()
            if reste > 0:
                time.sleep(reste)               # ne jamais couper une phrase en cours (« Stop ! »)
            duree = self.voix.jouer(text)
            self.fin_parole = horloge() + duree
            while horloge() < self.fin_parole:
                if (clic is not None and clic.is_set()) or (passer is not None and passer.is_set()) or ARRET.is_set():
                    self.voix.commande('STOP')
                    self.fin_parole = horloge()
                    break
                time.sleep(.03)
        # le clic repond a la question posee, meme avant la fin de la phrase ; ailleurs il coupe seulement
        if clic is not None and clic.is_set() and 'clique OK' in text.replace('Clique', 'clique'):
            self.acquitte = self.ui.reponse
        # les fichiers finissent deja par ~0,7 s de silence : l'ecoute rouvre 0,2 s apres, pour ne pas
        # ignorer un OK rapide (les doubles OK sont ecartes par attendre(), pas par cette sourdine)
        self.oreille.muet = time.monotonic() + 0.2

    def court(self, text, prioritaire=True):
        """Phrase jouee sans bloquer la mesure. Une phrase non prioritaire (Doucement, Continue) ne coupe
        jamais une consigne en cours : elle est simplement sautee. Stop, depart et inversion sont prioritaires."""
        now = horloge()
        if not prioritaire and now < getattr(self, 'fin_parole', 0):
            return 0.0
        log('DIT', text)
        self.ui.msg(text)
        duree = self.voix.jouer(text)
        self.fin_parole = now + duree
        self.oreille.muet = time.monotonic() + duree + 0.5
        return duree

    def attendre(self, permis=('ok', 'stop'), rappel=180):
        """Attend un des evenements permis ; « répète » redit la derniere annonce. Seules les reponses donnees
        apres la question comptent : un OK ancien ou un double clic ne repond pas a la question suivante."""
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        clic, self.acquitte = getattr(self, 'acquitte', False), False
        if clic:
            self.ui.clic_ok.clear()
            log('Clic pendant annonce', clic)
            if ARRET.is_set():
                return 'stop'
            if clic in permis:
                return clic
        t = time.monotonic()
        while True:
            if ARRET.is_set():
                return 'stop'
            try:
                ev = self.events.get(timeout=1)
            except queue.Empty:
                if time.monotonic() - t > rappel and self.derniere:
                    self.dire(*self.derniere)
                    t = time.monotonic()
                continue
            log('Evenement', ev)
            if ev == 'repete' and self.derniere:
                self.dire(*self.derniere)
            elif ev in permis:
                return ev

    def afficher_reperes(self):
        if SY.AUTONOME:                # la vue les dessine elle-meme
            return
        import win32gui
        if not win32gui.FindWindow(None, 'Repères OCAL'):
            pyw = Path(sys.executable).with_name('pythonw.exe')
            subprocess.Popen([str(pyw if pyw.exists() else sys.executable), '-B', str(BASE / 'reperes.py')],
                             cwd=str(BASE), creationflags=0x00000008)
            time.sleep(1.5)
        try:
            self.w.SetActive()
            if not self.par_vis and not self.w.IsMaximize():
                self.w.Maximize()
        except Exception:
            pass

    # -- Images et mesures
    def image_nouvelle(self, delai=1.0):
        """Image differente de la precedente ; None si rien de nouveau pendant `delai`."""
        t = time.monotonic()
        while time.monotonic() - t < delai:
            if ARRET.is_set():
                raise Arret()
            im = self.flux.image() if self.flux else o.image(self.w)
            if im is None or im.size == 0 or im.shape[0] < 300:   # fenetre OcalQt reduite : la rouvrir
                log('Fenetre OcalQt reduite, reouverture')
                try:
                    self.w.Maximize()
                except Exception as exc:
                    log('Maximize', exc)
                time.sleep(.8)
                self.derniere_image = None
                self.reouvert = True
                continue
            if self.derniere_image is not None and np.array_equal(im, self.derniere_image):
                time.sleep(.04)
                continue
            self.derniere_image = im
            self.montrer(im)
            return im
        return None

    def montrer(self, im):
        """Vue du flux a l'ecran, avec les cercles du manuel : vert = secondaire, rouge = primaire."""
        if SCENE.active:            # l'image du capteur y est deja, meme pendant la preparation (22/12)
            if self.flux:
                SCENE.reperer(tr('OCAL en direct'), self.virtuel[R], self.virtuel[R2])
            return
        if not self.flux or getattr(self, 'en_preparation', False):     # le moulinet suffit (utilisateur, 18/12)
            return
        try:
            import cv2
            x, y = self.flux.centre_image()
            vue = cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
            for k, couleur in ((R, (80, 220, 80)), (R2, (80, 80, 255))):
                cv2.circle(vue, (round(x / 2), round(y / 2)), round(self.virtuel[k] / 2), couleur, 1, cv2.LINE_AA)
            cv2.imshow(tr('OCAL en direct'), vue)
            cv2.waitKey(1)
        except Exception as exc:
            log('Affichage du flux', exc)

    @staticmethod
    def repere_ocal(m):
        """Mesure de Codex (y vers le bas) -> repere d'etapes_ocal (haut positif)."""
        if m is None:
            return None
        return {mi: (None if m.get(mi) is None else (m[mi][0], -m[mi][1], m[mi][2]))
                for mi in ('primaire', 'secondaire')}

    ombre_depuis = None
    observation_lache = False
    geste_en_cours = False      # entre le signal de depart et la fin du geste : bord partiel admis
    partiel = False             # derniere mesure faite sur une partie du bord
    dernier_point = None
    ecarts_sec = ()             # ecart gauche/droite du secondaire a chaque aller-retour

    def etapes_rapide(self, delai=1.0):
        """Mesure de la cible du passage sur une image nouvelle ; None si inexploitable."""
        im = self.image_nouvelle(delai)
        if im is None:
            self.ombre_depuis = None
            return None
        if getattr(self, 'reouvert', False):   # OcalQt rouvert : centre, offset et zoom doivent etre intacts
            self.reouvert = False
            self.verifier()
            if self.get(Z) != self.zoom_ctx:
                raise ValueError('Le zoom a changé (%s au lieu de %s)' % (self.get(Z), self.zoom_ctx))
        mesure = self.mo.mesure_etapes(im, self.ctx_ocal)
        self.partiel = False
        if self.geste_en_cours and (not mesure or mesure.get(self.cible) is None):
            # La main cache une partie du bord : estimer sur le reste (idee de utilisateur, 16/12).
            # La mesure qui compte est refaite bord entier, main retiree.
            estimer = getattr(self.mo, 'mesure_partielle', None)
            mesure = estimer(im, self.ctx_ocal, self.dernier_point) if estimer else None
            self.partiel = bool(mesure)
        if not mesure or mesure.get(self.cible) is None:
            self.ombre_depuis = None            # dernier_point garde : le bord reviendra tout pres
            return None
        self.dernier_point = mesure[self.cible][:2]
        change = mesure.get('lumiere_changee', False)
        if self.cible == 'primaire' and isinstance(self.flux, FX.Flux):
            niveau = self.flux.niveau(im)
            if self.niveau_primaire is None:
                self.niveau_primaire = niveau
            change = not self.mo._comparable(niveau, self.niveau_primaire)
        if not change:
            if not self.partiel and getattr(self.ctx_ocal, 'pointe', ()) and hasattr(self.mo, 'suivre_bord'):
                self.ctx_ocal = self.mo.suivre_bord(self.ctx_ocal, mesure)
                cle = 'secondaire_tissu' if self.cible == 'secondaire' else self.cible
                if cle in getattr(self, '_contextes_ocal', {}):
                    self._contextes_ocal[cle] = self.ctx_ocal
            self.ombre_depuis = None
        else:
            now = horloge()
            if self.ombre_depuis is None:
                self.ombre_depuis = now
            # Une mesure assombrie ne sert qu'à constater l'immobilité, ou à guider tant que la main fait de
            # l'ombre : la lumière est recontrôlée, bord entier, avant la mesure qui compte.
            if not self.observation_lache and not self.geste_en_cours:
                if now - self.ombre_depuis >= 1.0:
                    raise LumiereChangee
                return None
        return self.repere_ocal(mesure)

    def valider_pointage(self, med):
        """Le dessin devient une référence après la série stable, jamais sur une seule image."""
        from dataclasses import replace
        ctx = self.ctx_ocal
        r = med[2]
        sec = self.cible == 'secondaire'
        cle = 'secondaire_tissu' if sec else 'primaire'
        ctx = replace(ctx, rayon_montre=None, rayon_mesure=r/ctx.facteur)
        if sec:
            ctx = replace(ctx, rayon_secondaire=r/ctx.facteur)
            primaire = self._contextes_ocal.get('primaire')
            if primaire is not None:
                self._contextes_ocal['primaire'] = replace(primaire, vert_reference=round(r), plafond=round(r)+.5)
        self.put(R if sec else R2, round(r))
        self._contextes_ocal[cle] = self.ctx_ocal = ctx
        log('Pointage confirmé sur capteur', self.cible, r)

    def etapes_stable(self, n=7):
        """Mesure de controle, main retiree : mediane de n images ; centre a 1 px pres et rayon a 1,5 px pres."""
        c = self.cible
        essais, refus = 0, False
        while essais < 3:
            vals, t = [], time.monotonic()
            while len(vals) < n and time.monotonic() - t < MO.patience(8, n):
                try:
                    m = self.etapes_rapide()
                except LumiereChangee:
                    if not self.attendre_lache(None):
                        raise Arret()
                    vals = None
                    break
                if m is not None:
                    vals.append(m[c])
            if vals is None:
                continue
            provisoire = getattr(getattr(self, 'ctx_ocal', None), 'montre', False) is True
            if not vals:
                capture_ocal.retenir_echec(self, sys.modules[__name__], c, getattr(self, 'derniere_image', None))
                diag_cible.SUIVI.controle(self, getattr(self, 'derniere_image', None), c)
            if not vals and provisoire:
                raise FX.ContourIllisible('Mesure du bord instable')
            if not vals and isinstance(self.flux, FX.Flux):
                self.dire(PHRASES['perdu'], garder=False)
                if not self.attendre_lache(None):
                    raise Arret()
                continue
            essais += 1
            if len(vals) >= n:
                a = np.array(vals, dtype=float)
                if np.ptp(a[:, :2], axis=0).max() <= 1.0 and np.ptp(a[:, 2]) <= 1.5:
                    med = tuple(float(x) for x in np.median(a, axis=0))
                    if provisoire:
                        self.valider_pointage(med)
                    log('Stable %s gd %.2f hb %.2f r %.1f' % (c, *med))
                    capture_ocal.oublier_echec(self, c)
                    self.ui.dist('%s : %+.1f / %+.1f px' % (c, med[0], med[1]))
                    return {'primaire': None, 'secondaire': None, c: med}
                log('Instable', c, np.ptp(a, axis=0).round(2).tolist())
                self.dire(PHRASES['instable_' + c], garder=False)
            else:       # rien ne bouge : c'est le bord qui est mal lu (16/12, message trompeur)
                refus = True
                log('Bord mal lu', c, len(vals), 'images sur', n)
            # Le rapport montre ce bord, au moment ou il n'est pas lu (29/12 : l'image jointe etait celle de l'autre miroir).
            capture_ocal.retenir_echec(self, sys.modules[__name__], c, getattr(self, 'derniere_image', None))
            diag_cible.SUIVI.controle(self, getattr(self, 'derniere_image', None), c)
            time.sleep(1.5)
        raise FX.ContourIllisible('Bord du %s mal lu : trop décalé ou mal éclairé' % c if refus else 'Mesure du bord instable')

    def ajuster_lumiere(self):
        log("Lumière modifiée, nouvelle pose sans apprentissage")
        self.revision_pose = getattr(self, 'revision_pose', 0) + 1
        return self.preparer(self.cible, silencieux=True)

    def preparer(self, cible, silencieux=False, phrase=None):
        """Mise au point et contexte de mesure, sans changer l'eclairage. La premiere fois, prend la reference
        de ce bord (focus, pose, rayon) ; mesure_ocal la garde ensuite toute la seance."""
        self.verifier()
        premier = cible not in self.focus_fait
        if not silencieux:
            self.dire(PHRASES[phrase or ('focus_' if premier else 'mesure_') + cible], garder=False)
        self.focus_fait.add(cible)
        self.cible = cible
        self.ombre_depuis = None
        avant = {k: self.get(k) for k in (E, GAIN, LUM)}
        while True:
            try:
                self.ctx_ocal = self.mo.preparer_etapes(self, sys.modules[__name__], cible=cible,
                                                        angle_deg=self.angle, eclairage='tissu')
                break
            except FX.BordAbsent:
                for k, valeur in avant.items():
                    self.put(k, valeur)
                self.dire(PHRASES['perdu'], garder=False)
                if silencieux:
                    # attendre_lache reprend l'observation avec la pose rétablie.
                    return False
                # La main peut revenir dès le passage d'un miroir à l'autre.
                # Attendre sur le plan du miroir visé, sans lancer un geste.
                cle = 'secondaire_tissu' if cible == 'secondaire' else cible
                if cle not in getattr(self, '_contextes_ocal', {}):
                    raise
                self.ctx_ocal = self._contextes_ocal[cle]
                self.put(F, self.ctx_ocal.focus)
                self.put(E, self.ctx_ocal.exposition)
                self.niveau_primaire = None
                self.zoom_ctx = self.get(Z)
                if not self._observer_retour(None, 1.0):
                    raise Arret()
                self.ombre_depuis = None
        if cible == 'primaire' and self.flux:
            self.niveau_primaire = None
            self.pose_primaire = self.get(E), self.get(GAIN), self.get(LUM)
        self.zoom_ctx = self.get(Z)
        self.derniere_image = None
        return True

    # -- Un geste, mains libres : depart, mauvais sens et fin du geste sont vus sur l'image
    def suivre_geste(self, *args, **kw):
        try:
            return self._suivre_geste(*args, **kw)
        finally:
            self.geste_en_cours = self.partiel = False
            self.ombre_depuis = self.dernier_point = None

    composante = staticmethod(EO.composante)
    rotation_manuelle = False

    def _suivre_geste(self, g, sens, v0, intro, tol=EO.TOL):
        """Dit l'introduction (mesure suspendue), reprend une image fraiche, puis lance le signal de depart
        SANS attendre sa fin : le suivi commence avec lui. Rend (fin, sens, depart) : fin parmi 'ok' (stop dit),
        'sens' (mauvais sens non corrige : stop et remesure), 'perdu' (bord cache), 'temps' (aucun mouvement),
        'mesure' (utilisateur demande une mesure), 'deja' (bord deja bon ou deplace) ; sens et depart du
        dernier essai, pour apprendre."""
        secondaire = g in ('B', 'C')
        for phrases in (intro, ()):             # avant l'introduction, puis juste avant le depart
            m = self.etapes_rapide(1.5)
            v = None if m is None else self.composante(m, g)
            if v is None or abs(v) <= tol or v * v0 < 0 or abs(v - v0) > (.65 if secondaire else 1.5):
                log('Geste annule', g, 'ecart', v, 'au lieu de %.2f' % v0)
                return 'deja', sens, v0
            if phrases:
                self.dire(*phrases)
        while not self.events.empty():
            self.events.get_nowait()
        self.geste_en_cours = True
        self.court(EO.consigne_courte(g, sens))
        # La médiane des sept images est plus stable pour le rayon libre.
        # Les deux lectures fraîches doivent rester cohérentes avec elle.
        depart = v0 if secondaire else v
        suivi = EO.Suivi(depart, secondaire=secondaire)
        t0 = t_vu = t_ann = horloge()
        t_cache = t0 - 10
        bouge, rappel, etat = False, False, 'continue'
        inverse, inverse_fait = None, False      # apres « Mauvais sens » : (instant, extreme, mesures)
        while True:
            try:
                ev = self.events.get_nowait()
                if ev == 'mesure' and not bouge:
                    return 'mesure', sens, depart
                if ev == 'repete':
                    self.court(EO.consigne_courte(g, sens))
            except queue.Empty:
                pass
            m = self.etapes_rapide(.6)
            now = horloge()
            if now - t0 > 150:
                return 'temps', sens, depart
            if m is None:                       # plus de la moitie du bord cachee
                if now - t_vu > (3.0 if bouge else 8.0):   # il tourne peut-etre a l'aveugle : arreter
                    return 'perdu', sens, depart
                if not bouge and now - t_vu > 3.0 and now - t_cache > 6.0:
                    self.court(PHRASES['cache'], prioritaire=False)
                    t_cache = now
                continue
            t_vu, v = now, self.composante(m, g)
            # bord partiel : jusqu'a 0,7 px d'erreur quand la main arrive, ne pas la prendre pour un mouvement
            suivi.seuil_sens = max(1.6 if self.partiel else 0.7, 0.1 * abs(suivi.v0))
            if not bouge:                       # utilisateur n'a pas encore commence
                if abs(v - depart) < (1.0 if self.partiel else 0.4):
                    if now - t0 > 25 and not rappel:
                        self.court(EO.consigne_courte(g, sens))
                        rappel = True
                    continue
                bouge = True
            if inverse is not None:
                # On attend de VOIR le bord repartir vers zero avant de reprendre le suivi : le recul qui
                # continue pendant la phrase et le temps de reaction n'est pas un nouveau diagnostic.
                t_inv, extreme, hist = inverse
                hist.append(v)
                vm = sorted(hist[-3:])[len(hist[-3:]) // 2]
                extreme = vm if abs(vm) > abs(extreme) else extreme
                inverse = (t_inv, extreme, hist)
                if abs(extreme) - abs(vm) >= 0.4:
                    log('Inversion vue', g, 'extreme %.2f, repart de %.2f' % (extreme, vm))
                    depart, suivi, inverse, etat = vm, EO.Suivi(vm, secondaire=secondaire), None, 'continue'
                elif now - t_inv > 6 or abs(extreme) - abs(depart) > 5.0:   # phrase + reaction : 3 s environ
                    log('Inversion non vue', g, 'extreme %.2f' % extreme)
                    return 'sens', sens, depart
                continue
            verdict, reste = suivi.ajouter(now, v)
            self.ui.dist('%.1f px' % reste)
            if verdict == 'sens':
                if inverse_fait:
                    log('Mauvais sens apres inversion', g)
                    return 'sens', sens, depart
                self.strat.mauvais_sens(g, sens, depart)   # premier diagnostic, retenu tel quel
                sens, inverse_fait = -sens, True
                self.court(EO.INVERSE)
                log('Mauvais sens', g, 'on attend le retour, nouveau sens %+d' % sens)
                inverse = (now, v, [v])
                continue
            if secondaire and verdict in ('continue', 'doucement') and not self.partiel \
                    and abs(suivi.v0) - reste >= PAS_BC:
                log('Petit pas fini', g, 'reste %.2f' % reste)
                verdict = 'ok'
            if verdict == 'ok':
                log('Fin du suivi', g, 'reste %.2f' % reste)
                return 'ok', sens, depart
            if verdict == 'doucement' and etat != 'doucement':
                self.court(PHRASES['doucement'], prioritaire=False)
            elif verdict == 'continue' and now - t_ann > 6:
                self.court(PHRASES['continue'], prioritaire=False)   # encourager, sans bavarder
                t_ann = now
            etat = verdict

    def attendre_lache(self, g, fenetre=1.0):
        """Aucune recherche de pose avant le retour d'un bord stable."""
        while True:
            if not self._observer_retour(g, fenetre):
                return False
            if self.ombre_depuis is None or horloge() - self.ombre_depuis < 1.0:
                return True
            if self.ajuster_lumiere():
                return True

    def _observer_retour(self, g, fenetre):
        self.observation_lache = True
        try:
            return self._bord_immobile(g, fenetre)
        finally:
            self.observation_lache = False

    def _bord_immobile(self, g, fenetre):
        """Fin du geste sans OK : bord visible et immobile (0,3 px pres) sur une FENETRE DE TEMPS d'une seconde,
        quelle que soit la cadence (on garde l'image juste avant la borne). Au bout de 30 s, on demande OK."""
        t0, vals, fenetre = horloge(), [], MO.patience(fenetre, 3)
        while True:
            if horloge() - t0 >= 30:
                self.dire(PHRASES['lache_ok'])
                oreille = getattr(self, 'oreille', None)
                if oreille is not None:
                    oreille.seuil_ok = SEUIL_OK_LACHE
                try:
                    if self.attendre() == 'stop':
                        return False
                finally:
                    if oreille is not None:
                        oreille.seuil_ok = SEUIL_CONF
                # Un OK ne peut pas remplacer le retour du bord.
                t0, vals = horloge(), []
            m = self.etapes_rapide(.6)
            now = horloge()
            if m is None:
                vals = []
                continue
            point = m[self.cible][:2] if g is None else (self.composante(m, g),)
            vals.append((now, point))
            while len(vals) >= 2 and vals[1][0] <= now - fenetre:
                vals.pop(0)
            if vals[0][0] <= now - fenetre and len(vals) >= 3:
                if np.ptp([v for _, v in vals], axis=0).max() <= .3:
                    return True

    def rotation_directe(self, tol, duree=600., repos=None):
        """Support tenu a la main : suivi continu du reflet du primaire, GD positif a droite. Bord cache : on se tait
        et on attend, rien n'est jamais a recommencer. Rend ('centre' | 'ok' | 'temps', derniere valeur).
        'ok' : utilisateur clique OK pour dire qu'il s'arrete la.
        repos : ecart en appui. Aucun sens n'est donne avant que le miroir ait bouge (appuis liberes) puis se soit
        calme ; au bout de 40 s sans mouvement, on parle quand meme."""
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        # a main levee le miroir tremble de 2 a 5 px : a 1 px pres, un nouveau sens toutes les 2 s (18 h 43).
        # 2 px suffisent ici ; la mesure qui compte, en appui, reste a tol.
        tol = 2.
        signe = getattr(self, 'signe_rotation', 1)      # horaire = vers la droite (constate le 16/12)
        self.geste_en_cours = True
        debut = vu = horloge()
        annonce, t_annonce, v_annonce = None, -99., 0.
        t_cache, cale, hist, v = -99., None, [], None
        motif, libre = 'temps', None if repos is not None else debut
        try:
            while horloge() - debut < duree:
                if ARRET.is_set():
                    raise Arret()
                if not self.events.empty() and self.events.get_nowait() == 'ok':
                    motif = 'ok'
                    break
                mesure = self.etapes_rapide(.35)
                t = horloge()
                if mesure is None:
                    if t - vu > 1.:
                        hist.clear()
                        cale = None
                        self.ui.dist('Je ne vois pas le bord, j attends')
                    if t - vu > 8. and t - t_cache > 20.:
                        self.court(PHRASES['cache'], prioritaire=False)
                        t_cache = t
                    continue
                vu = t
                hist = [h for h in hist if t - h[0] < MO.patience(1.5, 3)] + [(t, float(mesure['primaire'][0]))]
                v = float(np.median([b for _, b in hist[-3:]]))
                self.ui.dist('Rotation   %+.1f px%s' % (v, ' (partiel)' if self.partiel else ''))
                if len(hist) < 3 or t - debut < 2.:
                    continue
                if annonce is None and repos is not None:
                    if libre is None:
                        if abs(v - repos) > 1.5 or t - debut > 40.:
                            libre = t
                            log('Appuis liberes', round(repos, 2), '->', round(v, 2))
                        continue
                    if t - libre < 3. or (np.ptp([b for _, b in hist]) > 2. and t - libre < 15.):
                        continue                        # il desserre encore : le laisser finir
                    repos = None
                vitesse = (abs(hist[0][1]) - abs(v)) / max(.3, t - hist[0][0])
                if annonce and abs(v) <= max(tol, min(4., .8 * vitesse)) or abs(v) <= tol or (annonce and v * v_annonce < 0):
                    if annonce:
                        self.court(EO.stop_phrase('rotation'))
                        log('Rotation, stop a', round(v, 2))
                        annonce, cale, t_annonce = None, t, t
                    cale = cale or t
                    if t - cale > 1.5 and abs(v) <= tol + .5:
                        motif = 'centre'
                        break
                    continue
                if cale and t - cale < 2.5:             # laisser la main s'arreter avant de reparler
                    continue
                cale = None
                sens = -1 if v * signe > 0 else 1
                if annonce is None:
                    self.court(PHRASES['rot_plus' if sens > 0 else 'rot_moins'])
                    log('Rotation, sens', sens, 'depart %.2f' % v)
                    annonce, t_annonce, v_annonce = sens, t, v
                elif t - t_annonce > 12. and abs(v) > abs(v_annonce) - 1.:     # sans progres : redire, sans couper
                    self.court(PHRASES['rot_plus' if sens > 0 else 'rot_moins'], prioritaire=False)
                    t_annonce, v_annonce = t, v
        finally:
            self.geste_en_cours = self.partiel = False
            self.ombre_depuis = self.dernier_point = None
        log('Rotation suivie', motif, 'fin', v)
        return motif, v

    def rotation_posee(self, m, tol):
        """OCAL 3.21/3.22. Seul le bord entier, en appui et main retiree, valide la rotation.
        Aucun clic pendant que les mains tiennent le support."""
        log('Controle rotation, primaire GD', round(m['primaire'][0], 2))
        if abs(m['primaire'][0]) <= tol:
            return m
        self.dire(PHRASES['rot_prete'], PHRASES['rot_valider'])
        if self.attendre(('ok', 'non', 'stop')) != 'ok':
            return None
        for essai in range(12):
            x = m['primaire'][0]
            self.dire(PHRASES['rot_appuis'])
            motif, fin = self.rotation_directe(tol, repos=x)
            self.dire(PHRASES['rot_repose'])
            if self.attendre(('ok', 'non', 'stop'), rappel=float('inf')) != 'ok':
                return None
            if not self.attendre_lache(None):
                return None
            m = self.etapes_stable()
            y = m['primaire'][0]
            log('Rotation en appui', motif, 'GD %.2f -> %.2f' % (x, y), 'avant appui', fin)
            if abs(y) <= tol:
                return m
        self.dire(PHRASES['rot_pause'], garder=False)
        return None

    # -- Un passage : une cible, des gestes jusqu'a la tolerance
    def passage(self, cible, strat):
        """Rend le nombre de gestes faits, ou None si le guidage doit s'arreter."""
        if not self.preparer(cible):
            return None
        self.strat = strat
        m = self.etapes_stable()
        if cible == 'secondaire':
            self.ecarts_sec = [*self.ecarts_sec, abs(m[cible][0])]
        strat.bilans = []
        for n in range(20):
            suivant = strat.prochain(m)
            if self.rotation_manuelle and suivant and suivant[0] == 'rotation':
                # ordre du manuel : A d'abord, puis la rotation, appuis relaches puis retablis
                m = self.rotation_posee(m, strat.marge)
                if m is None:
                    return None
                self.dire(PHRASES['rot_ok'], garder=False)
                continue                    # A peut avoir bouge : la reverifier
            if suivant is not None and cible == 'secondaire' and n and strat.faits & {'B', 'C'}:
                return n                    # recentrer d'abord l'image du primaire
            if suivant is None:
                if cible == 'secondaire':
                    self.hauteur = float(m[cible][1])
                self.dire(PHRASES['bon_' + cible], garder=False)
                return n
            if strat.bloque(m):
                self.dire(PHRASES['bloque'], garder=False)
                return None
            g, sens, v0 = suivant
            etape = strat.etape(g)
            intro = EO.intro(g, v0, lent=g in strat.lent, etape=etape if etape != self.etape_dite else None,
                             rappel=g not in strat.faits)
            self.etape_dite = etape
            revision = getattr(self, 'revision_pose', 0)
            try:
                fin, sens, depart = self.suivre_geste(g, sens, v0, intro, strat.tol)
            except LumiereChangee:
                self.court(EO.stop_phrase(g))
                fin, depart = 'lumiere', v0
            if fin in ('ok', 'sens'):
                self.court(EO.stop_phrase(g))
            elif fin in ('perdu', 'temps'):
                self.dire(PHRASES[fin], garder=False)
            elif fin == 'mesure':
                self.dire(PHRASES['remesure'], garder=False)
            if fin in ('ok', 'sens', 'perdu', 'lumiere') and not self.attendre_lache(g):
                return None
            # mesure en silence : rien ne doit couper « Stop ! »
            nouveau = self.etapes_stable()
            if getattr(self, 'revision_pose', 0) != revision:
                fin = 'lumiere'
            v1 = EO.composante(nouveau, g)
            # 'sens' : le sens a deja ete retenu au premier diagnostic ; le mouvement residuel n'apprend rien
            appris = fin == 'ok' and strat.apprendre(g, sens, depart, v1)
            if fin in ('ok', 'sens'):
                strat.enregistrer(GESTES_OCAL)
            log('Geste', g, 'sens', sens, 'fin', fin, '%.2f -> %.2f' % (depart, v1),
                'sens appris' if appris else 'pas appris')
            m = nouveau
        self.dire(PHRASES['trop'], garder=False)
        return None

    def etapes_1_a_3(self, strat):
        """Primaire puis secondaire, repetes jusqu'a ce que le secondaire soit bon sans geste juste apres
        le primaire : les deux bords sont alors centres ensemble. Rend True si c'est le cas."""
        self.ecarts_sec = []
        for cycle in range(CYCLES):
            v = self.ecarts_sec
            if len(v) > 4 and min(v[-4:]) > min(v[:-4]) - .3:
                log('Secondaire sans progres', [round(x, 2) for x in v])
                self.dire(PHRASES['bloque'], garder=False)
                return False
            if cycle:
                self.dire(PHRASES['recontrole'], garder=False)
            if self.passage('primaire', strat) is None:
                return False
            n = self.passage('secondaire', strat)
            if n is None:
                return False
            if n == 0:
                return True
        self.dire(PHRASES['abandon'], garder=False)
        return False

    def verifier_hauteur(self):
        """Hauteur du secondaire, a chaque seance (utilisateur, 15/12 : ne faire l'impasse sur rien). Les deux bords
        viennent d'etre centres : sa hauteur apparente est comparable d'une fois sur l'autre. Aucun geste demande :
        un ecart est signale, et le repere ne change qu'avec l'accord de utilisateur. False = on arrete."""
        h = self.hauteur
        try:
            repere = float(json.loads(HAUTEUR.read_text(encoding='utf8'))['hauteur_px'])
        except (OSError, ValueError, KeyError, TypeError):
            repere = None
        log('Hauteur du secondaire %+.2f px, repere %s' % (h, repere))
        if repere is not None and abs(h - repere) <= TOL_HAUTEUR:
            self.dire(PHRASES['hauteur_ok'], garder=False)
            return True
        if repere is None:
            self.dire(PHRASES['hauteur_repere'], garder=False)
        else:
            self.ui.msg('Hauteur du secondaire : %+.1f px, repère %+.1f px' % (h, repere))
            self.dire(PHRASES['hauteur_bouge'])
            if self.attendre(('ok', 'non', 'stop')) != 'ok':
                return False
        donnees.ecrire(HAUTEUR, {'hauteur_px': round(h, 2), 'date': time.strftime('%Y-%m-%d %H:%M')})
        return True

    def dans_marge(self, cible, m, tol):
        return max(abs(v) for v in (m[:1] if cible == 'secondaire' else m[:2])) <= tol

    def controle_final(self):
        """Apres l'etape 4 : les deux bords, sans geste. True si bons, False si l'un a bouge, None si arret."""
        for cible in ('primaire', 'secondaire'):
            if not self.preparer(cible, phrase='controle_' + cible):
                return None
            m = self.etapes_stable()[cible]
            # secondaire : gauche/droite, et hauteur comparee a celle d'avant l'etape 4
            bouge = cible == 'secondaire' and abs(m[1] - self.hauteur) > TOL_HAUTEUR
            if bouge or not self.dans_marge(cible, m, EO.TOL_CONTROLE):
                log('Controle final', cible, 'hors tolerance', m)
                self.dire(PHRASES['derive_' + cible], garder=False)
                return False
        return True

    @contextmanager
    def scan_sans_micro(self):
        micro = getattr(self, 'oreille', None)
        if not getattr(micro, 'ouvrir', None) or (self.par_vis and not MICRO):
            yield
            return
        micro.fermer()
        log('Micro coupe pendant la mesure - bouton Stop disponible')
        try:
            yield
        finally:
            if not ARRET.is_set():
                micro.ouvrir()
                log('Micro relance')

    def verifier_arret(self):
        if ARRET.is_set():
            raise Arret()

    def reference_po(self):
        """Premiere reference, « Center Offset » du manuel (p. 13) : le centre est le bord du porte-oculaire,
        mesure sur le capteur. Center Code jamais modifie ; OcalQt n'est pas touche ici."""
        with self.scan_sans_micro():
            f = self.flux
            self.dire(PHRASES['focus_po'], garder=False)
            centres = []
            pointe = getattr(f, 'po_pointe', False)
            if not pointe and isinstance(f, FX.Flux):
                self.passes_po = 2                      # taille gardee d'abord, deux passages ; puis tout le champ
            if pointe:                                  # montre a la main : aucun autre bord ne le remplace
                self._centre_po = 0., 0., f.rayon_po
                decalage = self.decalage_ocalqt()
                log('Porte-oculaire pointe : centre capteur %.2f %.2f, rayon %.1f, X/Y %s' % (*f.centre, f.rayon_po, decalage))
            for essai in range(0 if pointe else 4):
                self.virtuel[R] = EO_PO                   # bord du porte-oculaire, pas celui du secondaire
                depart = FX.depart()            # code incoherent : on cherche depuis le milieu de l'image
                if not CC.plausible(depart, (FX.LARGEUR, getattr(f, 'hauteur', 3000))):
                    depart = FX.LARGEUR / 2, getattr(f, 'hauteur', 3000) / 2
                x, y = f.centre if f.centre is not None else depart
                f.centre = (float(x), float(y))
                try:
                    if not essai and isinstance(f, FX.Flux) and not tailles.lire():
                        # Apprentissage incomplet : ne pas viser par défaut le rayon du Dobson de référence.
                        raise ValueError('Rayon du porte-oculaire à mesurer sur le champ complet')
                    dx, dy, r = self.mo.mesurer_po(self, sys.modules[__name__])
                except ValueError as exc:
                    if essai or not isinstance(f, FX.Flux):
                        raise
                    log('Porte-oculaire pas vu au centre attendu', exc)
                    try:
                        # deja trouve pendant l'apprentissage, sans les miroirs : pas de second balayage
                        x, y = f.centre = (f.centre if getattr(f, 'po_trouve', False) and not tailles.lire() else
                                           tailles.centre_po(f, log, self.verifier_arret))
                        f.regler_tailles()
                        self.passes_po = 6
                        dx, dy, r = self.mo.mesurer_po(self, sys.modules[__name__])
                    except ValueError as autre:         # jamais de recherche sans fin : l'utilisateur le montre
                        if not isinstance(self, GuideOeil):
                            raise
                        log('Porte-oculaire à montrer à la main', autre)
                        self.pointer_po()
                        return self.reference_po()
                f.centre = (float(x + dx), float(y + dy))
                centres.append(f.centre)
                decalage = self.decalage_ocalqt()
                log('Porte-oculaire : centre capteur %.2f %.2f, rayon %.1f, X/Y OcalQt %s' % (*f.centre, r, decalage))
                if np.hypot(dx, dy) < .3:
                    break
            else:                       # lumiere faible : 0,6 px de bruit le 16/12 au soir
                a = np.array(centres or [f.centre])     # pointe a la main : rien a stabiliser
                if np.ptp(a, axis=0).max() > 1.:
                    raise ValueError('Le centre du porte-oculaire ne se stabilise pas : ajoute de la lumière, bien uniforme.')
                f.centre = tuple(map(float, np.median(a, axis=0)))
                decalage = self.decalage_ocalqt()
                log('Centre bruite, mediane retenue', f.centre, 'ecarts', np.ptp(a, axis=0).round(2))
            if isinstance(f, FX.Flux) and not pointe:
                self.mo.confirmer_centre_po(self, sys.modules[__name__], r)
                if self.po_a_refaire():                 # avant toute ecriture : annuler ne change rien
                    return self.reference_po()
                if tailles.corriger_po(self._centre_po[2]):
                    log('Taille gardée du porte-oculaire corrigée', round(self._centre_po[2], 1))
        x, y = decalage
        if max(map(abs, decalage)) > 20 * MO.facteur():        # alerte, plus un blocage (utilisateur, 20/12)
            if not hasattr(self, 'actions'):    # ancien guidage vis par vis : pas de boutons pour repondre
                raise ValueError("Porte-oculaire trop loin du centre : vérifie que l'OCAL est bien enfoncé.")
            self.ui.msg('Attention : le porte-oculaire est à %.0f px du Center Code, cela paraît incohérent. Vérifie que l’OCAL est bien '
                        'enfoncé et que le Center Code est le bon. Tu peux continuer quand même.' % np.hypot(*decalage))
            self.actions(ok='Continuer', non='Arrêter')
            rep = self.attendre(('ok', 'non', 'stop'), rappel=float('inf'))
            log('Porte-oculaire loin du Center Code', decalage, rep)
            if rep != 'ok':
                return False
        self.montrer_centre()
        log('Centre mesure', decalage, 'centre valide', self.centre_valide())
        if not self.centre_tient():
            self.dire(PHRASES['po_decale'])         # X/Y ne changent qu'avec l'accord de utilisateur
            rep = self.attendre(('ok', 'non', 'stop'))
            if rep != 'ok':
                return False
            self.valider_centre(x, y)
            self.montrer_centre()
        self.dire(PHRASES['bon_po'], garder=False)
        return True

    @staticmethod
    def centre_valide():
        """Dernier X/Y valide par utilisateur, ou None."""
        import auto_po
        v = auto_po.previous()
        return v[:2] if v else None

    @staticmethod
    def valider_centre(x, y):
        import auto_po
        auto_po.remember((int(x), int(y), auto_po.RAYON))
        log('Centre valide : X %s Y %s' % (x, y))

    def montrer_centre(self):
        pass

    def verifier_center_code(self):
        """Center Code relu dans OcalQt a chaque lancement, jamais ecrit : les cercles et X/Y en dependent."""
        lu = o.lire('Center Settings/Center Code', self.r), o.lire('Center Settings/Center Code#1', self.r)
        log('Center Code local', lu, 'X/Y', self.get(X), self.get(Y))
        lu = CC.verifier(*lu)
        etat = CC.etat(MO.nom, lu)
        if etat in ('premier', 'change'):       # confirme une seule fois, puis garde pour cet OCAL (utilisateur, 18/12)
            self.actions(ok='C’est le bon', non='Non')
            doute = '' if CC.plausible(lu, MO.TAILLES[MO.famille]) else 'Il paraît incohérent pour cet OCAL, mais tu peux continuer. '
            self.ui.msg('Center Code local : %.12g / %.12g. ' % lu + doute + (
                'C’est bien celui de ton OCAL ?' if etat == 'premier' else
                ('Avant, c’était %.12g / %.12g. As-tu changé d’OCAL ?' if CC.attendu(MO.nom) == CC.confirme(MO.nom) else
                 'Tu avais saisi %.12g / %.12g. Lequel est le bon ? « C’est le bon » garde celui affiché ici.') % CC.attendu(MO.nom)))
            rep = self.attendre(('ok', 'non', 'stop'), rappel=float('inf'))
            log('Center Code', etat, lu, rep)
            if rep == 'stop':
                raise Arret()
            if rep != 'ok':
                raise ValueError('Saisis le bon Center Code dans Matériel, puis relance Collimation.')
        if etat != 'connu':
            if CC.confirme(MO.nom) is not None:     # autre code : X/Y et la hauteur valides ne correspondent plus
                import auto_po
                autres = [f for g in ('dernier_centrage*.json', 'hauteur_secondaire*.json') for f in auto_po.CACHE.parent.glob(g)]
                for f in {auto_po.CACHE, HAUTEUR, *autres}:         # tous les telescopes : X/Y depend de l'OCAL
                    if f.exists():
                        f.replace(f.with_suffix('.ancien'))
            CC.confirmer(MO.nom, lu)
            self.annoncer()
        FX.CENTER_CODE = tuple(map(float, lu))      # tel qu'inscrit, jamais mis a l'echelle
        self.code_seance = CC.attendu(MO.nom)       # celui sur lequel repose le centre de la seance
        v = self.centre_valide()
        if v and (self.get(X), self.get(Y)) != tuple(v):      # jamais d'ancien X/Y affiche (utilisateur, 17/12)
            log('X/Y remis au centre valide', v)
            for k, n in ((OFF, True), (X, v[0]), (Y, v[1])):
                self.put(k, n)

    def centre_tient(self):
        v = self.centre_valide()
        return v is not None and self.ecart_centre(v) <= TOL_PO

    def ecart_centre(self, v):
        """Distance entre le porte-oculaire mesure et le centre valide v (X/Y), en px de travail."""
        q = MO.facteur()
        return float(np.hypot(*(a - b - w / q for a, b, w in zip(self.source.centre, FX.depart(), v))))

    def decalage_ocalqt(self):
        """X et Y (Center Offset), en px de cet OCAL, qui posent les cercles d'OcalQt sur le porte-oculaire mesure."""
        return tuple(round((a - b) * MO.facteur()) for a, b in zip(self.source.centre, FX.depart()))

    def reflet_seance(self, pose):
        """Même séance et même centre. Réévaluer la lumière, vérifier le reflet avant de réutiliser son focus."""
        repere = (tuple(self.flux.centre_image()), self._pics_ocal['primaire'][1])
        precedent = getattr(self, '_reflet_seance', None)
        if precedent and precedent[0] == repere:
            _, derniere_pose, focus, rayon = precedent
            essai, _, _ = self.regler_reflet(derniere_pose, (focus, rayon))
            self.put(F, focus)
            points = []
            # l'image voilee fait sauter le reflet de 4 px et plus : juger l'ecart typique, pas le pire (29/12, 57 s perdues)
            sur = lambda: len(points) >= 3 and np.median(np.hypot(*(np.array(points) - np.median(points, axis=0)).T)) <= 3
            for _ in range(6):                  # trois images suffisent si elles s'accordent
                if ARRET.is_set():
                    raise Arret()
                if sur():
                    break
                im = self.flux.image()
                disque = self.rond(im)
                t = disque and RO.reflet(im, disque)
                if t and abs(t[2]-rayon) <= .15 * rayon:
                    points.append(t[:2])
            if sur():
                log('Reflet confirmé au focus de séance', focus)
                self._reflet_seance = repere, essai, focus, rayon
                return essai, focus, rayon
            self.put(F, repere[1])
            self._reflet_seance = None
        resultat = self.regler_reflet(pose)
        if resultat[2]:
            self._reflet_seance = repere, *resultat
        return resultat

    def reflet_au_depart(self):
        """Nettete du reflet cherchee avec les trois mises au point (utilisateur, 29/12) : 50 s d'attente en moins au milieu du
        reglage. L'etape 4 relit ce focus avant de s'en servir. Reflet absent (tube deregle) : cherche a l'etape 4, comme avant."""
        if not self.en_direct_flux() or 'primaire' not in getattr(self, '_pics_ocal', {}) or not hasattr(self, 'pose_primaire'):
            return
        focus, pose = self._pics_ocal['primaire'][1], self.pose_primaire
        centre = self.flux.centre_image()
        for k, v in zip((F, E, GAIN, LUM), (focus, *pose)):
            self.put(k, v)
        if not any(RO.disque(self.flux.image(), centre) for _ in range(3)):
            log('Reflet au depart : disque non vu, cherche a l\'etape 4')
            return
        self.noter_rond()
        self.ui.msg('Je cherche la netteté du reflet de l’OCAL. Ne bouge pas le télescope.')
        log('Reflet au depart : recherche')
        rayon = self.reflet_seance(pose)[2]
        log('Reflet au depart', 'pret' if rayon else 'non vu, cherche a l\'etape 4')
        for k, v in zip((F, E, GAIN, LUM), (focus, *pose)):     # l'accueil montre l'image du primaire
            self.put(k, v)

    GENE = ('La lumière gêne la lecture du reflet de l’OCAL. Ne tourne rien. Éteins la lampe qui éclaire l’intérieur du tube, '
            'ou place devant le tube une lumière large et uniforme.')                        # manuel p. 22
    manque_lumiere = False      # reflet non vu alors que la pose et le gain sont au maximum (30/12)
    ECLAIRER = ('Reflet de l’OCAL non vu : trop peu de lumière. Place une grande source douce devant le tube : '
                'mur bien éclairé ou écran d’ordinateur.')       # manuel p. 22

    def noter_rond(self):
        """Taille du rond noir (ombre du secondaire) a la pose du primaire, ou le fond n'est pas brule : trois images d'accord.
        Une lampe dans le tube ne peut que le rogner : la plus grande taille de la seance fait foi."""
        im = [RO.disque(self.flux.image(), self.flux.centre_image()) for _ in range(3)]
        r = sorted(d[2] for d in im if d)
        if len(r) == 3 and r[2] <= 1.05 * r[0] and r[1] > (getattr(self, '_rond', None) or 0):
            self._rond = r[1]
            log('Rond noir de reference', round(r[1], 1), 'px')

    def rond(self, im):
        """Disque sombre, ou None s'il n'a plus sa taille : la lumiere gene, le reflet lu dedans serait faux
        (01/01, lampe allumee pendant l'etape 4 : 51 px au lieu de 84, 25 px affiches et des vis a tourner)."""
        d, r = RO.disque(im, self.flux.centre_image()), getattr(self, '_rond', None)
        return None if d and r and abs(d[2] / r - 1) > RO.ROND else d

    def reflet_voile(self, pose, focus):
        """Le reflet lu est-il le vrai ? Un reflet reste a sa place quand la pose change (18/12, lumiere dans le tube eteinte : 2 px au plus) ;
        une lampe qui eclaire le rond noir y dessine une tache qui se deplace avec la pose (01/01 : 16 a 25 px ; testeur au 254 : 25 px).
        True : faux reflet. None : aucune autre pose ne permet d'en juger."""
        fx = self.flux
        ech, centre = fx.echelle(), fx.centre_image()

        def lire(p):
            if ARRET.is_set():
                raise Arret()
            for k, v in zip((E, GAIN, LUM), p):
                self.put(k, v)
            vus, niv, r = [], [], 0.
            for _ in range(5):
                im = fx.image()
                d = self.rond(im)
                if d:
                    r = d[2]
                    niv.append(RO.niveau(im, d))
                    vus.append(RO.reflet(im, d))
            vus = [(t[0] - centre[0], t[1] - centre[1]) for t in vus if t]
            return float(np.median(niv)) if len(niv) >= 3 else None, np.median(vus, axis=0) if len(vus) >= 3 else None, r

        self.put(F, focus)
        try:
            i = min(range(len(ech)), key=lambda n: (ech[n][0] != pose[0], abs(ech[n][1] - pose[1]), abs(ech[n][2] - pose[2])))
            niv, xy, r = lire(pose)
            if niv is None or xy is None:
                log('Reflet : lumiere non verifiable, reflet pas lu')
                return None
            for sens in (1, -1):
                j = i + sens
                while 0 <= j < len(ech):
                    n, autre, _ = lire(ech[j])
                    if n is None or n > 215 or n < 50:      # brule ou trop sombre : la place n'y est plus sure
                        break
                    if max(n / niv, niv / n) >= 1.35:
                        if autre is None:
                            break
                        ecart = float(np.hypot(*(autre - xy)))
                        log('Reflet : meme place a deux poses', pose, ech[j], round(ecart, 1), 'px', np.round(xy, 1), np.round(autre, 1))
                        return ecart > .08 * r
                    j += sens
            log('Reflet : lumiere non verifiable, une seule pose lisible')
            return None
        finally:
            for k, v in zip((E, GAIN, LUM), pose):
                self.put(k, v)

    def regler_reflet(self, pose, garder=None):
        """garder=(focus, rayon) : seule la lumiere a change, la pose est refaite sans rechercher le focus.
        Pose (exposition, gain, luminosite) et focus qui montrent le mieux le reflet de l'OCAL dans le primaire.
        Rien n'est repris d'une autre seance. Rend (pose, focus, rayon de la tache ou None)."""
        fx = self.flux
        ech = fx.echelle()
        centre = fx.centre_image()

        def regler(p):
            if ARRET.is_set():
                raise Arret()
            for k, v in zip((E, GAIN, LUM), p):
                self.put(k, v)

        def noirceur():
            im = fx.image()
            d = self.rond(im)
            return (None, RO.trop_sombre(im, centre)) if d is None else (RO.niveau(im, d), False)

        i = min(range(len(ech)), key=lambda n: (ech[n][0] != pose[0], abs(ech[n][1] - pose[1]), abs(ech[n][2] - pose[2])))
        lus, origine = {}, i
        while True:                         # assez clair pour voir la tache (mesure du 15/12 : nette au-dessus de 60)
            regler(ech[i])
            lus[i], nuit = noirceur()
            n = lus[i]
            if (nuit or n is not None and n < 90) and i + 1 < len(ech) and i + 1 not in lus:
                i += 1
            elif not nuit and (n is None or n > 200) and i and i - 1 not in lus:
                i -= 1
            else:
                break
        if lus[i] is None:                  # le disque se perd dans l'eblouissement : derniere pose ou il se voyait
            vus = [n for n in lus if lus[n] is not None]
            i = max(vus, key=lambda n: lus[n]) if vus else origine      # vu nulle part : pose de depart, prete au retour de la lumiere
        regler(ech[i])
        log('Reflet : pose', ech[i], 'lumiere', {ech[n]: lus[n] for n in lus})
        self._niveau_reflet = lus.get(i)    # repere de lumiere de l'etape 4
        if garder:
            return ech[i], *garder

        rayons = {}

        def note(f):
            if ARRET.is_set():
                raise Arret()
            if self.par_vis:
                self.ui.msg(f'Reflet de l’OCAL · Recherche de netteté au focus {f}. Ne touche à rien.')
            self.put(F, f)
            r = []
            for _ in range(3):
                im = fx.image()
                d = self.rond(im)
                t = d and RO.reflet(im, d)
                if t:
                    r.append(t)
            if len(r) < 2 or np.max(np.ptp(np.array(r)[:, :2], axis=0)) > 4:    # tache instable : du bruit
                return 0.
            rayons[f] = float(np.median([t[2] for t in r]))
            return float(np.median([t[3] for t in r]))

        plage = fx.plages[F]
        prim = self._pics_ocal['primaire'][1]
        notes = {f: note(f) for f in range(max(plage['min'], 100), min(plage['max'], prim + 120) + 1, 30)}
        if any(notes.values()):
            # Une note isolee entre deux focus illisibles est du bruit (17/12 : 145 choisi au lieu de 250) : juger avec les voisins.
            gros = sorted(notes)
            lisse = {f: (notes[gros[max(n-1, 0)]] + notes[f] + notes[gros[min(n+1, len(gros)-1)]]) / 3 for n, f in enumerate(gros)}
            depart = max(lisse, key=lisse.get)
            notes = {f: v for f, v in notes.items() if abs(f - depart) <= 30}
            for pas in (15, 8):
                f = max(notes, key=notes.get)
                for v in (f - pas, f + pas):
                    if v not in notes and plage['min'] <= v <= plage['max']:
                        notes[v] = note(v)
        f = max(notes, key=notes.get) if any(notes.values()) else prim
        log('Reflet : focus', f, 'nettete', {k: round(v, 3) for k, v in sorted(notes.items())}, 'rayon', rayons.get(f))
        self.manque_lumiere = not rayons.get(f) and ech[i][:2] == ech[-1][:2]
        return ech[i], f, rayons.get(f)

    par_vis = False         # True : ecarts affiches selon les trois vis (GuideOeil)

    def montrer_vis(self, lignes):
        getattr(self.ui, 'vis', lambda _: None)(lignes)

    def suite_lecon(self, lecon, xy, reprise, parler=True):
        """Avance l'apprentissage d'une position relevee. Rend la lecon en cours, ou None quand elle est finie."""
        bilan = lecon.mesurer(xy)
        log('Lecon', lecon.vis.miroir, bilan, np.round(xy, 1), {n: np.round(a, 1).tolist() for n, a in lecon.axes.items()})
        if bilan == 'finie':
            log('Roles', TV.roles(lecon.vis), 'pas', lecon.vis.pas)
            self.dire(PHRASES['lecon_finie'], garder=False)
            self.derniere = (PHRASES[reprise],)
            log('Noms choisis', {n: lecon.vis.nom(n) for n in lecon.vis.noms})
            self.ui.msg('\n'.join(TV.roles(lecon.vis)))
            return None
        if bilan == 'refusee':
            lecon = type(lecon)(lecon.vis, lecon.retour, None if lecon.paires else lecon.seules)
            lecon.mesurer(xy)
            if not lecon.paires:
                self.dire(PHRASES['lecon_refusee'], garder=False)
        elif bilan == 'muette':
            self.dire(PHRASES['lecon_muette'])
            return lecon
        self.vis_a_tourner = lecon.nom
        if bilan == 'hors_axe':
            self.actions(ok='Mesurer', non='Annuler')
            self.ui.msg('Retour hors axe. Ne tourne rien. Vérifie le montage puis mesure à nouveau.')
            return lecon
        if not parler:                  # tester_vis affiche ses propres consignes
            return lecon
        if lecon.paires:
            self.actions(ok='Mesurer', non='Annuler')
            self.ui.msg((DROIT if bilan == 'refusee' else '') + TV.consigne_paire(lecon, etat=bilan))
            return lecon
        if bilan in ('retour', 'pas_revenue', 'depassee'):
            self.dire(PHRASES[{'retour': 'lecon_retour', 'pas_revenue': 'lecon_reste', 'depassee': 'lecon_trop'}[bilan]])
            return lecon
        self.dire(PHRASES['lecon_%d' % (1 + lecon.vis.noms.index(lecon.nom))])
        return lecon

    def repere_reflet(self):
        """Lumiere du disque a la pose et au focus retenus : trois images d'accord a 15 %, celle du milieu. Une seule image,
        prise avant la mise au point, pouvait fausser le repere (Codex, 29/12). En cas de doute, l'ancien repere reste."""
        n = []
        for _ in range(3):
            im = self.flux.image()
            d = self.rond(im)
            n.append(RO.niveau(im, d) if d else 0.)
        n.sort()
        if n[0] > 0 and n[2] <= 1.15 * n[0]:
            self._niveau_reflet = n[1]
        return getattr(self, '_niveau_reflet', None)

    def regler_primaire(self, test=False):
        """Etape 4, dans « OCAL en direct » : a gauche l'araignee et le reticule, a droite le reflet de l'OCAL en gros
        plan avec le cercle bleu. Le gros plan est en direct ; l'araignee a sa propre pose, elle est reprise
        toutes les 8 s. utilisateur regle a l'oeil, sans la pastille. Rend 'ok' ou 'stop'.
        test : seulement le test des vis 1, 2 et 3 ; rend 'appris' ou 'annule'."""
        import cv2
        self.dire(PHRASES['cercles'], garder=False)
        fx, centre = self.flux, self.flux.centre_image()
        focus_prim, pose_prim = self._pics_ocal['primaire'][1], self.pose_primaire

        def poser(f, p):
            for k, v in zip((F, E, GAIN, LUM), (f, *p)):
                self.put(k, v)

        def boutons():
            self.actions(mesure='Test vis', lumiere='Lumière changée')      # utilisateur, 01/01

        poser(focus_prim, pose_prim)
        vx, vy, cote = bureau().vue(2)
        gauche = RO.Vue(centre, self.virtuel[R], self.virtuel[R2], cote)
        gauche.poser(fx.image())
        self.noter_rond()
        with self.scan_sans_micro():
            pose, focus, rayon = self.reflet_seance(pose_prim)
            gene = bool(rayon and self.par_vis and self.reflet_voile(pose, focus))
            poser(focus, pose)
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        vis = TV.TroisVis('primaire') if rayon and self.par_vis else None
        # Directions inconnues : le test des vis est demande une fois, puis garde pour ce telescope (utilisateur, 17/12).
        # Reflet deja bon : rien a tourner, donc pas de test impose (Codex, 17/12) ; l'accueil le propose.
        lecon = TV.Lecon(vis) if vis and test else None
        a_demander = bool(vis and not vis.appris and not test)
        if self.par_vis:
            if vis:
                boutons()
            serie = PO.Stabilite(5, 1.)
            pret = confirme = False
            self.tableau(self.disque, self.bord)
            if not rayon:
                self.ui.msg(self.ECLAIRER if self.manque_lumiere else 'Reflet non détecté. Vérifie le champ et relance la mesure.')
                self.actions(ok='Réessayer')
                return 'stop' if self.attendre() == 'stop' else 'reessai'
        if vis:
            self.dire(PHRASES['lecon' if lecon else 'etape4_vis'])
        else:
            self.dire(PHRASES['etape4' if rayon else 'reflet_absent'])
        releve = False              # OK recu pendant la lecon : attend cinq images neuves
        t, ecarts = horloge(), []
        perdu = placee = False
        lissage = RO.Lissage()
        fenetre = tr('OCAL en direct')          # nom garde jusqu'au bout, meme si la langue change
        SCENE.legender(fenetre, 'Araignée et réticule', 'Reflet de l’OCAL')
        suite, sombre = deque(maxlen=PO.IMAGES_REFLET), False
        vue_a_jour = doute = seul = force = False       # seul : reticule valide par le programme ; force : par l'utilisateur, hors tolerance
        araignee, permis = None, telescope.marges()['position']
        self.reticule_force = None
        # Repere pris pendant le reglage, jamais sur la premiere image : elle peut encore porter la pose sombre de l'araignee
        # (29/12 : 36 au lieu de 114, l'image etait reglee de nouveau sans fin).
        niv0, hors, essais, dernier = self.repere_reflet() if vis else None, 0, 0, horloge()

        if gene:                # lumiere deja genante a l'arrivee (01/01 : lampe allumee des le depart)
            log('Reflet : lumiere genante, reflet illisible')
            self.ui.msg(self.GENE)

        def reprendre_araignee(juger=False):
            """Vue de gauche refaite a sa propre pose. Le reticule y est tourne pour coller a l'araignee (utilisateur, 29/12) ;
            araignee : ecart de son croisement au centre, en px, ou None si elle n'est pas lue."""
            nonlocal t, araignee
            with SCENE.tenir():
                poser(focus_prim, pose_prim)
                images = [fx.image() for _ in range(3 if juger else 1)]
                poser(focus, pose)
            if juger:
                lue, araignee = AR.juger(images, centre, self.virtuel[R2], RO.disque), None
                if lue:
                    gauche.rotation, gauche.bras, araignee = lue[0].rotation, lue[0].nombre, lue[1]
                log('Araignee', 'illisible' if not lue else '%d branches, tournee de %.2f, croisement %+.1f %+.1f' % (
                    lue[0].nombre, lue[0].rotation, *lue[0].centre))
            gauche.poser(images[-1])
            t = horloge()

        demande = False         # clic sur « Lumiere changee »
        # gene : lumiere inutilisable, aucun chiffre tant que le rond noir n'a pas sa taille ou que le reflet lu se deplace avec la pose
        def juger_lumiere():
            """Lumiere utilisable ? La nettete cherchee sous une lumiere genante ne vaut rien : elle est refaite ensuite."""
            nonlocal gene
            avant = gene
            gene = not any(self.rond(fx.image()) for _ in range(3)) or bool(self.reflet_voile(pose, focus))
            if avant and not gene:
                refaire(nettete=True)
                gene = bool(self.reflet_voile(pose, focus))
            if gene:
                log('Reflet : lumiere genante, reflet illisible')
                self.ui.msg(self.GENE)
            elif not sombre:
                consigne()


        def refaire(lumiere=False, nettete=False):
            """La lumiere a change ou le reflet tremble : regler de nouveau les curseurs, sans rien demander."""
            nonlocal pose, focus, rayon, niv0, hors, dernier, t, pose_prim
            self.ui.msg('Je règle de nouveau l’image du reflet. Ne touche à rien.')
            if lumiere:                     # pose du primaire, taille du rond noir et vue de l'araignee, sous la nouvelle lumiere
                with SCENE.tenir():
                    poser(focus_prim, pose_prim)
                    try:
                        pose_prim = self.pose_primaire = fx.base(pose_prim[0]), self.get(GAIN), fx.lum
                    except ValueError as exc:
                        log('Pose du primaire non refaite', exc)
                    self.noter_rond()
                    gauche.poser(fx.image())
            with SCENE.tenir():                         # les deux vues restent a l'ecran (29/12)
                poser(focus_prim, pose)
                fx.image()
                with self.scan_sans_micro():
                    pose, f2, r2 = self.regler_reflet(pose, None if nettete else (focus, rayon))
                if r2:
                    focus, rayon = f2, r2
                    self._reflet_seance = (tuple(centre), focus_prim), pose, focus, rayon
                else:
                    self._reflet_seance = None
                poser(focus, pose)
            niv0, hors, dernier = self.repere_reflet(), 0, horloge()
            t = dernier - 9                             # sans guidage par vis : vue de l'araignee reprise aussitot

        def consigne(texte='Centre le reflet de l’OCAL dans le bleu.'):
            """Remet la consigne en cours ; pendant le test des vis, celle du test et ses boutons."""
            if lecon:
                self.dire(*self.derniere)
            else:
                self.ui.msg(texte)

        def montrer_direct(im, d):
            nonlocal placee
            # Vue de gauche en direct (utilisateur, 01/01), a la pose du reflet. Reflet centre : l'araignee a sa propre pose, nette,
            # pour juger le reticule.
            if vis and not vue_a_jour:
                gauche.poser(im)
            try:
                cv2.imshow(fenetre, np.hstack((gauche.image(), RO.gros_plan(im, centre, d, rayon or 24., cote, lissage))))
                if not placee:
                    try:
                        cv2.setMouseCallback(fenetre, gauche.souris)       # molette : zoom sur le reticule
                    except cv2.error as exc:
                        log('Zoom a la molette indisponible', exc)
                    cv2.moveWindow(fenetre, vx, vy)        # le panneau est a droite, il ne doit pas cacher le gros plan
                    if hasattr(self.ui, 'placer'):
                        self.ui.placer(*bureau().droite)
                    devant(fenetre)
                    placee = True
                cv2.waitKey(1)
            except cv2.error as exc:
                log('Affichage du reflet', exc)

        while True:
            if ARRET.is_set():
                return 'stop'
            try:
                ev = self.events.get_nowait()
                log('Evenement', ev)
                if ev == 'repete':
                    self.dire(*self.derniere)
                elif ev == 'lumiere' and vis and not lecon and not doute:
                    demande = True
                elif ev == 'mesure' and vis and self.en_direct():
                    if placee:
                        try:
                            cv2.destroyWindow(fenetre)
                            cv2.waitKey(1)
                        except cv2.error:
                            pass  # déjà fermée avec la croix
                    return 'stop' if self.tester_vis('primaire') == 'stop' else 'reessai'
                elif ev == 'mesure' and vis:            # reapprendre les vis
                    a_demander = False
                    pret = confirme = False
                    serie.ajouter(horloge(), None)
                    self.tableau(self.disque, self.bord)
                    lecon, releve = TV.Lecon(vis), False
                    self.dire(PHRASES['lecon'])
                elif (doute and ev == 'ok') or (ev == 'non' and pret and not lecon and araignee is not None):
                    # centre a controler, sans compter un essai
                    log('Reticule pas aligne : controle du centre')
                    self.montrer_vis([])
                    try:
                        cv2.destroyWindow(fenetre)
                        cv2.waitKey(1)
                    except cv2.error:
                        pass
                    return self.controler_centre()
                elif doute and ev == 'non':
                    doute = pret = confirme = vue_a_jour = False
                    ecarts.clear()
                    serie.ajouter(horloge(), None)
                    boutons()
                    consigne()
                elif ev == 'non' and pret and not lecon:
                    doute, pret = True, False
                    self.actions(ok='Contrôler le centre', non='Retour')
                    self.ui.msg('Croix penchée : Stop, tourne un peu l’OCAL, puis relance. '
                                'Croix décalée : contrôle le centre avant de toucher aux vis.')
                elif ev == 'non' and lecon:
                    lecon, releve = None, False
                    if test:
                        self.montrer_vis([])
                        return 'annule'
                    boutons()
                    self.dire(PHRASES['etape4_vis'])
                elif ev == 'ok' and lecon:
                    releve = True
                    ecarts.clear()
                    suite.clear()
                elif ev == 'ok' and self.par_vis:
                    if pret:                    # garde 10 s : un tremblement au moment du clic ne l'efface pas
                        confirme, pret, seul = horloge(), False, False
                        force = araignee is not None and araignee > permis
                        self.ui.msg('Réticule confirmé. Je vérifie que le reflet est stable.')
                elif ev in ('ok', 'stop'):
                    self.montrer_vis([])
                    return ev
            except queue.Empty:
                pass
            # Guidage par vis : jamais, chaque reprise figeait le chiffre pres de 4 s (29/12). L'araignee est relue une fois
            # le reflet centre et stable, juste avant de valider.
            if not vis and horloge() - t > 8:
                reprendre_araignee()
            im = fx.image()
            d = self.rond(im)
            if doute:                                   # la vue reste en direct pendant la question
                montrer_direct(im, d)
                continue
            tache = d and RO.reflet(im, d)
            if vis:
                niv = RO.niveau(im, d) if d else None
                if niv0 is None:
                    niv0 = niv
                change = gene or niv is None or niv > 220 or (niv0 and (not .5 < niv / niv0 < 1.8 or niv < 55 and niv0 >= 80))
                hors = hors + 1 if change else 0
                if hors == 3 or demande:               # plus aucun chiffre ni sens de vis : ils dateraient d'avant
                    self.tableau(self.disque, self.bord)
                    self.montrer_vis([])
                    if not lecon:
                        boutons()
                    ecarts.clear()
                    suite.clear()
                    serie.ajouter(horloge(), None)
                    pret = confirme = vue_a_jour = False
                if demande or hors >= 5 and horloge() - dernier > (15 if gene else 4):
                    log('Reflet : lumiere changee', niv0, niv, 'dit par l\'utilisateur' if demande else '')
                    if demande:
                        self.actions()
                    refaire(True, demande)
                    while demande and not self.events.empty():
                        ancien = self.events.get_nowait()
                        log('Evenement ancien ignore', ancien)
                        if ancien == 'stop':
                            return 'stop'
                    if demande:
                        boutons()
                    demande = False
                    juger_lumiere()
                    ecarts.clear()
                    suite.clear()
                    serie.ajouter(horloge(), None)
                    pret = confirme = vue_a_jour = False
                    continue
                if change and (niv is not None or gene):      # image d'une autre pose : elle ne compte pas dans la mesure
                    montrer_direct(im, d)
                    continue
            if tache:
                perdu = False
                suite.append((tache[0] - centre[0], centre[1] - tache[1]))
                ecarts = (ecarts + [PO.position(suite)])[-5:]
                xy = np.median(ecarts, axis=0)
                bruit = PO.tremblement(suite)
                if vis and (bruit > PO.BRUIT_REFLET or (sombre and bruit > .7*PO.BRUIT_REFLET)):
                    if not sombre:                      # pas de faux rouge : le chiffre ne vaut rien
                        log('Reflet trop bruite', round(bruit, 1), 'px')
                        self.tableau(self.disque, self.bord)
                        if not lecon:
                            boutons()
                        if not lecon and essais < 1:      # une seule fois : la meme pose revient (29/12 : trois reprises, 40 s chacune)
                            essais += 1
                            refaire()          # focus deja valide : garde, seule la lumiere est refaite (29/12 : 45 s perdues pour le meme focus)
                            ecarts.clear()
                            suite.clear()
                            serie.ajouter(horloge(), None)
                            pret = confirme = vue_a_jour = False
                            self.ui.msg('Centre le reflet de l’OCAL dans le bleu.')
                            juger_lumiere()
                            continue
                        self.ui.msg('Pas assez de lumière pour mesurer le reflet. Ne tourne rien : éclaire mieux le fond.'
                                    if (niv0 or 0) < 90 else
                                    'Le reflet tremble trop pour être mesuré. Ne tourne rien : attends une lumière stable.')
                    self.montrer_vis([('Reflet OCAL   ± %.0f px' % max(1, np.ptp(suite, axis=0).max()/2), None)])
                    sombre, pret, confirme, vue_a_jour = True, False, False, False
                    serie.ajouter(horloge(), None)
                    montrer_direct(im, d)
                    continue
                if sombre:
                    sombre = False
                    consigne()
                self.ui.dist('OCAL : %+.1f / %+.1f px' % tuple(xy))
                if vis and vis.scope != telescope.cle():
                    vis = TV.TroisVis('primaire')
                    lecon, releve, pret, confirme = TV.Lecon(vis) if test else None, False, False, False
                    serie.ajouter(horloge(), None)
                    if test:
                        self.dire(PHRASES['lecon'])
                    else:
                        boutons()
                if releve and len(ecarts) == 5 and np.ptp(ecarts, axis=0).max() <= 1:
                    releve = False
                    lecon = self.suite_lecon(lecon, xy, 'etape4_vis')
                    if test and not lecon:
                        self.montrer_vis([])
                        return 'appris'
                    if not lecon:
                        boutons()
                if vis:
                    limite = self.marges_lues()['primaire']
                    if a_demander and not lecon and len(ecarts) == 5 and len(suite) >= 5:
                        a_demander = False
                        if np.hypot(*xy) > limite and self.en_direct():
                            self.ui.msg('Vis 1 2 3 inconnues : amène le reflet dans le cercle bleu à l’œil. Test vis donne le sens de chaque vis.')
                        elif np.hypot(*xy) > limite:
                            lecon, releve = TV.Lecon(vis), False
                            self.dire(PHRASES['lecon'])
                    bon = not lecon and np.hypot(*ecarts[-1]) <= limite and np.hypot(*xy) <= limite
                    stable = serie.ajouter(horloge(), ecarts[-1] if bon else None)
                    self.montrer_vis(TV.lignes_lecon(lecon) if lecon else
                                     TV.lignes(vis, xy, limite, np.hypot(*xy) <= limite))
                    if not lecon:
                        self.tableau(self.disque, self.bord, xy)
                    tenu = stable or bool(pret and bon)     # la question reste tant que le reflet reste dans la tolerance
                    if not bon:
                        vue_a_jour = False
                    if confirme and (horloge() - confirme > MO.patience(10, 8) or np.hypot(*xy) > limite):
                        confirme = False
                        if seul:                # le reflet a tremble : le programme jugera de nouveau, sans question
                            vue_a_jour = False
                        consigne()
                    if stable and not vue_a_jour:
                        # Le réticule doit être vu après le dernier geste.
                        reprendre_araignee(juger=True)
                        vue_a_jour = True
                        if araignee is not None and araignee <= permis:       # aligne : valide sans rien demander
                            confirme, seul = horloge(), True
                            log('Reticule aligne tout seul', round(araignee, 1), 'px')
                            self.ui.msg('Réticule aligné sur l’araignée. Je vérifie que le reflet est stable.')
                        ecarts.clear()
                        serie.ajouter(t, None)
                        continue
                    if stable and confirme:
                        self.reflet_valide = tuple(xy)
                        self.reticule_force = araignee if force and not seul else None
                        log('Etape 4 reflet stable', self.reflet_valide, 'reticule', 'aligne' if seul else 'force' if force else 'confirme')
                        self.tableau(self.disque, self.bord, xy, True)
                        self.actions()
                        self.montrer_vis([])
                        return 'ok'
                    if tenu != pret and not lecon:
                        if tenu and araignee is not None and araignee > permis:
                            self.actions(ok='Valider quand même', non='Contrôler le centre')
                            self.ui.msg(f'Reflet centré, mais le réticule est à {PO.px(araignee)} px de l’araignée (max {PO.px(permis)}). '
                                        'Ne touche plus aux vis : contrôle d’abord le centre.')
                        elif tenu:
                            self.actions(ok='Réticule aligné', non='Pas aligné')
                            self.ui.msg('Vérifie le réticule sur l’araignée à gauche, puis confirme.')
                        else:
                            boutons()
                            self.ui.msg('Centre le reflet de l’OCAL dans le bleu.')
                    pret = tenu and not confirme
            elif not perdu:
                ecarts.clear()
                suite.clear()
                sombre = False
                self.ui.dist('Reflet non détecté')
                if vis:
                    serie.ajouter(horloge(), None)
                    pret = confirme = False
                    self.tableau(self.disque, self.bord)
                    if not lecon:
                        boutons()
                        self.montrer_vis([])
                        self.ui.msg('Reflet perdu. Vérifie que le champ est libre.')
                perdu = True
                vue_a_jour = False
            montrer_direct(im, d)

    def poser_cercles(self):
        """Fin de seance dans OcalQt : vert = secondaire, rouge = primaire, X/Y = centre valide.
        OcalQt l'oublie en redemarrant : il est remis tel quel, sans nouvelle question. Center Code jamais modifie."""
        x, y = getattr(self, "_xy_seance", None) or self.centre_valide()
        voulu = {OFF: True, X: x, Y: y, R: self.virtuel[R], R2: self.virtuel[R2]}
        pic = getattr(self, '_pics_ocal', {}).get('primaire')      # focus valide du primaire
        curseurs = {F: pic[1] if pic else self.flux.get(F), E: self.mo_base(), GAIN: self.flux.get(GAIN), LUM: 32}
        # Le dernier passage est sur le secondaire, parfois à gain renforcé.
        if hasattr(self, 'pose_primaire'):
            curseurs[E], curseurs[GAIN], curseurs[LUM] = self.pose_primaire
        self.rendre_flux()
        if isinstance(getattr(self, 'w', None), o.Fenetre):
            self.w.afficher_abc = False
        self.afficher_reperes()
        for k, v in [(AF, False), (AE, False), *voulu.items(), *curseurs.items(), (Z, 1), *((k, True) for k in OVER)]:
            self.put(k, v)

    def mo_base(self):
        """Pose de base de la derniere mesure du primaire : fond clair non brule, tous les reperes visibles."""
        return getattr(self, '_bases_ocal', {}).get('primaire', self.flux.get(E))

    explique = True         # consignes du guidage geste par geste

    def references(self):
        return all(self.preparer(cible) for cible in ('secondaire', 'primaire'))

    def accueil(self, bilan=''):
        return 'ok'

    def annoncer(self):
        pass

    def degrossir(self):
        pass

    def telescope_connu(self):
        return True

    def apprendre_tailles(self, refaire=False):
        """Premiere fois avec ce telescope : tailles des trois bords, gardees ensuite (utilisateur, 18/12).
        refaire : le porte-oculaire a change de place, quelle que soit la course (utilisateur, 20/12). Une fois par lancement."""
        if not isinstance(self.flux, FX.Flux) or getattr(self, 'tailles_neuves', False) or tailles.lire() and not refaire and not tailles.douteux():
            return False
        self.tailles_neuves = True
        log('Premiere fois avec ce telescope', tailles.cle(), 'tailles prevues', tailles.prevues())

        def stop():
            if ARRET.is_set():
                raise Arret()
        texte = ('Le porte-oculaire a changé de place : je relis la taille des miroirs. Ne bouge pas le télescope.' if refaire and not getattr(self.flux, 'po_pointe', False) else
                 'Première fois avec ce télescope : j’apprends la taille des miroirs. Ne bouge pas le télescope.')
        self.ui.msg(texte)
        v = self.centre_valide() or (0, 0)
        centre = tuple(a + b / MO.facteur() for a, b in zip(FX.depart(), v))
        self.flux.pile_bords = None
        if not refaire and not getattr(self.flux, 'po_pointe', False) and tailles.po_en_premier(self.flux, log, stop):
            centre = self.flux.centre
        while True:
            try:
                mesures = tailles.apprendre(self.flux, centre, stop, log, lambda p: self.ui.msg('%s %d %%' % (texte, 100 * p)), self.ui.msg)
                break
            except tailles.ApprentissageIncomplet as exc:
                if refaire or not isinstance(self, GuideOeil):
                    raise
                if 'po' in exc.manquent and not getattr(self.flux, 'po_pointe', False) and self.pointer_po():
                    continue                    # bord pas vu avec certitude : montre a la main, puis miroirs relus
                self.a_montrer = [c for c in exc.manquent if c != 'po']
                self._rayons_pointes = {c: b[2] for c, b in exc.bords.items() if b and c != 'po'}     # ceux qui sont confirmes
                # Aucune taille fictive enregistrée. Le PO reste obligatoire avant tout pointage.
                log('Tailles incomplètes, tentative de centrage indépendant du PO', exc)
                return False
        if refaire and self.flux.centre_verrouille:
            mesures['po'] = self._centre_po[2]
        tailles.ecrire(mesures)
        if refaire and self.flux.centre_verrouille:
            # La taille du PO validée et son cadrage restent ceux du début de séance.
            self.flux.part = tailles.facteur('primaire')
        else:
            self.flux.regler_tailles()
        if refaire:                             # mises au point cherchees avec les anciennes tailles : oubliees
            for c in ('secondaire', 'secondaire_tissu', 'primaire'):
                for nom in ('_contextes_ocal', '_pics_ocal', '_bases_ocal'):
                    getattr(self, nom, {}).pop(c, None)
            self.focus_fait -= {'secondaire', 'primaire'}
        return True

    def po_a_refaire(self):
        """Le cercle mesure est montre une fois par telescope, deja enregistre ou non ; un clic suffit (01/01, un miroir avait
        ete pris pour lui). Il revient si sa taille s'ecarte de celle acceptee. Rend True si l'utilisateur l'a refait."""
        accepte = getattr(self, 'po_confirme', 0) or tailles.lire() and tailles.po_vu()
        if not isinstance(self, GuideOeil) or tailles.po_accepte(self._centre_po[2], accepte):
            return False
        import pointage
        f = self.flux
        lu = (*f.centre, float(self._centre_po[2]))
        p = pointage.porte_oculaire(self, sys.modules[__name__], lu)
        if p is None:
            raise ValueError('Porte-oculaire non pointé : recommence quand tu veux.')
        self.po_confirme = float(p[2])
        log('Porte-oculaire montre a l\'utilisateur', 'confirme' if p == lu else 'refait', [round(v, 1) for v in lu], [round(v, 1) for v in p])
        if p == lu:
            tailles.noter_po_vu(p[2])
            return False
        f.centre, f.rayon_po, f.po_pointe = p[:2], p[2], True
        f.focus_po = getattr(f, 'focus_net_po', None) or self.get(F)
        if tailles.lire():                      # miroirs lus avec un mauvais porte-oculaire : relus
            self.tailles_neuves = False
            try:
                if self.apprendre_tailles(refaire=True):
                    tailles.noter_po_vu(p[2])
            except tailles.ApprentissageIncomplet as exc:
                self.a_montrer = [c for c in exc.manquent if c != 'po']
        return True

    def pointer_po(self):
        """Porte-oculaire montre a la main. Le programme garde ensuite ce cercle, sans le remplacer par un bord de miroir."""
        import pointage
        p = pointage.porte_oculaire(self, sys.modules[__name__])
        if p is None:
            raise ValueError('Porte-oculaire non pointé : recommence quand tu veux.')
        f = self.flux
        f.centre, f.rayon_po, f.po_pointe = p[:2], p[2], True
        f.focus_po = getattr(f, 'focus_net_po', None) or self.get(F)
        log('Porte-oculaire pointe a la main', [round(v, 1) for v in p])
        return True

    def controle_rotation(self):
        return False

    def tests_vis(self, choix):
        return True

    def deroule(self):
        try:
            self._deroule()
        except Arret:
            log('Arret demande')
            self.dire(PHRASES['arret'], garder=False)

    def _deroule(self):
        try:
            import mesure_ocal
        except ImportError:
            self.dire(PHRASES['absent'], garder=False)
            return
        self.mo = mesure_ocal
        self._reflet_seance = self._rond = None
        diag_cible.SUIVI.reset()
        self.ui.trame_ocal = self.ui.trame_echec = None     # jamais l'image d'une autre seance ou d'un autre tube
        log('Demarrage saisie du telescope')      # derniere etape atteinte, reprise par le rapport (27/12)
        if not self.telescope_connu():
            return
        self.annoncer()                         # centrage et mises au point des l'ouverture (utilisateur, 18/12)
        if self.w is None:
            log('Demarrage ouverture de la fenetre OCAL')
            self.w = o.fenetre()
            self.poignee = self.w.NativeWindowHandle
            if ARRET.is_set():
                return
            log('Demarrage lecture des reglages')
            self.r = o.reglages(self.w)
            self.ranger_ocalqt(False)
        log('Demarrage ouverture de la camera')
        self.ouvrir_camera()
        log('Demarrage camera ouverte')
        if isinstance(self.w, o.Fenetre) and CC.attendu(MO.nom) is None:
            raise ValueError('Center Code illisible dans Matériel.')
        self.focus_fait, self.etape_dite = set(), None
        affichage = {k: self.get(k) for k in [Z, F, E] + OVER}
        camera = {k: self.get(k) for k in (GAIN, LUM, AF, AE)}
        fini = False
        log('Depart : affichage', affichage, 'camera', camera)

        def remettre_affichage(cercles=None):
            for k, v in affichage.items():
                if cercles is not None and k in OVER:
                    v = cercles
                try:
                    self.put(k, v)
                except Exception as exc:
                    log('Restauration', k, exc)

        try:
            # Pas de OK : lancer le programme, c'est etre pret (utilisateur, 16/12).
            self.dire(PHRASES['accueil'], garder=False)
            # Valide par utilisateur le 15/12 : OCAL toujours monte pareil, branche reperee par la pince a linge en haut.
            self.angle = 0.0
            self.verifier_center_code()
            self.prendre_flux()
            self.degrossir()
            self.apprendre_tailles()
            if not self.reference_po():             # centre refuse : rien n'est change
                return
            if self.controle_rotation() and not self.reference_po():      # OCAL retire puis remis : centre remesure
                return
            if isinstance(self.flux, FX.Flux):
                xy = self.centre_valide()
                if xy is None:
                    raise ValueError('Centre du porte-oculaire non validé.')
                self.flux.verrouiller_centre()
                self._xy_seance = tuple(xy)
                if isinstance(getattr(self, 'w', None), o.Fenetre):
                    self.w.fixer_centre(tuple(v * MO.facteur(self.flux.famille) for v in self.flux.centre))
                log('Centre PO verrouillé pour la séance', self.flux.centre, 'X/Y', self._xy_seance)
            self.strat = strat = EO.Strategie.charger(GESTES_OCAL)
            # 2e et 3e references. Tout est refait a chaque lancement, puis verrouille jusqu'a la fin de la seance.
            with self.scan_sans_micro():
                if not self.references():
                    return
                self.reflet_au_depart()
            self.en_preparation = False
            choix = self.accueil()
            if choix == 'stop' or not self.tests_vis(choix):
                return
            if self.explique:
                self.dire(PHRASES['explication'], garder=False)
            for essai in range(2):
                if not self.etapes_1_a_3(strat) or not self.verifier_hauteur():
                    return
                resultat = 'reessai'
                while resultat == 'reessai':
                    resultat = self.regler_primaire()
                if resultat == 'stop':
                    return
                final = self.controle_final()
                if final is None:
                    return
                if final:
                    self.poser_cercles()            # OcalQt : X/Y valide et rayons de la seance
                    fini = True
                    self.dire(PHRASES['fin'], garder=False)
                    return
            self.dire(PHRASES['abandon'], garder=False)
            self.en_echec, self.echec = True, ValueError(PHRASES['abandon'])
        except ValueError as exc:
            log(diagnostic.lieu_arret(exc))
            log('Arret', exc)
            self.echec = exc
            self.en_preparation = False
            self.en_echec = True
            self.actions() if self.par_vis else None
            self.ui.msg(str(exc))
            self.dire(PHRASES['impossible'], garder=False)
        finally:
            if ARRET.is_set() and self.en_direct_flux():    # Stop : OcalQt va etre ferme, inutile de lui rendre la camera
                self.flux.fermer()
                self.flux = None
                log('Camera liberee par Stop')
            elif fini and isinstance(getattr(self, 'w', None), o.Fenetre):
                log('Dernière vue gardée jusqu’à la fermeture')
            else:
                self.rendre_flux()
                remettre_affichage()
                if not fini:
                    for k, v in ((GAIN, 0), (LUM, 32)):
                        try:
                            if self.get(k) != v:
                                self.put(k, v)
                        except Exception as exc:
                            log('Restauration', k, exc)
                for k in (AE, AF):                      # automatismes en dernier
                    try:
                        if camera[k] is not None and self.get(k) != camera[k]:
                            self.put(k, camera[k])
                    except Exception as exc:
                        log('Restauration', k, exc)
                try:
                    log('Camera : gain %s, luminosite %s (depart %s, %s)' % (self.get(GAIN), self.get(LUM),
                                                                               camera[GAIN], camera[LUM]))
                except Exception as exc:
                    log('Restauration', exc)

    def en_direct_flux(self):
        return isinstance(self.flux, FX.Flux)

    def fermer(self):
        self.oreille.fermer()
        self.voix.fermer()


class GuideRotation(Guide):
    # A et les vis laterales restent pilotees par le suivi normal.
    rotation_manuelle = True


# Manuel p. 16 : A est la vis qui regarde le porte-oculaire. Un autre choix fausse l'angle entre les deux gestes (31/12).
NOMMER_ABC = ('Appelle A la vis du secondaire côté porte-oculaire ; B et C sont les deux autres, dans l’ordre que tu veux. Garde ensuite ces noms pour le réglage. '
              'Ne tourne rien et clique sur Mesurer.')
NOMMER_123 = ('Nomme tes vis 1, 2 et 3 comme tu veux, l’ordre n’a pas d’importance. Garde ensuite les mêmes noms pour le réglage. '
              'Ne tourne rien et clique sur Mesurer.')
ACCUEIL = {'ok': 'Lancer la collimation', 'abc': 'Test A B C', '123': 'Test 1 2 3', 'rotation': 'Test rotation'}


class GuideOeil(Guide):
    """Methode de utilisateur (16/12) : le programme centre le vert sur le porte-oculaire et fait les mises au point ;
    utilisateur tourne les vis a l'oeil dans OcalQt. Une petite fenetre donne l'ecart selon chaque vis, en rouge hors
    tolerance, en vert quand c'est bon. Meme modele pour les vis du secondaire et celles du primaire."""
    explique = False
    par_vis = True

    def actions(self, **boutons):
        if not boutons and getattr(self, 'en_preparation', False):
            boutons = {**ACCUEIL, 'gris': True}
        getattr(self.ui, 'actions', lambda **kw: None)(**boutons)

    @staticmethod
    def marges_lues():
        """Le primaire garde 0,3 px pour le bruit de lecture, comme le controle final."""
        m = telescope.marges()
        return {**m, 'primaire': m['primaire'] + EO.TOL_CONTROLE - EO.MARGE}

    def tableau(self, disque=None, bord=None, reflet=None, confirme=False, stable=True):
        vis = TV.TroisVis('primaire') if reflet is not None else None
        vis = {n: v for n, (v, _) in vis.ecarts(reflet).items()} if vis and vis.axes else None
        lignes = PO.etapes(disque, bord, self.marges_lues(), reflet, confirme, stable, vis, getattr(self, 'laisses', ()))
        if getattr(self, 'ligne_centre', None):
            lignes = [self.ligne_centre] + lignes
        getattr(self.ui, 'etapes', lambda lignes: None)(lignes)

    def dire(self, *phrases, garder=True):
        """Les mesures avancent sans attendre la fin d'une annonce."""
        texte = phrases[-1]
        if garder:
            self.derniere = phrases
        if texte == PHRASES['po_decale']:
            n, v = self.decalage_ocalqt(), self.centre_valide()
            self.actions(ok='Prendre %d / %d' % n, non='Arrêter')
            texte = (('Le porte-oculaire est mesuré %s du centre validé. Vérifie que l’OCAL est bien enfoncé. '
                      'Clique sur Prendre pour changer le centre ; en cas de doute, arrête sans le modifier.' % self.ligne_centre[1].replace('.', ',')) if v else
                     'Porte-oculaire mesuré, rien à aligner ici. Vérifie que l’OCAL est bien enfoncé, puis clique sur « Prendre %d / %d » pour continuer.' % n)
        if texte in [PHRASES['lecon'+s] for s in ('', '_muette', '_retour', '_reste', '_trop')] or any(
                texte == PHRASES['lecon_'+n] for n in '123'):
            self.actions(ok='Mesurer', non='Annuler')
            if texte == PHRASES['lecon_retour']:
                texte = 'Première vis : reviens vers le départ en sens antihoraire. Un retour approximatif suffit. Lâche puis clique OK.'
            texte = texte.replace('clique OK', 'clique sur Mesurer')
            for rang in ('Première vis', 'Deuxième vis', 'Troisième vis'):      # A, B, C ou 1, 2, 3
                texte = texte.replace(rang, 'Vis %s' % getattr(self, 'vis_a_tourner', ''))
        elif texte in (PHRASES['oeil'], PHRASES['oeil_encore'], PHRASES['oeil_loin']):
            texte = 'Règle à l’œil dans OcalQt. Contrôle automatique dès que les bords sont stables.'
        elif texte == PHRASES['etape4_vis']:
            texte = 'Centre le reflet dans le bleu. Vérifie le réticule sur l’araignée.'
        elif texte == PHRASES['lache_ok']:
            self.actions(ok='Reprendre')
        elif texte == PHRASES['impossible']:
            return  # conserver le message exact déjà affiché
        elif texte == PHRASES['fin']:
            laisses = PO.bilan_laisses(getattr(self, 'disque', None), getattr(self, 'bord', None), getattr(self, 'laisses', ()),
                                       telescope.marges())
            force = getattr(self, 'reticule_force', None)
            if force is not None:
                laisses = (laisses + f" Réticule laissé à {PO.px(force)} px (max {PO.px(telescope.marges()['position'])}).").strip()
            haut = abs(getattr(self, 'hauteur', None) or 0) > telescope.marges()['position']       # detail dans bilan_hauteur
            texte = ((('Réglage terminé. Attention, étapes passées sans validation. ' + laisses).strip() if laisses or haut else
                      'Réglage validé, contrôle final réussi.')
                     + PO.bilan_hauteur(getattr(self, 'hauteur', None), telescope.marges()['position'])
                     + getattr(self, 'alerte_hauteur', '') + SUITE_ETOILE)
        elif texte == PHRASES['accueil']:
            return                              # le message de preparation reste affiche
        for n, (cible, bord) in enumerate((('po', 'porte-oculaire'), ('secondaire', 'secondaire'), ('primaire', 'primaire')), 1):
            if texte == PHRASES['focus_' + cible]:      # le test semblait lancer la collimation (utilisateur, 17/12)
                if getattr(self, 'en_preparation', False):
                    self.actions()
                texte = 'Centrage et mises au point en cours, %d sur 3 : %s. Ne bouge pas le télescope.' % (n, bord)
        self.ui.msg(texte)
        log('Panneau', texte)

    def montrer_centre(self):
        """Le centre est remis en question a chaque lancement (utilisateur) : ecart entre le porte-oculaire mesure et X/Y valide."""
        v = self.centre_valide()
        if v is None:
            self.ligne_centre = ('Centre', 'à valider', False)
        else:
            e = self.ecart_centre(v)
            self.ligne_centre = ('Centre', ('%.1f px' % e).replace('.', ','), e <= TOL_PO)
            log('Centre conteste : ecart au centre valide %.2f px' % e)
        self.tableau()

    def verifier_hauteur(self):
        """Comparee au repere a chaque seance ; un ecart est signale a la fin, sans clic ni blocage."""
        self.alerte_hauteur = ''
        try:
            repere = float(json.loads(HAUTEUR.read_text(encoding='utf8'))['hauteur_px'])
        except (OSError, ValueError, KeyError, TypeError):
            return True if getattr(self, 'bords_superposes', False) else super().verifier_hauteur()
        ecart = self.hauteur - repere
        log('Hauteur du secondaire %+.2f px, repere %+.2f' % (self.hauteur, repere))
        if abs(ecart) > TOL_REPERE:
            self.alerte_hauteur = (' Attention : la hauteur du secondaire a changé de %.0f px. '
                                   'Vérifie la sortie du porte-oculaire.' % abs(ecart))
        return True

    MONTRER = True          # apres un bord mal lu, l'essai suivant demande de montrer les deux miroirs

    def deroule(self):
        """Le dernier message reste a l'ecran jusqu'a « Stop » : la fenetre ne se ferme jamais seule (29/12).
        Apres un echec : la cause, quoi changer, « Réessayer » et « Signaler un problème » (utilisateur, 31/12)."""
        while True:
            self.en_echec, self.echec = False, None
            try:
                super().deroule()
            except Relancer as exc:
                self.en_preparation, self.echec = False, exc
                self.montrer_vis([])
                bouge = isinstance(exc, OcalBouge)
                encore = bouge and getattr(self, 'deja_bouge', False)
                self.deja_bouge = bouge and not encore
                if encore:                      # deux fois de suite : jamais en boucle, la cause est dite
                    self.en_echec, self.echec = True, ValueError('L’OCAL bouge encore')
                else:
                    log('Recommencer', exc)
                    while not self.events.empty() and not ARRET.is_set():
                        log('Evenement ancien ignore', self.events.get_nowait())
                    self.recommencer()
                    self.raison = str(exc) + ' '        # dite a l'ecran pendant le nouveau depart
                    continue
            except Exception as exc:            # camera perdue ou panne : avant, la seance etait finie
                if ARRET.is_set() or not hasattr(self.ui, 'actions'):
                    raise
                log(traceback.format_exc())
                self.en_preparation, self.en_echec, self.echec = False, True, exc
                self.montrer_vis([])
                self.dire(PHRASES['impossible'], garder=False)
            if ARRET.is_set() or not hasattr(self.ui, 'actions'):
                return
            echec = self.en_echec
            while not self.events.empty():          # un clic en trop sur « Reticule aligne » fermait la fenetre (29/12)
                log('Evenement ancien ignore', self.events.get_nowait())
            if echec and self.echec is not None:
                texte = self.message_echec(self.echec)
                self.ui.msg(texte)
                log('Panneau', texte)
            self.actions(**({'ok': 'Réessayer', 'non': 'Signaler un problème'} if echec else {}))
            rep, guette = None, echec and self.reprise_seule()
            self.ocal_absent, self.ocal_vu = False, 0
            while rep is None and not ARRET.is_set():
                try:
                    ev = self.events.get(timeout=1)
                except queue.Empty:
                    if guette and self.camera_revenue():
                        self.raison, rep = 'L’OCAL n’envoyait plus d’images : je recommence depuis le début. ', 'ok'
                    continue
                if ev == 'stop' or ev == 'ok' and echec:
                    rep = ev
                elif ev == 'non' and echec:
                    guette = False                  # rien ne bouge pendant que le rapport est rempli
                    self.demander_rapport()
            if rep != 'ok':
                return
            log('Recommencer')
            self.recommencer()

    def message_echec(self, exc):
        absent = MO.absent() if ECH.genre(exc) == 'camera' else None      # noms des cameras : a l'ecran seulement
        return ECH.message(exc, absent, self.MONTRER, seul=self.reprise_seule())

    retours, ocal_absent, ocal_vu = 0, False, 0

    def reprise_seule(self):
        """Camera perdue : la seance repart sans clic au retour de l'OCAL, trois fois au plus avant « Prêt » (01/01)."""
        return self.echec is not None and ECH.genre(self.echec) == 'camera' and self.retours < 3

    def camera_revenue(self):
        """Vrai si l'OCAL vient d'etre rebranche, ou s'il etait reste la : alors un seul essai, sans geste de l'utilisateur."""
        if MO.detecter()[0] is None:
            self.ocal_absent, self.ocal_vu = True, 0
            return False
        self.ocal_vu += 1
        if self.ocal_vu < 2 or not self.ocal_absent and self.retours:
            return False
        self.retours += 1
        log('OCAL de retour, essai', self.retours)
        return True

    def demander_rapport(self):
        """Ouvre la page « i » sur l'envoi du rapport, comme son bouton. L'image reste une question."""
        if hasattr(self.ui, 'q'):
            self.ui.q.put(('signaler', None))

    def recommencer(self):
        """Tout est refait, avec un nouveau flux et un centre libre ; apres une panne, la camera est rouverte."""
        exc, w = self.echec, getattr(self, 'w', None)
        for nom in ('tailles_neuves', '_contextes_ocal', '_pics_ocal', '_bases_ocal', '_bords_mesures', '_rayons_pointes',
                    '_amorces_points', '_vue_pointage', '_centre_po', '_po_lu', '_xy_seance', 'a_montrer', 'source', 'laisses', 'reflet_valide'):
            self.__dict__.pop(nom, None)
        self.montrer_bords = self.MONTRER and exc is not None and ECH.genre(exc) == 'bords'
        if hasattr(w, 'centre_fixe'):
            w.centre_fixe = None
        if exc is None or isinstance(exc, ValueError):
            return
        try:
            if hasattr(w, 'fermer_camera'):
                w.fermer_camera()
            elif w is not None and not w.Exists(.5):    # OcalQt ferme entre-temps : il est relance
                self.w = None
        except Exception as erreur:
            log('Camera non refermee', type(erreur).__name__)

    def attendre(self, *args, **kw):
        try:
            return super().attendre(*args, **kw)
        finally:
            self.actions()

    def accueil(self, bilan=''):
        """Centrage et mises au point finis (utilisateur, 18/12) : lancer la collimation, ou d'abord le test des vis.
        Rend 'ok', 'abc', '123', 'rotation' ou 'stop'."""
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        self.actions(**ACCUEIL, pret=True)
        self.retours = 0
        log('Accueil ouvert')                   # etape « attente » du bilan
        if SCENE.active and self.flux:          # cercles du manuel p. 17 sur la derniere image (utilisateur, 28/12) ; bleu a l'etape 4
            SCENE.reperer(tr('OCAL en direct'), self.virtuel[R], self.virtuel[R2])
            log('Prêt, cercles vert et rouge', self.virtuel[R], self.virtuel[R2])
        scope = None
        while not ARRET.is_set():
            if scope != telescope.cle():            # telescope change dans la fenetre : ses propres vis
                scope = telescope.cle()
                faits = [TV.TroisVis(m).appris for m in ('secondaire', 'primaire')]
                self.montrer_vis([('Vis %s   %s' % (n, 'connues' if f else 'à tester'), f or None)
                                  for n, f in zip(('A B C', '1 2 3'), faits)])
                ecart = telescope.ecart_dimensions((tailles.lire() or {}).get('primaire'), MO.famille)
                if ecart:
                    log(ecart)
                self.ui.msg('Prêt. ' + ecart + (self.ECLAIRER + ' ' if self.manque_lumiere and not bilan else '') + (bilan or ('Tu peux lancer la collimation.' if faits[0] else
                            'Fais d’abord le test A B C, une fois pour ce télescope.')))
            try:
                ev = self.events.get(timeout=.2)
            except queue.Empty:
                continue
            log('Accueil', ev)
            if ev in ('ok', 'abc', '123', 'rotation'):
                if telescope.cle() != getattr(self, 'cle_seance', telescope.cle()):     # centre et mises au point faits pour l'autre
                    raise Relancer('Télescope changé : je recommence depuis le début.')
                nom, famille = MO.detecter()
                if famille != MO.famille:               # references faites a l'echelle d'un autre modele
                    if nom:                             # sinon le nouveau depart retrouverait le meme ecart, sans fin
                        MO.nom, MO.famille = nom, famille
                    raise Relancer('OCAL changé : je recommence depuis le début.')
                if CC.attendu(MO.nom) != getattr(self, 'code_seance', CC.attendu(MO.nom)):     # meme modele, autre Center Code (Codex, 01/01)
                    raise Relancer('OCAL changé : je recommence depuis le début.')
                self.actions()
                self.montrer_vis([])
                return ev
        return 'stop'

    def telescope_connu(self):
        """Premier lancement : F et D d'abord, la taille des bords en depend. False si on arrete."""
        dernier, absente, vue, note = None, False, None, None
        while not ARRET.is_set():
            nom, famille = MO.detecter()
            if nom is not None and note != '':      # des qu'il est la, meme si le telescope reste a saisir (Codex, 02/01)
                log('OCAL vu, famille', famille)
                note = ''
            if nom is None:
                absente, vue = True, None
                absent = MO.absent()
                cause = MO.absence()
                if cause != note:                       # le bilan dit pourquoi, sans aucun nom de camera (02/01)
                    log('OCAL absent', cause)
                    note = cause
                texte = (absent + ' La recherche continue.' if absent else
                         'Branche un seul OCAL et ferme les autres applications caméra. Détection en cours…')
            elif telescope.renseigne() and CC.attendu(nom) is not None:
                MO.nom, MO.famille = nom, famille
                vue = vue or time.monotonic()
                if not absente or time.monotonic() - vue >= DEMARRAGE:
                    return True
                texte = 'OCAL détecté, il démarre…'      # branche apres le lancement : ouvert trop tot, il pourrait rester sans image (01/01)
            else:
                MO.nom, MO.famille = nom, famille
                texte = 'Indique ton télescope et ton Center Code, en haut à droite, pour commencer.'
            if texte != dernier:
                self.ui.msg(texte)
                dernier = texte
            ARRET.wait(.8)
        return False

    def annoncer(self):
        """Des l'ouverture : boutons grises et moulinet jusqu'a « Pret » (utilisateur, 18/12)."""
        self.en_preparation = True
        self.actions()
        self.montrer_vis([])
        self.ui.msg('Centrage et mises au point en cours. Ne touche ni au télescope ni à l’OCAL : rien à aligner.')

    def degrossir(self):
        """Manuel p. 17, figures 1 a 4 : secondaire tourne vers soi et primaire amene en entier, a l'oeil, avant toute
        recherche. Image en direct a chaque lancement, rien ne part avant le clic (utilisateur, 28/12)."""
        import cv2
        fx = self.flux
        if not isinstance(fx, FX.Flux):
            return
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        self.ui.msg(self.__dict__.pop('raison', '') + (MO.LENTES + ' ' if MO.lente else '') +
                    'Tourne le secondaire vers le porte-oculaire, puis joue sur A, B et C par petits gestes, jusqu’à voir '
                    'le primaire en entier. Ne touche pas à la vis centrale. Ensuite, clique sur Rechercher.')
        self.actions(ok='Rechercher', materiel=True)
        log('Degrossir a l\'oeil : image en direct')
        garde = tailles.lire_bords((0., 0.)).get('secondaire')
        lumiere, repere = 0., None
        if garde:
            fx.put(F, garde[3])
        if not TV.TroisVis('secondaire').appris:
            SCENE.montrer_etape('depart')
        cherche = [] if garde else [240, 310, 380, 450, 520]        # telescope inconnu : mise au point approchee, une fois
        nettete = {}

        def clarte(im):
            """Clarte autour du reflet du primaire, qui peut etre brule ici : c'est le bord du secondaire qu'on montre."""
            return float(np.median(im[::16, ::16].max(2))) + 1.
        while True:
            if ARRET.is_set():
                raise Arret()
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                ev = None
            if ev == 'stop':
                raise Arret()
            if ev == 'ok':
                if MO.detecter()[1] != MO.famille or CC.attendu(MO.nom) != getattr(self, 'code_seance', CC.attendu(MO.nom)):
                    raise Relancer('OCAL changé : je recommence depuis le début.')
                if telescope.cle() != getattr(self, 'cle_seance', telescope.cle()):     # choisi en haut a droite : rien n'est encore mesure
                    self.reperes_du_telescope(change=True)
                    fx.regler_tailles()
                    log('Telescope choisi a l\'ouverture')
                break
            im = fx.brute()                         # la fenetre montre chaque image lue
            if cherche:
                if repere is not None:
                    d = np.log(im[::4, ::4].max(2) + 4.)
                    nettete[fx.get(F)] = float(np.percentile(np.hypot(*np.gradient(cv2.GaussianBlur(d, (0, 0), 1))), 99))
                    cherche.pop(0)
                    fx.put(F, cherche[0] if cherche else max(nettete, key=nettete.get))
                    if not cherche:
                        log('Mise au point approchee', nettete)
                    continue
                fx.put(F, cherche[0])
            if horloge() >= lumiere:                # la lumiere change quand le miroir tourne
                if repere is None or not .6 < clarte(im) / repere < 1.7:
                    try:
                        fx.put(E, fx.sombre(fx.base()))         # bien plus clair que pour le primaire, comme a la mesure
                    except ValueError as exc:       # trop sombre ou trop clair : l'image reste affichee
                        log('Lumiere pendant le degrossissage', exc)
                    repere = clarte(fx.brute())
                lumiere = horloge() + 3.
        SCENE.montrer_etape(None)
        log('Degrossissage fini, recherche lancee')
        self.annoncer()

    def centre_bouge(self):
        """Porte-oculaire relu en cours de seance : de combien de px il a quitte le centre verrouille. None si son bord
        n'est plus lu, ou s'il a ete montre sans jamais avoir ete relu seul. Simple controle : le centre de la seance ne change jamais."""
        f = self.flux
        repere = getattr(self, '_po_lu', None) if getattr(f, 'po_pointe', False) else f.centre      # cercle montre : a quelques px du bord lu
        if repere is None:
            return None
        centre, verrou, po = f.centre, f.centre_verrouille, getattr(self, '_centre_po', None)
        f._verrouille = False
        try:
            (x, y), _, _ = self.mesurer_position(centre)
            return float(np.hypot(x - repere[0], y - repere[1]))
        except ValueError as exc:
            log('Centre illisible au controle', exc)
            return None
        finally:
            f.centre, f._verrouille, self._centre_po = centre, verrou, po

    TUBE = 'C’est donc sans doute le tube : araignée ou primaire décentré. Tu peux valider quand même.'

    def controler_centre(self):
        """Reflet centre mais reticule decale : le centre d'abord (manuel p. 10 et 13), puis un defaut du tube (p. 14). Jamais
        le secondaire, que le manuel ne cite pas pour le reticule. 'stop' ou 'reessai'."""
        self.actions()
        self.montrer_vis([])
        self.ui.msg('Je contrôle le centre. Ne touche à rien.')
        e, tol = self.centre_bouge(), telescope.marges()['position']
        log('Controle du centre', 'illisible' if e is None else round(e, 1))
        if e is None:
            texte = ('Je ne peux pas relire le porte-oculaire. Vérifie que l’OCAL est vissé à fond et que ton Center Code est le bon. '
                     'Si oui, c’est sans doute le tube : araignée ou primaire décentré. Tu peux valider quand même.')
        elif e > tol:
            self.ui.msg(f'L’OCAL a bougé de {PO.px(e)} px (max {PO.px(tol)}). Visse-le à fond et bloque-le. S’il ne revient pas à sa place, je recommence tout seul depuis le début.')
            self.actions(ok='C’est fait')
            if self.attendre(('ok', 'stop'), rappel=float('inf')) == 'stop':
                return 'stop'
            self.ui.msg('Je contrôle le centre. Ne touche à rien.')
            e = self.centre_bouge()
            log('Centre apres serrage', e)
            if e is None or e > tol:
                raise OcalBouge(BOUGE)
            return 'reessai'
        else:
            texte = f'Le centre n’a pas bougé ({PO.px(e)} px). Vérifie aussi ton Center Code. ' + self.TUBE
        self.ui.msg(texte)
        self.actions(ok='Retour')
        return 'stop' if self.attendre(('ok', 'stop'), rappel=float('inf')) == 'stop' else 'reessai'

    def rotation_demandee(self):
        """Test de rotation lance depuis « Prêt ». Rend le texte a afficher ensuite, ou None si l'utilisateur arrete. Le centre ne
        change jamais ici : l'OCAL doit revenir a sa place, sinon la seance repart de zero (01/01)."""
        try:
            touche = self.controle_rotation(demande=True)
        except ValueError as exc:
            log('Controle par rotation impossible', exc)
            return 'Test impossible : bord du porte-oculaire illisible. '
        if not touche:
            return ''
        for essai in range(2):
            self.actions()
            self.ui.msg('Je contrôle le centre. Ne touche à rien.')
            e = self.centre_bouge()
            log('Centre apres rotation', e)
            if e is not None and e <= RT.FERMETURE:
                self.deja_bouge = False
                return 'L’OCAL est revenu à sa place. '
            if essai:
                raise OcalBouge(BOUGE)
            self.ui.msg('L’OCAL n’est pas revenu à sa place. Visse-le à fond et bloque-le. Si ça ne suffit pas, je recommence tout seul depuis le début.')
            self.actions(ok='C’est fait')
            if self.attendre(('ok', 'stop'), rappel=float('inf')) == 'stop':
                return None

    def controle_rotation(self, demande=False):
        """Centrage de l'OCAL par rotation, propose une fois par telescope (utilisateur, 18/12), ou lance depuis « Prêt » (demande).
        Rien n'est corrige. Rend True si l'OCAL a ete touche. Porte-oculaire montre, ou cercle propose accepte : jamais
        propose, mais lance a la demande si le bord se relit seul tout pres de ce cercle (retour d'un 254/1200, 01/01)."""
        if not isinstance(self.flux, FX.Flux) or not demande and RT.fait():
            return False
        pointe = getattr(self.flux, 'po_pointe', False)
        if pointe and not demande:
            log('Controle par rotation non propose : porte-oculaire pointe')
            return False
        if not demande and TV.TroisVis('secondaire').appris:        # vis deja apprises : ce telescope n'est pas nouveau (utilisateur, 19/12)
            return False

        def demander(texte, ok, non=None):
            self.ui.msg(texte)
            self.actions(ok=ok, **({'non': non} if non else {}))
            rep = self.attendre(('ok', 'non', 'stop') if non else ('ok', 'stop'), rappel=float('inf'))
            if rep == 'stop':
                raise Arret()
            return rep == 'ok'

        if not demande and not demander('Nouveau télescope : je te propose de vérifier le centrage de l’OCAL, en le tournant de quart de tour '
                        'en quart de tour (5 mesures). Ce contrôle est facultatif.', 'Faire le test', 'Plus tard'):
            log('Controle par rotation remis a plus tard')
            return False
        f, depart = self.flux, self.flux.centre
        verrou, po, f._verrouille = getattr(f, 'centre_verrouille', False), getattr(self, '_centre_po', None), False
        touche = False
        trois = 'Trois essais refusés. Ce contrôle est facultatif : tu peux le passer. '
        normale = 'Remets l’OCAL dans sa position normale, bien enfoncé et serré.'
        SCENE.montrer_etape('rotation')
        try:
            refus = 0
            while True:
                centres, angles, vues, k, note = [], [], [], 0, ''
                while k <= RT.TOURS:
                    if k:
                        # Apres un refus, l'OCAL a deja tourne : ne pas redemander un quart de tour entier (01/01).
                        geste = '' if note not in ('', RT.PAS_TOURNE + ' ') else (
                            'Tourne l’OCAL d’un quart de tour, dans le sens horaire. ' if k == 1 else 'Tourne encore l’OCAL d’un quart de tour, dans le même sens. ')
                        if not demander((trois if refus >= RT.REFUS else '') + note + 'Mesure %d sur %d. ' % (k + 1, RT.TOURS + 1) + geste
                                        + 'Enfonce-le, serre-le, puis retire tes mains.', 'Mesurer', 'Passer ce test'):
                            log('Controle par rotation annule')
                            demander(normale, 'C’est fait')
                            return True
                        touche = True
                    self.ui.msg('Mesure %d sur %d en cours. Ne touche à rien.' % (k + 1, RT.TOURS + 1))
                    try:
                        centre, rayon, vue = self.mesurer_position(depart)
                        if pointe and not k:            # le meme bord que celui montre, sinon un autre prendrait sa place
                            r = f.rayon_po
                            if abs(rayon / r - 1) > .03 or np.hypot(centre[0] - depart[0], centre[1] - depart[1]) > .03 * r:
                                raise ValueError('Bord lu different du cercle montre')
                            if not touche:
                                self._po_lu = centre
                    except ValueError as exc:
                        log('Rotation : bord illisible', k, exc)
                        if not k:
                            raise
                        note, refus = 'Bord du porte-oculaire illisible, même après un nouveau réglage : éclaire mieux, sans changer la lumière pendant le test, et vérifie que l’OCAL est bien enfoncé. Ne le tourne pas davantage. ', refus + 1
                        continue
                    if k:
                        a, q = RT.angle(vues[0], vue, rayon)
                        sens = np.sign(angles[1] if k > 1 else a) or 1
                        defaut = 'Rotation non reconnue. Ne le tourne pas davantage.' if q < .4 else RT.quart_de_tour(angles[-1], a, k, sens)
                        log('Rotation', k, 'angle %.1f' % a, 'ressemblance %.2f' % q, 'centre', centre, defaut or 'ok')
                        if defaut == RT.REPRENDRE:
                            refus += 1
                            if not demander((trois if refus >= RT.REFUS else '') + defaut + ' ' + normale, 'C’est fait', 'Passer ce test'):
                                log('Controle par rotation annule')
                                demander(normale, 'C’est fait')
                                return True
                            centres, angles, vues, k, note = [], [], [], 0, ''
                            continue
                        if defaut:
                            note, refus = defaut + ' ', refus + 1
                            continue
                    else:
                        a = 0.
                        log('Rotation 0 centre', centre)
                    centres.append(centre)
                    angles.append(a)
                    vues = vues or [vue]
                    refus = 0 if k else refus
                    k, note = k + 1, ''
                b = RT.bilan(centres, angles, FX.depart())
                log('Controle par rotation', b)
                log('Test de rotation', 'reussi' if b['ok'] else 'non confirme')
                if b['ok']:
                    RT.garder(b)
                    demander(RT.phrase(b), 'Continuer')
                    return True
                if not demander(RT.phrase(b), 'Refaire', 'Continuer'):
                    return True
        finally:
            SCENE.montrer_etape(None)
            f.centre, f._verrouille, self._centre_po = depart, verrou, po
            log('Fin du controle par rotation, OCAL touche', touche)

    def relire_po(self):
        """Porte-oculaire relu au reglage de la seance. Plus lisible (OCAL tourne, un peu moins enfonce, lumiere moins bonne) :
        nettete et pose recherchees de nouveau avant de refuser (254/1200, 01/01 : cinq lectures refusees au meme reglage)."""
        G = sys.modules[__name__]
        try:
            return self.mo.mesurer_po(self, G)
        except ValueError as exc:
            noms = '_pics_ocal', '_contextes_ocal', '_bases_ocal'
            avant = {n: getattr(self, n, {}) for n in noms}
            if 'po' not in avant['_pics_ocal']:
                raise
            log('Porte-oculaire non relu au reglage de la seance, recherche complete', exc)
            self.ui.msg('Je ne vois plus bien le bord : je refais la netteté et la lumière. Ne touche à rien.')
            for n in noms:
                setattr(self, n, {k: v for k, v in avant[n].items() if k != 'po'})
            try:
                return self.mo.mesurer_po(self, G)
            except ValueError:
                for n in noms:
                    setattr(self, n, avant[n])
                raise

    def mesurer_position(self, depart):
        """Bord du porte-oculaire sur le capteur : centre, rayon, (image, centre dans l'image)."""
        f = self.flux
        f.centre = depart
        rayons = {k: self.virtuel[k] for k in (R, R2)}
        try:
            for _ in range(2):
                self.virtuel[R] = EO_PO
                x, y = f.centre
                dx, dy, r = self.relire_po()
                f.centre = (float(x + dx), float(y + dy))
            return f.centre, r, (f.image(), f.centre_image())
        finally:
            self.virtuel.update(rayons)

    def tests_vis(self, choix):
        """Tests demandes depuis l'accueil ; les trois references de la seance sont deja faites et restent valables."""
        while choix in ('abc', '123', 'rotation'):
            if choix == 'rotation':
                dit = self.rotation_demandee()
                if dit is None:                 # Stop
                    return False
                choix = self.accueil(dit and dit + ('Tu peux lancer la collimation.' if TV.TroisVis('secondaire').appris else
                                                    'Fais d’abord le test A B C, une fois pour ce télescope.'))
                continue
            if self.en_direct():
                resultat = self.tester_vis('secondaire' if choix == 'abc' else 'primaire')
            elif choix == 'abc':
                resultat = self.regler_a_l_oeil('oeil', test=True)
            else:
                self.disque = self.bord = None
                resultat = 'reessai'
                while resultat == 'reessai':
                    resultat = self.regler_primaire(test=True)
            log('Test des vis', choix, resultat)
            if resultat == 'stop':
                return False
            noms = 'A, B et C' if choix == 'abc' else '1, 2 et 3'
            choix = self.accueil('Vis %s apprises et gardées. Lance la collimation pour tout remettre au vert.' % noms
                                 if resultat == 'appris' else 'Test annulé. Rien n’a été gardé.')
        return choix != 'stop'

    def en_direct(self):
        """Camera reelle et mise au point du primaire deja faite : le test des vis peut se voir en direct."""
        return isinstance(self.flux, FX.Flux) and 'primaire' in getattr(self, '_pics_ocal', {}) and hasattr(self, 'pose_primaire')

    def tester_vis(self, miroir):
        """Test des vis sur l'image de la camera (utilisateur, 17/12) : lettre de la vis a tourner, axe du mouvement en direct,
        puis les trois axes qui se croisent au centre. Rend 'appris', 'annule' ou 'stop'."""
        import cv2
        import vue_vis as VV
        fx, centre = self.flux, self.flux.centre_image()
        pose, focus = self.pose_primaire, self._pics_ocal['primaire'][1]

        def poser():
            for k, v in zip((F, E, GAIN, LUM), (focus, *pose)):
                self.put(k, v)

        poser()
        if miroir == 'primaire':
            self.ui.msg('Je vérifie le reflet de l’OCAL. Ne touche à rien.')
            with self.scan_sans_micro():
                pose, focus, rayon = self.reflet_seance(pose)
            if not rayon:
                self.ui.msg(self.ECLAIRER if self.manque_lumiere else
                            'Reflet de l’OCAL non détecté. Vérifie la lumière, puis refais le test.')
                self.actions(ok='Retour')
                return 'stop' if self.attendre() == 'stop' else 'annule'
            poser()
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        vx, vy, cote = bureau().vue()
        nom = tr('Test des vis en direct')
        SCENE.legender(nom, '')                 # la vue porte deja sa consigne
        vis = TV.TroisVis(miroir)
        lecon, releve, fini, suite, perdues = TV.lecon(vis, retour=True), False, vis.appris, deque(maxlen=10), 0
        refuse = False              # le test vient d'etre refuse : on le dit avec la consigne suivante
        self.tableau()

        def proposer():
            """Vis connues : en refaire une seule, d'un clic sur sa carte (utilisateur, 17/12)."""
            self.actions(ok='Terminer', mesure='Tout refaire', refaire=True)
            self.montrer_vis([('Vis %s   %.0f px   refaire' % (n, vis.pas.get(n, 0)), True) for n in vis.noms])
            self.ui.msg('Clique sur une vis pour refaire son geste, ou sur Tout refaire. Terminer garde ces axes.' if lecon.paires else
                        'Clique sur une vis pour ne refaire qu’elle, ou sur Tout refaire. Terminer garde ces axes.')

        def consigne():
            """Serrer ou desserrer, au plus facile : le bouton clique dit lequel (utilisateur, 20/12)."""
            if lecon.avant is None:
                self.dire(PHRASES['lecon'])
                if not lecon.seules:        # l'utilisateur nomme ses vis, l'ordre est libre (utilisateur, 27/12)
                    self.ui.msg(NOMMER_ABC if lecon.paires else NOMMER_123)
                return
            if lecon.paires:
                if lecon.revenir:
                    self.actions(ok='Mesurer', non='Annuler')
                else:
                    self.actions(ok='C’est fait', mesure='J’ai fait l’inverse', non='Annuler')
                return self.ui.msg((DROIT if refuse else '') + TV.consigne_paire(
                    lecon, vise, lecon.etat_retour(retours[-1]) if retours and lecon.revenir else None))
            n, serree = lecon.nom, lecon.signe > 0
            if lecon.revenir:
                self.actions(ok='Mesurer', non='Annuler')
                if not retours:
                    t = ('Vis %s : reviens vers le départ, sens antihoraire. Un retour approximatif suffit. Lâche, puis clique sur Mesurer.' % n
                         if serree else 'Vis %s : reviens vers le départ, sens horaire. Un retour approximatif suffit. Lâche, puis clique sur Mesurer.' % n)
                elif lecon.etat_retour(retours[-1]) == 'depassee':
                    t = ('Vis %s : trop loin. Reviens un peu, sens horaire, puis clique sur Mesurer.' % n if serree else
                         'Vis %s : trop loin. Reviens un peu, sens antihoraire, puis clique sur Mesurer.' % n)
                else:
                    t = ('Vis %s : pas encore revenue. Tourne encore un peu, sens antihoraire, puis clique sur Mesurer.' % n if serree else
                         'Vis %s : pas encore revenue. Tourne encore un peu, sens horaire, puis clique sur Mesurer.' % n)
            else:
                self.actions(ok='J’ai serré', mesure='J’ai desserré', non='Annuler')
                t = ('Vis %s : serre ou desserre, au plus facile, jusqu’à %d px. Lâche, puis clique sur ce que tu as fait.'
                     % (n, round(vise)))
            self.ui.msg(t)

        def commencer(seules=None):
            nonlocal lecon, fini, refuse
            lecon, fini, refuse = TV.lecon(vis, retour=True, seules=seules), False, False
            self.montrer_vis(TV.lignes_lecon(lecon))
            consigne()
            if seules and not lecon.paires:
                self.ui.msg('Vis %s seule. Clique sur Mesurer sans rien tourner.' % seules[0])

        if fini:
            proposer()
        else:
            commencer()
        placee, retours = False, []
        suivi = deque(maxlen=PO.IMAGES_REFLET)
        pause = None
        vise, mini = TV.VISE[miroir], TV.MINI[miroir]
        MASQUE = 'Image masquée. Finis ton geste, puis retire ta main.'
        try:
            while True:
                if ARRET.is_set():
                    return 'stop'
                try:
                    ev = self.events.get_nowait()
                    log('Evenement', ev)
                    if ev == 'stop':
                        return 'stop'
                    if ev == 'repete':
                        self.dire(*self.derniere)
                    elif ev == 'non' and not fini:
                        if not vis.appris:
                            return 'annule'
                        fini, releve, pause = True, False, None      # vis deja connues : on revient au choix
                        proposer()
                    elif ev == 'ok' and fini:
                        return 'appris'
                    elif ev == 'mesure' and fini:
                        commencer()
                    elif ev.startswith('vis:') and fini and ev[4:] in vis.noms:
                        commencer([vis.nom(ev[4:])])
                    elif not releve and not fini and (ev == 'ok' or ev == 'mesure' and lecon.avant is not None and not lecon.revenir):
                        if lecon.avant is not None and not lecon.revenir:
                            lecon.signe = -1 if ev == 'mesure' else 1
                        releve, perdues, pause = True, 0, None
                        self.actions(non='Annuler')
                        suite.clear()
                        self.ui.msg('Je mesure. Ne touche plus à rien.')
                except queue.Empty:
                    pass
                im = fx.image()
                d = self.rond(im) if miroir == 'primaire' else None
                tache = VV.disque_clair(im, centre) if miroir == 'secondaire' else d and RO.reflet(im, d)
                if vis.scope != telescope.cle():
                    log('Test interrompu, changement de télescope')
                    return 'annule'
                if tache and not np.isfinite(tache[:3]).all():
                    tache = None
                if not fini and not releve and not tache and not pause:
                    pause = MASQUE
                    self.ui.msg(pause)
                elif tache and pause == MASQUE:             # la main est partie : la consigne de la vis revient
                    pause = None
                    consigne()
                brut = tache                                # le tremblement se juge sur les images brutes
                if tache and miroir == 'primaire':          # affichage : le chiffre ne saute plus quand rien ne bouge
                    suivi.append(tache[:2])
                    tache = (*PO.position(suivi), *tache[2:])
                elif not tache:
                    suivi.clear()
                if tache and releve:
                    suite.append((brut[0] - centre[0], centre[1] - brut[1]))
                elif releve:
                    suite.clear()   # ne jamais assembler deux séries de part et d’autre d’une occultation
                    perdues += 1
                    if perdues > 15:
                        releve = False
                        pause = 'Dégage le champ, puis clique à nouveau sans tourner.'
                        consigne()
                        self.ui.msg(pause)
                if releve and len(suite) == suite.maxlen:
                    p, releve = np.array(suite), False
                    xy = np.median(p, axis=0)
                    # dix images : un reflet qui tremble reste mesurable, s'il ne glisse pas
                    derive = np.hypot(*(np.median(p[5:], axis=0) - np.median(p[:5], axis=0)))
                    ecart = float(np.median(np.hypot(*(p - xy).T)))
                    log('Vis en direct', miroir, lecon.nom, np.round(xy, 1), 'tremblement %.1f derive %.1f px' % (ecart, derive))
                    if derive > max(1.5, 1.5 * ecart) or ecart > 4:
                        pause = 'Image instable. Ne tourne plus. Attends puis clique à nouveau.'
                    elif lecon.avant is not None and not lecon.revenir and np.hypot(*(xy - lecon.avant)) < max(mini, 4 * ecart):
                        pause = 'Trop peu : continue dans le même sens, jusqu’à %d px, puis clique sur ce que tu as fait.' % round(vise)
                    else:
                        retours = [*retours, xy] if lecon.revenir and lecon.etat_retour(xy) != 'proche' else []
                        suivante = self.suite_lecon(lecon, xy, 'lecon', parler=False)
                        fini = suivante is None
                        refuse = lecon.paires and suivante not in (None, lecon)
                        lecon = suivante or lecon
                        if miroir == 'primaire' and d and tache and not lecon.revenir:
                            vise, mini = TV.amplitude(d, tache)
                        if fini:
                            log('Angles entre axes', miroir, VV.bilan(vis.axes))
                            proposer()
                        elif not lecon.revenir or lecon.etat_retour(xy) != 'hors_axe':
                            consigne()
                    if pause:
                        consigne()
                        self.ui.msg(pause)
                    if not fini:
                        self.montrer_vis(TV.lignes_lecon(lecon))
                actif = None if fini or lecon.avant is None else lecon.nom
                if fini:
                    texte = 'Clique une vis pour la refaire  ·  Flèches en sens horaire'
                elif not tache:
                    texte = MASQUE
                elif releve:
                    texte = 'Mesure en cours  ·  %d / %d images  ·  Ne tourne rien' % (len(suite), suite.maxlen)
                elif pause:
                    texte = pause
                elif actif and lecon.paires:
                    ici = np.array((tache[0] - centre[0], centre[1] - tache[1]))
                    if lecon.revenir:
                        etat = lecon.etat_retour(ici)
                        texte = {'proche': 'Retour suffisant, lâche puis Mesurer', 'pas_revenue': TV.geste(lecon.roles),
                                 'depassee': 'Trop loin, reviens un peu', 'hors_axe': 'Hors axe, ne tourne rien et vérifie le montage'}[etat]
                    else:
                        bouge = np.hypot(*(ici - lecon.avant))
                        texte = ('%s  ·  %.0f / %d px' % (TV.geste(lecon.roles), bouge, round(vise)) if bouge < vise else
                                 '%.0f px, c’est assez : lâche, puis clique' % bouge)
                elif actif and lecon.revenir:
                    # le geste suit l'image en direct : encore, stop, ou trop loin
                    etat = lecon.etat_retour((tache[0]-centre[0], centre[1]-tache[1]))
                    texte = 'Vis %s  ·  %s' % (actif, {
                        'proche': 'Retour suffisant, lâche puis Mesurer',
                        'pas_revenue': 'Reviens vers le départ, sens antihoraire' if lecon.signe > 0 else 'Reviens vers le départ, sens horaire',
                        'depassee': 'Trop loin, reviens un peu, sens horaire' if lecon.signe > 0 else 'Trop loin, reviens un peu, sens antihoraire',
                        'hors_axe': 'Hors axe, ne tourne rien et vérifie le montage',
                    }[etat])
                elif actif:
                    bouge = np.hypot(*(np.array((tache[0]-centre[0], centre[1]-tache[1])) - lecon.avant))
                    texte = ('Vis %s  ·  serre ou desserre, jusqu’à %d px  ·  %.0f px' % (actif, round(vise), bouge)
                             if bouge < vise else 'Vis %s  ·  %.0f px, c’est assez : lâche, puis clique' % (actif, bouge))
                else:
                    texte = 'Clique sur Mesurer sans toucher aux vis'
                nommes = lambda x: {vis.nom(n): v for n, v in x.items()}
                vue = VV.dessiner(im, centre, miroir, [vis.nom(n) for n in vis.noms], nommes(vis.axes if fini else lecon.axes),
                                  actif and vis.nom(actif), None if fini else lecon.avant, tache, d,
                                  nommes(vis.pas if fini else {n: np.hypot(*a) for n, a in lecon.axes.items()}),
                                  TV.nommer(texte) if lecon.paires else texte,
                                  roles=nommes(lecon.roles) if lecon.paires and actif else None)
                SCENE.montrer_etape(None if fini or vis.echange else
                                    {'C': 'abc1', 'A': 'abc2'}.get(actif, 'noms') if lecon.paires else actif or '123')
                if cote != VV.TAILLE:
                    vue = cv2.resize(vue, (cote, cote), interpolation=cv2.INTER_AREA)
                cv2.imshow(nom, vue)
                if not placee:
                    cv2.moveWindow(nom, vx, vy)
                    devant(nom)
                    self.ui.placer(*bureau().droite)
                    placee = True
                cv2.waitKey(1)
        finally:
            SCENE.montrer_etape(None)
            self.actions()              # « Terminer » et les cartes restaient pendant la recherche qui suit (29/12)
            self.montrer_vis([])
            try:
                cv2.destroyWindow(nom)
                cv2.waitKey(1)
            except cv2.error:
                pass

    def controle_final(self):
        self.actions()
        self.montrer_vis([])
        mesures = {}
        for cible in ('primaire', 'secondaire'):
            if not self.preparer(cible, phrase='controle_' + cible):
                return None
            mesures[cible] = self.etapes_stable()[cible]
        d, b = mesures['primaire'], mesures['secondaire']
        bruit = EO.TOL_CONTROLE - EO.MARGE
        laisses = getattr(self, 'laisses', ())
        ok = PO.bords_ok(*PO.sans(d, b, laisses), telescope.marges(), bruit) and abs(b[1]-self.hauteur) <= TOL_HAUTEUR
        if laisses:                             # un ecart laisse ne doit pas avoir bouge pendant le reglage du primaire
            ok = bool(ok and np.max(np.abs(np.subtract([*d[:2], b[0]], [*self.disque[:2], self.bord[0]]))) <= TOL_HAUTEUR)
            if ok:
                self.disque, self.bord = d, b
        reflet = getattr(self, 'reflet_valide', None)
        ok = bool(ok and reflet is not None and np.hypot(*reflet) <= telescope.marges()['primaire'] + bruit)
        self.tableau(d, b, reflet if ok else None, ok)
        log('Controle final des bords', d, b, ok)
        if ok:
            self.garder_bords({'primaire': d, 'secondaire': b})
        return ok

    def references(self):
        if self.__dict__.pop('montrer_bords', False) and isinstance(self.flux, FX.Flux):       # nouvel essai apres un bord mal lu
            self.a_montrer = ['secondaire', 'primaire']
        self.recherche_courte = True            # d'abord 40 s au plus, puis toute la plage apres le coup d'oeil
        anciennes, relues = tailles.lire(), False
        if isinstance(self.flux, FX.Flux) and not getattr(self.flux, 'bords_connus', None):
            self.flux.bords_connus = tailles.lire_bords(self.flux.centre)
            log('Bords du dernier lancement, à remesurer', self.flux.bords_connus)
        while True:
            try:
                if not self.montrer_a_la_main('secondaire') or not self.preparer('secondaire'):
                    return False
                self.pose_oeil = self.get(F), self.get(E), self.get(GAIN), self.get(LUM)
                if not self.montrer_a_la_main('primaire') or not self.preparer('primaire'):
                    return False
                rep = self.verifier_distincts()
                if rep == 'stop':
                    return False
                if rep == 'remontrer':
                    continue
                self.garder_bords()
                return True
            except (FX.ContourIllisible, FX.BordAbsent) as exc:       # tube remonte : bords trop loin pour etre mesures
                try:                            # ou porte-oculaire deplace : les tailles gardees ne valent plus rien
                    if not getattr(self.flux, 'po_pointe', False) and self.apprendre_tailles(refaire=True):
                        relues = True
                        continue
                except ValueError as autre:
                    log('Tailles non relues', autre)
                if relues and anciennes:        # la relecture n'a rien arrange : on rend ce qui marchait
                    log('Anciennes tailles remises', anciennes)
                    tailles.ecrire(anciennes)
                    self.flux.regler_tailles()
                    relues = False
                log('Reference impossible, degrossir a l\'oeil :', exc)
                self.recherche_courte = False
                pointage = self.pointage_miroir()
                if pointage == 'stop':
                    return False
                if pointage:
                    continue
                if self.regler_a_l_oeil('oeil_loin') == 'stop':
                    return False

    def verifier_distincts(self):
        """Secondaire et primaire lus a la meme place et a la meme taille (F800 du 30/12) : dit avant tout reglage, sans consigne
        de vis. Deux bords vraiment superposes existent (manuel p. 7-8) : l'utilisateur peut valider."""
        if not isinstance(self.flux, FX.Flux):
            return 'ok'
        cles, v = {'secondaire': 'secondaire_tissu', 'primaire': 'primaire'}, []
        for cible, cle in cles.items():
            ctx = getattr(self, '_contextes_ocal', {}).get(cle)
            m = (*ctx.pointe[:2], ctx.rayon_montre) if getattr(ctx, 'montre', False) is True else getattr(self, '_bords_mesures', {}).get(cible)
            if not m or len(m) < 3:
                return 'ok'
            v.append(m)
        self.bords_superposes = False
        if not ECH.meme_bord(*v):
            return 'ok'
        log('Meme bord lu deux fois', *[np.round(m[:3], 1).tolist() for m in v])
        texte = ('Le secondaire et le primaire sont lus à la même place et à la même taille : c’est sans doute un seul bord, lu deux fois. '
                 'Ne tourne aucune vis et montre les deux bords. Valide seulement si tu vois bien deux cercles superposés.')
        self.ui.msg(texte)
        if not self.montrer_deux_bords(v):
            self.ui.msg(texte + ' Les images des deux bords n’ont pas pu être prises : dans le doute, montre-les.')
        while True:
            self.actions(ok='Montrer les bords', non='Valider quand même', mesure='Signaler')
            rep = self.attendre(('ok', 'non', 'mesure', 'stop'), rappel=float('inf'))
            log('Meme bord', {'ok': 'remontre', 'non': 'valide'}.get(rep, rep))
            if rep != 'mesure':
                break
            self.demander_rapport()
        SCENE.fermer(tr('Les deux bords'))
        if rep == 'stop':
            return 'stop'
        tailles.douter()                        # valide ou non : tailles relues au prochain lancement
        if rep != 'ok':
            self.bords_superposes = True        # aucun repere durable pris sur cette paire
            return 'ok'
        for nom in ('_contextes_ocal', '_pics_ocal', '_bases_ocal', '_bords_mesures', '_rayons_pointes', '_amorces_points'):
            garde = getattr(self, nom, {})
            setattr(self, nom, {k: x for k, x in garde.items() if k not in ('secondaire', 'secondaire_tissu', 'primaire')})
        self.focus_fait -= {'secondaire', 'primaire'}
        self.a_montrer = ['secondaire', 'primaire']
        return 'remontrer'

    def montrer_deux_bords(self, mesures):
        """Une image par bord, chacune a sa mise au point, avec le cercle lu : l'utilisateur voit s'il y a un bord ou deux (31/12).
        Affichage seul ; sans image, la question reste posee. True si la vue est a l'ecran."""
        if not SCENE.active:
            return False
        reglages = F, E, GAIN, LUM
        avant = [self.get(k) for k in reglages]
        images = []
        try:
            for cle in ('secondaire_tissu', 'primaire'):
                ctx = self._contextes_ocal[cle]
                for k, x in zip(reglages, (ctx.focus, ctx.exposition, ctx.gain, ctx.luminosite)):
                    if x is not None:
                        self.put(k, x)
                images.append(self.flux.image())
        except (AttributeError, KeyError, RuntimeError, ValueError) as exc:
            log('Deux bords non montres', exc)
            return False
        finally:                                # chaque curseur revient, meme si une image ou un autre curseur a manque (Codex, 31/12)
            for k, x in zip(reglages, avant):
                try:
                    self.put(k, x)
                except (RuntimeError, ValueError) as exc:
                    log('Curseur non remis', k, x, exc)
        try:
            nom = tr('Les deux bords')
            SCENE.legender(nom, 'Secondaire, cercle vert', 'Primaire, cercle rouge')
            SCENE.imshow(nom, deux_bords(images, self.flux.centre_image(), mesures, bureau().vue(2)[2]))
            return True
        except (AttributeError, KeyError, RuntimeError, ValueError) as exc:
            log('Deux bords non montres', exc)
            return False

    def garder_bords(self, mesures=None):
        """Place des deux miroirs, pour commencer au bon endroit au prochain lancement. Un cercle montre n'est pas une mesure."""
        if not isinstance(self.flux, FX.Flux) or getattr(self, '_rayons_pointes', None):
            return
        if getattr(self, 'bords_superposes', False):    # paire douteuse, validee quand meme : jamais gardee, quel que soit l'appel (31/12)
            return
        try:
            m = mesures or self._bords_mesures
            (x, y, r), (xs, ys, rs) = m['primaire'][:3], m['secondaire'][:3]
            if np.hypot(x - xs, y - ys) + r > rs - 4:         # reflet coupe par le bord du secondaire : les deux sont mal lus
                return
            focus = {'secondaire': self._pics_ocal['secondaire_tissu'][1], 'primaire': self._pics_ocal['primaire'][1]}
            tailles.ecrire_bords({c: [*m[c][:3], focus[c]] for c in focus}, (0., 0.))
        except (AttributeError, KeyError, TypeError, ValueError, IndexError, OSError) as exc:
            log('Bords non gardes', exc)

    def montrer_a_la_main(self, cible):
        """Bord que les trois methodes n'ont pas confirme : on le demande tout de suite. False si on arrete."""
        if cible not in getattr(self, 'a_montrer', ()):
            return True
        self.a_montrer.remove(cible)
        self.cible = cible
        return self.pointage_miroir() != 'stop'

    def pointage_miroir(self):
        """Amorce du détecteur uniquement. La mesure indépendante reste obligatoire."""
        import pointage
        cible = getattr(self, 'cible', None)
        if cible not in ('primaire', 'secondaire') or not isinstance(self.flux, FX.Flux):
            return False
        cle = 'secondaire_tissu' if cible == 'secondaire' else cible
        if cle in getattr(self, '_contextes_ocal', {}):
            return False
        po = self._centre_po[2]
        rayons = getattr(self, '_rayons_pointes', {})
        r = pointage.choisir(self, sys.modules[__name__], cible, po,
                             rayons.get(cible, tailles.REFERENCE[cible] * tailles.facteur(cible)))
        if r is None:
            return 'stop'
        if r:
            rayons[cible] = r
        else:
            rayons.pop(cible, None)
        self._rayons_pointes = rayons
        self.focus_fait.discard(cible)
        log('Pointage du rayon', cible, r, 'centre PO inchangé', self.flux.centre)
        return True

    def etapes_1_a_3(self, strat):
        phrase, passer = 'oeil', False
        self.reflet_valide = None
        self.tableau()
        while True:
            m = {}
            # Un bord illisible n'efface plus la bonne mesure de l'autre (rapport du 29/12, 254/1200).
            for cible in ('primaire', 'secondaire'):
                try:
                    if not self.preparer(cible):
                        return False
                    m[cible] = self.etapes_stable()[cible]
                except FX.ContourIllisible as exc:
                    if getattr(getattr(self, 'ctx_ocal', None), 'montre', False) is True:
                        log('Pointage en attente', cible)
                    else:
                        log('Bord illisible', exc)
            self.non_lus = tuple(c for c in ('primaire', 'secondaire') if c not in m)
            d, b = m.get('primaire'), m.get('secondaire')
            self.bord_capteur = None if b is None else tuple(b[:2])
            self.disque_capteur = None if d is None else tuple(d[:2])
            # Rien n'a bougé depuis le contrôle d'avant : l'écran ne relance plus le capteur sans vrai geste (28/12 : la fenêtre
            # passait sans fin d'une vue à l'autre).
            avant = getattr(self, '_controle_avant', None)
            lu = {c: tuple(v[:2]) for c, v in m.items()}
            self.sans_geste = avant is not None and avant.keys() == lu.keys() and all(
                np.max(np.abs(np.subtract(lu[c], avant[c]))) <= IMMOBILE for c in lu)
            self._controle_avant = lu
            self.tableau(d, b)
            self.finition = False
            self.passable = len(m) == 2                          # sans mesure des deux bords, rien a laisser
            if passer and len(m) == 2:
                self.laisser(d, b)
            ok = PO.bords_ok(*PO.sans(d, b, getattr(self, 'laisses', ())), telescope.marges())
            if ok and self.corriger_hauteur(d, b):
                phrase = 'oeil_encore'
            elif ok and self.affiner(d, b):
                phrase = 'oeil_encore'
            elif ok:
                self.disque, self.bord, self.hauteur = d, b, b[1]
                log('Etapes 1-3 sur capteur', d, b)
                return True
            rep = self.regler_a_l_oeil(phrase if len(m) == 2 else 'oeil_loin')
            if rep == 'stop':
                return False
            phrase, passer = 'oeil_encore', rep == 'passer'

    def laisser(self, d, b):
        """« Passer ce reglage » (29/12, hors manuel) : le reglage en cours reste comme il est, on enchaine sur le suivant."""
        if getattr(self, 'hauteur_en_cours', False):
            self.hauteur_en_cours, self.hauteur_laissee = False, True
            log('Hauteur laissee', round(float(b[1]), 1))
            return
        laisses = set(getattr(self, 'laisses', ()))
        geste = getattr(self, 'geste_passe', ()) or tuple(PO.gestes(*PO.sans(d, b, laisses), telescope.marges()))
        self.laisses = laisses | {'BC' if n in ('B', 'C') else n for n in geste}
        log('Reglage laisse', geste, 'disque', np.round(d[:2], 1), 'bord', np.round(b[:2], 1))

    def corriger_hauteur(self, d, b):
        """Manuel p. 20 : une fois B, C, la rotation et A bons, la hauteur, puis on recommence. Au choix (29/12)."""
        limite = telescope.marges()['position']
        conseil = PO.conseil_hauteur(b, limite)
        self.hauteur_en_cours = False
        if conseil is None or getattr(self, 'hauteur_laissee', False):
            return False
        self.montrer_vis(TV.lignes_abc(TV.TroisVis('secondaire'), {}, True, PO.par_vis(d, b), telescope.marges(), b[1]))
        self.ui.msg('Reste la hauteur. %s' % conseil)
        self.actions(ok='Corriger', non='Continuer')
        rep = self.attendre(('ok', 'non', 'stop'), rappel=float('inf'))
        self.montrer_vis([])
        if rep == 'stop':
            raise Arret()
        log('Hauteur a corriger', round(float(b[1]), 1), rep)
        self.hauteur_en_cours, self.hauteur_laissee = rep == 'ok', rep == 'non'
        return self.hauteur_en_cours

    def affiner(self, d, b):
        """Dans la tolerance mais perfectible : le sens reste affiche et utilisateur choisit (19/12). True s'il affine."""
        vis = TV.TroisVis('secondaire')
        sens = TV.sens_abc(vis) if vis.appris else dict.fromkeys('ABC', 0)
        ds, bs = PO.sans(d, b, getattr(self, 'laisses', ()))
        fines = PO.marges_fines(ds, bs, telescope.FIN)
        conseil = PO.conseil(ds, bs, fines, sens)
        if not conseil or 'incertain' in conseil:
            return False
        self.montrer_vis(TV.lignes_abc(vis, PO.gestes(ds, bs, fines, sens), True, PO.par_vis(d, b), telescope.marges(), b[1]))
        self.ui.msg('C’est bon. Pour affiner : %s' % conseil)
        self.actions(ok='Affiner', non='Continuer')
        rep = self.attendre(('ok', 'non', 'stop'), rappel=float('inf'))
        self.montrer_vis([])
        if rep == 'stop':
            raise Arret()
        log('Affiner', conseil, rep == 'ok', {n: round(float(v), 1) for n, v in PO.par_vis(d, b).items()})
        self.finition = rep == 'ok'
        return self.finition

    def montrer_ocalqt(self):
        """Rend la camera a OcalQt et y pose le centre valide, les cercles et la mise au point de la seance."""
        x, y = getattr(self, "_xy_seance", None) or self.centre_valide()
        virtuel = self.virtuel
        q = tailles.facteur_seance(self, 'secondaire')
        attendu = tailles.REFERENCE['secondaire'] * q
        vert = virtuel[R] if virtuel[R] != EO_PO and abs(virtuel[R] / attendu - 1) < .1 else round(attendu)     # avant la 1re mesure
        f, e, gain, lum = getattr(self, 'pose_oeil', None) or (self.mo.amorce_journal(sys.modules[__name__], 'secondaire', 364)[0], -2, 0, 32)
        self.rendre_flux()
        if isinstance(getattr(self, 'w', None), o.Fenetre):
            self.w.afficher_abc = True
        self.afficher_reperes()
        for k, v in [(AF, False), (AE, False), (OFF, True), (X, x), (Y, y), (R, vert), (R2, virtuel[R2]), (F, f), (E, e),
                     (GAIN, gain), (LUM, lum), (Z, zoom_oeil(vert)), (OVER[0], True), (OVER[1], True), (OVER[2], False), (OVER[3], True)]:
            self.put(k, v)
        return vert, e

    def lire_affichage(self, vert):
        import affichage_ocal
        if ARRET.is_set():
            raise Arret()
        try:
            if not SY.AUTONOME:
                import win32gui
            if not SY.AUTONOME and win32gui.IsIconic(self.w.NativeWindowHandle):
                self.ranger_ocalqt(False)
                return {}
            if SY.AUTONOME:                # image sans cercles, centre et echelle connus
                im, repere = o.image_nue(self.w)
                return affichage_ocal.mesure(im, vert, repere, guide=self)
            return affichage_ocal.mesure(o.image(self.w, plein_ecran=False), vert, guide=self)
        except (ValueError, np.linalg.LinAlgError) as exc:
            log('Affichage illisible', exc)
            return {}

    def exposer_affichage(self, vert, e):
        """Exposition ou les deux bords se lisent le mieux dans OcalQt, cherchee a chaque fois (exigence 1)."""
        notes = {}
        for v in (e, e - 1, e - 2, e + 1, e - 3, e + 2):
            if not -13 <= v <= -1:
                continue
            if ARRET.is_set():
                raise Arret()
            self.put(E, v)
            if ARRET.wait(1.2):
                raise Arret()
            m = self.lire_affichage(vert)
            notes[v] = sum(m[c][3] for c in m)
            if notes[v] > 1.6:
                break
        v = max(notes, key=notes.get)
        log('Affichage OcalQt : exposition', v, {k: round(float(n), 2) for k, n in notes.items()})
        self.put(E, v)

    def montres(self):
        """Bords de miroir montres a la main et utilises en ce moment. Jamais le porte-oculaire : son centre est verrouille."""
        ctx = getattr(self, '_contextes_ocal', {})
        return [c for c, cle in (('secondaire', 'secondaire_tissu'), ('primaire', 'primaire'))
                if c in getattr(self, '_amorces_points', {}) and cle in ctx]

    def boutons_reglage(self):
        """« Remontrer » seulement si un bord a ete montre a la main (utilisateur, 27/12)."""
        m = self.montres()
        self.actions(ok='Contrôler', **({'non': 'Remontrer un bord' if len(m) == 2 else 'Remontrer le ' + m[0]} if m else {}),
                     **({'passer': 'Passer ce réglage'} if getattr(self, 'passable', False) else {}),
                     mesure='Test vis')

    def remontrer(self):
        """Refaire un bord montre a la main. Le nouveau cercle n'est qu'un depart : le capteur le confirme comme la premiere fois.
        Rend True s'il a change, False si l'ancien est garde, 'stop'."""
        from dataclasses import replace
        import pointage
        m = self.montres()
        if not m:
            return False
        cible = m[0]
        if len(m) == 2:
            self.ui.msg('Quel bord veux-tu remontrer ?')
            self.actions(ok='Le secondaire', mesure='Le primaire', non='Annuler')
            rep = self.attendre(('ok', 'mesure', 'non', 'stop'), rappel=float('inf'))
            if rep in ('non', 'stop'):
                return 'stop' if rep == 'stop' else False
            cible = 'secondaire' if rep == 'ok' else 'primaire'
        cle = 'secondaire_tissu' if cible == 'secondaire' else cible
        noms = '_contextes_ocal', '_pics_ocal', '_bases_ocal', '_rayons_pointes', '_amorces_points'
        avant = {n: dict(getattr(self, n, {})) for n in noms}
        ancien = avant['_contextes_ocal'][cle]
        divers = {n: getattr(self, n) for n in ('ctx_ocal', 'ctx', 'cible', 'niveau_primaire', 'pose_primaire', 'zoom_ctx') if hasattr(self, n)}
        curseurs = {k: self.get(k) for k in (R, R2, F, E, GAIN, LUM)}
        faits = set(self.focus_fait)

        def remettre(illisible=True):
            for n, v in {**avant, **divers}.items():
                setattr(self, n, v)
            for k, v in curseurs.items():
                if v is not None:
                    self.put(k, v)
            self.focus_fait, self.derniere_image = faits, None
            log('Ancien cercle garde', cible)
            if illisible:
                self.ui.msg('Nouveau cercle illisible : l’ancien est gardé.')
                self.actions(ok='Retour')
                if self.attendre(('ok', 'stop'), rappel=float('inf')) == 'stop':
                    return 'stop'
            return False

        r = pointage.choisir(self, sys.modules[__name__], cible, self._centre_po[2], avant['_amorces_points'][cible][1][2],
                             ancien=avant['_amorces_points'][cible][1])
        if not r:
            return remettre(False)
        log('Bord remontre', cible, r, 'centre PO inchangé', self.flux.centre)
        for n in noms[:3]:
            setattr(self, n, {k: v for k, v in avant[n].items() if k != cle})
        self._rayons_pointes = {**avant['_rayons_pointes'], cible: r}
        self.focus_fait.discard(cible)
        try:
            if not self.preparer(cible):
                return remettre()
        except (FX.ContourIllisible, FX.BordAbsent) as exc:
            log('Bord remontre illisible', exc)
            return remettre()
        # Non lu, preparer_etapes garde le dessin tel quel : un cercle deja lu par le capteur ne se perd pas pour autant (relecture de Codex).
        # Si l'ancien n'avait jamais ete lu non plus, le dernier cercle montre fait foi, comme au depart (26/12).
        if self._contextes_ocal[cle].montre and not ancien.montre:
            return remettre()
        primaire = self._contextes_ocal.get('primaire')
        if cible == 'secondaire' and primaire is not None:      # son controle suit le rayon du vert
            v = self.get(R)
            self._contextes_ocal['primaire'] = replace(primaire, vert_reference=v, plafond=v + .5)
        return True

    def pointage_en_attente(self):
        return any(getattr(ctx, 'montre', False) is True
                   for ctx in getattr(self, '_contextes_ocal', {}).values())

    def regler_a_l_oeil(self, phrase, test=False):
        """Image d'OcalQt pour utilisateur, petite fenetre a jour a chaque image. Rend 'ok' ou 'stop'.
        test : seulement le test des vis A, B et C ; rend 'appris' ou 'annule'."""
        vert, e = self.montrer_ocalqt()
        self.exposer_affichage(vert, e)
        vis, lecon, releve, lus = TV.TroisVis('secondaire'), None, False, []
        xy = bord = None
        while not self.events.empty():
            log('Evenement ancien ignore', self.events.get_nowait())
        self.boutons_reglage()
        serie = PO.Stabilite(6, 3.)                 # images de suite avant de passer au contrôle
        position = PO.Stabilite(3, .5)
        centrage = PO.Stabilite(3, .5)
        attente = PO.Stabilite(4, 3.)               # vis lâchées : le capteur relit le bord perdu
        connu, repere_xy, bouge = getattr(self, 'bord_capteur', None), None, 0
        # Après un désaccord écran/capteur, éviter une boucle automatique sans geste.
        # Bord montré, pas encore confirmé : les flèches viennent de l'image du moment, le capteur validera ; il ne repart
        # pas seul tant que rien n'a bougé.
        sans_geste = getattr(self, 'sans_geste', False)
        auto = phrase != 'oeil_encore' and not sans_geste and not self.pointage_en_attente()
        origine, geste, loin = None, (), 0          # geste : vis demandees a l'image precedente ; loin : images de suite ailleurs
        vu, bons, bascules = None, False, []        # vu : derniere image ou les deux bords sont lus ; bascules : bon <-> pas bon
        self.dire(PHRASES[phrase])
        if test or (not vis.appris and phrase == 'oeil' and not isinstance(getattr(self, 'source', None), FX.Flux)):         # une seule fois par telescope
            lecon = TV.lecon(vis)
            self.dire(PHRASES['lecon'])
        reponse = None
        while reponse is None:
            if ARRET.is_set():
                reponse = 'stop'
                break
            try:
                ev = self.events.get(timeout=.1)
                log('Evenement', ev)
                if ev == 'repete':
                    self.dire(*self.derniere)
                elif ev == 'mesure' and 'primaire' in getattr(self, '_pics_ocal', {}) and hasattr(self, 'pose_primaire') \
                        and isinstance(getattr(self, 'source', None), FX.Flux):
                    self.prendre_flux()
                    if self.tester_vis('secondaire') == 'stop':
                        reponse = 'stop'
                        break
                    vert, e = self.montrer_ocalqt()
                    self.exposer_affichage(vert, e)
                    vis = TV.TroisVis('secondaire')
                    self.boutons_reglage()
                    self.dire(PHRASES['oeil'])
                elif ev == 'mesure':                    # reapprendre A, B et C
                    lecon, releve = TV.lecon(vis), False
                    self.dire(PHRASES['lecon'])
                elif ev == 'non' and lecon:
                    lecon, releve = None, False
                    if test:
                        reponse = 'annule'
                        break
                    self.boutons_reglage()
                    self.dire(PHRASES['oeil'])
                elif ev == 'ok' and lecon:
                    releve, lus = True, []
                elif ev == 'non' and self.montres():
                    reponse = 'remontrer'
                    break
                elif ev == 'passer' and not lecon and not test:
                    self.geste_passe = tuple(geste)
                    reponse = ev
                    break
                elif ev in ('ok', 'stop'):
                    reponse = ev
                    break
            except queue.Empty:
                pass
            m = self.lire_affichage(vert)
            if vis.scope != telescope.cle():
                vis = TV.TroisVis('secondaire')
                lecon, releve, lus = TV.lecon(vis) if test else None, False, []
                if test:
                    self.dire(PHRASES['lecon'])
                else:
                    self.boutons_reglage()
                serie.ajouter(horloge(), None)
            xy = m['disque'][:2] if 'disque' in m else None
            bord = m['noir'][:2] if 'noir' in m else None
            # Bord noir illisible a l'ecran (19/12) : le dernier controle du capteur fait foi, sinon aucune vis n'est
            # conseillee et « Controler » tourne en rond. Le passage a l'etape 4 reste decide par le capteur.
            # Il ne vaut que tant que rien n'a bougé : ensuite B et C restaient sur l'ancien écart (testeur, 27/12).
            if bord is not None and xy is not None:
                connu, repere_xy, bouge = bord, xy, 0
            fige = bord is None and xy is not None and not lecon and connu is not None
            if fige:
                bord = connu
                repere_xy = xy if repere_xy is None else repere_xy
                if bouge < SUITE:                   # plusieurs images de suite, pas un sursaut de lecture
                    # Le capteur vient de relire ce bord : sans vrai geste, on ne lui redemande pas (28/12 : sans fin).
                    seuil = GESTE if sans_geste else 2. if phrase == 'oeil_encore' else 1.
                    bouge = bouge + 1 if np.max(np.abs(np.subtract(xy, repere_xy))) > seuil else 0
            if lecon:
                serie.ajouter(horloge(), None)
                position.ajouter(horloge(), None)
                centrage.ajouter(horloge(), None)
                if releve:
                    lus = (lus + [xy])[-3:] if xy is not None else []
                    if len(lus) == 3 and np.ptp(lus, axis=0).max() <= 1:
                        releve = False
                        lecon = self.suite_lecon(lecon, np.median(lus, axis=0), 'oeil')
                        if test and not lecon:
                            reponse = 'appris'
                            break
                        if not lecon:
                            self.boutons_reglage()
                self.montrer_vis(TV.lignes_lecon(lecon) if lecon else [])
                self.tableau()
                continue
            instant = horloge()
            if 'disque' in m and 'noir' in m:
                vu = instant
            elif vu is not None and instant - vu < TENUE:       # un bord manque un instant : l'affichage ne saute pas
                continue
            marges = telescope.marges()
            laisses = getattr(self, 'laisses', ())
            reste_d, reste_b = PO.sans(xy, bord, laisses)       # sans les reglages passes
            dedans = xy is not None and bord is not None and PO.bords_ok(reste_d, reste_b, marges)       # vert : dans la tolerance
            fines = PO.marges_fines(reste_d, reste_b, telescope.FIN)
            # On vise plus fin que la tolerance ; « Controler » reste possible avant.
            marges = {**marges, 'disque': telescope.AFFINER * marges['disque'],
                      **(telescope.FIN if getattr(self, 'finition', False) else {})}
            if bons:                                # deja bon : il faut en sortir nettement pour rebasculer
                marges = {k: max(v, min(1.5 * v, telescope.marges()[k])) for k, v in marges.items()}
            perime = fige and bouge >= SUITE
            if perime and 'BC' not in laisses and abs(connu[0]) > marges['position']:
                self.tableau(xy, None)
                self.montrer_vis([])
                self.ui.msg('Bord du secondaire illisible à l’écran. Lâche les vis et attends : je mesure tout seul.')
                serie.ajouter(instant, None)
                if attente.ajouter(instant, xy) and attente.immobile():
                    log('Bord du secondaire perdu, vis lachees : relu sur capteur')
                    reponse = 'ok'
                continue
            attente.ajouter(0., None)
            if perime:                              # B et C étaient bons : supposés bons, le capteur tranchera
                bord = (0., 0.)
                reste_d, reste_b = PO.sans(xy, bord, laisses)
                dedans = PO.bords_ok(reste_d, reste_b, telescope.marges())
                fines = PO.marges_fines(reste_d, reste_b, telescope.FIN)
            if not auto and xy is not None and bord is not None:
                courant = np.array([*xy, *bord])
                if origine is None:
                    origine = courant
                loin = loin + 1 if np.max(np.abs(courant-origine)) > (GESTE if sans_geste else IMMOBILE) else 0
                auto = loin >= SUITE
            avant, bons = bons, bool(PO.bords_ok(reste_d, reste_b, marges))      # numpy.bool ne se multiplie pas (29/12)
            bascules = [t for t in bascules + [instant] * (avant != bons) if instant - t < 10]
            stable = serie.ajouter(instant, (*xy, *bord) if bons else None)
            # Indications provisoires sur l'écran, contrôle sur capteur avant l'étape 4.
            s1 = position.ajouter(instant, bord[:1] if bord is not None else None)
            s2 = centrage.ajouter(instant, xy)
            self.tableau(xy, None if perime else bord, stable=(s1, s2, stable))
            # Après annulation ne pas substituer les anciens axes à une mesure.
            sens = TV.sens_abc(vis) if vis.appris else dict.fromkeys('ABC', 0)
            if xy is None or bord is None:
                self.montrer_vis([])
            else:
                g = (not dedans and PO.gestes(reste_d, reste_b, marges, sens, geste)) or PO.gestes(reste_d, reste_b, fines, sens)
                cartes = TV.lignes_abc(vis, g, dedans, PO.par_vis(xy, bord), telescope.marges(), bord[1],
                                       PO.sens_tous(xy, bord, sens))
                self.montrer_vis(cartes[2:4] if perime else cartes)     # seuls la rotation et A sont encore lus
            conseil = PO.conseil(reste_d, reste_b, marges, sens, geste)
            if xy is not None and bord is not None:
                geste = tuple(PO.gestes(reste_d, reste_b, marges, sens, geste))
            fin = PO.conseil(reste_d, reste_b, fines, sens) if dedans else None
            if fin and 'incertain' not in fin and (conseil or not auto):
                conseil = 'C’est bon. Pour affiner : %s' % fin
            if bons and not auto:                   # l'écran et le capteur ne sont pas d'accord : dire quoi faire
                d, b = getattr(self, 'disque_capteur', None), getattr(self, 'bord_capteur', None)
                reste = PO.conseil(*PO.sans(d, b, laisses), marges, sens) if d is not None and b is not None else None
                if reste and 'incertain' not in reste:
                    conseil = 'À l’écran c’est bon, mais le contrôle trouve encore un écart. %s Puis clique sur Contrôler.' % reste
                elif sans_geste and getattr(self, 'non_lus', ()):
                    conseil = NON_LUS[self.non_lus]
            elif auto and len(bascules) >= 4:       # à la limite : la mesure hésite
                conseil = 'La mesure hésite. Lâche les vis, ne touche plus au tube, ou clique sur Contrôler.'
            conseil = conseil or ('Garde le tube immobile.' if auto else 'Clique sur Contrôler après correction.')
            if fige and not auto and not PO.bords_ok(reste_d, reste_b, marges):
                conseil += ' Puis clique sur Contrôler.'
            if getattr(self, 'hauteur_en_cours', False) and not perime and bord is not None:
                haut = PO.conseil_hauteur(bord, telescope.marges()['position'])
                self.hauteur_en_cours = haut is not None        # dans la tolerance : B, C, rotation et A reprennent
                conseil = haut or conseil
            self.ui.msg(conseil)
            if stable and auto:
                log("Bords stables à l'écran, vérification sur capteur")
                reponse = 'ok'
        self.actions()
        if reponse == 'ok':
            log('Reglage a l\'oeil fini', None if xy is None else np.round(xy, 1), 'bord', None if bord is None else np.round(bord, 1))
        self.montrer_vis([])
        if reponse != 'stop':
            self.prendre_flux()
        if reponse == 'remontrer':
            change = self.remontrer()
            return change if change == 'stop' else 'ok' if change else self.regler_a_l_oeil(phrase, test)
        return reponse


def fermer_ocalqt(g):
    """Ferme OcalQt comme avec sa croix. Jamais de fermeture forcee, rien n'est enregistre."""
    if SY.AUTONOME:
        o.fermer()
        return
    try:
        import win32gui
        # La poignee Windows, pas une nouvelle recherche : elle echouait en silence et OcalQt restait ouvert (17/12).
        h = getattr(g, 'poignee', None) or (g.w.NativeWindowHandle if getattr(g, 'w', None) else None)
        if not h or not win32gui.IsWindow(h):
            return
        win32gui.PostMessage(h, 16, 0, 0)       # WM_CLOSE, comme la croix
        for _ in range(60):
            if not win32gui.IsWindow(h):
                log('OcalQt ferme avec Stop')
                return
            time.sleep(.1)
        log('OcalQt est reste ouvert')
    except Exception as exc:
        log('Fermeture OcalQt', exc)


def noter_materiel():
    """Pour le diagnostic : quel OCAL, quel telescope, quel ecran. Refait quand le telescope est saisi (20/12)."""
    try:
        t, e, cameras = telescope.lire(), bureau(), list(MO.cameras())
        log(diagnostic.materiel(maj.VERSION, MO.choix(), MO.reconnaitre(cameras)[0] and MO.reconnaitre(cameras)[1],
                                t['focale'], t['diametre'], (e.largeur, e.hauteur), cameras))
        if MO.reconnaitre(cameras)[0] is None:
            log('OCAL absent', MO.absence())        # pour le bilan, sans nom de camera (02/01)
    except Exception as exc:
        log('Materiel illisible', type(exc).__name__)


def main():
    if '--voix' in sys.argv:     # enregistre toutes les phrases (a faire avec Internet, une fois)
        manquent = Voix().preparer(vocabulaire())
        print('%d phrases, %d manquantes' % (len(vocabulaire()), len(manquent)), *manquent, sep='\n')
        return
    lock = SY.verrou()
    if lock is None:
        sys.exit(2)
    repris = reprise.reprendre()                # avant toute lecture : nouvelle version dans un nouveau dossier
    bilan.ouvrir()
    log('=' * 20, time.strftime('%Y-%m-%d'))
    if repris:
        log('Reglages repris de la version', repris)
    log('Systeme', SY.version())
    noter_materiel()
    events = queue.Queue()
    ui = Panneau(events)
    if not SY.MAC:
        ui.start()
        seance(events, ui, ui.is_alive)
        return
    # Mac : la fenetre appartient au fil principal, la seance passe dans l'autre
    fenetre = threading.Event()
    fil = threading.Thread(target=seance, args=(events, ui, lambda: not fenetre.is_set()), daemon=True)
    fil.start()
    try:
        ui.run()
    finally:
        fenetre.set()
        fil.join(20.)


def seance(events, ui, vivante):
    for _ in range(300):                # un PC lent peut mettre plus de cinq secondes a ouvrir la fenetre
        if ui.pret.wait(.1) or not vivante():
            break
    if not ui.pret.is_set():            # sans fenetre ni bouton Stop, on n'ouvre pas la camera (Codex, 22/12)
        log('Fenetre non ouverte, arret avant la camera')
        sys.exit(3)
    g = None
    try:
        g = (GuideRotation if '--pas-a-pas' in sys.argv else GuideOeil)(events, ui)     # ancien guidage vis par vis
        g.deroule()
    except Exception as exc:
        log(traceback.format_exc())
        ui.msg(ECH.message(exc, relance=False))
        try:
            if g is not None and not g.par_vis:
                g.voix.jouer(tr(PHRASES['probleme']))
        except Exception:
            pass
        if g and g.par_vis:
            ui.actions(ok='Fermer')
            while not ARRET.is_set():
                try:
                    if events.get(timeout=.25) in ('ok', 'stop'):
                        break
                except queue.Empty:
                    continue
        else:
            ARRET.wait(8)
    finally:
        try:
            if g:
                g.fermer()
        finally:
            try:
                fermer_ocalqt(g)
            finally:
                ui.fin()
                if not SY.MAC:
                    ui.join(timeout=2.)
                bilan.finir(ARRET.is_set())
        if not SY.AUTONOME and g and getattr(g, 'w', None) is not None and not ARRET.is_set() and g.par_vis:
            try:
                g.w.Maximize()
            except Exception as exc:
                log('Fin du rangement', exc)
        log('Session terminee')


if __name__ == '__main__':
    main()
