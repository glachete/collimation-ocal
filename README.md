# OCAL Collimation

*[Version française](README.fr.md)*

A free assistant for collimating a Newtonian telescope with the OCAL electronic collimator, on Windows.
You turn the screws. The program sets focus and exposure, measures the live OCAL image, and shows the error for each screw.

**Version 0.1.0-beta.10 · public beta**

| View through the OCAL | The program |
|---|---|
| <img src="images/view.jpg" width="420" alt="OCAL view with the green, red and blue circles"> | <img src="images/window.png" width="320" alt="Program window, ready to start"> |

## What it does

- Finds focus for the focuser, the secondary and the primary, and adapts to the available light.
- Checks the centering on the focuser at each start. It only changes X/Y if you agree.
- Guides you through the secondary, the disc, the secondary height, then the primary.
- Learns what each screw does on your telescope (A B C, then 1 2 3).
- Reads the Center Code from OcalQt and never changes it.
- Works in English and French: use the FR | EN button at the top of the window.

## Download

1. Click **Code**, then **Download ZIP** at the top of this page.
2. Extract it to a folder you can write to, and keep it there.
3. Double-click **Install Collimation (English).bat**. Internet is needed to download the modules.

You need Windows 10 or 11, 64-bit Python 3.11 or later (the installer offers to install it), and OcalQt, the OCAL software, installed separately.

Read [README.txt](README.txt) before the first try.

## Please note

- Only the OCAL 4.1 on a 356/1650 mm Newtonian has been tried on a real telescope. Sizes from 130 to 400 mm and focal ratios from f/4 to f/8 have only been simulated.
- If an outline looks wrong, do not turn any screw.
- Never point the telescope at the Sun.
- Always check the final result on a star.

## Feedback

Open an [issue](../../issues) and say which step caused trouble. Attach `Diagnostic-OCAL.json`: click **i**, then **Report a problem** in the program, or run **Export diagnostics (English).bat**. It holds your OCAL model, your telescope, the measurements and where the error happened; read it first. Do not send the `donnees` folder or the raw log.

This is an independent project, not affiliated with the maker of the OCAL.

Released under the [MIT license](LICENSE).
