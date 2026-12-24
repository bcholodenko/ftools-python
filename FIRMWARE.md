# Cluster firmware map (Explorer JB5T and Mondeo JS7T)

Worked out from the firmware files: the install scripts, the boot filesystem
and disassembly. Items marked *(inferred)* are not directly confirmed.

## What each part is

| Part | Contents | Examined |
|---|---|---|
| 14C026-B* / -F* | "IFS1": startup code, QNX 6.4.0 kernel, flash and CAN-download tools | JB5T-FB |
| 14C088-B* / -F* | "IFS3": all bitmaps and fonts, plus the two install scripts | JB5T-FB |
| 14C088-A* / -E* | "IFS2": the gauge application `hmi`, plus `efs.bin` (extra bitmaps) | JS7T-AJB, JB5T-EB |
| 14C026-A* / -E* | "controller", a second processor: warning lights, fuel and range, as-built settings | JS7T-AJB, JB5T-EB |

The controller decides which lights are on and sends that to `hmi` in small
messages; `hmi` draws them.

## Controller (14C026-A* / -E*)

PowerPC VLE. JS7T-14C026-AJB and JB5T-14C026-EB come from the same source:
3293 functions pair up: 3184 match and 109 changed. Flash is 0x8000-0xFFFFF; unused space from
0x922CC (JS7T) is filled with 0xEF. A second block (0xC04 bytes) loads at
0x020002E4.

**Checksum:** the word at 0x8314 makes all big-endian 32-bit words of
0x8000-0xFFFFF sum to 0. Both stock files obey this. What checks it (probably
the bootloader below 0x8000) is not in our files. `controller_patch.py`
recalculates it.

### Tow/Haul

| Piece | JS7T-14C026-AJB | JB5T-14C026-EB |
|---|---|---|
| Light table, row 9 | 0x88588, diesel "wait to start" | 0x87EA0, Tow/Haul |
| Row 9 logic | 0x3F6BA | 0x3FB50 |
| Received message | 0x4000777C, decoded but unused | 0x400076AC |
| Telltale record (bit 10) | 0x8DC98, never written | 0x8D5AC |

Explorer rule: ignition state 4 or 8, both message fault flags 0, mode value
(+7) equal to 3. `hmi` and the graphics of the JS7T set already support the
light. The patch gives row 9 the Explorer's rule and record. In emulation it
matched the Explorer's code for all 720 input combinations tried. That both
builds take the message from the same CAN ID is *(inferred)* from matching
handler code. A diagnostic read of the light states may report Tow/Haul as
the "wait to start" light.

### Hill Descent Control and Off Road Mode

| Piece | JS7T-14C026-AJB | JB5T-14C026-EB |
|---|---|---|
| Hill Descent state, 3 bits | 0x400072DC + 0x14, decoded but unused | 0x4000720C + 0x14 |
| Off Road state, 5 bits | 0x40007190 + 0x12 | 0x400070C0 + 0x12 |
| Hill Descent logic, field | none, record 0x8C294 never written | 0x4BB80, 0x8BBA8 |
| Off Road logic, field | none, record 0x8D164 never written | 0x4BD86, 0x8CA78 |

`hmi` has a handler for all 11 Hill Descent and 4 Off Road messages, with the
same display settings as the Explorer's, and the two
`wrn_*_hill_descent_control` pictures are identical. The patch puts equivalent
code (`hill_descent.s`, 288 bytes) in place of the diesel particulate filter
message at 0x4C428, whose slot in the task table runs it. It keeps the previous
state in two unused bytes, 0x40004156 and 0x40004157.

It gave the same results as the Explorer's code in all 13,800 emulated steps
tried, covering every message. *(inferred)*: that both builds take the states
from the same CAN IDs, and which text `hmi` shows for each message. The Hill
Descent popup has been confirmed in a car, Off Road Mode has not. Neither build
has a Hill Descent light: the state only feeds the popup.

### Distance to empty

The calculation is the same in both builds. The assumed fuel economy differs:

| | Value | Where |
|---|---|---|
| JS7T | 1190 = 11.90 km/L (28.0 mpg US) | 0x639A0, 0x639BC |
| JB5T | 765 = 7.65 km/L (18.0 mpg US) | 0x63614, 0x63630 |

It seeds the economy history, and is reused after a reset. At startup the
firmware compares it with the value it used last time and restarts the
estimate if they differ, so the patch takes effect on the first start. Two
other uses of 0x4A6 (0x62E48, 0x6823E) are the same in the Explorer build and
are left alone. Not patched, purpose or effect unclear: display limit (9999
against 999/1999), and CAN signal 242, which the Explorer sends from a stored
fuel value and JS7T only sets to 0.

### Fuel door side

Both `hmi` builds use only `fuel_telltale` and `low_fuel_telltale`, so the
side is decided by the bitmaps in 14C088-B*/-F*.

Status: both patches flashed to a 2016 Explorer Platinum on 2026-12-24 with
FORScan 2.4.22; the owner reports they work as expected.

### Community JS7T files

The NoMask 14C088-AJB has a stale CRC-16 on block 19 (81B8, should be 4818).
FORScan stops there with "Checksum doesn't match". A copy with corrected
checksums flashed normally.

## Flash (32 MiB at 0x10000000)

| Address | Size | Use |
|---|---|---|
| 0x10000000 | 128 KiB | bootloader (IPL) |
| 0x10020000 | 1792 KiB | IFS1, copy 1 |
| 0x10220000 | 1792 KiB | IFS1, copy 2 |
| 0x10400000 | 6 MiB | IFS2, gauge application |
| 0x10A00000 | 4 MiB | EFS, extra bitmaps (`dd seek=80`) |
| 0x10E00000 | 18 MiB | IFS3, graphics |

Installing 14C088-FB erases and writes only the last row
(`flashctl -o 14m -l 18m`, then `dd bs=128k seek=112`). It does not touch the
bootloader or the application.

## Boot

1. The bootloader finds an IFS1 copy and starts it: the
   startup code, stored at offset 0x20000 of the part.
2. `startup-jade-cd4 -n2703,0 -i0,0x10400000,0x10E00000` runs. `-i` gives the
   flash addresses of IFS2 and IFS3.
3. For each, it reads `image_size` (offset 8) and checks the word at
   `address + image_size`. IFS2 goes to RAM at 0x44000000.
4. It gives the display everything between the end of the graphics and
   0x44000000 ("graphics-aperture0").
5. The kernel's boot script starts the flash driver, the CAN download server
   (`vsfdi_jade` / `vsfdp`), and then `hmi`.

## Rules for the graphics image

| Rule | If broken |
|---|---|
| `image_size` ≤ 0x1000000 (16 MiB) | not loaded |
| word at `image_size` = 0x00FF7EEB | not loaded |
| 32-bit words of the first `image_size` bytes sum to 0 | not checked at boot here; keep it right anyway |

"Not loaded" is not a clean failure. The display memory is then computed from
address 0 instead of the end of the graphics. Measured by running the startup
code in an emulator (`loader_emulator.py`):

| Image | Result | Display memory starts at |
|---|---|---|
| stock | loaded to 0x401D3000 | 0x41057000, 47.7 MiB |
| one icon edited, old `ftool.py pack` | `IFS3 invalid signature`, not loaded | 0x00E84000 (invalid) |
| same edit, current version | loaded | 0x41057000 |

Every byte added to the graphics comes out of display memory. At the 16 MiB
limit the display still has about 46 MiB. How much `hmi` needs is not known
without IFS2.

## Programs in the gauge app image

In both gauge apps examined (14C088-AJB, -EB), all 29 programs start at a
multiple of 4096 bytes; the graphics image has no such padding. Tool versions
before 2026-12-24 dropped the padding when rebuilding.

## Bitmap header

| Offset | Field |
|---|---|
| 0, 2 | width, height (u16) |
| 4 | 0x02 opaque, 0x82 one-bit transparency, 0x03 separate mask plane |
| 5 | always 0x80 |
| 6 | format: 4 raw, 5 RLE, 6 raw + mask, 7 RLE + mask, 2 raw + mask with unpadded rows |

Raw formats store one spare row when the height is not a power of two (never
for format 2), then pad to a multiple of 64 bytes. With a mask, the mask plane
starts after the spare row. All 307 stock bitmaps follow these rules.

## Oddities in the stock graphics

- `fuel_telltale.ddb` and `low_fuel_telltale.ddb` each exist twice, 42x36 and
  56x36, under the same path. Which one is displayed is not known.
- `tow_haul_telltale.ddb` is present.
