OCAL Collimation 0.1.0-beta.54 · public beta
Focuser radius is measured in the images independently of telescope focal length and aperture.

For Newtonians, on Windows 10/11, with 64-bit Python 3.11 or later.
On Ubuntu, test version: read README-UBUNTU.txt instead of this file.
Only the OCAL 4.1 on a 356/1650 mm Newtonian has been tried on a real telescope.
Sizes from 130 to 400 mm and focal ratios from f/4 to f/8 have been simulated.
Other setups remain experimental. Use the visual mode.

Language
The program opens in French if Windows is in French, otherwise in English.
The FR | EN button at the top of the window switches at any time.

Installation
1. Install OcalQt separately and check that you can see the image and your Center Code.
2. Extract everything to a folder you can write to. Keep it there.
3. Double-click "Install Collimation (English)". Internet is needed to download the modules.
   If asked, locate OcalQt.exe, then create the shortcut. A Collimation shortcut already
   on the Desktop may be replaced. Rename it first if you want to keep it.

First try, without turning any screws
1. Put the OCAL in the focuser and always keep the same orientation. Point the tube
   at an even, bright background, far from the Sun. Never point at the Sun.
2. Start Collimation. Enter the native focal length and the mirror diameter in mm.
   Compare the Center Code with the one for your device. If in doubt, stop.
3. Keep the tube still. The first time, the program learns the size of the three
   outlines before focusing. Allow several minutes. Check the centering on the
   focuser before accepting any X/Y change. Its circle is shown once per telescope:
   confirm it if it follows the edge, otherwise show the edge.
   If prompted, click the top, bottom, left and right edges, avoiding clips.
   Add a fifth point if requested. Right-click to undo. Scroll to zoom.
   Detection resumes automatically. The focuser center stays locked.
   The center stays locked while the software measures the edge.
4. For a new telescope, an optional check of the OCAL centering is offered. Rotate the OCAL a
   quarter turn for each measurement, always in the same direction, until it is back
   where it started. Insert and tighten it the same way each time. "Later" offers it
   again at the next start. Nothing is corrected.
5. When "Ready" appears, check the outlines. If an edge looks doubtful, do not adjust
   any screw. An uncertain edge can remain even if its size has been learned. Check
   that the background is even and bright enough before trying again. A reflection on
   the edge of the secondary can shift its measured center. If the measurement is
   still uncertain, stop the session. Do not trust the screw instructions if the edge
   is wrongly identified. Stop also closes OcalQt. For a later session, calibrate
   A B C and then 1 2 3 on your own instrument before trusting the directions shown.
   A is the secondary screw on the focuser side; B and C are the other two.

Automatic reports, if you agree
Off by default. The question is asked at first launch, and you can change your
mind at any time on the "i" page. It is a voluntary contribution: successes and
failures both help us improve the program.
Sent at the end of the session: version, system, OCAL model, F and D, time per
step, edge searches, light, offsets, “same edge” alerts,
rotation test result, reason if the OCAL is not seen, buttons used and result.
Never pictures, names or addresses. Without Internet the report is discarded.
A sent report carries no name, so it cannot be found and deleted.

If something goes wrong
During edge selection, click "i" then "Report a problem".
If a camera image is available, check reflections in the preview.
Choose "Send with image", "Measurements only" or "Cancel".
With your consent the report includes a JPEG preview. The lossless PNG stays
on your PC in donnees/captures. You can share it separately.
If no image is available, clicking sends only the technical report.
The report includes the model, telescope, measurements and errors.
A local copy stays in Diagnostic-OCAL.json until the next export.
If the window no longer opens, run "Export diagnostics (English)" in that folder and send
Diagnostic-OCAL.json to the person who shared the program with you.
The program reads the Center Code from OcalQt and never changes it.
Do not send the "donnees" folder or the raw log.

Updates
At startup, if you are online, the program reads the latest version number from GitHub
and tells you if it is newer. Nothing installs by itself. Close Collimation, then extract
the new ZIP to the same place and replace the files: your settings, in the "donnees"
folder, are kept. In a new folder, they are taken from the old version automatically at
first launch, and the screen says so. The old folder is not changed.

Always check the final result on a star.
