# Sega CD BRAM Tool

Back up and restore the Sega CD internal backup RAM before a battery or FRAM mod.

The console runs a small disc program. An Arduino Nano bridges controller port 2 to USB serial. A PC app can start a dump or a restore while the tool menu is on screen. START and C on the controller still work if you want to trigger the transfer yourself.

This project was created with help from AI. The hardware dump and restore path was tested on a real Sega CD. The PC-command path in this version still needs a disc burn and a console test.

Guide: https://marsniper27.github.io/sega-cd-bram-tool/

## What is not in this repository

A bootable disc image has to start with the security block from a US Sega CD disc. That data is not included. Build the image from Track 01 of a US Sega CD game you own. Save dumps are also left out.

## Build the disc image

Install [Python 3](https://www.python.org/downloads/). The repository includes the assembled programs `ip.bin` and `sp.bin`, so SGDK is not required for a normal build.

```bat
python build_iso.py "D:\games\Your Game (Track 01).bin"
```

Use `--assemble` only if you change `ip.s` or `sp.s`. That path needs SGDK's `as.exe` and `objcopy.exe`. Set `GDK` if SGDK is not at `G:\retro\Sega CD\sgdk211`.

Burn `scd_bram_tool.cue` with ImgBurn at 4x, or another low speed, for the best chance of a Sega CD reading the disc. Keep `scd_bram_tool.iso` beside the cue sheet. The image is MODE1/2048 and is meant for a US console BIOS.

## Flash the Nano

Use the [Arduino IDE](https://www.arduino.cc/en/software) or [PlatformIO](https://platformio.org/install/ide?install=vscode). Open `SegaCd_MEM_Transfer/SegaCd_MEM_Transfer.ino`, select Arduino Nano, and for a clone choose the ATmega328P old bootloader. `platformio.ini` is set up for that clone case.

arduino-cli, for a clone:

```bat
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328old SegaCd_MEM_Transfer
arduino-cli upload -p COM12 --fqbn arduino:avr:nano:cpu=atmega328old SegaCd_MEM_Transfer
```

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

A restore writes backup RAM only after the full 8192-byte image and its CRC-16 check out. Green `DONE` means the console wrote the image and read it back. Red means backup RAM was not written.
