"""PC side of the Sega CD BRAM bridge protocol."""
import binascii
import json
import time
from pathlib import Path

import serial
from serial.tools import list_ports

BRAM_SIZE = 8192
BRAM_SIZE_32K = 32768
SUPPORTED_SIZES = (BRAM_SIZE, BRAM_SIZE_32K)
SETTINGS_PATH = Path(__file__).resolve().parent / "settings.json"
BAUD_RATE = 115200
SYNC_MAGIC = b"\xA5SCD"
BANNER_PREFIX = b"SCD-BRIDGE"
CHUNK = 32
BANNER_WAIT = 8
COMMAND_WAIT = 6
START_WAIT = 120
STALL_TIMEOUT = 10

CMD_PING = 0x01
CMD_DUMP = 0xD1
CMD_RESTORE = 0xC1
CMD_DUMP_32K = 0xD2
CMD_RESTORE_32K = 0xC2


def load_memory_size():
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        size = int(data.get("memory_size", BRAM_SIZE))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return BRAM_SIZE
    return size if size in SUPPORTED_SIZES else BRAM_SIZE


def save_memory_size(size):
    if size not in SUPPORTED_SIZES:
        raise ValueError("Backup RAM size must be 8192 or 32768 bytes.")
    SETTINGS_PATH.write_text(json.dumps({"memory_size": size}, indent=2) + "\n", encoding="utf-8")


def check_size(size):
    if size not in SUPPORTED_SIZES:
        raise ValueError("Backup RAM size must be 8192 or 32768 bytes.")
    return size


def crc16(data):
    return binascii.crc_hqx(data, 0xFFFF)


def list_serial_ports():
    return [port.device for port in list_ports.comports()]


def read_exact(ser, count, timeout):
    buf = bytearray()
    deadline = time.monotonic() + timeout
    while len(buf) < count:
        part = ser.read(count - len(buf))
        if part:
            buf += part
            deadline = time.monotonic() + timeout
        elif time.monotonic() > deadline:
            break
    return bytes(buf)


def wait_for_banner(ser, timeout=BANNER_WAIT):
    seen = b""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        seen += ser.read(32)
        if BANNER_PREFIX in seen and b"\n" in seen:
            return True
    return False


def open_bridge(port):
    ser = serial.Serial(port, BAUD_RATE, timeout=0.5)
    if not wait_for_banner(ser):
        ser.close()
        raise RuntimeError(
            "The Nano did not announce SCD-BRIDGE. Flash the bridge firmware and check the COM port."
        )
    ser.reset_input_buffer()
    return ser


def send_command(ser, command):
    frame = bytes([0xA5, 0x43, 0x4D, command, command ^ 0xFF])
    ser.write(frame)
    reply = read_exact(ser, 1, COMMAND_WAIT)
    if reply == b"K":
        return
    if reply == b"E":
        raise RuntimeError(
            "The console did not accept the command. Boot the BRAM tool disc and wait for its menu."
        )
    raise RuntimeError("The Nano did not answer the command.")


def wait_for_sync(ser, timeout):
    window = b""
    deadline = time.monotonic() + timeout
    while window != SYNC_MAGIC:
        if time.monotonic() > deadline:
            return False
        window = (window + ser.read(1))[-len(SYNC_MAGIC) :]
    return True


def dump_bram(port, filename, remote=True, progress=None, size=BRAM_SIZE):
    size = check_size(size)
    command = CMD_DUMP_32K if size == BRAM_SIZE_32K else CMD_DUMP
    with open_bridge(port) as ser:
        if remote:
            send_command(ser, command)
        if progress:
            progress("Waiting for the console dump...")
        if not wait_for_sync(ser, START_WAIT):
            raise RuntimeError("No dump arrived. Nothing was saved.")
        body = read_exact(ser, size + 2, STALL_TIMEOUT)
    if len(body) != size + 2:
        raise RuntimeError(f"Dump stalled after {len(body)} of {size + 2} bytes. Nothing was saved.")
    data, sent_crc = body[:size], int.from_bytes(body[size:], "big")
    if crc16(data) != sent_crc:
        raise RuntimeError(
            f"CRC mismatch (console {sent_crc:04X}, received {crc16(data):04X}). Nothing was saved."
        )
    with open(filename, "wb") as handle:
        handle.write(data)
    return sent_crc


def restore_bram(port, filename, remote=True, progress=None, size=BRAM_SIZE):
    size = check_size(size)
    with open(filename, "rb") as handle:
        data = handle.read()
    if len(data) != size:
        raise RuntimeError(
            f"{filename} is {len(data)} bytes; the selected backup RAM size is {size} bytes. "
            "Choose a file that matches the memory size setting."
        )
    command = CMD_RESTORE_32K if size == BRAM_SIZE_32K else CMD_RESTORE
    frame = SYNC_MAGIC + data + crc16(data).to_bytes(2, "big")
    with open_bridge(port) as ser:
        if remote:
            send_command(ser, command)
        if progress:
            progress("Sending the save image...")
        for pos in range(0, len(frame), CHUNK):
            chunk = frame[pos : pos + CHUNK]
            ser.write(chunk)
            echo = read_exact(ser, len(chunk), START_WAIT if pos == 0 else STALL_TIMEOUT)
            if echo != chunk:
                raise RuntimeError(
                    f"Restore stopped after {pos + len(echo)} of {len(frame)} bytes. "
                    "Reset the console before retrying. Backup RAM is written only after a complete transfer."
                )
            if progress:
                progress(f"{min(pos + CHUNK, len(frame))} / {len(frame)} bytes")
    return crc16(data)
