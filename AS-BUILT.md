# JS7T as-built settings (block 720)

What each instrument cluster as-built setting does in the Mondeo **JS7T**
firmware. It was worked out only by tracing the firmware code
(`JS7T-14C026-AJB` and `JS7T-14C088-AJB`), not from forum lists or FORScan
labels. See [FIRMWARE.md](FIRMWARE.md) for how the firmware files fit together.

> [!WARNING]
> - Save your original as-built values before changing anything.
> - This page is for JS7T only. Other firmware (JB5T, KS7T) uses some bits
>   differently.
> - Some options make the cluster expect messages from another module. Turning
>   on one the car doesn't have can set a trouble code. The codes listed are the
>   ones that could be identified and may not be complete.
> - A menu item can appear and still do nothing if the car doesn't support the
>   feature.

## Contents

- [How to read the tables](#how-to-read-the-tables)
- [720-01](#720-01) | [720-02](#720-02) | [720-03](#720-03) | [720-04](#720-04) | [720-05](#720-05) | [720-06](#720-06) | [720-07](#720-07)
- [Values that use several bits](#values-that-use-several-bits)
- [Confirmed in a car](#confirmed-in-a-car)
- [Limits](#limits)
- [Where to look in the code](#where-to-look-in-the-code)

## How to read the tables

- **Bits** is a hex mask within the byte. For example, `04` in a byte that reads
  `52` gives `56` when turned on.
- Where a setting uses several bits, its values are counted from its lowest bit.
  For example, with `60`, value 1 is `20`, value 2 is `40` and value 3 is `60`.
- **Default** is the value (decimal, counted the same way) that the firmware
  loads when nothing is stored. It is not a recommended value.
- For menu items, on (1) shows the item and off (0) hides it, unless the row
  says otherwise.
- The last byte of each line is a checksum: the low byte of
  `07 + 20 + block + line + data bytes`, in hex. FORScan normally works this out.

| Confidence | Meaning | Settings |
|---|---|---|
| Tested | Changed on its own in an emulator, and the matching output changed | 80 |
| Traced | Followed through the code by reading it | 39 |
| Likely | Read by the code for that feature, but the exact effect isn't confirmed | 27 |
| Unknown | Used by the firmware, but its purpose wasn't found | 21 |

"Tested" does not mean tested in a car. See
[Confirmed in a car](#confirmed-in-a-car).

## 720-01

### 720-01-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `80` | 1 | Read in two places; changes internal request 0x82. Purpose not found | Unknown |  |
| 1 | `60` | 1 | All-wheel drive type. The code checks for 0, 1 and 2; also gates the AWD warnings | Tested |  |
| 1 | `10` | 0 | Automatic engine idle shutdown: must be 0 for the menu item to show. The warning reads it too | Tested |  |
| 1 | `08` | 0 | Automatic engine idle shutdown: must be 1, with the bit above at 0, for the menu item to show. The warning reads it too | Tested |  |
| 1 | `04` | 1 | Brake/ABS equipment. Gates `u8CheckBrakeSysWrn`, one light at signal offset 0 (no name) and part of the brake light | Tested |  |
| 1 | `02` | 0 | Adaptive cruise menu item; needs this bit and the next one | Tested |  |
| 1 | `01` | 1 | Adaptive cruise: distance display, status and warnings | Tested |  |
| 2 | `80` | 0 | Adaptive headlamps submenu (`u8StgAHLSubMenuConfig`) | Traced | U0241-00 |
| 2 | `40` | 0 | Read next to a message (0x73AC) that is otherwise used for the diesel particulate filter warning | Likely |  |
| 2 | `20` | 0 | AdvanceTrac / traction control menu item and status | Tested |  |
| 2 | `10` | 0 | Default distance unit (status 1 or 2) when no choice is stored | Tested |  |
| 2 | `08` | 0 | Gates the traction control warning (`u8TractionControlWrn`) | Likely |  |
| 2 | `04` | 0 | Auto high beam menu item | Traced |  |
| 2 | `02` | 0 | Autolamp delay menu item | Traced |  |
| 2 | `01` | 1 | Autolock menu item | Traced |  |
| 3 | `80` | 0 | Adaptive headlamp traffic side menu item | Traced |  |
| 3 | `40` | 0 | Auto relock menu item | Traced |  |
| 3 | `20` | 0 | Auto stop-start page, menu and light | Tested |  |
| 3 | `10` | 1 | Auto unlock menu item | Traced |  |
| 3 | `08` | 0 | Loads 125 (off: 0) into the trip/fuel setup. Purpose not found | Unknown |  |
| 3 | `04` | 1 | Average speed page. **Confirmed in a car** | Tested |  |
| 3 | `02` | 0 | Intelligent AWD page (wheel torque display) | Tested |  |
| 4 | `80` | 1 | Ignition-on check on message 0x71A8. Purpose not found | Unknown |  |
| 4 | `40` | 1 | The cluster rewrites this bit by itself (0x964A) after watching the car. Purpose not found | Unknown | U0452-81 |
| 4 | `20` | 1 | Also rewritten by the cluster itself. Purpose not found | Unknown | U0452-81 |
| 4 | `10` | 1 | Also rewritten by the cluster itself. Purpose not found | Unknown |  |
| 4 | `08` | 0 | Adjustable damping (CCD) menu items: standalone or combined | Tested | U0122-00 |
| 4 | `06` | 2 | Values 0, 1 and 2 are checked in a large message decoder (0x209B0 to 0x21FCA). Purpose not found | Unknown | U0193-00 |
| 4 | `01` | 0 | City Safety menu item and warning | Tested | U0121-00 |
| 5 | `80` | 1 | Approach detection menu item | Traced |  |
| 5 | `40` | 1 | Compass display | Tested |  |
| 5 | `20` | 0 | Courtesy wipe menu item | Traced |  |
| 5 | `10` | 1 | Cross traffic alert menu, status and warning | Tested | U0533-82, U0534-82 |
| 5 | `0C` | 1 | Park slot chime type (the code checks for 1, 2 and 3) | Likely |  |
| 5 | `02` | 1 | Auto high beam indicator (`u8AutoHighBeamRTT`) | Traced |  |

Not used by this firmware: byte 3 bits `01`, byte 5 bits `01`.

### 720-01-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `20` | 0 | Miles-to-empty sensitivity menu item | Tested |  |
| 1 | `0C` | 2 | Power liftgate or decklid menu: 1 and 2 liftgate, 0 and 3 decklid. Also read by the door ajar code | Tested |  |
| 1 | `02` | 0 | Driver alert menu, status and warning | Tested |  |
| 1 | `01` | 0 | Left or right hand drive seat layout | Tested |  |
| 2 | `80` | 0 | Read in the units / fuel economy setup (0x150AC, 0x63570) | Likely |  |
| 2 | `40` | 0 | Changes internal request 0x56 in a large display function. Purpose not found | Unknown |  |
| 2 | `30` | 1 | Values 1 and 2 both enable an engine-running check (0x3CFCA). Purpose not found | Unknown |  |
| 2 | `08` | 1 | Easy entry/exit seat menu item | Traced | U0260-00 |
| 2 | `04` | 0 | Electronic parking brake: light, ECE setting and warning | Tested | U0121-00 |
| 2 | `02` | 1 | Power steering warning | Tested |  |
| 2 | `01` | 1 | Brake message check (0x39E7C), only together with stability control value 2 or 3 | Likely |  |
| 3 | `C0` | 0 | Collision warning type: 1 = sensitivity menu, 2 = front distance alert menu. Also the pre-collision warning | Tested | U0104-00 |
| 3 | `20` | 0 | Read in the fuel economy setup (0x63570) | Likely |  |
| 3 | `10` | 1 | Front fog lamp indicator | Traced |  |
| 3 | `08` | 0 | Frost indicator: on at 4 C (39 F) or below, off above, ignition on only, with a delay | Tested |  |
| 3 | `04` | 0 | Fuel operated heater menus and messages | Tested |  |
| 3 | `02` | 0 | Picks one of two limits (off 25000, on 9500) in 0x9F22. Purpose not found | Unknown |  |

Not used by this firmware: byte 1 bits `D0`, byte 3 bits `01`.

## 720-02

### 720-02-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `80` | 0 | Sets the starting value of a stored preference at power-up and settings reset (0x150AC, 0x1CC5C) | Unknown |  |
| 1 | `40` | 0 | Copied unchanged into a data block (0x400052E0). Purpose not found | Unknown |  |
| 1 | `20` | 0 | Remote window open/close menu items; either this bit or the next shows them. This one also changes the status | Traced |  |
| 1 | `10` | 0 | Remote window open/close menu items (see the bit above) | Traced |  |
| 1 | `08` | 1 | Read by the door ajar code (0x45680) | Likely |  |
| 1 | `04` | 1 | Fuel history page | Tested |  |
| 1 | `02` | 0 | Instant fuel economy display type; also changes the economy values | Tested |  |
| 1 | `01` | 1 | Instant fuel economy page | Tested |  |
| 2 | `80` | 1 | Read beside a message (0x716C) used for the parking brake and brake fluid warnings | Likely |  |
| 2 | `40` | 0 | Daytime running lamps menu item | Traced |  |
| 2 | `30` | 0 | Lane assist type. Mode menu at 2 only, intensity menu at 1 or 2; also changes the lane warning | Tested |  |
| 2 | `04` | 0 | Low washer fluid indicator | Tested |  |
| 3 | `80` | 0 | Mirror autofold menu item | Traced | U0199-00 |
| 3 | `40` | 0 | Mirror reverse tilt menu item (`u8StgMirrorRevTiltConfig`) | Traced |  |
| 3 | `20` | 1 | Read (inverted) in the large message decoder (0x2139A, 0x22C68). Purpose not found | Unknown |  |
| 3 | `10` | 0 | MyKey do not disturb menu item | Tested |  |
| 3 | `08` | 0 | MyKey 911 Assist menu item | Tested |  |
| 3 | `04` | 0 | MyKey: all MyKey menu items | Tested |  |
| 3 | `01` | 0 | Auto hold warning | Tested |  |
| 4 | `E0` | 3 | MyKey speed choices. Limiter: 1 = 65/70/75/80 mph (105 to 129 km/h), 2 = 62/68/75/81 mph (100 to 130 km/h), 4 = 87 mph (140 km/h), others = 80 mph (129 km/h). Warning: 3 = 45/55/65 mph, 0 and 4 to 7 = 47/56/62 mph, 1 and 2 = neither of those sets | Tested |  |
| 4 | `10` | 1 | MyKey volume limit menu item | Tested |  |
| 4 | `08` | 1 | Only changes which missing-data code is watched for (U0424 or U0557) | Traced | U0424-80, U0424-81, U0557-80, U0557-81 |
| 4 | `01` | 0 | Neutral tow menu item; also used by the shift-by-wire messages | Tested |  |
| 5 | `20` | 0 | Enables a check (0x1374C) on two messages, one shared with auto stop-start. Purpose not found | Unknown |  |
| 5 | `10` | 1 | Oil life page and oil change warnings | Tested |  |
| 5 | `04` | 0 | One or two stage unlock menu item | Traced |  |
| 5 | `02` | 0 | Outside temperature. **Confirmed in a car** | Tested | U0424-80, U0424-81 |
| 5 | `01` | 0 | Overspeed indicator (`u8GCCOverspeedRTT`); also read by the upshift light. The code checks for both on and off | Likely |  |

Not used by this firmware: byte 2 bits `0B`, byte 3 bits `02`, byte 4 bits `06`, byte 5 bits `C8`.

### 720-02-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `80` | 0 | Read by the park lock / not-in-Park messages (0x469F2, 0x4B244) | Likely |  |
| 1 | `40` | 0 | Perimeter alarm guard menu item | Tested |  |
| 1 | `20` | 0 | Read by the park aid warning code (0x458E4) | Likely |  |
| 1 | `10` | 0 | Rear park aid menu item and status | Tested |  |
| 1 | `08` | 0 | Push-button start setting; key and MyKey messages | Tested | U0140-00 |
| 1 | `04` | 0 | Power liftgate menu item and status | Tested |  |
| 1 | `02` | 0 | "MyKey park aid cannot be deactivated" message | Likely |  |
| 1 | `01` | 0 | Read beside the power liftgate bit in 0x3D52E | Likely |  |
| 2 | `80` | 0 | Rain sensing wipers menu item | Traced |  |
| 2 | `40` | 0 | Read by the seat belt display code (0x41B76, 0x42202) | Likely |  |
| 2 | `3C` | 0 | Rear belt monitor seat layout, 4-bit value | Tested |  |
| 2 | `02` | 1 | Rear fog lamp indicator | Traced |  |
| 3 | `80` | 0 | Remote start climate menu items | Traced |  |
| 3 | `40` | 0 | Remote start seat and wheel: starting status | Tested |  |
| 3 | `20` | 0 | Remote start: system and duration items, and required for every remote start item | Traced | U0256-00 |
| 3 | `10` | 0 | Remote start seat and wheel choices (0x170EA, 0x17228) | Likely |  |
| 3 | `08` | 0 | Remote start menu handling (0x1E704) | Likely |  |
| 3 | `04` | 0 | Remote start: 1 = seat and wheel items, 0 = seat only item | Tested |  |
| 3 | `01` | 1 | "Transmission not in Park" warnings | Likely |  |

Not used by this firmware: byte 2 bits `01`, byte 3 bits `02`.

## 720-03

### 720-03-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `80` | 0 | Shift-by-wire messages. The code checks for both on and off | Tested | U0103-00, U019E-00 |
| 1 | `40` | 1 | Blind spot monitoring menu, status, warning and off indicator | Tested | U0533-82 |
| 1 | `20` | 1 | Side marker (parking lamp) indicator | Traced |  |
| 1 | `10` | 0 | Picks a different result (7 instead of 1) in 0x3538C, close to the tachometer code. Purpose not found | Unknown |  |
| 1 | `04` | 0 | Traffic signs: warning-change menu item and overspeed threshold unit | Tested |  |
| 1 | `02` | 0 | Upshift light | Likely |  |
| 2 | `0F` | 2 | Fuel tank size, high 4 bits | Traced |  |
| 3 | `FF` | 113 | Fuel tank size, low 8 bits | Traced |  |

Not used by this firmware: byte 1 bits `09`, byte 2 bits `F0`, byte 4, byte 5.

### 720-03-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `C0` | 0 | Stability control type: 0 = none; the code also checks for 1, 2 and 3. Gates the stability control and stability off lights | Tested |  |
| 1 | `08` | 1 | Tire pressure monitoring: light and warnings | Tested | U0422-00 |
| 1 | `04` | 0 | Tire pressure menu layout: 0 = standalone monitor item, 1 = submenu with reset | Tested |  |
| 1 | `02` | 0 | Transmission type, copied to `u8TransTypeConfig`. 1 also shows hill start assist. Used by the wrench light and park lock | Tested |  |
| 1 | `01` | 1 | Read by the gauge code (0x34E82); changes internal request 0x86. Purpose not found | Unknown |  |
| 2 | `80` | 0 | Traffic sign recognition: signs and menus | Tested | U023A-00 |
| 2 | `40` | 1 | Trailer sway menu item and status | Tested |  |
| 2 | `08` | 0 | Welcome sequence | Tested |  |
| 3 | `01` | 0 | Trailer warnings | Tested |  |

Not used by this firmware: byte 1 bits `30`, byte 2 bits `37`, byte 3 bits `FE`.

## 720-04

### 720-04-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `10` | 0 | Instant economy with a number: only selects another scale. No visible change in the car it was tried in | Tested |  |
| 1 | `0C` | 0 | Tire pressure units. Status is 0, 0, 1, 2 for values 0 to 3 | Tested |  |
| 1 | `01` | 0 | Low beam malfunction indicator | Traced |  |
| 2 | `80` | 0 | Recommended (placard) tire pressures. 1 hides the bar unit in the setup I tested | Tested |  |
| 2 | `02` | 0 | Changes starting values across the economy and averaging code (0xDC18 to 0xFEB2) | Likely |  |
| 2 | `01` | 1 | Turn signal level follows speed: off = fixed 2; on = 0 up to 40 mph, 2 at 50, 4 at 60, 5 from 70 | Traced |  |
| 3 | `04` | 0 | Active steering warning | Tested |  |
| 3 | `02` | 0 | Upshift light | Likely |  |
| 3 | `01` | 0 | Collision warning active braking menu item | Traced |  |
| 4 | `80` | 0 | Chime menu and park slot chime items | Tested |  |
| 4 | `40` | 0 | Traffic sign overspeed chime menu item (0x179B2) and its chime | Likely |  |
| 4 | `30` | 0 | Park lock control: 1 and 3 show the personal menu item, 2 shows the non-personal one, 0 shows neither | Tested | U0140-00 |
| 4 | `08` | 0 | Park lock control enabled status | Likely | U0140-00 |
| 4 | `04` | 0 | Electronic brake ECE setting | Tested |  |
| 4 | `01` | 0 | Adaptive steering menu items | Traced | U0126-00 |
| 5 | `80` | 0 | Low fuel warning: 1 skips several of its conditions | Likely |  |
| 5 | `7F` | 1 | Low fuel warning: distance limit, 0 to 81 (larger is treated as 81) | Traced |  |

Not used by this firmware: byte 1 bits `E2`, byte 2 bits `7C`, byte 3 bits `F8`, byte 4 bits `02`.

### 720-04-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `FF` | 85 | Country code, first letter (ASCII) | Traced |  |
| 2 | `FF` | 83 | Country code, second letter (ASCII) | Traced |  |
| 3 | `18` | 1 | Tachometer red line: 0 off, any other value on | Tested |  |
| 3 | `04` | 0 | Low fuel warning: picks one of two sets of distance limits | Likely |  |
| 3 | `02` | 0 | Park aid warning | Tested | U0159-00 |
| 3 | `01` | 0 | High beam indicator. The code checks for both on and off | Traced |  |

Not used by this firmware: byte 3 bits `E0`.

## 720-05

### 720-05-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `80` | 0 | AM/FM in the audio menu | Tested |  |
| 1 | `40` | 0 | CD in the audio menu | Tested |  |
| 1 | `20` | 0 | DAB in the audio menu | Tested |  |
| 1 | `10` | 0 | Sirius in the audio menu | Tested |  |
| 1 | `08` | 1 | Copied into the audio/phone data (0x2DE6A). Purpose not found | Unknown |  |
| 2 | `20` | 0 | Entertainment menu | Tested |  |
| 2 | `10` | 0 | Navigation menu | Tested |  |
| 2 | `08` | 0 | Phone menu | Tested |  |

Not used by this firmware: byte 1 bits `07`, byte 2 bits `C7`, byte 3, byte 4, byte 5.

### 720-05-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 3 | `F8` | 1 | The code checks for 1, 2, 4, 8 and 16; changes requests 0x82 and 0x86. Purpose not found | Unknown |  |
| 3 | `04` | 0 | Front park aid menu, status and warning. The code checks for both on and off | Tested | U0159-00 |
| 3 | `02` | 0 | Language list order; also used to pick the starting language | Traced |  |
| 3 | `01` | 1 | Gates part of the audio source code (0x2D5F2). Purpose not found | Unknown |  |

Not used by this firmware: byte 1, byte 2.

## 720-06

### 720-06-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 3 | `40` | 1 | Audible locking feedback menu item | Traced |  |
| 3 | `20` | 1 | Visual locking feedback menu item | Traced |  |
| 3 | `0F` | 2 | Copied into the trip/fuel setup. Purpose not found | Unknown |  |

Not used by this firmware: byte 1, byte 2, byte 3 bits `90`, byte 4, byte 5.

### 720-06-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 2 | `80` | 0 | Brake light picture: 0 sends 1, 1 sends 2 | Tested |  |
| 2 | `1F` | 1 | Third input to the language choice; a change makes the cluster choose again | Traced |  |

Not used by this firmware: byte 1, byte 2 bits `60`, byte 3.

## 720-07

### 720-07-01

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `18` | 0 | Adaptive cruise and distance alert; 1 and 2 change the pre-collision warning (`u8PreCollisionWrn`) | Tested |  |
| 1 | `04` | 1 | AWD warning (`u8CheckAwd4wd4x4Wrn`) | Tested |  |
| 2 | `20` | 0 | Read in the damping/steering menu setup (0x14758). Effect not found | Unknown |  |
| 2 | `01` | 1 | Digital speedometer value (0x12B1C) | Likely |  |
| 4 | `02` | 0 | Adaptive headlamps warning | Tested |  |
| 5 | `08` | 0 | AWD and power transfer unit warnings | Likely |  |
| 5 | `04` | 1 | Terrain management | Likely |  |

Not used by this firmware: byte 1 bits `E3`, byte 2 bits `DE`, byte 3, byte 4 bits `FD`, byte 5 bits `F3`.

### 720-07-02

| Byte | Bits | Default | Setting | Confidence | Trouble code |
|---|---|---|---|---|---|
| 1 | `01` | 0 | Lane assist warning | Tested |  |
| 2 | `30` | 0 | Terrain management: mode display and warnings; the value selects the type | Tested |  |
| 3 | `40` | 0 | MyKey: 0 = 911 Assist item, 1 = Emergency Assist item | Tested |  |
| 3 | `08` | 0 | Tachometer source: 0 or 1 picks a different engine speed input | Traced |  |

Not used by this firmware: byte 1 bits `FE`, byte 2 bits `CF`, byte 3 bits `B7`.

## Values that use several bits

**Fuel tank size:** `720-03-01`, low half of byte 2 plus all of byte 3. This is
one 12-bit number, used in the range calculation. The default is `271` hex (625).

**Country:** `720-04-02`, bytes 1 and 2. These are two ASCII letters, for example
`5553` = "US". The firmware looks them up in a table of 168 codes to choose the
language group. "US" is not in the table, so it uses group 0. Groups F9 to FF are
handled separately by the code.

<details>
<summary>Country groups</summary>

| Group | Countries |
|---|---|
| 03 | AR BL BR CI CO EC FK GY PA PE UY VE |
| 04 | AS NZ |
| 05 | AQ BX CB CH CQ HK LA MC MG SN |
| 06 | ID MY RP TH TW VM |
| 07 | AA NT |
| 08 | AF AG BA EG IZ JO KU LE LY MO MR MU QA SA SY TC TS YM |
| F9 | BM |
| FA | DJ IS SO SU |
| FB | CD ER |
| FC | GK MW RE |
| FD | CF CN CT EK GA GV NG NP TO TP |
| FE | AJ AL AM AN AO AU BE BG BK BN BO BU BY CE CG CM CV CY DA EI EN ET EZ FI FJ FO FP FR FX GB GG GH GI GL GM GR HR HU IC IN IT IV KE KG KZ LG LH LI LO LS LU MA MD MI MK ML MN MP MT MZ NC NI NL NO PK PL PO PP PU RO RS RW SE SF SG SH SI SL SM SP SR SV SW SZ TI TU TX TZ UG UK UP UV UZ VT ZA ZI |
| FF | JA KS |

</details>

## Confirmed in a car

Tried in a 2016 Ford Explorer running JS7T firmware:

| Setting | Line | Bits | Result |
|---|---|---|---|
| Average speed | 720-01-01, byte 3 | `04` | Works |
| Outside temperature | 720-02-01, byte 5 | `02` | Works |
| Instant economy with a number | 720-04-01, byte 1 | `10` | No visible change |

Everything else on this page comes from the code only. If you test a setting,
please open an issue with your car, what you changed and what happened.

## Limits

- This firmware stores blocks 720-01 to 720-07 only.
- "Not used" means no code was found that reads the bit. The check covered the
  settings lookup, the functions that read bytes directly, and other references
  to the stored data.
- The emulator tests changed one setting at a time, with the rest set as in one
  car. Results can differ with other combinations.
- Another seven settings are kept outside these lines and are not covered here.

## Where to look in the code

Addresses are in the controller program, `JS7T-14C026-AJB`.

| Item | Address |
|---|---|
| Settings lookup function | `0x203BA` |
| Settings table (265 entries: address, mask, shift) | `0x817E8` |
| Stored as-built data in memory (8 bytes per block) | `0x40001318` |
| Functions that read bytes directly | `0x2044E` (tank size), `0x2049A` (country), `0x207FE`, `0x2082E`, `0x20860`, `0x20890`, `0x208C0` |
| Function that writes a setting back | `0x203FA` |
| Menu table (47 rows of 40 bytes) | `0x800B0` |
| Indicator light tables | `0x884A8`, `0x88588` |
| Missing-message checks | `0x79FBA`, `0x7AB0A`, `0x7ADC2`, `0x7AF2E` |
| Trouble code table (4 bytes per code) | `0x88910` |
| Country table | `0x80B00` |
