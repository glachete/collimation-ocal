"""Créer un lien distinct du raccourci public, sans écraser un lien étranger."""
from pathlib import Path
import sys
import win32com.client

base=Path(__file__).resolve().parent
shell=win32com.client.Dispatch('WScript.Shell')
lien=Path(shell.SpecialFolders('Desktop'))/'OCAL Autonome EXP4.lnk'
s=shell.CreateShortcut(str(lien))
if lien.exists() and Path(s.WorkingDirectory).resolve()!=base:
    raise SystemExit('Un autre lien existe déjà avec ce nom.')
exe=Path(sys.executable).with_name('pythonw.exe')
assert exe.exists() and (base/'icones/collimation.ico').is_file()
s.TargetPath=str(exe)
s.Arguments='-B "'+str(base/'demarrer.py')+'"'
s.WorkingDirectory=str(base)
s.IconLocation=str(base/'icones/collimation.ico')+',0'
s.Description='OCAL Autonome EXP4 · Collimation sans OcalQt'
s.Save()
r=shell.CreateShortcut(str(lien))
assert Path(r.TargetPath).samefile(exe) and Path(r.WorkingDirectory).samefile(base) and r.Arguments==s.Arguments
print(lien)
