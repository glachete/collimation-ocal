# OCAL Collimation

*[Version française](README.fr.md)*

A free assistant for collimating a Newtonian telescope with the OCAL electronic collimator, on Windows. An Ubuntu version is being tested.
You turn the screws. The program sets focus and exposure, measures the live OCAL image, and shows the error for each screw.

**Version 0.1.0-beta.55 · public beta**

| View through the OCAL | The program |
|---|---|
| <img src="images/view.jpg" width="420" alt="OCAL view with the green, red and blue circles"> | <img src="images/window.png" width="320" alt="Program window, ready to start"> |

## What it does

- Finds focus for the focuser, the secondary and the primary, and adapts to the available light.
- Checks the centering on the focuser at each start. It only changes X/Y if you agree.
- Guides you through the secondary, the disc, the secondary height, then the primary.
- Learns what each screw does on your telescope (A B C, then 1 2 3).
- Reads the Center Code from OcalQt and never changes it.
- Shows two animated tutorials, preparation then collimation (direct version and Android).
- It tells you live what it measures, what it sees and its doubts (direct version and Android).
- It takes over your settings when you install a new version in another folder.
- Works in English and French: use the FR | EN button at the top of the window.

## Download

1. Click **Code**, then **Download ZIP** at the top of this page.
2. Extract it to a folder you can write to, and keep it there.
3. Double-click **Install Collimation (English).bat**. Internet is needed to download the modules.

You need Windows 10 or 11, 64-bit Python 3.11 or later (the installer offers to install it), and OcalQt, the OCAL software, installed separately.

**Without OcalQt, on Windows, Linux or Mac:** a direct version is being tested in the [direct](direct) folder. A full adjustment was done on Windows with an OCAL 4.1 on a 356/1650 Newtonian. It has never been tried on Linux or Mac. Read [direct/README.txt](direct/README.txt).

**On Ubuntu:** same download. In the folder, run `bash installer-linux.sh`, then `./lancer-collimation.sh`. OcalQt is not needed. Read [README-UBUNTU.txt](README-UBUNTU.txt): it has only run with a simulated camera, never with a real OCAL.

**On an Android phone:** install [the 0.9.40 app](android/Collimation-OCAL-Android-0.9.40.apk) (download button on the right of the page). You need Android 10 or later and a USB cable that carries data. This version is for testing: it has run in simulation, and the previous one was tried on a single phone. Read [android/README.md](android/README.md#english).

Read [README.txt](README.txt) before the first try.

## Please note

- Only the OCAL 4.1 on a 356/1650 mm Newtonian has been tried on a real telescope. Sizes from 130 to 400 mm and focal ratios from f/4 to f/8 have only been simulated.
- If an outline looks wrong, do not turn any screw.
- Never point the telescope at the Sun.
- Always check the final result on a star.

## Feedback

In the program, click **i**, then **Report a problem**: the report is sent directly if you are online. It holds your OCAL model, your telescope, the measurements and where the error happened, without any name or address. The PC direct version shows you up to three OCAL images: they are sent only if you choose “Send with images”. This report is sent only on that click. You can also open an [issue](../../issues) and say which step caused trouble. Do not send the `donnees` folder or the raw log.

You can also take part in **automatic reports**: a voluntary contribution to improving the program, on only if you accept. A question offers it at first launch, and you can change your mind at any time on the **i** page; in the direct version the box is already ticked and you can untick it. Nothing is sent before you answer. If you accept, a report is sent at the end of each session, successful or not, because failures and successes both help us: version, system, OCAL model, F and D, time per step, edge searches, light, offsets, “same edge” alerts, rotation test result, reason if the OCAL is not seen, buttons used and result. In the direct version, if an edge is misread, if the measurement jumps or if you have to show an edge, the OCAL pictures concerned are sent with the report, after closing: they show the inside of the telescope, with its reflections. Never names or addresses, and never pictures in the other versions. Without Internet it is discarded. It goes to a Google form and carries no name, so a report already sent cannot be found and deleted.

This is an independent project, not affiliated with the maker of the OCAL.

Free for noncommercial use, under the [PolyForm Noncommercial 1.0.0 license](LICENSE). Selling it or using it commercially requires the author's permission: open an [issue](../../issues). Versions published up to December 25, 2026 (commit f8f2173) remain under the MIT license.
