#!/usr/bin/env python3
"""
imgconvert.py - single-file image converters for IPC bitmap resources.

Three subcommands, each a self-contained converter for a different image
format this project deals with. They don't share a format or a workflow -
grouped here only because each is a small, standalone "convert one file"
tool, so it's one script to remember instead of three.

  ddb   .ddb <-> PNG, for graphics-VBF/EXE-VBF bitmap resources (this
        project's own new format support - see ftools_lib/ddb.py).
        Round-trips byte-for-byte. Requires a donor .ddb to pack (-P),
        since a .ddb's header carries format/dimension metadata a PNG
        doesn't - point -d at the original file being replaced.

  eif   Ford EBD.EIF <-> BMP. Port of FTools-5.0's EifViewer
        ("eifconverter"). Used by ftool.py automatically for VBF section-1
        image resources; this subcommand is for standalone EIF work
        outside a full unpack/pack cycle.

  bmp   PNG -> 16-bit BMP (A1R5G5B5), standalone - no donor file and no
        VBF involved. Produces exactly the format community IPC
        customization guides ask for when uploading custom background
        templates or base+mask bitmaps directly (as opposed to going
        through this project's own .ddb/VBF pipeline).

Usage:
    imgconvert.py ddb -U -i image.ddb -o image.png
    imgconvert.py ddb -P -i edited.png -d image.ddb -o new.ddb

    imgconvert.py eif -U -i image.eif -o image.bmp
    imgconvert.py eif -P -d 16 -i image.bmp -o image.eif
    imgconvert.py eif -B -i ./bmp_dir -o ./eif_dir

    imgconvert.py bmp input.png output.bmp
    imgconvert.py bmp input.png output.bmp --no-alpha --no-dither
"""

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from PIL import Image
except ImportError:
    sys.exit("This tool requires Pillow: pip install Pillow")

from ftools_lib import ddb as ddbmod
from ftools_lib import eif as eifmod
from ftools_lib.ddb import dither_rgb_to_5bit
from ftools_lib.utils import read_file


# ═══════════════════════════════════════════════════════════════════════
# ddb subcommand
# ═══════════════════════════════════════════════════════════════════════

def _add_ddb_parser(subparsers):
    p = subparsers.add_parser("ddb", description=".ddb <-> PNG converter",
                              help=".ddb <-> PNG (this project's own bitmap format)")
    p.add_argument("-P", "--pack", action="store_true", help="Pack a PNG back into .ddb format")
    p.add_argument("-U", "--unpack", action="store_true", help="Unpack a .ddb file to PNG")
    p.add_argument("-i", "--input", help="Input file (.ddb for -U, .png for -P)")
    p.add_argument("input_pos", nargs="?", default=None, help=argparse.SUPPRESS)
    p.add_argument("-o", "--output", help="Output file")
    p.add_argument(
        "-d", "--donor",
        help="(required for -P) the original .ddb file this PNG came from",
    )
    p.add_argument(
        "--no-dither", action="store_true",
        help="Disable Floyd-Steinberg dithering when packing (-P); results in visible "
             "color banding on gradients but matches the literal nearest 5-bit level.",
    )
    p.add_argument(
        "--efs", action="store_true",
        help="This .ddb came from an EXE-VBF's efs.bin container (extracted via "
             "ftools_lib.efs.EfsFs), not a graphics-VBF's bitmaps.bin imagefs - uses "
             "the different realWidth rounding rule efs.bin files need. Without this "
             "flag, efs.bin-sourced files will very likely round-trip with corrupted "
             "pixel data, since the row stride assumption is wrong for them. Make sure "
             "-i/-d keeps the file's real original name (or close to it) when using "
             "this flag - it doubles as the lookup key for two known named exceptions "
             "to the realWidth rule (see ftools_lib/ddb.py's _EFS_REALWIDTH_OVERRIDES).",
    )
    return p


def _run_ddb(args):
    input_path = args.input or args.input_pos
    if not input_path:
        print("Please specify an input file with -i/--input.")
        return 0
    input_path = Path(input_path)
    width_convention = "efs" if args.efs else "bitmaps"

    try:
        if args.unpack:
            out_path = Path(args.output) if args.output else input_path.with_suffix(".png")
            data = read_file(input_path)
            ddbmod.ddb_to_png_file(data, out_path, context=str(input_path),
                                   width_convention=width_convention)
            print(f"Wrote {out_path}")

        elif args.pack:
            if not args.donor:
                print("Packing requires -d/--donor (the original .ddb this PNG came from).")
                return 0
            out_path = Path(args.output) if args.output else Path(args.donor)
            ddbmod.png_file_to_ddb_file(input_path, Path(args.donor), out_path,
                                        dither=not args.no_dither,
                                        width_convention=width_convention)
            print(f"Wrote {out_path}")

        else:
            print("Specify -U/--unpack or -P/--pack.")

    except ddbmod.DdbError as e:
        print(f"Error: {e}")
        return -1
    except OSError as e:
        print(f"File error: {e}")
        return -1

    return 0


# ═══════════════════════════════════════════════════════════════════════
# eif subcommand
# ═══════════════════════════════════════════════════════════════════════

def _add_eif_parser(subparsers):
    p = subparsers.add_parser("eif", description="Ford EBD.EIF converter",
                              help="Ford EBD.EIF <-> BMP (port of FTools-5.0's EifViewer)")
    p.add_argument("-P", "--pack", action="store_true", help="Pack EIF file")
    p.add_argument("-U", "--unpack", action="store_true", help="Unpack EIF file")
    p.add_argument("-B", "--bulk", action="store_true", help="Bulk mode. Create shared palette for images set")
    p.add_argument("-d", "--depth", type=int, default=0, help="Output Eif type 8/16/32")
    p.add_argument("-i", "--input", help="Input file")
    p.add_argument("input_pos", nargs="?", default=None, help=argparse.SUPPRESS)
    p.add_argument("-o", "--output", help="Output file")
    p.add_argument("-s", "--scheme", help="(optional) Use external palette when unpack and pack")
    return p


def _run_eif(args):
    input_path = args.input or args.input_pos
    if not input_path:
        print("Please specify an input file with -i/--input.")
        return 0
    input_path = Path(input_path)

    palette_path = Path(args.scheme) if args.scheme else None

    if args.output:
        out_path = Path(args.output)
    else:
        out_path = input_path
        if input_path.is_file():
            out_path = out_path.with_suffix(".bmp" if args.unpack else ".eif")

    try:
        if args.bulk:
            eifmod.bulk_pack(input_path, out_path)

        elif args.unpack:
            eif_data = read_file(input_path)
            eifmod.eif_to_bmp_file(eif_data, out_path, palette_path=palette_path, store_palette=True)

        elif args.pack:
            if args.depth not in (8, 16, 32):
                print("Invalid color depth: must be 8, 16, or 32.")
                return 0
            eifmod.bmp_file_to_eif_file(input_path, args.depth, out_path, palette_path=palette_path)

        else:
            print("Specify -U/--unpack, -P/--pack, or -B/--bulk.")

    except RuntimeError as e:
        print(f"Error: {e}")
        return -1
    except OSError as e:
        print(f"File error: {e}")
        return -1

    return 0


# ═══════════════════════════════════════════════════════════════════════
# bmp subcommand
# ═══════════════════════════════════════════════════════════════════════

def png_to_a1r5g5b5_pixels(img: "Image.Image", force_opaque: bool = False, dither: bool = True) -> bytes:
    """Returns raw top-down 16-bit-per-pixel A1R5G5B5 pixel data.

    Uses the exact same Floyd-Steinberg dithering as ftools_lib.ddb's
    encode_ddb() (imported from there, not reimplemented here), so a
    .ddb and a BMP produced from the same source image are quantized
    identically.
    """
    img = img.convert("RGBA")
    w, h = img.size
    rgba = img.tobytes()

    out = bytearray(w * h * 2)
    if dither:
        planes = dither_rgb_to_5bit(rgba, w, h)
        for i in range(w * h):
            r5, g5, b5 = planes[i]
            a = 255 if force_opaque else rgba[i * 4 + 3]
            word = (r5 << 10) | (g5 << 5) | b5
            if a >= 0x80:
                word |= 0x8000
            struct.pack_into("<H", out, i * 2, word)
    else:
        for i in range(w * h):
            o = i * 4
            r, g, b = rgba[o], rgba[o + 1], rgba[o + 2]
            a = 255 if force_opaque else rgba[o + 3]
            r5 = max(0, min(31, int(r * 31 / 255 + 0.5)))
            g5 = max(0, min(31, int(g * 31 / 255 + 0.5)))
            b5 = max(0, min(31, int(b * 31 / 255 + 0.5)))
            word = (r5 << 10) | (g5 << 5) | b5
            if a >= 0x80:
                word |= 0x8000
            struct.pack_into("<H", out, i * 2, word)
    return bytes(out)


def write_bmp_16bit_a1r5g5b5(pixels_top_down: bytes, width: int, height: int, out_path) -> None:
    """Writes a standard BITMAPINFOHEADER BMP, 16 bits/pixel, BI_BITFIELDS
    compression with explicit R/G/B masks (0x7C00/0x03E0/0x001F) - the
    common "16-bit X1R5G5B5 / A1R5G5B5" BMP variant Photoshop/GIMP export
    and the community tooling expects. Rows are stored bottom-up per the
    BMP spec (each row padded to a multiple of 4 bytes).
    """
    row_bytes_unpadded = width * 2
    row_stride = (row_bytes_unpadded + 3) & ~3
    pad = row_stride - row_bytes_unpadded

    # flip top-down -> bottom-up, and pad each row
    rows = []
    for y in range(height - 1, -1, -1):
        row = pixels_top_down[y * row_bytes_unpadded:(y + 1) * row_bytes_unpadded]
        rows.append(row + b"\x00" * pad)
    pixel_data = b"".join(rows)

    DIB_HEADER_SIZE = 40
    MASKS_SIZE = 12  # 3 DWORDs: R, G, B (BI_BITFIELDS)
    pixel_data_offset = 14 + DIB_HEADER_SIZE + MASKS_SIZE
    file_size = pixel_data_offset + len(pixel_data)

    file_header = b"BM" + struct.pack("<IHHI", file_size, 0, 0, pixel_data_offset)

    dib_header = struct.pack(
        "<IiiHHIIiiII",
        DIB_HEADER_SIZE,  # biSize
        width,            # biWidth
        height,           # biHeight (positive = bottom-up)
        1,                # biPlanes
        16,               # biBitCount
        3,                # biCompression = BI_BITFIELDS
        len(pixel_data),  # biSizeImage
        0, 0,             # biXPelsPerMeter, biYPelsPerMeter
        0,                # biClrUsed
        0,                # biClrImportant
    )
    masks = struct.pack("<III", 0x7C00, 0x03E0, 0x001F)  # R, G, B

    Path(out_path).write_bytes(file_header + dib_header + masks + pixel_data)


def _add_bmp_parser(subparsers):
    p = subparsers.add_parser(
        "bmp",
        description="PNG -> 16-bit BMP (A1R5G5B5) converter with dithering, for direct "
                     "upload workflows that don't go through this project's .ddb/VBF pipeline "
                     "at all - no donor file needed.",
        help="PNG -> 16-bit BMP (A1R5G5B5), for direct community-tool upload (no donor/VBF)",
    )
    p.add_argument("input_png", type=Path)
    p.add_argument("output_bmp", type=Path)
    p.add_argument("--no-alpha", action="store_true",
                   help="Force every pixel fully opaque, ignoring the PNG's alpha channel "
                        "(use for base/background bitmaps; omit this for _mask files - "
                        "those should be saved as 8-bit grayscale separately, not via this tool)")
    p.add_argument("--no-dither", action="store_true",
                   help="Disable Floyd-Steinberg dithering (results in visible color banding on gradients).")
    return p


def _run_bmp(args):
    img = Image.open(args.input_png)
    w, h = img.size
    pixels = png_to_a1r5g5b5_pixels(img, force_opaque=args.no_alpha, dither=not args.no_dither)
    write_bmp_16bit_a1r5g5b5(pixels, w, h, args.output_bmp)
    print(f"Wrote {args.output_bmp} ({w}x{h}, 16-bit A1R5G5B5, "
          f"{'opaque' if args.no_alpha else 'with alpha'}, "
          f"{'nearest-neighbor' if args.no_dither else 'dithered'})")
    return 0


# ═══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(prog="imgconvert.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="format")
    _add_ddb_parser(subparsers)
    _add_eif_parser(subparsers)
    _add_bmp_parser(subparsers)

    args = parser.parse_args()

    if args.format == "ddb":
        return _run_ddb(args)
    elif args.format == "eif":
        return _run_eif(args)
    elif args.format == "bmp":
        return _run_bmp(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
