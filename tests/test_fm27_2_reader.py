"""The save reader the app ships reads FM27 27.2 training calendars and mentoring groups.

fmsave 0.18.1 from PyPI reads a 27.2 save's players but not its mentoring groups, so the app
uses the patched copy in vendor/fmsave until an fmsave release covers 27.2. If this fails after
switching back to a PyPI release, that release doesn't read 27.2 mentoring groups yet.
"""

from fmsave.readers.training import find_training_layout

TRAINING_SCHEMA = 32


def test_fm27_2_saves_read_their_weekly_training_records():
    layout = find_training_layout(TRAINING_SCHEMA, "27.2.0+2531741")
    assert layout.week_lead_byte == 0x0C
    assert layout.week_record_fixed_bytes == 81
    assert layout.block_tail_bytes == 33


def test_a_27_2_hotfix_build_tries_the_same_layout():
    assert find_training_layout(TRAINING_SCHEMA, "27.2.1+2540000").week_lead_byte == 0x0C


def test_earlier_fm27_saves_read_as_before():
    for build in ("27.0.0+2486695", "27.1.0+2505117", "27.1.1+2511875"):
        layout = find_training_layout(TRAINING_SCHEMA, build)
        assert layout.week_lead_byte == 0x0B
        assert layout.week_record_fixed_bytes == 80
        assert layout.block_tail_bytes == 32
