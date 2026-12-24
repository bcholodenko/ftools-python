#!/usr/bin/env python3
"""Patch the Mondeo cluster controller firmware (JS7T-14C026-AJB) for an Explorer.

    python3 controller_patch.py list
    python3 controller_patch.py apply JS7T-14C026-AJB.vbf out.vbf --tow --range --hill
    python3 controller_patch.py check some-14C026.vbf

  --tow    light the Tow/Haul telltale. The Mondeo firmware already receives
           the Tow/Haul state and already has a message slot and artwork for
           the light, but nothing connects them. This reuses the diesel "wait
           to start" light's code, with the Explorer's (JB5T-14C026-EB) rule.
           Not for diesel vehicles: that light no longer works.
  --range  distance to empty: use the Explorer's assumed fuel economy,
           7.65 km/L (18 mpg), instead of the Mondeo's 11.90 km/L (28 mpg).

  --hill   show the Hill Descent Control and Off Road Mode messages. The Mondeo
           firmware still receives both states and its gauge app still has the
           messages, but the code between them was removed. This adds it back
           with the Explorer's (JB5T-14C026-EB) rules, in place of the diesel
           particulate filter message. Not for diesel vehicles.

This part drives the real warning lights. Keep the unmodified file at hand.
See FIRMWARE.md for how each change was worked out.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ftools_lib.vbf import VbfFile, VbfError

BASE = 0x8000
CHECKSUM_ADDR = 0x8314
SUPPORTED = {"fc44b5e7b6d0f49183a11c2c9d29555bd91376b39e2f9165fb684a810219f6b4": "JS7T-14C026-AJB"}

# address, original bytes, new bytes, what the new code does
PATCHES = {
    "tow": [
        (0x3F6D0, "482300e3481400c479fe0ce37460063f2a00e637", "300d92d01800c80ce622e8054400440044004400", "only with the ignition on (replaces the diesel check)"),
        (0x3F70A, "1c6873f8", "1c68777e", "read the Tow/Haul message instead"),
        (0x3F70E, "8403", "8e03", "message missing?"),
        (0x3F714, "300873f8", "3008778d", "message invalid?"),
        (0x3F720, "8303", "8503", "mode value"),
        (0x3F726, "4810", "4830", "3 = Tow/Haul"),
        (0x3128C, "1c683414", "1c6830c0", "light on: Tow/Haul slot"),
        (0x3129E, "1c683414", "1c6830c0", "light off: Tow/Haul slot"),
    ],
    "range": [
        (0x639A0, "710004a6", "710002fd", "assumed economy, fallback"),
        (0x639BC, "706004a6", "706002fd", "assumed economy, default"),
    ],
    # Source of the new code: hill_descent.s
    "hill": [
        (0x4244C, "78000415", "7800a0d1", "clear the new code's two bytes of memory at start"),
        (0x4284A, "78000017", "78009cd3", "the same when the messages are reset"),
        (0x4C428,
         "0080d101182106e01d6100207802ff97482300e3481400c479fd3f7b013e481f300d92d000c02230e6042270"
         "e602480f480300c3780008c37460063f7c00003468507404063f7128e000300973d400c0190094ff7d080110"
         "1c6973d4810300c0190094ff7d0801107128e000300973ac00c0190094ff7c0801107405063f1c6973ac8103"
         "00c0190094ff7c0801107406063f30ed919d33a30012480077e3063f2a03e6207483063f2a03e61c74e3063f"
         "2a03e21877c3063f2a03e21374a3063f2a03e21074c3063f2a03e20c77a3063f2203e2034900e8062213e204"
         "4810e80248007403043f23f3e6047003a840e2071c8d91c0833465839334e8071c6d91c083437484067f9343"
         "7100e0091d08abd81c6806d87404043f7801018d7802feae",
         "0080182106f0d501d3f14803780008eb480f2a03e208300d92d02230e6032270e202481f70e8e00030c772f0"
         "48042a0fe622300d919d2a00e21e580772dc2a00e21a7060e00501606c2004035083c52830ad91ae6c254054"
         "7484073f22e4e204308d91afe8082a36e206300d870c2a00e2022404348d91af34cd91ae30ad91b830cd91b5"
         "61e561c62aa4e20365e565c634ad91b834cd91b548104240681001047060e0091c63c294780101fd48042a0f"
         "e61870e8e000300771912a00e212300771a2482422d0e60d484422e0e60a48042300e2074884300d870c2a00"
         "e20248147060e0091c63d164c501c3f1009020f1780101b448005c0d91ae79ff633e44000333030fbbbbbbbb"
         "01000f015555f557222222228888888899999999aaaaaaaa",
         "Hill Descent and Off Road Mode logic (replaces the diesel particulate filter message)"),
    ],
}


class PatchError(RuntimeError):
    pass


def checksum(image: bytes) -> int:
    """Value for CHECKSUM_ADDR: makes all big-endian 32-bit words of the
    image sum to zero. Confirmed on JS7T-14C026-AJB and JB5T-14C026-EB."""
    data = bytearray(image)
    o = CHECKSUM_ADDR - BASE
    data[o:o + 4] = bytes(4)
    return -sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF


def stored_checksum(image: bytes) -> int:
    return struct.unpack_from(">I", image, CHECKSUM_ADDR - BASE)[0]


def split(image: bytes) -> tuple:
    """(stock image, names of the patches in it). Raises PatchError unless the
    image is JS7T-14C026-AJB with nothing but these patches applied."""
    out, names = bytearray(image), []
    for name, edits in PATCHES.items():
        if all(out[a - BASE:a - BASE + len(n) // 2] == bytes.fromhex(n) for a, _, n, _ in edits):
            names.append(name)
            for addr, old, _new, _note in edits:
                out[addr - BASE:addr - BASE + len(old) // 2] = bytes.fromhex(old)
    struct.pack_into(">I", out, CHECKSUM_ADDR - BASE, checksum(out))
    if hashlib.sha256(out).hexdigest() not in SUPPORTED:
        raise PatchError("this is not a stock JS7T-14C026-AJB; nothing was changed")
    return bytes(out), names


def apply(image: bytes, names) -> bytes:
    """Stock image plus exactly the named patches."""
    if len(image) < CHECKSUM_ADDR - BASE + 4:
        raise PatchError("this is not a stock JS7T-14C026-AJB; nothing was changed")
    out = bytearray(split(image)[0])
    for name in names:
        for addr, old, new, _ in PATCHES[name]:
            old, new = bytes.fromhex(old), bytes.fromhex(new)
            o = addr - BASE
            if len(old) != len(new) or out[o:o + len(old)] != old:
                raise PatchError(f"unexpected bytes at 0x{addr:X}; nothing was changed")
            out[o:o + len(new)] = new
    struct.pack_into(">I", out, CHECKSUM_ADDR - BASE, checksum(out))
    return bytes(out)


def is_controller(vbf) -> bool:
    if vbf.sections_count() < 1:
        return False
    info = vbf.get_section_info(0)
    return info["start_addr"] == BASE and info["length"] == 0x100000 - BASE


def open_controller(path):
    vbf = VbfFile()
    vbf.open_file(path)
    if not is_controller(vbf):
        raise PatchError(f"{path} is not a controller firmware file (14C026-A*/-E*)")
    return vbf, vbf.get_section_raw(0)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a = sub.add_parser("apply")
    a.add_argument("vbf")
    a.add_argument("output")
    a.add_argument("--tow", action="store_true")
    a.add_argument("--range", action="store_true")
    a.add_argument("--hill", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("vbf")
    args = p.parse_args()
    try:
        if args.cmd == "list":
            for name, edits in PATCHES.items():
                print(f"{name}:")
                for addr, old, new, note in edits:
                    if len(old) > 40:
                        old, new = f"{len(old) // 2} bytes", f"{len(new) // 2} bytes"
                    print(f"  0x{addr:05X}  {old} -> {new}  {note}")
            return 0
        vbf, image = open_controller(args.vbf)
        if args.cmd == "check":
            good = stored_checksum(image) == checksum(image)
            print(f"internal checksum 0x{stored_checksum(image):08X}: "
                  f"{'correct' if good else 'WRONG - do not flash'}")
            return 0 if good else 1
        names = [n for n in PATCHES if getattr(args, n)]
        if not names:
            raise PatchError("choose at least one of --tow, --range, --hill")
        vbf.replace_section_raw(0, apply(image, names))
        vbf.save_to_file(args.output)
        _, back = open_controller(args.output)
        if stored_checksum(back) != checksum(back):
            raise PatchError("verification of the written file failed")
        print(f"Wrote {args.output} ({', '.join(names)}), checksum 0x{stored_checksum(back):08X}")
        return 0
    except (PatchError, VbfError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
