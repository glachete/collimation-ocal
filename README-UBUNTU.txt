OCAL Collimation 0.1.0-beta.11 · Ubuntu version, for testing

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

If something goes wrong, or if all is well
Click "i", then "Report a problem": the report is sent directly, you only need to be
online. It holds no name or address. If the window does not open, type ./exporter-diagnostic.sh and send Diagnostic-OCAL.json to the
person who shared the program with you.
If the camera is not found, also send what this prints:
   .venv/bin/python camera_linux.py
