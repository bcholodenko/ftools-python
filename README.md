If you found this project useful and want to support it and future projects: [<img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" width="150">](https://buymeacoffee.com/bcholodenko)
# ftools-python

A Python 3 port of [FTools-5.0](https://github.com/AuRoN89/FTools), a
toolset for unpacking and repacking the firmware of Ford IPC (instrument
cluster) infotainment units, focused on the image/font/text resources
stored inside `.vbf` firmware files. The original project is a set of
C++17 console tools built with CMake; this port re-implements every tool
as a pure Python 3 script that runs on macOS and Linux without compiling
anything. A few additional tools with no equivalent in the original
project are also included - see [New tools](#new-tools-not-in-ftools-50)
below for which is which.

---

## Quick start — `ftool.py`

The simplest way to work with a `.vbf` file is the master tool, which
auto-detects what's inside and invokes every sub-tool automatically:

```
python3 ftool.py unpack firmware.vbf ./workspace/
python3 ftool.py pack   ./workspace/ patched.vbf
python3 ftool.py check  patched.vbf
```

**Graphics corrupted after flashing?** Earlier versions of this tool
overwrote a marker the cluster looks for at the end of the graphics image, so
it refused to load any edited file. Run `check` on your file, and `repair` to
fix one you already made:

```
python3 ftool.py repair old-patched.vbf fixed.vbf
```

See the [ftool.py](#ftoolpy) section below for full details. The individual
sub-tools remain available if you need finer-grained control.

---

## Installation

Requires Python 3.9+ (tested on 3.9 and 3.13) and two pure-Python dependencies:

```
pip3 install -r requirements.txt
```

(`Pillow` is used for 256-colour palette generation; `numpy` is used for
exact nearest-colour pixel matching when remapping onto a fixed palette.
Everything else -- BMP/VBF/zip/CRC handling -- is implemented from scratch
using only the standard library, so there is nothing to compile.)

No other setup is required -- just run the scripts with `python3`.

---

## ftool.py

The master unpack/pack tool. Accepts a `.vbf` firmware file, auto-detects
every section's content type, and runs the appropriate sub-tool on each one.
No knowledge of which sections contain what is required.

##### Unpack
```
python3 ftool.py unpack firmware.vbf ./workspace/
```

The workspace directory must not already exist. After unpacking, the layout
is:

```
workspace/
  manifest.json                    ← bookkeeping for pack (do not edit)
  section_NN_<type>/               ← one directory per non-trivial section
    ...                            ← type-specific contents (see below)
```

What each section type produces:

**`imagefs`** (QNX image filesystem, raw or gzip+tar wrapped):
```
section_18_imagefs/
  files/                           ← full imagefs file tree (real paths)
    images/variant/.../foo.ddb     ← original .ddb, always kept
    images/variant/.../foo.png     ← decoded PNG for editing (transparency-aware)
    fonts/MHeiM18030_C.ttf         ← other embedded files
  imagefs_config.json              ← required by pack
  wrapping.json                    ← required by pack
```

**`imgsection`** (FTools zip+EIF image section):
```
section_01_imgsection/
  bmp/                             ← all images as editable .bmp files
  eif/                             ← original .eif files
  ttf/                             ← font files
  header_lines.csv
  export_list.csv
  custom/                          ← drop replacement .bmp/.ttf files here
```

**`textsection`** (Ford UI string binary):
```
section_NN_textsection/
  text_section.bin                 ← original binary, required as pack template
  ui_texts.csv                     ← editable UI strings
  ui_alerts.csv                    ← editable alert strings
```

**`bootimage`** (the boot image in part 14C026-F*): `data.bin`, plus a
read-only copy of its files under `extracted/`. Changes to `extracted/` are not
packed, because this part contains the bootloader.

**`raw`** (anything else):
```
section_NN_raw/
  data.bin                         ← verbatim binary dump
```

##### Editing

- **imagefs `.ddb` bitmaps:** edit the `.png` in place (including its alpha
  channel — see the `imgconvert.py` `ddb` section below for how transparency
  maps between the two formats). The PNG can be resized to different
  dimensions than the original. Pack compares its pixels with what was
  unpacked and re-encodes it if they differ (file times don't matter); an
  unedited `.ddb` always passes through byte-for-byte unchanged. If an edited
  image can't be encoded, pack stops and writes nothing. Re-encoding applies the
  same Floyd-Steinberg dithering as `imgconvert.py`'s `bmp` subcommand (see
  that section for why) - pass `--no-dither` to `pack` to disable it
  VBF-wide if needed; it has no effect on images that weren't actually
  edited.
- **imagefs other files:** overwrite in place under `files/`.
- **imgsection images/fonts:** drop replacements into `custom/` using the
  same filename as the original (same convention as `imgunpacker.py`).
- **textsection:** edit `ui_texts.csv` and/or `ui_alerts.csv` in place.
- **raw:** edit `data.bin` in place.

##### Pack
```
python3 ftool.py pack ./workspace/ patched.vbf
```

The original `.vbf` must be in the same directory as the workspace
(detected by name from `manifest.json`), or specified explicitly:

```
python3 ftool.py pack ./workspace/ patched.vbf --vbf /path/to/original.vbf
```

Pack is change-aware: it compares each section's current content to the
original and only rebuilds sections where something actually changed.
An unmodified workspace produces a byte-identical copy of the original.

Every `.vbf`'s ASCII header declares a `file_checksum` (a CRC-32 over the
binary content), and every section separately carries its own CRC-16.
`pack` always recalculates both correctly from scratch when saving, so a
packed file's checksums are always valid regardless of what the input
looked like.

The cluster loads at most 16 MiB (16,777,216 bytes) of graphics. The stock
Explorer image uses 15,217,128, so there are about 1.5 MB to grow into. `pack`
prints how much is left and refuses to write a file that is over the limit or
that the cluster would reject for any other known reason. See
[FIRMWARE.md](FIRMWARE.md) for where these rules come from.

##### Check, repair and fix checksums
```
python3 ftool.py check  some.vbf
python3 ftool.py repair some.vbf fixed.vbf
python3 ftool.py fixsum some.vbf fixed.vbf
```

`check` verifies every checksum in the file and applies the same tests as the
cluster's startup code. It also lists bitmaps that don't follow Ford's format.
`pack` runs it automatically. A pass means the cluster will load the file. It
can't tell you whether pictures are drawn where you want them.

`fixsum` corrects out-of-date checksums and changes nothing else. Use it when
FORScan stops with `Checksum doesn't match, Expected: ..., Actual: ...`, which
is common with modified files shared online. It refuses compressed blocks that
are actually damaged.

`repair` also corrects graphics files made by an older version of this tool. It
lists each bitmap it changes. Correcting a transparency flag can change how
see-through areas look, so if a file already looks right on your cluster, use
`fixsum` instead.

Don't edit or repair gauge app files (`14C088-A*`/`-E*`) with versions of this
tool from before December 24, 2026: they moved the programs inside.

##### Prepare Mondeo JS7T files for an Explorer
```
python3 ftool.py explorer ./js7t-files/ ./explorer-files/
```

Give it a folder with the JS7T files (any names; they are recognised by the
part number inside). It writes copies named in flashing order:

| Part | What it does |
|---|---|
| `EJ7T-14C025-AA` | copied as it is |
| `JS7T-14C026-AJB` | connects the Tow/Haul light; uses the Explorer's assumed fuel economy (18 instead of 28 mpg) for distance to empty; adds the Hill Descent Control and Off Road Mode messages |
| `JS7T-14C026-BJB`, `JS7T-14C088-AJB` | corrects checksums if needed |
| `JS7T-14C088-BJB` | corrects checksums if needed; points the fuel pump icon right |

Options: `--no-tow`, `--no-range`, `--no-hill`, `--no-fuel-side`,
`--repair-graphics`. Gasoline vehicles only: the Tow/Haul and Hill Descent
changes replace two diesel functions. The Hill Descent and Off Road Mode
messages match the Explorer's logic in emulation. The Hill Descent popup also
works in a car; Off Road Mode has not been confirmed in one. Use `--no-hill` to
leave them out.
Other firmware versions are refused. Flash at your own risk, and keep the
originals.

Resizing a `.ddb` whose filename contains `cut`, `pointer`, `tab_`,
`message_center.ddb`, `tray`, `_on.ddb`, `_off.ddb`, `popups`, or
`scale.ddb` prints an additional note: these tend to be one of a
positioned or paired set (matching backgrounds, on/off state pairs, a
tray and its corresponding tab, etc.), so a size change to one may need a
matching change elsewhere to still line up correctly. Pack still applies
the edit either way - it's a heads-up, not a block.

##### Working with a VBF that already has a bad checksum

Both `unpack` and `pack` verify the file-level CRC-32 before doing
anything else. If you have a file whose stored checksum is already stale
for some other reason and you still want to work with it, pass
`--ignore-crc`:

```
python3 ftool.py unpack already-modified.vbf ./workspace/ --ignore-crc
python3 ftool.py pack ./workspace/ patched.vbf --ignore-crc
```

This downgrades the check to a printed warning instead of stopping.
Nothing else changes - the actual section data is read/written exactly the
same way, and `pack`'s output will have a correct checksum either way. The
same `--ignore-crc` flag is available on `vbfsection.py`'s `vbf`
subcommand, `imagefsunpacker.py`, and `imgunpacker.py`.

---

## imgunpacker.py

Works directly on a `.vbf` file. Extracts all images and fonts from the
FTools "image section" (zip+EIF blob, typically VBF section 1).

##### Extract images and fonts
```
python3 imgunpacker.py -u -o ./dest_dir original.vbf
```

The output directory must already exist. Images go to `./dest_dir/eif`
(native EIF format) and `./dest_dir/bmp` (converted to BMP for editing);
fonts go to `./dest_dir/ttf`. `./dest_dir/export_list.csv` records which
resource is which and `./dest_dir/header_lines.csv` describes each UI
element's size/colour/position. An empty `./dest_dir/custom/` folder is
created for replacements.

##### Modify resources
Drop edited `.bmp` or `.ttf` files into `./dest_dir/custom/`, using the
**same filenames** as the originally extracted resources.

##### Pack back into a VBF
```
python3 imgunpacker.py -p -c ./dest_dir/export_list.csv -v original.vbf -o ./out_dir
```

Produces `./out_dir/patched.vbf`.

---

## vbfsection.py

Manual, one-section-at-a-time VBF tools. Three subcommands, each a
faithful port of a separate original FTools-5.0 command-line tool,
operating at a different level of a VBF file. Grouped into one script
because they're naturally used in sequence on the same file, not because
they share code -- each subcommand's flags mirror its original tool's
exactly, just nested under the subcommand name.

For the common case -- unpack a whole VBF, edit resources, pack it back --
`ftool.py` is simpler; it auto-detects section types and calls the same
underlying logic these subcommands do, without needing you to manually
chain them together. Reach for `vbfsection.py` when you want one of the
original tools' exact one-step-at-a-time behavior, or need to operate on
a section in isolation.

##### `vbf` -- whole-VBF unpack/pack/info (port of FTools-5.0's VbfEditor)

Raw section-level access to `.vbf` files. Useful for inspecting or manually
swapping binary sections; for full image/text editing, `ftool.py` is simpler.

```
python3 vbfsection.py vbf -u -i firmware.vbf -o ./dir
python3 vbfsection.py vbf -p -i ./dir/firmware.vbf_config.json -o out.vbf
python3 vbfsection.py vbf -I -i firmware.vbf
```

##### `imgsection` -- raw VBF section-1 (zip+EIF) unpack/pack (port of FTools-5.0's ImgSectionParser)

Works directly on a raw image-section binary blob (e.g. a section file
produced by `vbfsection.py vbf -u`, or the same data `imgunpacker.py`
normally reads automatically from VBF section 1).

```
python3 vbfsection.py imgsection -u -i section_1.bin -o ./dest_dir
python3 vbfsection.py imgsection -p -i ./dest_dir/_config.json -o ./patched.bin
```

##### `textsection` -- raw VBF text-section unpack/pack (port of FTools-5.0's TextSectionParser)

```
python3 vbfsection.py textsection -u -i vbf_text_section.bin -o ./dest_dir
```

Produces `ui_alerts.csv` and `ui_texts.csv`. Edit the `line_content` column
of either file as needed.

```
python3 vbfsection.py textsection -p -i vbf_text_section.bin -o ./patched.bin
```

The edited `.csv` files must sit in the **same directory** as the
`vbf_text_section.bin` passed to `-i`.

---

## ziprepacker.py

Replaces the single entry inside a `.zip` archive with new content, keeping
the original entry's filename.

```
python3 ziprepacker.py -i original.zip -c new_content.eif -o repacked.zip
```

---

## imagefsunpacker.py

Some IPC firmware downloads embed a QNX `mkifs` "image filesystem" inside
one of the `.vbf`'s binary sections, usually wrapped in a gzip+tar archive.
This is a different container format from the zip+EIF image section that
`imgunpacker.py` works with. `ftool.py` handles this automatically; use this
tool directly if you need section-level control.

##### Unpack
```
python3 imagefsunpacker.py -u -o ./exported_dir firmware.vbf
```

Every VBF section is scanned automatically. Each image filesystem found is
unpacked into `./exported_dir/section_N/`, with every embedded file written
under `files/` (preserving its original path), plus `imagefs_config.json`
and `wrapping.json`.

##### Modify resources
Overwrite files under `./exported_dir/section_N/files/` in place.

##### Repack
```
python3 imagefsunpacker.py -p -e ./exported_dir -o patched.vbf firmware.vbf
```

Sections whose files weren't actually touched are left byte-for-byte
identical to the input; only changed sections are rebuilt and re-compressed.

##### A note on aliased entries
Some entries in a real image filesystem deliberately point at the exact
same underlying data as another entry, rather than having their own copy
(`background_migration.py`'s space-freeing step creates this on purpose).
That sharing is preserved through edits and rebuilds automatically -
editing one of the aliased entries only gives that one its own storage
again, leaving the others still sharing theirs.

##### The end of the image
The image ends with a checksum and the marker word `0x00FF7EEB`. Both are
written correctly on every rebuild. An untouched stock image rebuilt from its
parts is identical to the original.

##### A note on duplicate paths
Real firmware has been observed to contain more than one directory entry
under the exact same path (an intentional QNX shadowing mechanism, not
corruption). In the Explorer graphics the two copies are different images
(for example a 42x36 and a 56x36 `fuel_telltale.ddb`), so each is exported
under its own name: `fuel_telltale.png` and `fuel_telltale.dup2.png`. Edit
both, since it isn't known which one the cluster uses.

---

## imgconvert.py

Single-file image converters. Three subcommands, each a self-contained
converter for a different image format this project deals with -- they
don't share a format or workflow, grouped here only because each is a
small, standalone "convert one file" tool.

### `ddb` -- `.ddb` bitmaps

Converts a single `.ddb` bitmap to/from `.png`. `ftool.py` handles `.ddb`
conversion automatically during unpack/pack; use this subcommand for
individual files.

```
python3 imgconvert.py ddb -U -i image.ddb -o image.png
python3 imgconvert.py ddb -P -i edited.png -d image.ddb -o new.ddb
```

Packing (`-P`) requires `-d/--donor`: the original `.ddb` file, which
supplies the format. The
replacement image can be a different size than the original - the file's
width/height fields and internal layout are recomputed to match. Same-size
edits additionally preserve any padding columns/rows from the donor
byte-for-byte, so an unedited image round-trips to an identical file; a
resized image is rebuilt fresh at the new dimensions instead, since the
donor's padding doesn't correspond to anything at a different size. PNG
was chosen over BMP specifically because `.ddb` pixels can carry
transparency, and PNG's alpha channel maps onto it directly.

Packing applies Floyd-Steinberg dithering by default (the same algorithm,
and literally the same code, as the `bmp` subcommand below - see that
section for why) to avoid visible banding on gradients. This is a
no-op for pixels already exactly representable in 5-bit color - in
particular, packing a `.png` that was unpacked from a `.ddb` and never
edited still round-trips byte-identically. Pass `--no-dither` to disable
it (matches the literal nearest 5-bit level instead, same as before this
existed).

Pass `--efs` when the file came from an EXE-VBF's `efs.bin` container
(extracted via `ftools_lib.efs.EfsFs`) rather than a graphics-VBF's
`bitmaps.bin` imagefs - the two containers use a different row-padding
rule for the same pixel formats (see Format below), and this flag selects
the right one. Keep the file's real name on `-i`/`-d` when using this flag:
it also doubles as the lookup key for two known files
(`c489_backup_slot.ddb`, `das_TJA_grey_dash_6_.ddb`) whose row padding is a
one-off override rather than following the general rule.

##### Format

`.ddb` is a proprietary bitmap format used by the IPC's QNX image
filesystem. Five format variants are supported, covering every bitmap
found in a typical resource pack, with byte-exact round-trip (decode to
PNG, re-encode to `.ddb`, identical to the original) for every one of them.

**Header** (8 bytes, little-endian):

| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 2 | width | visible width, pixels |
| 2 | 2 | height | visible height, pixels |
| 4 | 1 | type_byte | 0x02 opaque, 0x82 one-bit transparency, 0x03 mask plane; set from the pixels when encoding |
| 5 | 1 | byte5 | always 0x80 in every sample |
| 6 | 1 | format | see table below — determines everything else |
| 7 | 1 | always 0 |

**Pixel format** — a 16-bit word per pixel, A1R5G5B5 (*not* RGB565):

| Bits | Field |
|---|---|
| 15 | alpha flag (1=opaque, 0=transparent) — only meaningful where there's no separate mask plane |
| 14–10 | red (5 bits) |
| 9–5 | green (5 bits) |
| 4–0 | blue (5 bits) |

Each 5-bit channel scales to 8-bit by multiplying by `255/31`.

**The `format` byte** encodes two flags directly: `rle = format % 2 != 0`
and `mask = format in (2, 6, 7)` (mask means a separate per-pixel alpha
plane follows the color plane, instead of relying on bit 15):

| format | rle | mask | typical use |
|---|---|---|---|
| 4 | no | no | opaque backgrounds/panels |
| 6 | no | yes | opaque-or-transparent icons |
| 2 | no | yes | infotainment tray panels |
| 5 | yes | no | compressed, fully opaque images |
| 7 | yes | yes | compressed icons/signs with transparency |

Pixel data is stored in a row-major grid padded wider than the visible
image (`realWidth` columns, only the leftmost `width` are visible) so the
renderer can address rows with a shift instead of a multiply. `realWidth`
is the smallest value in `[16,32,64,128,256,512,1024]` that's `>= width`,
except format 2 which uses `ceil(width/4)*4`. The mask plane (when
present) pads its own row width to a multiple of 8.

Compressed formats (5, 7) use a PackBits-style run-length scheme: a control
word's top bit selects between a literal run (copy N raw pixels) and a
repeat run (one pixel value repeated N times); the mask plane uses the same
scheme one byte at a time instead of one 16-bit word at a time. Full bit-
level detail is in the `ftools_lib/ddb.py` module docstring.

### `eif` -- Ford EBD.EIF images

Port of FTools-5.0's EifViewer. `ftool.py` handles `.eif` conversion
automatically for VBF section-1 (ImageSection) resources during
unpack/pack; use this subcommand for individual files outside that flow.

##### EIF → BMP
```
python3 imgconvert.py eif -U -i logo.eif -o out.bmp
```

##### BMP → EIF
```
python3 imgconvert.py eif -P -d 16 -i edited.bmp -o out.eif
```

EIF images come in three colour depths:
- `-d 32` -- SUPERCOLOR, true colour (32-bit BGRA)
- `-d 16` -- MULTICOLOR, 256-colour palette + per-pixel alpha
- `-d 8`  -- MONOCHROME, 8-bit grayscale

##### Bulk mode (shared palette)
```
python3 imgconvert.py eif -B -i ./bmp_dir -o ./eif_dir
```

Converts every `.bmp` in `bmp_dir` to 256-colour `.eif`, all sharing one
combined palette computed across the whole set.

### `bmp` -- PNG → 16-bit BMP (A1R5G5B5), no donor/VBF involved

Standalone PNG → 16-bit BMP (A1R5G5B5) converter, independent of the
`.ddb`/VBF pipeline above in the sense that it produces a `.bmp` rather
than touching any VBF - it does, however, import its dithering from
`ftools_lib/ddb.py` (the same `dither_rgb_to_5bit()` `encode_ddb()` uses)
specifically so the two always quantize color identically; it isn't a
separate reimplementation. Some IPC customization workflows expect a
bitmap in exactly this pixel format as a direct upload, rather than a
`.ddb` file.

```
python3 imgconvert.py bmp input.png output.bmp
python3 imgconvert.py bmp input.png output.bmp --no-alpha
python3 imgconvert.py bmp input.png output.bmp --no-dither
```

Produces a standard `BITMAPINFOHEADER` BMP, 16 bits/pixel, `BI_BITFIELDS`
compression with explicit R/G/B masks (`0x7C00`/`0x03E0`/`0x001F`) - the
same bit layout as the `.ddb` pixel format above (1-bit alpha + 5-5-5 RGB).
Use `--no-alpha` to force every pixel fully opaque, for files meant as a
base/background bitmap rather than something with its own transparency
mask (a separate mask image, saved as 8-bit grayscale, is generally
expected to carry transparency information instead - that file is
produced with standard image editing tools, not this script).

5-bit-per-channel color only has 32 levels per channel, so a smooth
gradient quantized naively shows visible banding. Floyd-Steinberg
dithering is applied by default to break that up; pass `--no-dither` for
plain nearest-level rounding instead (faster, but bands visibly on
gradients - fine for flat-color icons where there's nothing to band).

---

## split_fullscreen_template.py

Splits a single 1280x422 background template image into the 6 individual
background pieces (`left`/`center`/`right`, `active`/`quiet`), each cropped
to its correct position and size. Companion to `background_migration.py`:
that tool relocates the 4 active/quiet-cut backgrounds to full-screen size
as blank canvases; this one fills a canvas of that size from one source
image, instead of requiring six manually-cropped pieces.

```
python3 split_fullscreen_template.py template.png ./output_dir/
python3 split_fullscreen_template.py template.png ./output_dir/ --pieces active
```

Drop the resulting PNGs into the corresponding
`images/variant/backgrounds/*.png` files in a `ftool.py`-unpacked
workspace, then pack normally. The active pieces only fit correctly if the
VBF has already been migrated to full-screen size first (see
`background_migration.py`). `--pieces quiet` produces just the 3 pieces
that stay at their original (non-migrated) size.

For the 3 active pieces specifically, only the top 422 rows of each
(440x448/796x448/424x474) canvas get filled from the source template - the
extra height beyond that (26/26/52 rows) comes out fully transparent
rather than filled with more cropped content. This matches the reference
tool's own equivalent feature exactly (confirmed by re-implementing its
row-mapping logic and testing it against a row-tagged image, not just by
reading the geometry table) - the migrated canvas is taller than the
literal 1280x422 screen it's meant to map onto, and that extra height is
padding, not additional visible area.

---

## background_migration.py

Relocates the 4 background image pieces (`left_active_cut`,
`center_active_cut`, `right_active_cut`, `center_quiet_cut`) inside a
graphics VBF's imagefs to full-screen dimensions, by de-duplicating the
startup needle-sweep pointer animation frames and defragmenting the space
that frees up.

```
python3 background_migration.py input-FB.vbf output-FB.vbf
python3 background_migration.py input-FB.vbf output-FB.vbf --keep-animation
```

The 4 relocated pieces come out as blank/transparent canvases at full
size, ready for custom artwork. Options:

- `--keep-animation` -- let the image grow towards the 16 MiB limit instead of
  freezing the startup needle sweep. Keeps 54 of its 59 frames on the Explorer
  file. Accepted by the cluster's loader in emulation, **not yet tried in a
  vehicle**.
- `--headroom KIB` -- with `--keep-animation`, space to leave for your artwork
  (default 256).
- `--skip-join` -- skip the frame sharing in the default mode; there may
  not be enough free space for the migration without that step, though.
- `--section N` -- the imagefs section index. Found automatically by default.

In the default mode the section's overall size never changes.

---

## controller_patch.py

Patches the Mondeo controller firmware `JS7T-14C026-AJB` for an Explorer.
`--tow` connects the Tow/Haul light; `--range` uses the Explorer's assumed
fuel economy (18 instead of 28 mpg) for distance to empty; `--hill` adds the
Hill Descent Control and Off Road Mode messages (Hill Descent confirmed in a car). Only
stock files, or files with just these patches, are accepted. Keep the original
so you can flash it back.

```
python3 controller_patch.py apply JS7T-14C026-AJB.vbf patched.vbf --tow --range --hill
python3 controller_patch.py check patched.vbf
python3 controller_patch.py list
```

How it was worked out is in [FIRMWARE.md](FIRMWARE.md).
What each JS7T as-built setting does is in [AS-BUILT.md](AS-BUILT.md).

---

## loader_emulator.py

Developer tool: runs the cluster's own startup code from `JB5T-14C026-FB.vbf`
on an emulated CPU against your graphics file, and reports whether it accepts
it. Needs `pip3 install unicorn`.

```
python3 loader_emulator.py JB5T-14C026-FB.vbf patched.vbf
```

---

## Tests

```
pip3 install pytest unicorn
FTOOLS_GRAPHICS_VBF=JB5T-14C088-FB.vbf FTOOLS_BOOT_VBF=JB5T-14C026-FB.vbf python3 -m pytest tests
```

Without the two variables, only the tests that need no firmware run. Set
`FTOOLS_CONTROLLER_VBF=JS7T-14C026-AJB.vbf` and
`FTOOLS_GAUGE_VBF=JB5T-14C088-EB.vbf` to test the Explorer patches and the
gauge app too.

---

## New tools (not in FTools-5.0)

The following have no equivalent in the original C++ project and were
added in this port:

- **`ftool.py`** -- master unpack/pack orchestrator; auto-detects and
  handles all section types in one command.
- **`imagefsunpacker.py`** / **`ftools_lib/imagefs.py`** -- QNX `mkifs`
  image filesystem support, for firmware downloads that use this container
  instead of (or alongside) the FTools zip+EIF format.
- **`imgconvert.py`**'s `ddb` subcommand / **`ftools_lib/ddb.py`** --
  pixel-level `.ddb` bitmap conversion, covering all known format variants
  with byte-exact round-trip.
- **`imgconvert.py`**'s `bmp` subcommand -- standalone PNG to 16-bit BMP
  (A1R5G5B5) converter.
- **`background_migration.py`** -- full-screen background relocation
  within a graphics VBF's imagefs.
- **`split_fullscreen_template.py`** -- splits one 1280x422 image into the
  6 background pieces `background_migration.py` and the imagefs expect.
- **`ftools_lib/efs.py`** -- read/extract support for the separate `efs.bin`
  container format used by EXE-type VBFs.

Everything else (`imgunpacker.py`, `imgconvert.py`'s `eif` subcommand,
`vbfsection.py`'s `vbf`/`imgsection`/`textsection` subcommands,
`ziprepacker.py`) is a direct port of the corresponding original
FTools-5.0 tool - `imgconvert.py` and `vbfsection.py` just group several
of those small single-purpose ports into one script each via subcommands,
rather than one script per original tool.

---

## EFS container support (`ftools_lib/efs.py`)

An EXE-type VBF (the one holding the main HMI executable) has its own
`efs.bin` container for its own `.ddb` images, separate from the
`imagefs`/`bitmaps.bin` format the rest of this project handles. It's a
genuinely different format, not just different content:

- No fixed directory section - each entry's header and its data are
  interleaved, found by scanning forward in fixed 8-byte steps from a
  fixed start offset, with a specific byte pattern marking a header and
  another marking the end of the container.
- Entries are padded with `0xFF`, not zero.
- Its `.ddb` files use a different `realWidth` rounding rule than
  `bitmaps.bin`'s - plain "smallest power of 2 >= width", with no minimum
  of 16. `ddb.py`'s `decode_ddb()`/`encode_ddb()`/`is_supported_ddb()` all
  accept `width_convention="efs"` for this; the default `"bitmaps"`
  matches every other tool in this project. Two specific files
  (`c489_backup_slot.ddb`, `das_TJA_grey_dash_6_.ddb`) don't follow that
  rule and are special-cased by name in `ftools_lib/ddb.py`'s
  `_EFS_REALWIDTH_OVERRIDES` - pass the file's real name as `context` (the
  default for the CLI and the `EfsFs`-based workflow below) so the
  override is actually reachable.

`imgconvert.py`'s `ddb` subcommand supports this container via `--efs`
(see that section above) for single-file conversion. For bulk extraction,
or anything beyond single-file convert, use `ftools_lib.efs.EfsFs` directly:

```python
from ftools_lib.efs import EfsFs
fs = EfsFs()
fs.parse_file("efs.bin")
fs.export("./out_dir")  # dumps every entry's raw bytes + a JSON manifest
```

`export()` writes raw bytes for every entry, `.ddb` files included - it
does not decode them to `.png` the way `ftools_lib/imagefs.py`'s
`export()` does. Decode one yourself through `ddb.py` with
`width_convention="efs"`, the same way the tests do:

```python
import ftools_lib.ddb as ddbmod
raw = fs.get_file_data("afe_background.ddb")
decoded = ddbmod.decode_ddb(raw, context="afe_background.ddb", width_convention="efs")  # {"width","height","rgba"}
```

**Known limitation:** the header-detection rule is a loose pattern match
against whatever bytes happen to be at each candidate position, not a
true delimiter. Scanning through RLE-compressed pixel data occasionally
produces a coincidental match in the middle of a file's own data, which
truncates that file and desyncs parsing until the next genuine header is
found. Confirmed against a real sample: this affects a minority of larger
RLE-compressed files specifically (~10% of `.ddb` entries in that
sample), not anything else. Treat an entry that fails to decode as
suspect for this reason. `replace_file()` only supports same-size-or-
smaller in-place replacement for now, deliberately - shifting later
entries to support growing one would compound this risk.

---

## Disclaimer

* **No Affiliation:** This project is completely independent and has **no affiliation, association, authorization, endorsement, or official connection** with Ford Motor Company, Lincoln Motor Company, Mazda Motor Corporation, Volvo Car Corporation, Jaguar Land Rover (JLR), Geely Auto, or any of their subsidiaries or affiliates.
* **Trademarks:** All product names, logos, brands, and trademarks (including "Ford", "Lincoln", "Mazda", "Volvo", "Jaguar", "Land Rover", "Geely", and ".vbf") are the property of their respective owners. Their use in this project is strictly for asset identification and compatibility purposes and does not imply any endorsement or relationship.
* **Use at Your Own Risk:** This software is provided "as is" without warranty of any kind. The author assumes no responsibility for any damage, data loss, or bricked hardware caused by the use or misuse of this tool. Use of this software may void your vehicle's warranty.

## License

This project is licensed under the GNU General Public License v3.0 (GPLv3).
See the `LICENSE` file for the full license text.
