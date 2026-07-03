#!/usr/bin/env python3
"""
vbfsection.py - manual, one-section-at-a-time VBF tools.

Three subcommands, each a faithful port of a separate original FTools-5.0
command-line tool, operating at a different level of a VBF file. Grouped
here because they're naturally used in sequence on the same file (vbf ->
find a section -> imgsection or textsection on that section's raw bytes),
not because they share code.

For the common case - unpack a whole VBF, edit resources, pack it back -
use ftool.py instead; it auto-detects section types and calls the same
underlying logic these subcommands do, without needing you to manually
chain them together. Reach for these subcommands when you want the
original tools' exact one-step-at-a-time behavior, or need to operate on
a section in isolation (e.g. a section blob obtained some other way).

  vbf          Whole-VBF unpack/pack/info. Port of FTools-5.0's VbfEditor.
  imgsection   A raw VBF section-1 (zip+EIF "ImageSection") blob's
               unpack/pack. Port of FTools-5.0's ImgSectionParser.
               Operates on bytes already extracted via `vbf -u`, or found
               via `vbf -I`.
  textsection  A raw VBF text-section blob's unpack/pack. Port of
               FTools-5.0's TextSectionParser.

Usage:
    vbfsection.py vbf -u -i firmware.vbf -o ./exported_dir
    vbfsection.py vbf -p -i ./exported_dir/firmware.vbf_config.json -o ./repacked.vbf
    vbfsection.py vbf -I -i firmware.vbf

    vbfsection.py imgsection -u -i section_1.bin -o ./exported_dir
    vbfsection.py imgsection -p -i ./exported_dir/_config.json -o ./patched.bin

    vbfsection.py textsection -u -i text_section.bin -o ./exported_dir
    vbfsection.py textsection -p -i ./exported_dir/text_section.bin -o ./patched.bin

Note (textsection -p only): -i must point to the ORIGINAL binary template
(the same file that was unpacked), and ui_texts.csv / ui_alerts.csv must
sit in that file's directory - this mirrors the original tool exactly.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ftools_lib.vbf import VbfFile, VbfError
from ftools_lib.image_section import ImageSection
from ftools_lib import text_section as ts
from ftools_lib.utils import read_file


# ═══════════════════════════════════════════════════════════════════════
# vbf subcommand
# ═══════════════════════════════════════════════════════════════════════

def _add_vbf_parser(subparsers):
    p = subparsers.add_parser("vbf", description="Simple console VBF files unpacker/packer",
                              help="whole-VBF unpack/pack/info (port of FTools-5.0's VbfEditor)")
    p.add_argument("-p", "--pack", action="store_true", help="Pack VBF file")
    p.add_argument("-u", "--unpack", action="store_true", help="Unpack VBF file")
    p.add_argument("-I", "--info", action="store_true", help="Show info about VBF file")
    p.add_argument("-i", "--input", help="Input file")
    p.add_argument("input_pos", nargs="?", default=None, help=argparse.SUPPRESS)
    p.add_argument("-o", "--output", default="", help="Output directory")
    p.add_argument("--ignore-crc", action="store_true",
                   help="Continue even if the VBF's stored CRC-32 doesn't match its actual "
                        "content - prints a warning instead of stopping")
    return p


def _run_vbf(args):
    input_path = args.input or args.input_pos
    if not input_path:
        print("Please specify an input file with -i/--input.")
        return 0

    if args.pack:
        vbf = VbfFile()
        try:
            vbf.import_config(input_path)
        except VbfError as e:
            print(f"Error importing config: {e}")
            return 0
        if not args.output:
            print("Please specify an output file with -o/--output.")
            return 0
        try:
            vbf.save_to_file(args.output)
        except VbfError as e:
            print(f"Error saving VBF file: {e}")
        return 0

    if args.unpack:
        vbf = VbfFile()
        try:
            vbf.open_file(input_path, ignore_crc_mismatch=args.ignore_crc)
        except VbfError as e:
            print(f"Error opening VBF file: {e}")
            return 0
        if not args.output:
            print("Please specify an output directory with -o/--output.")
            return 0
        try:
            vbf.export(args.output)
        except VbfError as e:
            print(f"Error exporting VBF file: {e}")
        return 0

    if args.info:
        vbf = VbfFile()
        try:
            vbf.open_file(input_path, ignore_crc_mismatch=args.ignore_crc)
        except VbfError as e:
            print(f"Error opening VBF file: {e}")
            return 0

        sections_count = vbf.sections_count()
        print(f"Found {sections_count} section(s).")

        if sections_count:
            print("  #" + " | " + "   Offset   " + " | " + " Start addr " + " | " + " Length ")

            hex_off = vbf.header_sz()
            for i in range(sections_count):
                info = vbf.get_section_info(i)
                start_addr = info["start_addr"]
                length = info["length"]

                row = (
                    f"{i:>3}"
                    + " | "
                    + " 0x"
                    + f"{hex_off:08x}"
                    + " "
                    + " | "
                    + " 0x"
                    + f"{start_addr:08x}"
                    + " "
                    + " | "
                    + " 0x"
                    + f"{length:08x}"
                    + f" ({length})"
                )
                print(row)

                hex_off += length + 4 + 4 + 2  # uint32 + uint32 + uint16

        return 0

    print("Specify -u/--unpack, -p/--pack, or -I/--info.")
    return 0


# ═══════════════════════════════════════════════════════════════════════
# imgsection subcommand
# ═══════════════════════════════════════════════════════════════════════

def _add_imgsection_parser(subparsers):
    p = subparsers.add_parser(
        "imgsection", description="Ford IPC images extractor",
        help="raw VBF section-1 (zip+EIF) unpack/pack (port of FTools-5.0's ImgSectionParser)",
    )
    p.add_argument("-u", "--unpack", action="store_true",
                    help="Extract resources form image section to destination dir")
    p.add_argument("-p", "--pack", action="store_true", help="Pack image section")
    p.add_argument("-i", "--input", help="Input file")
    p.add_argument("input_pos", nargs="?", default=None, help=argparse.SUPPRESS)
    p.add_argument("-o", "--output", default="", help="Output directory")
    return p


def _run_imgsection(args):
    input_path = args.input or args.input_pos
    if not input_path:
        print("Please specify an input file with -i/--input.", file=sys.stderr)
        return -1

    if not args.output:
        out_path = Path.cwd() / "patched.bin"
    else:
        out_path = Path(args.output)
        if not out_path.is_dir() and not out_path.parent.is_dir():
            print(f"Output directory does not exist: '{out_path.parent}'", file=sys.stderr)
            return -1

    try:
        if args.pack:
            section = ImageSection()
            section.import_config(input_path)
            section.save_to_file(out_path)
        elif args.unpack:
            section = ImageSection()
            section.parse_file(input_path)
            section.export(out_path)
        else:
            print("Specify -u/--unpack or -p/--pack.", file=sys.stderr)
            return -1
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return -1

    return 0


# ═══════════════════════════════════════════════════════════════════════
# textsection subcommand
# ═══════════════════════════════════════════════════════════════════════

def _add_textsection_parser(subparsers):
    p = subparsers.add_parser(
        "textsection", description="Ford IPC text resources extractor",
        help="raw VBF text-section unpack/pack (port of FTools-5.0's TextSectionParser)",
    )
    p.add_argument("-u", "--unpack", action="store_true", help="Extract text resources form to destination dir")
    p.add_argument("-p", "--pack", action="store_true", help="Pack text section")
    p.add_argument("-i", "--input", help="Input file")
    p.add_argument("input_pos", nargs="?", default=None, help=argparse.SUPPRESS)
    p.add_argument("-o", "--output", default="", help="Output directory")
    return p


def _run_textsection(args):
    input_path = args.input or args.input_pos
    if not input_path:
        print("Please specify an input file with -i/--input.", file=sys.stderr)
        return -1
    input_path = Path(input_path)

    out_path = Path(args.output) if args.output else Path.cwd()

    try:
        if args.pack:
            ts.pack(input_path, out_path)
        elif args.unpack:
            ts.unpack(read_file(input_path), out_path)
        else:
            print("Specify -u/--unpack or -p/--pack.", file=sys.stderr)
            return -1
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return -1

    return 0


# ═══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(prog="vbfsection.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="section")
    _add_vbf_parser(subparsers)
    _add_imgsection_parser(subparsers)
    _add_textsection_parser(subparsers)

    args = parser.parse_args()

    if args.section == "vbf":
        return _run_vbf(args)
    elif args.section == "imgsection":
        return _run_imgsection(args)
    elif args.section == "textsection":
        return _run_textsection(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
