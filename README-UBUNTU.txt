OCAL Collimation 0.1.0-beta.54 · Ubuntu version, for testing
Focuser radius is measured in the images independently of telescope focal length and aperture.

It has run on Ubuntu with a simulated camera built from real OCAL 4.1 images.
No real OCAL has been connected on Linux yet: you are the first. Do not trust the
screw instructions yet, check what you see in the image first.

OcalQt does not exist on Linux. The program opens its own window, OcalVue, with the
live image and the green, red and blue circles.

The .bat files are for Windows, ignore them.

Installation
1. Extract everything to a folder of yours and keep it there.
2. Open a terminal in that folder and type:   bash installer-linux.sh
   It installs any missing Ubuntu packages (your password is asked), then numpy,
   opencv and pillow inside this folder only.
3. Connect the OCAL, then start "Collimation OCAL" from your applications, or
   type:   ./lancer-collimation.sh
   First close any other program using the camera.

First try, without turning any screws
1. OCAL in the focuser, tube towards an even bright background, never the Sun.
2. Enter the focal length and diameter in mm, and your Center Code. Unknown?
   Enter 2000 / 1500: the program measures the center itself.
3. Do not move the telescope. The first time it learns the size of the three edges,
   which takes several minutes. At "Ready", check that the circles follow the edges.
   If prompted, click the top, bottom, left and right edges, avoiding clips.
   Add a fifth point if requested. Right-click to undo. Scroll to zoom.
   Detection resumes automatically. The focuser center stays locked.
   The center stays locked while the software measures the edge.

Automatic reports, if you agree
Off by default. The question is asked at first launch, and you can change your
mind at any time on the "i" page. It is a voluntary contribution: successes and
failures both help us improve the program.
Sent at the end of the session: version, system, OCAL model, F and D, time per
step, edge searches, light, offsets, “same edge” alerts,
rotation test result, reason if the OCAL is not seen, buttons used and result.
Never pictures, names or addresses. Without Internet the report is discarded.
A sent report carries no name, so it cannot be found and deleted.

If something goes wrong, or if all is well
During edge selection, click "i" then "Report a problem".
If a camera image is available, check reflections in the preview.
Choose "Send with image", "Measurements only" or "Cancel".
With your consent the report includes a JPEG preview. The lossless PNG stays
on your PC in donnees/captures. You can share it separately.
If no image is available, clicking sends only the technical report.
The report includes the model, telescope, measurements and errors.
A local copy stays in Diagnostic-OCAL.json until the next export.
If the window does not open, type ./exporter-diagnostic.sh and send Diagnostic-OCAL.json to the
person who shared the program with you.
If the camera is not found, also send what this prints:
   .venv/bin/python camera_linux.py
