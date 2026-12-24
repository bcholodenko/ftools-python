#!/usr/bin/env python3
"""Run the cluster's own startup code against a graphics VBF, on a PC.

Developer tool. Takes the boot image from JB5T-14C026-FB, places it and your
graphics image in an emulated flash, runs Ford's startup code on an emulated
ARM CPU, and reports whether it accepted and copied the graphics. It covers
the load step only: it does not draw anything.

    pip3 install unicorn
    python3 loader_emulator.py JB5T-14C026-FB.vbf your-graphics.vbf

Only the startup build found in JB5T-14C026-FB is supported, because the
script hooks fixed addresses inside it.
"""
import gzip
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ftools_lib import bootimage
from ftools_lib.vbf import VbfFile
import imagefsunpacker as ifu

RAM, FLASH = 0x40000000, 0x10000000
IFS2_FLASH, IFS3_FLASH = 0x10400000, 0x10E00000
SUPPORTED_STARTUP = "d2a1252c2df80cdbf77b053d65e45ce52ea762e896bc17b91334a3c0e9deed74"

# Addresses inside that startup build
A_OPTION, A_PRINT, A_CRASH = 0x4000049C, 0x4000561C, 0x4000564C
A_UART, A_SPLASH, A_VERBOSE = 0x40008CFC, 0x40002730, 0x4001475C
A_COPY, A_DONE = 0x400073C0, 0x40001168


def startup_hash(app: bytes) -> str:
    base = bootimage.find_startup(app)
    size = struct.unpack_from("<I", app, base + 32)[0]
    return hashlib.sha256(app[base + 0x100:base + size]).hexdigest()


def emulate(app: bytes, graphics: bytes, timeout_s: int = 60) -> dict:
    from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE,
                         UC_HOOK_MEM_UNMAPPED)
    from unicorn import arm_const as arm

    if startup_hash(app) != SUPPORTED_STARTUP:
        raise RuntimeError("this startup build is not supported by the emulator script")
    base = bootimage.find_startup(app)
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.ctl_set_cpu_model(arm.UC_CPU_ARM_926)
    uc.mem_map(RAM, 0x8000000)
    uc.mem_map(FLASH, 0x2000000)
    uc.mem_write(RAM, app[base:])
    uc.mem_write(FLASH, b"\xff" * 0x2000000)
    uc.mem_write(FLASH, app)
    uc.mem_write(IFS3_FLASH, graphics)
    # A minimal stand-in for the gauge application partition.
    ifs2 = bytearray(0x1004)
    ifs2[:7] = b"imagefs"
    struct.pack_into("<I", ifs2, 8, 0x1000)
    struct.pack_into("<I", ifs2, 0x1000, 0x00FF7EEB)
    uc.mem_write(IFS2_FLASH, bytes(ifs2))

    result = {"log": [], "copied": False, "finished": False}
    regs = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)

    def text(addr):
        out = bytes(uc.mem_read(addr, 256))
        return out.split(b"\0")[0].decode("latin-1")

    def ret(value=None):
        if value is not None:
            uc.reg_write(regs[0], value)
        uc.reg_write(arm.UC_ARM_REG_PC, uc.reg_read(arm.UC_ARM_REG_LR))

    def on_code(_uc, addr, _size, _data):
        if addr == A_OPTION:
            uc.mem_write(A_VERBOSE, struct.pack("<I", 4))
        elif addr in (A_PRINT, A_CRASH):
            r = [uc.reg_read(x) for x in regs]
            fmt = text(r[0])
            try:
                msg = fmt % tuple(r[1:1 + fmt.count("%")])
            except (TypeError, ValueError):
                msg = fmt
            result["log"].append(msg.strip())
            if fmt.startswith("graphics-aperture0 start"):
                result["display_start"] = r[1]
            elif fmt.startswith("graphics-aperture0 size"):
                result["display_size"] = r[1]
            ret()
        elif addr == A_UART:
            ret(0x60)
        elif addr == A_SPLASH:
            ret()
        elif addr == A_COPY:
            result["copy"] = tuple(uc.reg_read(x) for x in regs[:3])
        elif addr == A_DONE:
            result["finished"] = True
            uc.emu_stop()

    def on_unmapped(_uc, _access, addr, _size, _value, _data):
        try:
            uc.mem_map(addr & ~0xFFFFF, 0x100000)
            return True
        except UcError:
            return False

    for a in (A_OPTION, A_PRINT, A_CRASH, A_UART, A_SPLASH, A_COPY, A_DONE):
        uc.hook_add(UC_HOOK_CODE, on_code, begin=a, end=a)
    uc.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)
    uc.reg_write(arm.UC_ARM_REG_SP, 0x47000000)
    uc.emu_start(struct.unpack_from("<I", app, base + 12)[0], 0xFFFFFFFF,
                 timeout=timeout_s * 1_000_000)
    if "copy" in result:
        dst, _src, size = result["copy"]
        result["copied"] = bytes(uc.mem_read(dst, size)) == graphics[:size]
    return result


def boot_image_from_vbf(path) -> bytes:
    vbf = VbfFile()
    vbf.open_file(path)
    for i in range(vbf.sections_count()):
        raw = vbf.get_section_raw(i)
        if raw[:2] == b"\x1f\x8b":
            app = gzip.decompress(raw)
            if bootimage.looks_like_bootimage(app):
                return app
    raise RuntimeError(f"no boot image in {path}")


def graphics_from_vbf(path) -> bytes:
    vbf = VbfFile()
    vbf.open_file(path)
    found = ifu.find_imagefs_sections(vbf)
    if len(found) != 1:
        raise RuntimeError(f"expected one graphics image in {path}, found {len(found)}")
    return next(iter(found.values()))[0]


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    r = emulate(boot_image_from_vbf(sys.argv[1]), graphics_from_vbf(sys.argv[2]))
    for line in r["log"]:
        if "ifs3" in line.lower() or "aperture0 s" in line:
            print("  startup:", line)
    ok = r["finished"] and r["copied"]
    print("ACCEPTED: graphics loaded into RAM intact" if ok else "REJECTED: graphics were not loaded")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
