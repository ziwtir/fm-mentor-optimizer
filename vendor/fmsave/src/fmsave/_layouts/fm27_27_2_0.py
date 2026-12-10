"""Build-specific layouts for FM27 27.2.0+2531741.

Only `training_man` is registered. Measured on one career saved just before the update
(27.1.1+2511875, 17 Feb) and twice after it (27.2.0+2531741, 19 Feb and later), four team
blocks each: every weekly record now leads with 0x0c instead of 0x0b and carries one more
byte after its schedule name (fixed part 81 rather than 80), and each team block's tail is 33
bytes rather than 32, its first byte 0x0a rather than 0x09. The mentoring groups that follow
read byte for byte as on 27.1.1: the save from two days after the update holds the same five
groups with the same members as the one from before it.

The build is not added to KNOWN_BUILDS, so every other region still borrows its layout and the
save keeps its unverified-build warning.
"""

from dataclasses import replace

from fmsave._layouts import LayoutEntry, fm27_27_0_0

BUILD = "27.2.0+2531741"
KNOWN_BUILDS: tuple[str, ...] = ()

TRAINING = replace(
    fm27_27_0_0.TRAINING,
    week_lead_byte=0x0C,
    week_record_fixed_bytes=81,
    block_tail_bytes=33,
)

LAYOUTS = (LayoutEntry("training_man", 32, BUILD, TRAINING),)
