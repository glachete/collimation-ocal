"""Lecteur et reconnaissance du mode facultatif pas à pas des deux éditions PC."""
import hashlib
from pathlib import Path
import queue
import subprocess
import threading
import time

import systeme as SY

VOIX = 'fr-FR-EloiseNeural'     # choisie par utilisateur le 15/12 (Denise : 'fr-FR-DeniseNeural')
VITESSE = '-8%'    # un peu plus lent que la normale, pour comprendre depuis le tube
SEUIL_CONF = 0.55  # confiance minimale pour un mot entendu (vrais OK de utilisateur : 0,57 a 0,95)
SEUIL_STOP = 0.7   # plus exigeant pour arreter, pour eviter un arret sur un bruit

MOTS = {'passe': 'passe', 'OK': 'ok', 'okay': 'ok', 'oké': 'ok', 'oui': 'ok', 'non': 'non', 'répète': 'repete',
        'stop': 'stop', 'arrête': 'stop'}
# Mots reconnus mais sans effet : le micro y range une partie des bruits au lieu de les prendre pour un oui
# ou un non (matin du 15/12 : une vingtaine de faux mots en 90 secondes).
LEURRES = ("d'accord", "c'est bon", "c'est fait", 'vas-y', 'mesure')

class Voix:
    """Phrases enregistrees une fois par say.ps1 (voix neuronale, cache mp3 du dossier « voix »), puis jouees
    par lecteur_voix.ps1 : le meme lecteur que say.ps1 (MediaPlayer), lance une seule fois pour la seance.
    Le lecteur MCI de Windows, utilise avant, se bloquait ou restait muet (essais du 15/12)."""

    base: Path  # dossier de la version lancée

    def __init__(self, log):
        self.log = log
        self.proc, self.lock, self.reponses = None, threading.Lock(), queue.Queue()

    def demarrer(self):
        if self.proc is not None:
            return self.proc.poll() is None
        try:
            self.proc = subprocess.Popen(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.base / 'lecteur_voix.ps1')],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding='utf-8', bufsize=1, creationflags=0x08000000)
            threading.Thread(target=self._lire, daemon=True).start()
            if self.reponses.get(timeout=20) == 'PRET':
                return True
        except Exception as exc:
            self.log('Lecteur de voix', exc)
        self.log('Lecteur de voix indisponible')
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
                self.log('Lecteur de voix', cmd[:5], exc)
                return False
        if not r.startswith('OK'):
            self.log('Lecteur de voix', cmd, r)
        return r.startswith('OK')

    def charger(self, phrases):
        """Ouvre les phrases a l'avance : la lecture est ensuite immediate (Stop, Inverse !)."""
        for text in phrases:
            if self.fichier(text).exists():
                self.commande('LOAD %s' % self.fichier(text))

    @classmethod
    def fichier(cls, text):
        cle = hashlib.sha1(f'{VOIX}|{VITESSE}|{text}'.encode('utf-8')).hexdigest()
        return (cls.base.parent / 'voix' / (cle + '.mp3')).resolve()

    def enregistrer(self, text):
        try:
            subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.base.parent / 'say.ps1'),
                            '-Text', text, '-Voice', VOIX, '-Speed', VITESSE, '-CacheOnly'],
                           capture_output=True, timeout=60, creationflags=0x08000000)
        except Exception as exc:
            self.log('Enregistrement voix', exc)
        return self.fichier(text).exists()

    def preparer(self, phrases):
        manquent = [t for t in phrases if not self.fichier(t).exists()]
        for t in manquent:
            self.enregistrer(t)
        return [t for t in manquent if not self.fichier(t).exists()]

    def jouer(self, text):
        """Lance la phrase et rend sa duree (s), sans attendre la fin. Jamais d'enregistrement ici
        (hors ligne au telescope) : une phrase absente passe a la voix Windows, et le journal le dit."""
        if SY.LINUX or getattr(SY, 'MAC', False):      # pas de voix : tout est ecrit dans la fenetre
            return 0.
        f = self.fichier(text)
        if f.exists() and self.commande('PLAY %s' % f):
            return f.stat().st_size / 6000          # MP3 a 48 kbit/s : duree exacte du fichier
        self.log('VOIX DE SECOURS (Windows)', repr(text))
        try:
            import win32com.client
            if not hasattr(self, 'sapi'):
                self.sapi = win32com.client.Dispatch('SAPI.SpVoice')
            self.sapi.Speak(text, 3)
        except Exception as exc:
            self.log('Voix de secours', exc)
        return 0.25 + 0.07 * len(text)

    def fermer(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(3)
            except Exception:
                self.proc.kill()


class Oreille:
    def __init__(self, events, base, log, signaler):
        self.base, self.log, self.signaler = base, log, signaler
        self.events = events
        self.muet = float('inf')
        self.passer = threading.Event()
        self.seuil_ok = SEUIL_CONF
        self.p = None
        self.ouvrir()

    def ouvrir(self):
        if self.p is not None:
            return
        try:
            self.p = subprocess.Popen(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.base / 'ecoute.ps1'),
                 '-Mots', ';'.join([*MOTS, *LEURRES])],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding='utf-8', creationflags=0x08000000)
            threading.Thread(target=self.lire, args=(self.p,), daemon=True).start()
        except Exception as exc:
            self.log('Ecoute indisponible', exc)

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
            self.log('Entendu', repr(mot), conf, '(ignore)' if ignore else '')
            if not ignore and proc is self.p:
                self.signaler(self.events, MOTS[mot])

    def fermer(self):
        proc, self.p = self.p, None
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
