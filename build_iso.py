import argparse
import os
import struct
import subprocess

GDK = os.environ.get("GDK", r"G:\retro\Sega CD\sgdk211")
AS = os.path.join(GDK, "bin", "as.exe")
OBJCOPY = os.path.join(GDK, "bin", "objcopy.exe")

SECTOR = 2048
IP_START = 0x200  # IP always starts here; the BIOS copies it to Main CPU Work RAM at $FF0000
SECURITY_SIZE = 0x584  # US security block (license screen) that must open the IP
IP_CODE = IP_START + SECURITY_SIZE  # 0x784: first byte of our own Main CPU code ($FF0584)
IP_MAX = 0x8000  # the BIOS copies 32 KB of IP into Work RAM


def assemble(src, bin_out):
    obj = src + ".o"
    subprocess.run(
        [AS, "-m68000", "--register-prefix-optional", src, "-o", obj], check=True
    )
    subprocess.run([OBJCOPY, "-O", "binary", obj, bin_out], check=True)
    os.remove(obj)


def align(n):
    return (n + SECTOR - 1) // SECTOR * SECTOR


def read_sector0(path):
    with open(path, "rb") as handle:
        raw = handle.read(2352)
    if len(raw) < SECTOR:
        raise SystemExit(f"{path} is too small to be a Sega CD track.")
    if raw[:12] == b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00":
        if len(raw) < 16 + SECTOR:
            raise SystemExit(f"{path} is a raw track but sector 0 is incomplete.")
        return bytearray(raw[16 : 16 + SECTOR])
    return bytearray(raw[:SECTOR])


def main():
    parser = argparse.ArgumentParser(
        description="Build scd_bram_tool.iso using the boot header from your own US Sega CD disc."
    )
    parser.add_argument(
        "donor_track",
        help="Track 01 of a US Sega CD game you own, as .bin or a 2048-byte/sector image.",
    )
    parser.add_argument("-o", "--output", default="scd_bram_tool.iso")
    parser.add_argument(
        "--assemble",
        action="store_true",
        help="Rebuild ip.bin and sp.bin with SGDK before making the ISO.",
    )
    args = parser.parse_args()

    if args.assemble or not (os.path.exists("ip.bin") and os.path.exists("sp.bin")):
        assemble("ip.s", "ip.bin")
        assemble("sp.s", "sp.bin")
    with open("ip.bin", "rb") as handle:
        ip_code = handle.read()
    with open("sp.bin", "rb") as handle:
        sp_code = handle.read()

    sec0 = read_sector0(args.donor_track)
    if sec0[:14] != b"SEGADISCSYSTEM":
        raise SystemExit("Donor file is not a Sega CD Track 01 image.")

    ip_end = IP_CODE + len(ip_code)
    if ip_end - IP_START > IP_MAX:
        raise SystemExit(f"IP too large ({ip_end - IP_START} bytes)")
    ip_extra = align(max(ip_end - SECTOR, 1))
    sp_addr = SECTOR + ip_extra
    sp_size = align(len(sp_code))
    if sp_addr + sp_size > 16 * SECTOR:
        raise SystemExit("Boot area overflows into the ISO9660 volume descriptor")

    num_sectors = 4096
    iso = bytearray(num_sectors * SECTOR)
    iso[0:IP_CODE] = sec0[0:IP_CODE]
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

    with open(args.output, "wb") as handle:
        handle.write(iso)

    print(
        f"Built {args.output}: IP code {len(ip_code)} bytes at 0x{IP_CODE:04X} "
        f"(+0x{ip_extra:X} after sector 0), SP {len(sp_code)} bytes at 0x{sp_addr:04X}"
    )


if __name__ == "__main__":
    main()
