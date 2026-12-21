"""Read, separate, and rebuild the individual saves inside Sega CD backup RAM."""
import json
import struct
from dataclasses import dataclass
from pathlib import Path

BRAM_SIZE = 8192
SUPPORTED_SIZES = (8192, 32768)
BLOCK = 64
SAVE_MAGIC = b"SCDSAV01"
SAVE_EXT = ".scdsave"


class RS:
    def __init__(self, poly, symsize, polygen):
        self.polygen = polygen
        self.nn = (1 << symsize) - 1
        self.index_of = [0] * 256
        self.alpha_to = [0] * 256
        sr = 1
        for i in range(1, self.nn + 1):
            self.index_of[sr] = i
            self.alpha_to[i] = sr
            sr <<= 1
            if sr & (1 << symsize):
                sr ^= poly
            sr &= self.nn

    def add_mod(self, i, d):
        d += self.polygen[i]
        while d >= self.nn:
            d -= self.nn
        return self.alpha_to[d + 1]

    def encode(self, data):
        data[6] = 0
        data[7] = 0
        for i in range(6):
            d = data[i]
            if d:
                d = self.index_of[d] - 1
                data[6] ^= self.add_mod(i, d)
                data[7] ^= self.add_mod(i + 6, d)

    def decode(self, data):
        error_mask = 0
        error_loc = 0
        for i in range(8):
            d = data[i]
            error_mask ^= d
            if d:
                d = self.index_of[d] + 6 - i
                while d >= self.nn:
                    d -= self.nn
                error_loc ^= self.alpha_to[d + 1]
        if error_mask:
            d = self.nn + self.index_of[error_loc] - self.index_of[error_mask]
            while d >= self.nn:
                d -= self.nn
            if d < 8:
                data[7 - d] ^= error_mask
                return 2
            return 4
        return 0


RS8 = RS(0x1D, 8, [87, 166, 113, 75, 198, 25, 167, 114, 76, 199, 26, 1])
RS6 = RS(3, 6, [20, 58, 56, 18, 26, 6, 59, 57, 19, 27, 7, 1])
CRC_TAB = []
for i in range(256):
    d = i << 8
    for _ in range(8):
        d = ((d << 1) ^ (0x1021 if d & 0x8000 else 0)) & 0xFFFF
    CRC_TAB.append(d)


def crc16(msg):
    d = 0
    for b in msg:
        d = ((d << 8) ^ CRC_TAB[b ^ (d >> 8)]) & 0xFFFF
    return d


def interleave_data(src):
    out = bytearray()
    p = 0
    for _ in range(12):
        sr = src[p]
        p += 1
        out.append(sr & 0xFF)
        sr = ((sr << 8) | src[p]) & 0xFFFF
        p += 1
        out.append((sr >> 2) & 0xFF)
        sr = ((sr << 8) | src[p]) & 0xFFFF
        p += 1
        out.append((sr >> 4) & 0xFF)
        out.append((sr << 2) & 0xFF)
    return out


def deinterleave_data(src):
    out = bytearray()
    p = 0
    for _ in range(12):
        sr = src[p]
        p += 1
        sr = (sr << 6) & 0xFFFF
        sr = (sr & 0xFF00) | src[p]
        p += 1
        out.append((sr >> 6) & 0xFF)
        sr = (sr << 6) & 0xFFFF
        sr = (sr & 0xFF00) | src[p]
        p += 1
        out.append((sr >> 4) & 0xFF)
        sr = (sr << 6) & 0xFFFF
        sr = (sr & 0xFF00) | src[p]
        p += 1
        out.append((sr >> 2) & 0xFF)
    return out


LAST = [0x2D, 0x2E, 0x2F, 0x08, 0x11, 0x1A, 0x23, 0x2C]


def interleave_rs6(block, src, out):
    for i in range(5):
        out[block + i * 9] = (src[i] << 2) & 0xFF
    out[LAST[block]] = (src[5] << 2) & 0xFF
    out[0x30 + block] = (src[6] << 2) & 0xFF
    out[0x38 + block] = (src[7] << 2) & 0xFF


def deinterleave_rs6(block, src):
    out = [0] * 8
    for i in range(5):
        out[i] = src[block + i * 9] >> 2
    out[5] = src[LAST[block]] >> 2
    out[6] = src[0x30 + block] >> 2
    out[7] = src[0x38 + block] >> 2
    return out


def interleave_rs8(block, src, out):
    for i in range(8):
        tmp = src[i]
        for j in range(8):
            out[block + j * 8] = ((out[block + j * 8] << 1) | (tmp >> 7)) & 0xFF
            tmp = (tmp << 1) & 0xFF


def deinterleave_rs8(block, src):
    out = [0] * 8
    for i in range(8):
        tmp = src[block + i * 8]
        for j in range(8):
            out[j] = ((out[j] << 1) | (tmp >> 7)) & 0xFF
            tmp = (tmp << 1) & 0xFF
    return out


def encode_block(buf36):
    buf = bytearray(buf36)
    c = crc16(buf[2:34])
    buf[0] = c >> 8
    buf[1] = c & 0xFF
    buf[34] = (~buf[0]) & 0xFF
    buf[35] = (~buf[1]) & 0xFF
    out = interleave_data(buf)
    out.extend(b"\x00" * (64 - len(out)))
    for block in range(8):
        sym = deinterleave_rs6(block, out)
        RS6.encode(sym)
        interleave_rs6(block, sym, out)
    for block in range(8):
        sym = deinterleave_rs8(block, out)
        RS8.encode(sym)
        interleave_rs8(block, sym, out)
    return bytes(out[:64])


def decode_block(raw):
    packet = bytearray(raw)
    flags = 0
    for block in range(8):
        sym = deinterleave_rs8(block, packet)
        flags |= RS8.decode(sym)
        interleave_rs8(block, sym, packet)
    for block in range(8):
        sym = deinterleave_rs6(block, packet)
        flags |= RS6.decode(sym)
        interleave_rs6(block, sym, packet)
    buf = deinterleave_data(packet)
    c = crc16(buf[2:34])
    check1 = (buf[0] << 8) | buf[1]
    check2 = (~((buf[34] << 8) | buf[35])) & 0xFFFF
    if c != check1 and c != check2:
        flags |= 8
    return buf, flags


def repeat_value(data, off):
    vals = [int.from_bytes(data[off + i * 2 : off + i * 2 + 2], "big") for i in range(4)]
    for value in vals:
        if vals.count(value) >= 3:
            return value
    raise ValueError("Backup RAM counters are damaged.")


@dataclass
class SaveFile:
    name: bytes
    ecc: int
    blocks: int
    raw: bytes
    source: str = ""

    @property
    def display_name(self):
        return self.name.decode("ascii", "replace").rstrip("_ ").rstrip() or self.name.decode("ascii", "replace")

    @property
    def payload(self):
        if not self.ecc:
            return self.raw
        chunks = []
        for i in range(self.blocks):
            buf, _flags = decode_block(self.raw[i * BLOCK : (i + 1) * BLOCK])
            chunks.append(bytes(buf[2:34]))
        return b"".join(chunks)


def check_image(data):
    if len(data) not in SUPPORTED_SIZES:
        raise ValueError(f"Backup RAM image is {len(data)} bytes; expected 8192 or 32768.")
    if data[-0x20:-0x14] != b"SEGA_CD_ROM\x00" or data[-0x10:] != b"RAM_CARTRIDGE___":
        raise ValueError("This file is not a formatted Sega CD backup RAM image.")


def list_saves(data):
    check_image(data)
    top = len(data) - 0x40
    count = repeat_value(data, top + 0x18)
    if count < 0 or count > len(data) // BLOCK:
        raise ValueError("Backup RAM file count is invalid.")
    saves = []
    pos = top - 0x20
    for _ in range(count):
        base = pos & ~0x3F
        buf, flags = decode_block(data[base : base + BLOCK])
        if flags & 8:
            raise ValueError(f"Directory checksum failed at {pos:#x}.")
        off = 2 + ((pos ^ base) >> 1)
        desc = bytes(buf[off : off + 16])
        name = desc[:11]
        ecc = desc[11]
        start = int.from_bytes(desc[12:14], "big")
        blocks = int.from_bytes(desc[14:16], "big")
        if start < 1 or blocks < 1 or (start + blocks) * BLOCK > top:
            raise ValueError(f"Save {name!r} points outside backup RAM.")
        raw = bytes(data[start * BLOCK : (start + blocks) * BLOCK])
        if ecc:
            for i in range(blocks):
                _buf, file_flags = decode_block(raw[i * BLOCK : (i + 1) * BLOCK])
                if file_flags & 8:
                    raise ValueError(f"Save {name!r} has a damaged protected block.")
        saves.append(SaveFile(name, ecc, blocks, raw))
        pos -= 0x20
    return saves


def free_blocks_for(saves, size=BRAM_SIZE):
    used = sum(save.blocks for save in saves)
    return (size // BLOCK) - 3 - used - (len(saves) // 2)


def pack_save(save):
    header = SAVE_MAGIC + save.name + bytes([save.ecc]) + struct.pack(">H", save.blocks)
    return header + save.raw


def unpack_save(data, source=""):
    if len(data) < 22 or data[:8] != SAVE_MAGIC:
        raise ValueError("This file is not an extracted Sega CD save.")
    name = data[8:19]
    ecc = data[19]
    blocks = int.from_bytes(data[20:22], "big")
    raw = data[22:]
    if blocks < 1 or len(raw) != blocks * BLOCK:
        raise ValueError("Extracted save data is incomplete.")
    return SaveFile(name, ecc, blocks, raw, source)


def safe_name(name):
    text = name.decode("ascii", "replace")
    cleaned = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in text).strip("._")
    return cleaned or "SAVE"


def library_versions(library_dir, name):
    """Library files whose stored Sega CD save name matches name."""
    return [(path, save) for path, save in load_library(library_dir) if save.name == name]


def version_path(library_dir, save, as_version=False):
    """Choose a readable filename for a new version of a save.

    The first copy is NAME.scdsave. Later versions are NAME__v002.scdsave,
    NAME__v003.scdsave, and so on. The version suffix is only part of the
    library filename. The save name written back into backup RAM comes from
    the name stored inside the file.
    """
    library_dir = Path(library_dir)
    base = safe_name(save.name)
    candidate = library_dir / f"{base}{SAVE_EXT}"
    if not as_version and not candidate.exists():
        return candidate
    number = 2
    while True:
        candidate = library_dir / f"{base}__v{number:03d}{SAVE_EXT}"
        if not candidate.exists():
            return candidate
        number += 1


def write_library_save(path, save, source):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pack_save(save))
    meta = {
        "save": save.name.decode("ascii", "replace"),
        "source": source,
        "blocks": save.blocks,
        "protected": bool(save.ecc),
    }
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return path


def extract_to_library(image_path, library_dir, decide=None):
    """Separate the saves in a backup into the library.

    A save whose name is not in the library is written as NAME.scdsave.
    If that content is already stored, the existing file is kept.
    If the same save name exists with different content, decide() chooses
    what to do. It receives the incoming save, the existing versions, and
    the source backup name, and returns one of:
      ("replace", path)  overwrite that existing library file
      ("new", None)      keep the existing files and add NAME__vNNN.scdsave
      ("skip", None)     leave the library unchanged for this save
      ("cancel", None)   stop importing the remaining saves
    If decide is omitted, a different version is saved as a new version.
    """
    image_path = Path(image_path)
    library_dir = Path(library_dir)
    library_dir.mkdir(parents=True, exist_ok=True)
    saves = list_saves(image_path.read_bytes())
    result = {"added": [], "replaced": [], "versions": [], "unchanged": [], "skipped": [], "cancelled": False}
    for save in saves:
        blob = pack_save(save)
        existing = library_versions(library_dir, save.name)
        if any(path.read_bytes() == blob for path, _stored in existing):
            result["unchanged"].append(save.display_name)
            continue
        if not existing:
            path = write_library_save(version_path(library_dir, save), save, image_path.name)
            result["added"].append(path)
            continue

        if decide is None:
            choice, target = "new", None
        else:
            choice, target = decide(save, existing, image_path.name)

        if choice == "cancel":
            result["cancelled"] = True
            break
        if choice == "skip":
            result["skipped"].append(save.display_name)
            continue
        if choice == "replace":
            allowed = {path.resolve() for path, _stored in existing}
            target = Path(target)
            if target.resolve() not in allowed:
                raise ValueError(f"Cannot replace {target.name}; it is not an existing version of {save.display_name}.")
            write_library_save(target, save, image_path.name)
            result["replaced"].append(target)
            continue
        if choice == "new":
            path = write_library_save(version_path(library_dir, save, as_version=True), save, image_path.name)
            result["versions"].append(path)
            continue
        raise ValueError(f"Unknown choice for {save.display_name}: {choice}")
    return result


def load_library(library_dir):
    library_dir = Path(library_dir)
    if not library_dir.exists():
        return []
    saves = []
    for path in sorted(library_dir.glob(f"*{SAVE_EXT}")):
        save = unpack_save(path.read_bytes(), source=path.name)
        meta_path = path.with_suffix(".json")
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if meta.get("source"):
                    save.source = f"{meta['source']} / {path.name}"
            except (OSError, json.JSONDecodeError):
                pass
        saves.append((path, save))
    return saves


def empty_image(size=BRAM_SIZE):
    if size not in SUPPORTED_SIZES:
        raise ValueError("Backup RAM size must be 8192 or 32768 bytes.")
    data = bytearray(size)
    data[:BLOCK] = b"\xFF" * BLOCK
    top = size - 0x40
    data[top : top + 11] = b"_" * 11
    data[top + 0x0B : top + 0x10] = bytes([0, 0, 0, 0, 0x40])
    free = (size // BLOCK) - 3
    for i in range(4):
        data[top + 0x10 + i * 2 : top + 0x12 + i * 2] = free.to_bytes(2, "big")
        data[top + 0x18 + i * 2 : top + 0x1A + i * 2] = (0).to_bytes(2, "big")
    data[top + 0x20 : top + 0x40] = b"SEGA_CD_ROM\x00\x01\x00\x00\x00RAM_CARTRIDGE___"
    return data


def write_directory_entry(data, pos, desc):
    base = pos & ~0x3F
    buf, _flags = decode_block(bytes(data[base : base + BLOCK]))
    off = 2 + ((pos ^ base) >> 1)
    buf = bytearray(buf)
    buf[off : off + 16] = desc
    data[base : base + BLOCK] = encode_block(buf)


def build_image(saves, size=BRAM_SIZE):
    if size not in SUPPORTED_SIZES:
        raise ValueError("Backup RAM size must be 8192 or 32768 bytes.")
    names = [save.name for save in saves]
    if len(names) != len(set(names)):
        raise ValueError("Two selected saves have the same name. Keep only one version of each save.")
    free = free_blocks_for(saves, size)
    if free < 0:
        needed = -free
        raise ValueError(f"The selected saves need {needed} more blocks than the selected backup RAM size holds.")

    data = empty_image(size)
    top = size - 0x40
    start = 1
    for index, save in enumerate(saves):
        if len(save.raw) != save.blocks * BLOCK:
            raise ValueError(f"Save {save.display_name} has incomplete data.")
        desc = bytearray(16)
        desc[:11] = save.name
        desc[11] = save.ecc
        desc[12:14] = start.to_bytes(2, "big")
        desc[14:16] = save.blocks.to_bytes(2, "big")
        pos = top - 0x20 - index * 0x20
        write_directory_entry(data, pos, desc)
        data[start * BLOCK : (start + save.blocks) * BLOCK] = save.raw
        start += save.blocks

    for i in range(4):
        data[top + 0x10 + i * 2 : top + 0x12 + i * 2] = free.to_bytes(2, "big")
        data[top + 0x18 + i * 2 : top + 0x1A + i * 2] = len(saves).to_bytes(2, "big")

    rebuilt = list_saves(bytes(data))
    if len(rebuilt) != len(saves):
        raise ValueError("The rebuilt backup RAM directory could not be read back.")
    for original, check in zip(saves, rebuilt):
        if original.name != check.name or original.raw != check.raw or original.ecc != check.ecc:
            raise ValueError(f"Save {original.display_name} did not match after rebuilding.")
    return bytes(data)
