import argparse
import os
import re
import struct
import subprocess
import zlib
from pathlib import Path

GDK = os.environ.get("GDK", r"G:\retro\Sega CD\sgdk211")
AS = os.path.join(GDK, "bin", "as.exe")
OBJCOPY = os.path.join(GDK, "bin", "objcopy.exe")
ROOT = Path(__file__).resolve().parent

SECTOR = 2048
IP_START = 0x200  # IP always starts here; the BIOS copies it to Main CPU Work RAM at $FF0000
SECURITY_SIZE = 0x584  # US security block (license screen) that must open the IP
IP_CODE = IP_START + SECURITY_SIZE  # 0x784: first byte of our own Main CPU code ($FF0584)
IP_MAX = 0x8000  # the BIOS copies 32 KB of IP into Work RAM
NOP = b"\x4E\x71"

# Security-code length and CRC-32 identify the region the console BIOS accepts.
# Shorter regional codes are followed by NOP instructions so execution reaches
# the tool program at disc offset 0x784.
REGIONS = {
    "us": {"label": "US", "sizes": ((1412, 0xF361AB57, 1412),)},
    "europe": {"label": "Europe / PAL", "sizes": ((1390, 0x6FFB4732, 1390),)},
    # The Japanese code is 0x156 bytes. Its CRC-32 is checked over the first 340 bytes.
    "japan": {"label": "Japan", "sizes": ((342, 0x4571F623, 340),)},
}
REGION_CHOICES = ("auto", "us", "europe", "japan")


class BuildError(Exception):
    pass


def assemble(src, bin_out):
    obj = src + ".o"
    subprocess.run(
        [AS, "-m68000", "--register-prefix-optional", src, "-o", obj], check=True
    )
    subprocess.run([OBJCOPY, "-O", "binary", obj, bin_out], check=True)
    os.remove(obj)


def align(n):
    return (n + SECTOR - 1) // SECTOR * SECTOR


def resolve_donor(path):
    """Return the Track 01 image for a .bin, .iso, or .cue file."""
    path = Path(path)
    if not path.is_file():
        raise BuildError(f"Could not find {path}.")
    if path.suffix.lower() != ".cue":
        return path

    text = path.read_text(encoding="utf-8", errors="replace")
    files = []
    current = None
    for line in text.splitlines():
        file_match = re.match(r'\s*FILE\s+(?:"([^"]+)"|(\S+))', line, re.IGNORECASE)
        if file_match:
            current = file_match.group(1) or file_match.group(2)
            continue
        track_match = re.match(r"\s*TRACK\s+(\d+)\s+(\S+)", line, re.IGNORECASE)
        if track_match and current:
            files.append((int(track_match.group(1)), track_match.group(2).upper(), current))

    track = next((item for item in files if item[0] == 1), files[0] if files else None)
    if track is None:
        raise BuildError(f"{path.name} does not list a data track.")
    if track[1] not in ("MODE1/2048", "MODE1/2352"):
        raise BuildError(
            f"Track 01 in {path.name} is {track[1]}. Choose a Sega CD data track in MODE1/2048 or MODE1/2352."
        )
    image = Path(track[2])
    if not image.is_absolute():
        image = path.parent / image
    if not image.is_file():
        raise BuildError(f"The cue sheet points to {image}, which was not found.")
    return image


def read_sector0(path):
    with open(path, "rb") as handle:
        raw = handle.read(2352)
    if len(raw) < SECTOR:
        raise BuildError(f"{path} is too small to be a Sega CD track.")
    if raw[:12] == b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00":
        if len(raw) < 16 + SECTOR:
            raise BuildError(f"{path} is a raw track but sector 0 is incomplete.")
        return bytearray(raw[16 : 16 + SECTOR])
    return bytearray(raw[:SECTOR])


def detect_region(sector):
    code = bytes(sector[IP_START:])
    for key, info in REGIONS.items():
        for size, crc, checked in info["sizes"]:
            if (zlib.crc32(code[:checked]) & 0xFFFFFFFF) == crc:
                return key, size
    return None, None


def region_layout(sector, requested):
    detected, size = detect_region(sector)
    if requested not in REGION_CHOICES:
        raise BuildError("Region must be auto, us, europe, or japan.")
    if detected is None:
        raise BuildError(
            "The security code in this disc was not recognized as US, Europe / PAL, or Japan. "
            "Choose Track 01 of an original Sega CD game from the same region as the console."
        )
    if requested != "auto" and requested != detected:
        raise BuildError(
            f"This disc has the {REGIONS[detected]['label']} security code, "
            f"and the selected region is {REGIONS[requested]['label']}. "
            "Use Automatic, or choose the region that matches the donor disc and the console."
        )
    return detected, size


def build_image(donor, output, region="auto", assemble_programs=False):
    donor_image = resolve_donor(donor)
    output = Path(output)
    if output.suffix.lower() != ".iso":
        output = output.with_suffix(".iso")
    cue = output.with_suffix(".cue")
    protected = {Path(donor_image).resolve(), Path(donor).resolve()}
    if Path(donor).suffix.lower() == ".cue":
        cue_text = Path(donor).read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', cue_text, re.IGNORECASE | re.MULTILINE):
            referenced = Path(match.group(1) or match.group(2))
            if not referenced.is_absolute():
                referenced = Path(donor).parent / referenced
            protected.add(referenced.resolve())
    if output.resolve() in protected or cue.resolve() in protected:
        raise BuildError("Choose an output name that does not replace the donor game or its cue sheet.")

    ip_path = ROOT / "ip.bin"
    sp_path = ROOT / "sp.bin"
    if assemble_programs or not (ip_path.exists() and sp_path.exists()):
        assemble(str(ROOT / "ip.s"), str(ip_path))
        assemble(str(ROOT / "sp.s"), str(sp_path))
    ip_code = ip_path.read_bytes()
    sp_code = sp_path.read_bytes()

    sec0 = read_sector0(donor_image)
    if sec0[:14] != b"SEGADISCSYSTEM":
        raise BuildError("Donor file is not a Sega CD Track 01 image.")
    detected, security_size = region_layout(sec0, region)

    ip_end = IP_CODE + len(ip_code)
    if ip_end - IP_START > IP_MAX:
        raise BuildError(f"IP too large ({ip_end - IP_START} bytes)")
    ip_extra = align(max(ip_end - SECTOR, 1))
    sp_addr = SECTOR + ip_extra
    sp_size = align(len(sp_code))
    if sp_addr + sp_size > 16 * SECTOR:
        raise BuildError("Boot area overflows into the ISO9660 volume descriptor")

    security_end = IP_START + security_size
    gap = IP_CODE - security_end
    if gap < 0 or gap % 2:
        raise BuildError("The regional security code does not fit before the tool program.")

    num_sectors = 4096
    iso = bytearray(num_sectors * SECTOR)
    iso[0:security_end] = sec0[0:security_end]
    iso[security_end:IP_CODE] = NOP * (gap // 2)
    iso[IP_CODE:ip_end] = ip_code
    iso[sp_addr : sp_addr + len(sp_code)] = sp_code

    struct.pack_into(">4I", iso, 0x030, SECTOR, ip_extra, 0, 0)
    struct.pack_into(">4I", iso, 0x040, sp_addr, sp_size, 0, 0)

    pvd = 16 * SECTOR
    iso[pvd] = 0x01
    iso[pvd + 1 : pvd + 6] = b"CD001"
    iso[pvd + 6] = 0x01
    iso[pvd + 40 : pvd + 72] = b"SCD_BRAM_TOOL".ljust(32, b" ")
    struct.pack_into("<I", iso, pvd + 80, num_sectors)
    struct.pack_into(">I", iso, pvd + 84, num_sectors)
    struct.pack_into("<H", iso, pvd + 120, 1)
    struct.pack_into(">H", iso, pvd + 122, 1)
    struct.pack_into("<H", iso, pvd + 124, 1)
    struct.pack_into(">H", iso, pvd + 126, 1)
    struct.pack_into("<H", iso, pvd + 128, SECTOR)
    struct.pack_into(">H", iso, pvd + 130, SECTOR)

    vdst = 17 * SECTOR
    iso[vdst] = 0xFF
    iso[vdst + 1 : vdst + 6] = b"CD001"
    iso[vdst + 6] = 0x01

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(iso)
    cue.write_text(
        f'FILE "{output.name}" BINARY\n  TRACK 01 MODE1/2048\n    INDEX 01 00:00:00\n',
        encoding="ascii",
    )
    return {
        "output": output,
        "cue": cue,
        "region": detected,
        "region_label": REGIONS[detected]["label"],
        "donor": donor_image,
        "ip_size": len(ip_code),
        "sp_size": len(sp_code),
        "padding": gap,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Build scd_bram_tool.iso using the boot header and security code from your own Sega CD disc."
    )
    parser.add_argument(
        "donor_track",
        help="Track 01 of a Sega CD game you own (.bin or .iso), or its .cue file.",
    )
    parser.add_argument("-o", "--output", default="scd_bram_tool.iso")
    parser.add_argument(
        "--region",
        choices=REGION_CHOICES,
        default="auto",
        help="Region of the donor disc and console. Automatic detects it from the security code.",
    )
    parser.add_argument(
        "--assemble",
        action="store_true",
        help="Rebuild ip.bin and sp.bin with SGDK before making the ISO.",
    )
    args = parser.parse_args()
    try:
        result = build_image(args.donor_track, args.output, args.region, args.assemble)
    except BuildError as exc:
        raise SystemExit(str(exc))

    print(
        f"Built {result['output']}: {result['region_label']} security code, "
        f"IP code {result['ip_size']} bytes at 0x{IP_CODE:04X}, "
        f"SP {result['sp_size']} bytes. Cue sheet: {result['cue']}"
    )


if __name__ == "__main__":
    main()
