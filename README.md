# Sega CD BRAM Tool

Back up and restore the Sega CD internal backup RAM before a battery or FRAM mod.

The console runs a small disc program. An Arduino Nano bridges controller port 2 to USB serial. A PC app can start a dump or a restore while the tool menu is on screen. START and C on the controller still work if you want to trigger the transfer yourself.

This project was created with help from AI. The standard 8 KB read and write are fully tested and working on a Sega CD with its stock backup RAM, using the current disc and PC app. The 32 KB FRAM version has not been tested on a modded console yet.

Guide: https://marsniper27.github.io/sega-cd-bram-tool/

## What is not in this repository

A bootable disc image has to start with the security code from a Sega CD disc of the same region as the console. That data is not included. Build the image from a US, Europe / PAL, or Japan Sega CD game you own. Save dumps are also left out.

## Build the disc image

Install [Python 3](https://www.python.org/downloads/). The repository includes the assembled programs `ip.bin` and `sp.bin`, so SGDK is not required for a normal build.

The **Build disc** tab in `bram_app.py` lets you choose a game `.cue`, `.iso`, or Track 01 `.bin` file and create the tool image and its cue sheet. Leave the region on Automatic to detect US, Europe / PAL, or Japan from the security code.

Command line:

```bat
python build_iso.py "D:\games\Your Game.cue"
python build_iso.py "D:\games\Your Game (Track 01).bin" --region auto
```

`--region` accepts `auto`, `us`, `europe`, or `japan`. For the shorter Europe / PAL and Japan security codes, the builder fills the space before the tool program with `NOP` instructions. In RetroArch with Genesis Plus GX, the US build and the Europe / PAL build both reached the BRAM tool menu. The Europe / PAL and Japan builds have not been tested on those consoles, and the Japan build has not been booted in the emulator.

Use `--assemble` only if you change `ip.s` or `sp.s`. That path needs SGDK's `as.exe` and `objcopy.exe`. Set `GDK` if SGDK is not at `G:\retro\Sega CD\sgdk211`.

Burn `scd_bram_tool.cue` with ImgBurn at 4x, or another low speed, for the best chance of a Sega CD reading the disc. Keep `scd_bram_tool.iso` beside the cue sheet. The image is MODE1/2048 and boots on a console whose region matches the security code from the donor game.

## Flash the Nano

Use the [Arduino IDE](https://www.arduino.cc/en/software) or [PlatformIO](https://platformio.org/install/ide?install=vscode). Open `SegaCd_MEM_Transfer/SegaCd_MEM_Transfer.ino`, select Arduino Nano, and for a clone choose the ATmega328P old bootloader. `platformio.ini` is set up for that clone case.

arduino-cli, for a clone:

```bat
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328old SegaCd_MEM_Transfer
arduino-cli upload -p COM12 --fqbn arduino:avr:nano:cpu=atmega328old SegaCd_MEM_Transfer
```

## 32 KB FRAM

The Transfer tab has a **Backup RAM size** setting: **8 KB, standard internal backup RAM**, or **32 KB, FM18W08 FRAM with 32 KB BIOS**. The choice is saved in `settings.json` and is used again the next time the app opens. The Save library builds its RAM set for the same size.

Choose 32 KB only when the FM18W08 mod and the modified BIOS expose the full 32 KB without bank switching. A 32 KB write on memory that still mirrors the first 8 KB can overwrite the original saves. The file written to the console must match the selected size.

With a 32 KB FRAM that uses physical bank switches, use the standard 8 KB setting. Set the bank switches to the bank you want to back up or write, then run the transfer. Each transfer covers the 8 KB bank selected by the switches. To save every bank, repeat the backup for each switch position and keep a separate file for each bank.

On the disc menu, START dumps 8 KB and C restores 8 KB. A dumps 32 KB and B restores 32 KB. The PC app sends the command for the selected size. This needs the updated disc and the updated Nano firmware, which announces `SCD-BRIDGE v3`.

Command line:

```bat
python scd_bram.py dump COM12 backup-32k.brm --size 32
python scd_bram.py restore COM12 backup-32k.brm --size 32
```

Without `--size`, the command line uses the size saved by the PC app.

## Individual saves

The Save library tab in `bram_app.py` can separate a backup into individual game saves and build a new backup RAM image from the saves you select. Extracted saves are stored in `save_library`, which is not committed.

The first copy of a save is stored as `NAME.scdsave`. If that save name is already in the library and the imported copy is different, the app asks whether to replace the selected existing version or save a new version. New versions are named `NAME__v002.scdsave`, `NAME__v003.scdsave`, and so on. That suffix stays in the library filename. A rebuilt RAM set uses the original save name stored inside the file. An imported copy that matches a stored copy is left unchanged.

## Use the PC app

```bat
pip install -r requirements.txt
python bram_app.py
```

Command line, with the BRAM tool menu already on screen:

```bat
python scd_bram.py dump COM12 backup.brm
python scd_bram.py restore COM12 backup.brm
```

Add `--manual` if you want to press START or C on the console instead of letting the PC send the command.

A restore writes backup RAM only after the full image and its CRC-16 check out. Green `DONE` means the console wrote the image and read it back. Red means backup RAM was not written.
