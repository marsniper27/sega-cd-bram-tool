import argparse
import sys

from bram_link import dump_bram, load_memory_size, restore_bram

def main():
    parser = argparse.ArgumentParser(description="Dump or restore Sega CD internal backup RAM.")
    parser.add_argument("action", choices=("dump", "restore"))
    parser.add_argument("port")
    parser.add_argument("filename")
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Wait for START or C on the console instead of sending the command from the PC.",
    )
    parser.add_argument(
        "--size",
        choices=("8", "32"),
        help="Backup RAM size in KB. Defaults to the size saved by the PC app, otherwise 8.",
    )
    args = parser.parse_args()
    size = {"8": 8192, "32": 32768}[args.size] if args.size else load_memory_size()
    try:
        if args.action == "dump":
            if not args.manual:
                print("Asking the console to dump. The BRAM tool menu must be on screen.")
            elif size == 32768:
                print("Press A on the Sega CD BRAM tool to dump 32 KB.")
            else:
                print("Press START on the Sega CD BRAM tool.")
            crc = dump_bram(args.port, args.filename, remote=not args.manual, size=size)
            print(f"Saved {size} bytes to {args.filename} (CRC {crc:04X} OK)")
        else:
            if not args.manual:
                print("Asking the console to receive. The BRAM tool menu must be on screen.")
            elif size == 32768:
                print("Press B on the Sega CD BRAM tool to restore 32 KB.")
            else:
                print("Press C on the Sega CD BRAM tool.")
            crc = restore_bram(
                args.port,
                args.filename,
                remote=not args.manual,
                progress=lambda text: print(text),
                size=size,
            )
            print(
                f"All bytes delivered (CRC {crc:04X}). "
                "Green DONE on the console means the write and read-back passed."
            )
    except Exception as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
