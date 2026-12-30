OCAL Collimation, SCT EXP: Windows, Linux and Mac
=================================================
Trial version for Schmidt-Cassegrain telescopes (SCT). NEVER TRIED ON A REAL SCT.
It follows the steps shown by OCAL in its SCT video. For a Newtonian, keep the other version.
Always check by eye that the circles follow the edges before touching a screw.
Close OcalQt and any program using the camera. Never point at the Sun.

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
"Collimation OCAL Mac.command" into the window, then press Return.

TRIAL
1. OCAL directly on the back of the tube, tight, no play, no diagonal and no reducer.
   Point the tube at an even bright background.
2. Enter the focal length, the aperture and the Center Code of your OCAL. FR | EN is at the top.
3. You should see a bright disc surrounded by a dark ring. Click Search,
   then do not touch anything: the program looks for these two edges.
   Edge not found: you show it with four clicks.
4. The green circle must follow the dark ring. This is the reference, you confirm it.
5. Test A B C, once per telescope: the program learns your three secondary screws.
6. Start the collimation. The disc goes into the red, then the OCAL reflection into the blue.
   Small moves, never force. If a screw is stuck, loosen the other two slightly.
   Never remove a screw completely: they hold the secondary mirror.
7. Tighten, let the program check, then finish on a star. The star has the final say.
The 5 px tolerance is a choice of this program: OCAL gives none for an SCT.

YOUR PICTURES
The program keeps a few OCAL pictures on your computer, in donnees/photos-sct.
They are only sent if you click "Send the pictures" ("Pictures" button on the Ready screen,
and a question at the end). Sent to the author through a Google form: these pictures, the readings
and the steps of the session, the errors, the version, the system, the OCAL model, F and D. Never a name, an address,
a screenshot or any other file. Your pictures are useful even if you do not finish the adjustment.

Your settings stay in the donnees folder.
PolyForm Noncommercial License 1.0.0, see LICENSE.
