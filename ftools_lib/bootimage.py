"""Read-only support for the cluster's boot image (part 14C026-F*, member
jade_application.bin): bootloader (IPL) + QNX startup code + a compressed
QNX image filesystem holding the kernel, drivers and flashing tools.

Layout:
    0x00000   IPL
    0x20000   struct startup_header (signature 0x00FF7EEB), startup code
    +startup_size
              the boot image filesystem, compressed in blocks: big-endian u16
              length, then that many bytes of UCL NRV2B; length 0 ends it.

Extraction only. Repacking is deliberately not offered: this part contains
the bootloader, and a bad one can leave the cluster unable to start.
"""
import re
import struct

from .imagefs import STARTUP_SIGNATURE, word_sum

_COMPRESS_MASK = 0x1C
_COMPRESS_UCL = 3 << 2


class BootImageError(RuntimeError):
    pass


def nrv2b_decompress(src: bytes) -> bytes:
    """Decompress one UCL NRV2B (8-bit) block."""
    out = bytearray()
    pos = 0
    bits = 0  # current byte with a marker bit below the unread bits
    last_offset = 1

    def bit():
        nonlocal bits, pos
        if bits & 0x7F:
            bits <<= 1
        else:
            bits = (src[pos] << 1) | 1
            pos += 1
        value = (bits >> 8) & 1
        bits &= 0xFF
        return value

    try:
        while True:
            while bit():
                out.append(src[pos])
                pos += 1
            offset = 1
            while True:
                offset = offset * 2 + bit()
                if bit():
                    break
            if offset == 2:
                offset = last_offset
            else:
                offset = (offset - 3) * 256 + src[pos]
                pos += 1
                if offset == 0xFFFFFFFF:
                    break
                offset += 1
                last_offset = offset
            length = bit()
            length = length * 2 + bit()
            if length == 0:
                length = 1
                while True:
                    length = length * 2 + bit()
                    if bit():
                        break
                length += 2
            if offset > 0xD00:
                length += 1
            start = len(out) - offset
            if start < 0:
                raise BootImageError("corrupt compressed block")
            for k in range(length + 1):
                out.append(out[start + k])
    except IndexError:
        raise BootImageError("truncated compressed block") from None
    if pos != len(src):
        raise BootImageError("trailing data in compressed block")
    return bytes(out)


def find_startup(data: bytes) -> int:
    """Offset of the startup header, or -1."""
    marker = struct.pack("<IH", STARTUP_SIGNATURE, 1)
    for m in re.finditer(re.escape(marker), data):
        if m.start() % 0x100 == 0:
            return m.start()
    return -1


def looks_like_bootimage(data: bytes) -> bool:
    return find_startup(data) >= 0


def parse(data: bytes) -> dict:
    """Returns {"startup_offset", "startup_vaddr", "ram_paddr", "bootargs",
    "imagefs"}; imagefs is the decompressed boot filesystem."""
    base = find_startup(data)
    if base < 0:
        raise BootImageError("no QNX startup header found")
    flags1 = data[base + 6]
    vaddr, _bias, _image_paddr, ram_paddr, _ram_size, startup_size, stored_size, \
        _ifs_paddr, ifs_size = struct.unpack_from("<9I", data, base + 12)
    pos = base + startup_size
    kind = flags1 & _COMPRESS_MASK
    if kind == 0:
        ifs = data[pos:pos + ifs_size]
    elif kind == _COMPRESS_UCL:
        blocks = []
        while True:
            n = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            if n == 0:
                break
            blocks.append(nrv2b_decompress(data[pos:pos + n]))
            pos += n
        ifs = b"".join(blocks)
    else:
        raise BootImageError(f"unsupported compression type {kind >> 2}")
    if len(ifs) != ifs_size:
        raise BootImageError(f"boot filesystem is {len(ifs)} bytes, header says {ifs_size}")
    if word_sum(ifs[:struct.unpack_from('<I', ifs, 8)[0]]) != 0:
        raise BootImageError("boot filesystem checksum is wrong")
    args = []
    m = re.search(rb"startup-[\w-]+\0(?:-[^\0]+\0)*", data[base:base + startup_size])
    if m:
        args = [a.decode("latin-1") for a in m.group().split(b"\0") if a]
    return {"startup_offset": base, "startup_vaddr": vaddr, "ram_paddr": ram_paddr,
            "stored_size": stored_size, "bootargs": args, "imagefs": ifs}
