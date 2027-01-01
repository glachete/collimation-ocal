OCAL Collimation, direct version EXP4: Windows, Linux and Mac
==============================================================
Test version. It reads the OCAL without OcalQt.
Tried on Windows with a single OCAL (4.1), no full adjustment yet: always check that the circles follow the edges
before you touch a screw.
The usual version, with OcalQt, is still available. Keep it.
Close OcalQt and any software using the camera. Never point at the Sun.

WINDOWS 10 or 11
You need Python 3.11 or later, 64-bit (python.org).
Extract the whole ZIP, then double-click Lancer-Autonome.cmd.
Installer-Autonome.cmd creates a desktop shortcut.

LINUX (Ubuntu, Debian)
Extract the whole ZIP, open a terminal in the folder and type:
    bash installer-linux.sh
    bash lancer-collimation.sh

MAC
You need Python 3.11 or later (python.org, macOS installer).
Extract the whole ZIP. Open Terminal, type bash followed by a space, drag the file
"Collimation OCAL Mac.command" into the window, then press Enter.
On first launch, answer y to install the missing components, then allow Terminal to
use the camera when the Mac asks.
If focus does not move, please send what the Terminal shows.

TUTORIALS
Two animations, Preparation then Collimation, play at first launch.
Next, Previous or Skip. To see them again: "i" page, at the top.

FIRST TRY
1. OCAL at the focal plane, no corrector, tube toward an even bright background.
2. Enter the focal length, the diameter and the Center Code of your OCAL.
3. Do not move the telescope: the program looks for the three edges.
   Focuser and secondary in green, primary in red, OCAL reflection in blue.
4. Three methods run in turn for each edge. Two agree: the edge is kept.
   If not, a second try runs on its own, with new images. Allow about one more minute.
   Only one: its circle is shown, you confirm it or click the edge.
   None: you click four points on the edge.
   Hold the button to move a point finely. Click a point to pick it up again.
   Right-click removes one. Once confirmed, the edge is kept.
   Edge hard to see: place a sheet of white paper behind the secondary, without touching the mirror or the screws.
5. At "Ready", check the circles, then follow the steps.

Mouse wheel over the image: zoom. Double-click: back to the initial view. Move the
mouse over the image for the full screen button (F11, Esc to leave).
FR | EN at the top of the panel. "Report a problem", on the "i" page, sends a report
only when you click.

Automatic reports, if you agree
Off by default. The question is asked at first launch, and you can change your
mind at any time on the "i" page. It is a voluntary contribution: successes and
failures both help us improve the program.
Sent at the end of the session: version, system, OCAL model, F and D, time per
step, edge searches, light, offsets, “same edge” alerts, buttons used and result.
Never pictures, names or addresses. Without Internet the report is discarded.
A sent report carries no name, so it cannot be found and deleted.

Your settings stay in the donnees folder. A new version installed in another folder takes
them over automatically at first launch, without changing the old one.
