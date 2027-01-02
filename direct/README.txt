OCAL Collimation, direct version: Windows, Linux and Mac
========================================================
Test version. It reads the OCAL without OcalQt.
Full adjustment done on Windows with an OCAL 4.1 on a 356/1650 Newtonian. Never tried on
Linux or Mac. Always check that the circles follow the edges before you touch a screw.
Close OcalQt and any software using the camera. Never point at the Sun.

WINDOWS 10 or 11
You need Python 3.11 or later, 64-bit (python.org).
Extract the whole ZIP, then double-click Lancer-Autonome.cmd.
Installer-Autonome.cmd creates the "OCAL Autonome EXP4" desktop shortcut.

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
3. The live OCAL image appears. Adjust A, B and C a little until you see the whole
   primary, then click "Search".
4. Do not move the telescope any more: the program looks for the three edges.
   Focuser and secondary in green, primary in red, OCAL reflection in blue.
   The focuser circle is shown to you once per telescope: confirm it if it follows the
   edge, or click four points.
5. Three methods run in turn for each edge. Two agree: the edge is kept.
   If not, a second try runs on its own, with new images. Allow about one more minute.
   Only one: its circle is shown, you confirm it or click the edge.
   None: you click four points on the edge.
   Hold the button to move a point finely. Click a point to pick it up again.
   Right-click removes one. Once confirmed, the edge is kept.
   Edge hard to see: place a sheet of white paper behind the secondary, without touching the mirror or the screws.
6. New telescope: an optional check of the OCAL centering is offered. Turn it a quarter turn
   clockwise for each measurement. "Later" offers it again. Nothing is corrected.
7. At "Ready", check the circles, then run Test A B C and Test 1 2 3 once per telescope.
   A is the secondary screw on the focuser side; B and C are the other two, in any order.
   On the primary, 1, 2 and 3 are free. Keep these names for the adjustment.
8. Start the collimation and follow the steps. Check the final result on a star.

During the session, three lines tell you what the program measures, what it sees and
whether it has a doubt (in orange).

Mouse wheel over the image: zoom. Double-click: back to the initial view. Move the
mouse over the image for the full screen button (F11, Esc to leave).
FR | EN at the top of the panel. "Report a problem", on the "i" page, sends a report
only when you click.

Automatic reports, if you agree
They help improve the program, successes and failures alike. The box is ticked at first
launch: untick it if you do not want this. Nothing is sent before you answer, and you
can change your mind at any time on the "i" page.
Sent at the end of the session: version, system, OCAL model, F and D, time per
step, edge searches, light, offsets, “same edge” alerts,
rotation test result, reason if the OCAL is not seen, buttons used and result.
If an edge is misread, if the measurement jumps or if you have to show an edge: the
OCAL pictures concerned are sent with the report, after closing. They show the
inside of the telescope, with its reflections.
Never names or addresses. Without Internet, nothing is kept for later.
A sent report carries no name, so it cannot be found and deleted.

Your settings stay in the donnees folder. A new version installed in another folder takes
them over automatically at first launch, without changing the old one.

If something goes wrong
Open "i" then "Report a problem", if possible while it is stuck. Up to three OCAL images
are shown to you: check reflections, then choose "Send with images", "Measurements only"
or "Cancel". The report also holds the OCAL model, F and D, the version, the camera
settings, measurements, rejections, your clicks on the edge and timings. Never a name or
an address. It goes to the developer via Google Forms. Keep the program open while the
images are being sent.
