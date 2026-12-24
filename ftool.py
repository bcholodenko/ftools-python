#!/usr/bin/env python3
"""
ftool.py - Master Ford/Volvo IPC firmware workspace tool.

Unpacks a .vbf firmware file into an editable workspace directory, or
repacks a previously-unpacked workspace back into a patched .vbf.

Every sub-format (imagefs, ImageSection text/EIF resources, .ddb bitmaps) is
handled automatically based on what is detected inside the VBF -- no manual
tool-chaining required. (The same underlying logic is also available as
standalone single-format tools -- see imagefsunpacker.py, imgunpacker.py,
vbfsection.py, and imgconvert.py -- for working on one section or file at a
time instead of a whole VBF.)

Usage:
    ftool.py unpack firmware.vbf ./workspace/
    ftool.py pack   ./workspace/ patched.vbf
    ftool.py check  patched.vbf
    ftool.py repair broken.vbf fixed.vbf
    ftool.py fixsum stale.vbf fixed.vbf
    ftool.py explorer ./js7t-files/ ./explorer-files/

Workspace layout after unpack
──────────────────────────────
  workspace/
    manifest.json                  ← roundtrip bookkeeping (do not edit)
    section_NN_<type>/             ← one directory per non-trivial section
      <type-specific contents>     ← see below per type

Section types detected and what gets unpacked:

  imagefs  (gzip+tar wrapped or raw QNX imagefs blob)
    files/                         ← all imagefs files laid out as real paths
      images/variant/.../foo.ddb   ← original .ddb (always kept for roundtrip)
      images/variant/.../foo.png   ← decoded PNG for editing
    imagefs_config.json            ← imagefs metadata (required by pack)
    wrapping.json                  ← gzip+tar wrapper metadata (required by pack)

  imgsection  (FTools ImageSection zip+EIF blob, typically section 1)
    bmp/                           ← all images as editable .bmp files
    eif/                           ← original .eif files (kept for roundtrip)
    ttf/                           ← font files
    header_lines.csv               ← image header records
    export_list.csv                ← image index/name/depth/palette catalogue
    custom/                        ← drop replacement .bmp/.ttf files here

  textsection  (Ford text-string binary blob)
    text_section.bin               ← original binary (required as pack template)
    ui_texts.csv                   ← editable UI strings
    ui_alerts.csv                  ← editable alert strings

  raw  (anything not recognised above)
    data.bin                       ← verbatim binary dump

Editing workflow:
  - imagefs .ddb files: edit the .png; pack compares its pixels with what was
    unpacked and re-encodes it if they differ. Untouched files keep their
    original .ddb bytes.
  - imgsection images: drop replacement .bmp/.ttf into custom/; pack picks
    them up from there (same as imgunpacker.py's workflow).
  - textsection: edit ui_texts.csv / ui_alerts.csv in-place.
  - raw / unknown: edit data.bin in-place.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

# ── locate the ftools_lib package next to this script ─────────────────────────
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ftools_lib.vbf import VbfFile, VbfError
from ftools_lib.imagefs import ImageFs, ImageFsError, MAX_LOADABLE_SIZE, PROGRAM_ALIGN, check_loadable, refresh_checksum
from ftools_lib import bootimage
from ftools_lib.image_section import ImageSection
from ftools_lib.text_section import STRUCT_SIZE as _TEXT_SECTION_STRUCT_SIZE
from ftools_lib import text_section as ts
from ftools_lib import ddb as ddbmod
from ftools_lib.utils import read_file, write_file
import controller_patch as _ctrl
import imagefsunpacker as _ifsmod
import ftools_lib.img_unpacker as _imgmod


# ═══════════════════════════════════════════════════════════════════════════════
# Section type detection
# ═══════════════════════════════════════════════════════════════════════════════

def _detect_section_type(raw: bytes) -> str:
    """Return a string tag for the content type of a VBF section's raw bytes."""
    if len(raw) < 4:
        return "raw"
    # QNX imagefs (raw)
    if ImageFs.looks_like_imagefs(raw):
        return "imagefs"
    # gzip — might wrap an imagefs (gzip+tar) or something else
    if raw[:2] == b"\x1f\x8b":
        result = _ifsmod._try_unwrap_gzip_tar(raw)
        if result is not None:
            return "imagefs"
        try:
            if bootimage.looks_like_bootimage(gzip.decompress(raw)):
                return "bootimage"
        except (OSError, EOFError):
            pass
    # FTools ImageSection: starts with a specific header validated by parse()
    try:
        sec = ImageSection()
        sec.parse(raw)
        return "imgsection"
    except Exception:
        pass
    # Ford text section: recognised purely by size
    if len(raw) == _TEXT_SECTION_STRUCT_SIZE:
        return "textsection"
    return "raw"


# ═══════════════════════════════════════════════════════════════════════════════
# Per-type unpack helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _is_ddb(name: str) -> bool:
    return name.endswith(".ddb") or ".ddb.dup" in name


def _png_for(ddb_path: Path) -> Path:
    """foo.ddb -> foo.png, foo.ddb.dup2 -> foo.dup2.png"""
    stem, _, suffix = ddb_path.name.partition(".ddb")
    return ddb_path.with_name(stem + suffix + ".png")


def _pixel_hash(width: int, height: int, rgba: bytes) -> str:
    return hashlib.sha256(struct.pack("<II", width, height) + rgba).hexdigest()


def _read_png(path: Path) -> tuple:
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGBA")
        return im.width, im.height, im.tobytes()


def _unpack_imagefs(section_idx: int, raw: bytes, section_dir: Path, verbose: bool) -> dict:
    """Unpack a QNX imagefs section (raw or gzip+tar wrapped).
    Returns the per-section manifest entry dict."""
    result = _ifsmod._try_unwrap_gzip_tar(raw)
    if result is not None:
        imagefs_bytes, wrap_info = result
    else:
        imagefs_bytes, wrap_info = raw, None

    ifs = ImageFs()
    ifs.parse(imagefs_bytes)
    ifs.export(section_dir)  # writes imagefs_config.json + all files under files/

    wrap_path = section_dir / "wrapping.json"
    with open(wrap_path, "w") as f:
        json.dump({"section_index": section_idx, "wrap": wrap_info}, f, indent=2)

    # Convert supported .ddb files to .png alongside the originals, and record
    # each one's pixels so pack can tell which were edited. (File times are not
    # used: they don't survive zip files, git or many editors.)
    ddb_converted = 0
    ddb_skipped = 0
    png_index = {}
    duplicates = []
    files_dir = section_dir / "files"
    for ddb_path in sorted(p for p in files_dir.rglob("*") if _is_ddb(p.name)):
        ddb_data = read_file(ddb_path)
        try:
            decoded = ddbmod.decode_ddb(ddb_data, context=ddb_path.name)
        except ddbmod.DdbError as e:
            if verbose:
                print(f"    WARNING: could not decode {ddb_path.name}: {e}")
            ddb_skipped += 1
            continue
        png_path = _png_for(ddb_path)
        ddbmod.ddb_to_png_file(ddb_data, png_path, context=str(ddb_path))
        png_index[png_path.relative_to(files_dir).as_posix()] = {
            "ddb": ddb_path.relative_to(files_dir).as_posix(),
            "pixels": _pixel_hash(decoded["width"], decoded["height"], decoded["rgba"]),
        }
        ddb_converted += 1
        if ".ddb.dup" in ddb_path.name:
            duplicates.append(png_path.relative_to(files_dir).as_posix())
    with open(section_dir / "png_index.json", "w") as f:
        json.dump(png_index, f, indent=1)

    kind = "gzip+tar+imagefs" if wrap_info else "imagefs"
    n_files = len(ifs.list_files())
    print(f"  section {section_idx:2d}  [{kind}]  {n_files} files, "
          f"{ddb_converted} .ddb→.png, {ddb_skipped} .ddb unsupported")
    for name in duplicates:
        print(f"    NOTE: {name} is a second, different image stored under the same name; "
              f"edit it as well as the one without '.dup'")

    return {
        "section_index": section_idx,
        "type": "imagefs",
        "dir": section_dir.name,
    }


def _unpack_imgsection(section_idx: int, raw: bytes, section_dir: Path,
                       vbf_path: Path, verbose: bool) -> dict:
    """Unpack an FTools ImageSection (zip+EIF blob).  Delegates to the
    existing img_unpacker library (which itself opens the VBF), so we just
    point it at the right paths."""
    # img_unpacker.unpack_img() wants (vbf_path, out_dir); it always reads
    # section index 1 from the VBF.  Since the master tool calls this for
    # whichever section is the imgsection, we use the same approach but
    # delegate knowing the section may not be index 1.  For now we call the
    # library directly and replicate the minimal logic to avoid hard-coding
    # "section 1".
    section_dir.mkdir(parents=True, exist_ok=True)

    img_sec = ImageSection()
    img_sec.parse(raw)
    ImageSection.header_to_csv(img_sec.header_data, section_dir / "header_lines.csv")

    eifs_path = section_dir / "eif"
    bmps_path = section_dir / "bmp"
    ttf_path  = section_dir / "ttf"
    custom_path = section_dir / "custom"
    for p in (eifs_path, bmps_path, ttf_path, custom_path):
        p.mkdir(parents=True, exist_ok=True)

    import ftools_lib.eif as eifmod
    from ftools_lib.crc import crc16_ccitt_false
    _EIF_HEADER_FMT = "<7sBIHH"

    export_rows = []
    zip_items = img_sec.get_items_count("zip")
    for i in range(zip_items):
        eif_data, eif_name = _imgmod.get_eif_from_img_section(img_sec, i)
        write_file(eifs_path / eif_name, eif_data)
        bmp_path = (bmps_path / eif_name).with_suffix(".bmp")
        eifmod.eif_to_bmp_file(eif_data, bmp_path)
        _sig, eif_type, _length, width, height = struct.unpack_from(_EIF_HEADER_FMT, eif_data, 0)
        crc_str = "0"
        if eif_type == eifmod.EIF_TYPE_MULTICOLOR:
            palette = eif_data[16:16 + 768]
            crc_str = f"{crc16_ccitt_false(palette):04X}"
        depth = eifmod.eif_type_to_depth(eif_type)
        export_rows.append((i, eif_name, depth, crc_str, width, height))

    ttf_items = img_sec.get_items_count("ttf")
    for i in range(ttf_items):
        item_bin = img_sec.get_item_data("ttf", i)
        write_file(ttf_path / f"{i}.ttf", item_bin)
        export_rows.append((i, f"{i}.ttf", 0, "0", 0, 0))

    export_list_path = section_dir / "export_list.csv"
    with open(export_list_path, "w", newline="") as f:
        f.write("Idx,Name,Depth,palette_crc16,Width,Height\n")
        for row in export_rows:
            f.write(",".join(str(v) for v in row) + "\n")

    print(f"  section {section_idx:2d}  [imgsection]  "
          f"{zip_items} images, {ttf_items} fonts → {section_dir.name}/")

    return {
        "section_index": section_idx,
        "type": "imgsection",
        "dir": section_dir.name,
    }


def _unpack_textsection(section_idx: int, raw: bytes, section_dir: Path,
                        verbose: bool) -> dict:
    section_dir.mkdir(parents=True, exist_ok=True)
    # Keep original binary so pack can use it as a template
    bin_path = section_dir / "text_section.bin"
    write_file(bin_path, raw)
    ts.unpack(raw, section_dir)
    print(f"  section {section_idx:2d}  [textsection]  "
          f"ui_texts.csv + ui_alerts.csv → {section_dir.name}/")
    return {
        "section_index": section_idx,
        "type": "textsection",
        "dir": section_dir.name,
    }


def _unpack_bootimage(section_idx: int, raw: bytes, section_dir: Path) -> dict:
    """Boot image: dumped raw for pack, plus a read-only extraction."""
    entry = _unpack_raw(section_idx, raw, section_dir)
    info = bootimage.parse(gzip.decompress(raw))
    ifs = ImageFs()
    ifs.parse(info.pop("imagefs"))
    ifs.export(section_dir / "extracted")
    with open(section_dir / "extracted" / "startup.json", "w") as f:
        json.dump(info, f, indent=2)
    print(f"              boot filesystem: {len(ifs.list_files())} files → "
          f"{section_dir.name}/extracted/  (read-only; edits there are not packed)")
    print(f"              startup command: {' '.join(info['bootargs'])}")
    return entry


def _unpack_raw(section_idx: int, raw: bytes, section_dir: Path) -> dict:
    section_dir.mkdir(parents=True, exist_ok=True)
    write_file(section_dir / "data.bin", raw)
    info_str = f"{len(raw)} bytes"
    print(f"  section {section_idx:2d}  [raw]  {info_str} → {section_dir.name}/data.bin")
    return {
        "section_index": section_idx,
        "type": "raw",
        "dir": section_dir.name,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Per-type pack helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _pack_imagefs(entry: dict, workspace: Path, vbf: VbfFile, dither: bool = True) -> None:
    """Repack an imagefs section, converting any edited .png files back to
    .ddb first. Files without a corresponding .png, or with an unsupported
    .ddb, pass through unchanged."""
    section_idx = entry["section_index"]
    section_dir = workspace / entry["dir"]
    files_dir = section_dir / "files"

    # Reload the wrapping metadata
    with open(section_dir / "wrapping.json") as f:
        wrapping = json.load(f)
    wrap_info = wrapping["wrap"]

    # Filename patterns the reference community tooling for this firmware
    # family explicitly refuses to let you resize/replace via its own
    # single-file editor (it requires its own special-cased workflow for
    # these instead) - usually because the file is one of a positioned/paired
    # set, or is itself a regular background/template piece. Resizing one
    # of these through the generic PNG-edit path below still works
    # mechanically, but is more likely to need the position/pairing
    # accounted for by hand than an ordinary icon would.
    _RESIZE_CAUTION_PATTERNS = (
        "cut", "pointer", "tab_", "message_center.ddb", "tray",
        "_on.ddb", "_off.ddb", "popups", "scale.ddb",
    )

    ifs = ImageFs()
    ifs.import_config(section_dir / "imagefs_config.json")

    index_path = section_dir / "png_index.json"
    png_index = None
    if index_path.exists():
        with open(index_path) as f:
            png_index = json.load(f)
    else:
        print("    NOTE: this workspace was unpacked by an older version, which only recorded "
              "file times. PNGs older than their .ddb are treated as unedited.")

    # Encode edited PNGs into the in-memory image. The .ddb files on disk stay
    # as unpacked, so packing twice always starts from the original.
    failures = []
    known_pngs = set()
    for entry_ in ifs.entries:
        if entry_.kind != "file" or not _is_ddb(entry_.path) or entry_.disk_rel is None:
            continue
        ddb_path = section_dir / entry_.disk_rel
        png_path = _png_for(ddb_path)
        known_pngs.add(png_path)
        if not png_path.exists():
            continue
        try:
            width, height, rgba = _read_png(png_path)
        except OSError as e:
            failures.append(f"{png_path.name}: {e}")
            continue
        if png_index is not None:
            record = png_index.get(png_path.relative_to(files_dir).as_posix())
            if record and record["pixels"] == _pixel_hash(width, height, rgba):
                continue
        elif png_path.stat().st_mtime <= ddb_path.stat().st_mtime:
            continue
        try:
            old = ddbmod.decode_ddb(entry_.data, context=ddb_path.name)
            if (width, height) != (old["width"], old["height"]) and \
                    any(p in ddb_path.name for p in _RESIZE_CAUTION_PATTERNS):
                print(f"    NOTE: {ddb_path.name} matches a filename pattern that's often part of "
                      f"a positioned or paired set ({old['width']}x{old['height']} -> {width}x{height})"
                      f" - double-check anything else that's meant to line up with it.")
            entry_.data = ddbmod.encode_ddb(entry_.data, rgba, width, height,
                                            context=ddb_path.name, dither=dither)
            print(f"    re-encoded {ddb_path.name} from .png")
        except ddbmod.DdbError as e:
            failures.append(f"{png_path.name}: {e}")
    for png_path in sorted(set(files_dir.rglob("*.png")) - known_pngs):
        print(f"    WARNING: {png_path.name} has no matching .ddb — skipping")
    if failures:
        raise ImageFsError("these edited images could not be encoded, nothing was written:\n    "
                           + "\n    ".join(failures))

    original_raw = vbf.get_section_raw(section_idx)
    original_result = _ifsmod._try_unwrap_gzip_tar(original_raw)
    if original_result is not None:
        original_imagefs_bytes, _ = original_result
    elif ImageFs.looks_like_imagefs(original_raw):
        original_imagefs_bytes = original_raw
    else:
        original_imagefs_bytes = None

    unchanged = False
    if original_imagefs_bytes is not None:
        orig_ifs = ImageFs()
        orig_ifs.parse(original_imagefs_bytes)
        unchanged = (_ifsmod._entries_equal(orig_ifs.entries, ifs.entries)
                     and not check_loadable(original_imagefs_bytes)[0])

    if unchanged:
        # Content is byte-identical to original — keep original compressed bytes.
        # This handles both "no PNGs touched" and "PNGs re-encoded losslessly".
        print(f"  section {section_idx:2d}  [imagefs]  unchanged — keeping original bytes")
        return

    imagefs_bytes = _ifsmod.build_checked(ifs)
    size = len(imagefs_bytes) - 4
    print(f"    graphics image: {size:,} bytes, {MAX_LOADABLE_SIZE - size:,} below the cluster's limit")

    if wrap_info is None:
        new_section_bytes = imagefs_bytes
    else:
        new_section_bytes = _ifsmod._rewrap_gzip_tar(imagefs_bytes, wrap_info)
    print(f"  section {section_idx:2d}  [imagefs]  repacked ({len(new_section_bytes):,} bytes)")
    vbf.replace_section_raw(section_idx, new_section_bytes)


def _pack_imgsection(entry: dict, workspace: Path, vbf: VbfFile) -> None:
    """Repack an ImageSection by invoking the img_unpacker library's
    repack_resources() exactly as imgunpacker.py does."""
    section_idx = entry["section_index"]
    section_dir = workspace / entry["dir"]

    raw = vbf.get_section_raw(section_idx)
    img_sec = ImageSection()
    img_sec.parse(raw)
    img_sec.header_data = ImageSection.header_from_csv(section_dir / "header_lines.csv")

    export_list_path = section_dir / "export_list.csv"
    csv_rows = _imgmod.read_csv(export_list_path)

    custom_dir = section_dir / "custom"
    has_custom = any(custom_dir.iterdir()) if custom_dir.exists() else False
    if not has_custom:
        print(f"  section {section_idx:2d}  [imgsection]  no files in custom/ — keeping original")
        return

    _imgmod.repack_resources(export_list_path, img_sec, csv_rows)
    new_raw = img_sec.save_to_vector()
    vbf.replace_section_raw(section_idx, new_raw)
    print(f"  section {section_idx:2d}  [imgsection]  repacked ({len(new_raw):,} bytes)")


def _pack_textsection(entry: dict, workspace: Path, vbf: VbfFile) -> None:
    section_idx = entry["section_index"]
    section_dir = workspace / entry["dir"]
    bin_path = section_dir / "text_section.bin"
    out_path = section_dir / "text_section_packed.bin"
    ts.pack(bin_path, out_path)
    new_raw = read_file(out_path)
    vbf.replace_section_raw(section_idx, new_raw)
    print(f"  section {section_idx:2d}  [textsection]  repacked ({len(new_raw):,} bytes)")


def _pack_raw(entry: dict, workspace: Path, vbf: VbfFile) -> None:
    section_idx = entry["section_index"]
    section_dir = workspace / entry["dir"]
    data_path = section_dir / "data.bin"
    raw = read_file(data_path)
    original = vbf.get_section_raw(section_idx)
    if raw == original:
        print(f"  section {section_idx:2d}  [raw]  unchanged")
        return
    vbf.replace_section_raw(section_idx, raw)
    print(f"  section {section_idx:2d}  [raw]  updated ({len(raw):,} bytes)")


# ═══════════════════════════════════════════════════════════════════════════════
# Main commands: unpack / pack
# ═══════════════════════════════════════════════════════════════════════════════

def cmd_unpack(vbf_path: Path, workspace: Path, verbose: bool, ignore_crc: bool = False) -> int:
    print(f"Opening {vbf_path.name} …")
    vbf = VbfFile()
    try:
        vbf.open_file(vbf_path, ignore_crc_mismatch=ignore_crc)
    except VbfError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    n = vbf.sections_count()
    print(f"  {n} sections found")

    if workspace.exists() and any(workspace.iterdir()):
        print(f"Error: workspace '{workspace}' already exists and is not empty.\n"
              f"Delete it or choose a different path.", file=sys.stderr)
        return 1
    workspace.mkdir(parents=True, exist_ok=True)

    manifest = {
        "vbf_filename": vbf_path.name,
        "sections_total": n,
        "sections": [],
    }

    raw_count = 0
    for i in range(n):
        raw = vbf.get_section_raw(i)
        kind = _detect_section_type(raw)

        if kind == "imagefs":
            # Distinguish trivial (4-byte sentinel) sections from real imagefs
            if len(raw) <= 8:
                kind = "raw"

        if kind == "raw" and len(raw) <= 8:
            # Tiny sentinel sections (4 bytes, all identical in the reference VBF)
            # are extremely common; batch them silently under a shared directory
            # and only mention them in the manifest.
            raw_count += 1
            manifest["sections"].append({
                "section_index": i,
                "type": "raw_sentinel",
                "dir": None,
            })
            continue

        # Give each section a directory: section_NN_type
        dir_name = f"section_{i:02d}_{kind}"
        section_dir = workspace / dir_name

        if kind == "imagefs":
            entry = _unpack_imagefs(i, raw, section_dir, verbose)
        elif kind == "imgsection":
            entry = _unpack_imgsection(i, raw, section_dir, vbf_path, verbose)
        elif kind == "textsection":
            entry = _unpack_textsection(i, raw, section_dir, verbose)
        elif kind == "bootimage":
            entry = _unpack_bootimage(i, raw, section_dir)
        else:
            entry = _unpack_raw(i, raw, section_dir)

        manifest["sections"].append(entry)

    if raw_count:
        print(f"  ({raw_count} small sentinel sections stored only in manifest)")

    manifest_path = workspace / "manifest.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nWorkspace written to: {workspace}")
    print("Edit files under the section directories, then run:")
    print(f"  ftool.py pack {workspace} <output.vbf>")
    return 0


def cmd_pack(workspace: Path, out_vbf: Path, vbf_override: Path | None,
             verbose: bool, ignore_crc: bool = False, dither: bool = True) -> int:
    manifest_path = workspace / "manifest.json"
    if not manifest_path.exists():
        print(f"Error: no manifest.json in '{workspace}' — was this unpacked with ftool.py?",
              file=sys.stderr)
        return 1

    with open(manifest_path) as f:
        manifest = json.load(f)

    # Find the source VBF: prefer explicit override, then look next to workspace
    vbf_path = vbf_override
    if vbf_path is None:
        # Try to find it next to the workspace, by original filename
        candidate = workspace.parent / manifest["vbf_filename"]
        if candidate.exists():
            vbf_path = candidate
    if vbf_path is None or not vbf_path.exists():
        print(
            f"Error: cannot locate the original VBF '{manifest['vbf_filename']}'.\n"
            f"Place it next to the workspace directory, or specify it with --vbf.",
            file=sys.stderr,
        )
        return 1

    print(f"Opening {vbf_path.name} …")
    vbf = VbfFile()
    try:
        vbf.open_file(vbf_path, ignore_crc_mismatch=ignore_crc)
    except VbfError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    print("Repacking sections …")
    for entry in manifest["sections"]:
        kind = entry["type"]
        if kind == "raw_sentinel":
            continue  # tiny sentinels keep their original bytes
        try:
            if kind == "imagefs":
                _pack_imagefs(entry, workspace, vbf, dither=dither)
            elif kind == "imgsection":
                _pack_imgsection(entry, workspace, vbf)
            elif kind == "textsection":
                _pack_textsection(entry, workspace, vbf)
            elif kind == "raw":
                _pack_raw(entry, workspace, vbf)
        except Exception as e:
            print(f"  ERROR in section {entry['section_index']}: {e}", file=sys.stderr)
            if verbose:
                import traceback
                traceback.print_exc()
            return 1

    try:
        vbf.save_to_file(out_vbf)
    except VbfError as e:
        print(f"Error saving VBF: {e}", file=sys.stderr)
        return 1

    print(f"\nWrote {out_vbf}  ({out_vbf.stat().st_size:,} bytes)")
    print("Checking the written file …")
    return cmd_check(out_vbf)


# ═══════════════════════════════════════════════════════════════════════════════
# check / repair
# ═══════════════════════════════════════════════════════════════════════════════

def _check_content(vbf: VbfFile) -> tuple:
    """(errors, warnings, notes) for an opened VBF."""
    errors, warnings, notes = [], [], []
    for idx in vbf.stale_sections():
        errors.append(f"block {idx + 1}: its checksum is out of date, flashing will stop there "
                      f"(fix with 'ftool.py fixsum')")
    if _ctrl.is_controller(vbf):
        image = vbf.get_section_raw(0)
        if _ctrl.stored_checksum(image) != _ctrl.checksum(image):
            errors.append("the controller firmware's internal checksum is wrong "
                          "(fix with 'ftool.py fixsum')")
        else:
            notes.append("controller firmware: internal checksum")
    for idx, (blob, _wrap) in sorted(_ifsmod.find_imagefs_sections(vbf).items()):
        bad, odd = check_loadable(blob)
        ifs = ImageFs()
        ifs.parse(blob)
        blank = 0
        for e in ifs.entries:
            if e.kind != "file" or e.alias_key is None:
                continue
            if e.data[:4] == b"\x7fELF" and e.alias_key[0] % PROGRAM_ALIGN:
                bad.append(f"{e.path}: program does not start on a page boundary")
            if not _is_ddb(e.path):
                continue
            if e.data[:4] == bytes(4):
                blank += 1  # 0x0 pixels: blanked on purpose by some mods
                continue
            try:
                odd += [f"{e.path}: {p}" for p in ddbmod.check_ddb(e.data, e.path)]
            except ddbmod.DdbError as exc:
                odd.append(f"{e.path}: cannot be decoded: {exc}")
        if blank:
            odd.append(f"{blank} bitmap(s) are blanked (0x0 pixels)")
        errors += [f"section {idx}: {m}" for m in bad]
        warnings += [f"section {idx}: {m}" for m in odd]
        if not bad:
            size = struct.unpack_from("<I", blob, 8)[0]
            notes.append(f"section {idx}: cluster will load this image ({size:,} of "
                         f"{MAX_LOADABLE_SIZE:,} bytes)")
    return errors, warnings, notes


def cmd_check(vbf_path: Path) -> int:
    """Read a VBF back and apply the cluster's own load rules to it."""
    vbf = VbfFile()
    try:
        vbf.open_file(vbf_path)
    except VbfError as e:
        print(f"  FAIL  {e}\n        (if only the checksum is stale: 'ftool.py fixsum')")
        return 1
    errors, warnings, notes = _check_content(vbf)
    if not vbf.stale_sections():
        print("  ok    VBF checksums")
    for label, messages in (("FAIL", errors), ("warn", warnings), ("ok  ", notes)):
        for m in messages:
            print(f"  {label}  {m}")
    print("RESULT: DO NOT FLASH this file." if errors
          else "RESULT: passes every known load check.")
    return 1 if errors else 0


def _fix_checksums(vbf: VbfFile) -> list:
    """Correct block and controller checksums in memory. Refuses data that
    is visibly damaged rather than merely unsigned."""
    done = []
    for idx in vbf.stale_sections():
        raw = vbf.get_section_raw(idx)
        if raw[:2] == b"\x1f\x8b":
            try:
                gzip.decompress(raw)
            except (OSError, EOFError, zlib.error) as e:
                raise VbfError(f"block {idx + 1} is damaged ({e}), not just missing a checksum "
                               f"update. Get a fresh copy of this file.")
    if _ctrl.is_controller(vbf):
        image = bytearray(vbf.get_section_raw(0))
        old, new = _ctrl.stored_checksum(image), _ctrl.checksum(image)
        if old != new:
            struct.pack_into(">I", image, _ctrl.CHECKSUM_ADDR - _ctrl.BASE, new)
            vbf.replace_section_raw(0, bytes(image))
            done.append(f"controller checksum 0x{old:08X} -> 0x{new:08X}")
    for idx, old, new in vbf.refresh_section_crcs():
        done.append(f"block {idx + 1} checksum {old:04X} -> {new:04X}")
    return done


def _same_file(a: Path, b: Path) -> bool:
    return b.exists() and a.resolve() == b.resolve()


def cmd_fixsum(vbf_path: Path, out_vbf: Path) -> int:
    """Correct checksums only; the firmware itself is not touched."""
    if _same_file(vbf_path, out_vbf):
        print("Error: write to a new file, so the original stays as a backup.", file=sys.stderr)
        return 1
    vbf = VbfFile()
    try:
        vbf.open_file(vbf_path, ignore_crc_mismatch=True)
        old = vbf.crc32
        done = _fix_checksums(vbf)
        vbf.save_to_file(out_vbf)
    except VbfError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if vbf.crc32 != old:
        done.append(f"file checksum {old:08X} -> {vbf.crc32:08X}")
    for line in done or ["all checksums were already correct"]:
        print(f"  {line}")
    print(f"Wrote {out_vbf}")
    return cmd_check(out_vbf)


def _repair_images(vbf: VbfFile) -> None:
    """Repair the images in an opened VBF. Nothing is moved unless a bitmap
    or the image structure really needs it."""
    for idx, (blob, wrap) in sorted(_ifsmod.find_imagefs_sections(vbf).items()):
        ifs = ImageFs()
        ifs.parse(blob)
        fixed = []
        for e in ifs.entries:
            if e.kind != "file" or not _is_ddb(e.path) or e.data[:4] == bytes(4):
                continue
            try:
                data = ddbmod.repair_ddb(e.data, e.path)
            except ddbmod.DdbError as exc:
                print(f"  WARNING: {e.path} left as it is: {exc}")
                continue
            if data != e.data:
                fixed.append((e.path, ddbmod.check_ddb(e.data, e.path)))
                e.data = data
        misplaced = any(e.kind == "file" and e.data[:4] == b"\x7fELF"
                        and e.alias_key[0] % PROGRAM_ALIGN for e in ifs.entries)
        errors, warnings = check_loadable(blob)
        if fixed or errors or misplaced:
            ifs._original_bytes = None
            new = _ifsmod.build_checked(ifs)
            print(f"  section {idx}: rebuilt, {len(fixed)} bitmap(s) corrected")
            for path, why in fixed:
                print(f"    {path}: {'; '.join(why)}")
        elif warnings:
            new = bytearray(blob)
            refresh_checksum(new)
            new = bytes(new)
            print(f"  section {idx}: internal checksum corrected, contents untouched")
        else:
            print(f"  section {idx}: nothing to repair")
            continue
        vbf.replace_section_raw(idx, new if wrap is None else _ifsmod._rewrap_gzip_tar(new, wrap))


def cmd_repair(vbf_path: Path, out_vbf: Path) -> int:
    """Rebuild graphics images damaged by older versions of this tool."""
    if _same_file(vbf_path, out_vbf):
        print("Error: write to a new file, so the original stays as a backup.", file=sys.stderr)
        return 1
    vbf = VbfFile()
    try:
        vbf.open_file(vbf_path, ignore_crc_mismatch=True)
        for line in _fix_checksums(vbf):
            print(f"  {line}")
        _repair_images(vbf)
        vbf.save_to_file(out_vbf)
    except (VbfError, ImageFsError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Wrote {out_vbf}")
    return cmd_check(out_vbf)


# ═══════════════════════════════════════════════════════════════════════════════
# explorer: prepare the Mondeo JS7T set for an Explorer
# ═══════════════════════════════════════════════════════════════════════════════

# part number -> (position in the flashing order, what it is)
_JS7T_SET = {
    "EJ7T-14C025-AA": (0, "secondary bootloader"),
    "JS7T-14C026-AJB": (1, "controller"),
    "JS7T-14C026-BJB": (2, "startup code"),
    "JS7T-14C088-AJB": (3, "gauge app"),
    "JS7T-14C088-BJB": (4, "graphics"),
}
_FUEL_ICONS = ("fuel_telltale", "low_fuel_telltale")


def _fuel_side_right(vbf: VbfFile) -> None:
    """Point the fuel pump icons right. The gauge app only ever draws
    <name>.ddb, so put the right-hand artwork (<name>_right.ddb) there."""
    for idx, (blob, wrap) in sorted(_ifsmod.find_imagefs_sections(vbf).items()):
        ifs = ImageFs()
        ifs.parse(blob)
        by_name = {}
        for e in ifs.entries:
            if e.kind == "file":
                by_name.setdefault(e.path.rsplit("/", 1)[-1], []).append(e)
        changed = False
        for name in _FUEL_ICONS:
            right = by_name.get(name + "_right.ddb")
            if not right or name + ".ddb" not in by_name:
                print(f"    {name}: no right-hand version in this file, left as it is")
                continue
            for e in by_name[name + ".ddb"]:
                if e.data != right[0].data:
                    e.data = right[0].data
                    changed = True
                    print(f"    {name}: now points right")
                else:
                    print(f"    {name}: already points right")
        if changed:
            ifs._original_bytes = None
            new = _ifsmod.build_checked(ifs)
            vbf.replace_section_raw(idx, new if wrap is None else _ifsmod._rewrap_gzip_tar(new, wrap))


def cmd_explorer(inputs: list, out_dir: Path, tow: bool, range_: bool,
                 fuel_right: bool, repair_graphics: bool, hill: bool = True) -> int:
    """Prepare JS7T files for an Explorer. Originals are never modified."""
    files = []
    for item in inputs:
        files += sorted(p for p in item.iterdir() if p.suffix.lower() == ".vbf") if item.is_dir() else [item]
    found, results = {}, []
    try:
        for path in files:
            vbf = VbfFile()
            vbf.open_file(path, ignore_crc_mismatch=True)
            part = vbf.part_number()
            if part not in _JS7T_SET:
                raise VbfError(f"{path.name} is {part or 'an unknown part'}; this command only knows "
                               f"{', '.join(_JS7T_SET)}")
            if part in found:
                raise VbfError(f"{path.name} and {found[part].name} are both {part}; "
                               f"leave only the one you want")
            found[part] = path
            results.append((part, path, vbf))
        if not results:
            raise VbfError("no .vbf files found")
        results.sort(key=lambda r: _JS7T_SET[r[0]][0])
        out_dir.mkdir(parents=True, exist_ok=True)
        if any(_same_file(p, out_dir / p.name) for p in files):
            raise VbfError("choose an output folder other than the one holding the originals")
        written = []
        for part, path, vbf in results:
            order, what = _JS7T_SET[part]
            print(f"{path.name}  ({what})")
            suffix = ""
            fixes = []
            if part == "EJ7T-14C025-AA":
                pass
            elif what == "controller":
                names = [n for n, on in (("tow", tow), ("range", range_), ("hill", hill)) if on]
                image = vbf.get_section_raw(0)
                stock, had = _ctrl.split(image)
                new = _ctrl.apply(image, names)
                if new != image:
                    vbf.replace_section_raw(0, new)
                suffix = "".join({"tow": "_TowHaul", "range": "_Range", "hill": "_HillDescent"}[n] for n in names)
                print(f"    patches: {', '.join(names) or 'none'}"
                      + (f" (the input already had: {', '.join(had)})" if had else ""))
                fixes = _fix_checksums(vbf)
            else:
                fixes = _fix_checksums(vbf)
                if what == "graphics":
                    if repair_graphics:
                        _repair_images(vbf)
                    if fuel_right:
                        _fuel_side_right(vbf)
            for line in fixes:
                print(f"    {line}")
            target = out_dir / f"{order}-{part}{suffix}.vbf"
            old_crc = vbf.crc32
            vbf.save_to_file(target)
            if part == "EJ7T-14C025-AA":
                target.write_bytes(path.read_bytes())
            elif vbf.crc32 != old_crc:
                print("    file checksum updated")
            back = VbfFile()
            back.open_file(target)
            errors = _check_content(back)[0]
            if errors:
                target.unlink()
                raise VbfError(f"{target.name} failed the final check: {'; '.join(errors)}")
            written.append(target.name)
    except (VbfError, ImageFsError, _ctrl.PatchError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"\nWritten to {out_dir}, in flashing order:")
    for name in written:
        print(f"  {name}")
    missing = [p for p in _JS7T_SET if p not in found]
    if missing:
        print(f"Not included: {', '.join(missing)}. All five are needed when the cluster does not "
              f"run JS7T yet.")
    print("Keep the original files so you can flash them back.")
    return 0


# ═══════════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════════

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ftool.py",
        description="Master Ford/Volvo IPC firmware workspace tool.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Usage:")[1].split("\n\nWorkspace")[0].strip(),
    )
    p.add_argument("-v", "--verbose", action="store_true",
                   help="Print extra detail (warnings, tracebacks)")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    up = sub.add_parser("unpack", help="Unpack a .vbf into an editable workspace")
    up.add_argument("vbf", type=Path, help="Input .vbf firmware file")
    up.add_argument("workspace", type=Path, help="Output workspace directory (must not exist)")
    up.add_argument("--ignore-crc", action="store_true",
                    help="Continue even if the VBF's stored CRC-32 doesn't match its actual "
                         "content (e.g. a file that's already been hand-modified elsewhere) - "
                         "prints a warning instead of stopping")

    pk = sub.add_parser("pack", help="Repack a workspace into a patched .vbf")
    pk.add_argument("workspace", type=Path, help="Workspace directory created by 'unpack'")
    pk.add_argument("output", type=Path, help="Output .vbf path")
    pk.add_argument("--vbf", dest="vbf_source", type=Path, default=None,
                    help="Original .vbf to patch (default: auto-detected from manifest)")
    pk.add_argument("--ignore-crc", action="store_true",
                    help="Same as unpack's --ignore-crc, applied when opening the donor .vbf")
    pk.add_argument("--no-dither", action="store_true",
                    help="Disable Floyd-Steinberg dithering when re-encoding edited .ddb images; "
                         "results in visible color banding on gradients. Has no effect on "
                         "images that weren't edited.")

    ck = sub.add_parser("check", help="Check whether the cluster would accept a .vbf's graphics")
    ck.add_argument("vbf", type=Path)
    rp = sub.add_parser("repair", help="Fix a graphics .vbf packed by an older version of this tool")
    rp.add_argument("vbf", type=Path)
    rp.add_argument("output", type=Path)

    fx = sub.add_parser("fixsum", help="Correct out-of-date checksums; changes nothing else")
    fx.add_argument("vbf", type=Path)
    fx.add_argument("output", type=Path)

    ex = sub.add_parser("explorer", help="Prepare the Mondeo JS7T files for a Ford Explorer")
    ex.add_argument("inputs", type=Path, nargs="+", help="folder with the JS7T files, or the files")
    ex.add_argument("output", type=Path, help="folder for the results")
    ex.add_argument("--no-tow", action="store_true", help="don't connect the Tow/Haul light")
    ex.add_argument("--no-range", action="store_true",
                    help="keep the Mondeo's assumed fuel economy for distance to empty")
    ex.add_argument("--no-hill", action="store_true",
                    help="don't add the Hill Descent Control and Off Road Mode messages")
    ex.add_argument("--no-fuel-side", action="store_true",
                    help="don't point the fuel pump icon to the right")
    ex.add_argument("--repair-graphics", action="store_true",
                    help="also correct bitmaps that don't follow Ford's format; can change how "
                         "transparent areas of a modified graphics file look")

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "unpack":
        return cmd_unpack(args.vbf, args.workspace, args.verbose, args.ignore_crc)
    elif args.command == "pack":
        return cmd_pack(args.workspace, args.output,
                        getattr(args, "vbf_source", None), args.verbose, args.ignore_crc,
                        dither=not args.no_dither)
    elif args.command == "check":
        return cmd_check(args.vbf)
    elif args.command == "repair":
        return cmd_repair(args.vbf, args.output)
    elif args.command == "fixsum":
        return cmd_fixsum(args.vbf, args.output)
    elif args.command == "explorer":
        return cmd_explorer(args.inputs, args.output, not args.no_tow, not args.no_range,
                            not args.no_fuel_side, args.repair_graphics, not args.no_hill)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
