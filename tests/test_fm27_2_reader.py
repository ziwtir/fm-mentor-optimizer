"""fmsave 0.18.2 reads FM27 27.2 training calendars, and with them the mentoring groups.

If this fails after an fmsave upgrade, that release has stopped reading 27.2 saves' groups.
"""

from fmsave.readers.training import find_training_layout

TRAINING_SCHEMA = 32


def test_fm27_2_saves_read_their_weekly_training_records():
    layout = find_training_layout(TRAINING_SCHEMA, "27.2.0+2531741")
    assert layout.week_lead_byte == 0x0C
    assert layout.week_record_fixed_bytes == 81
    assert layout.block_tail_bytes == 33


def test_earlier_fm27_saves_read_as_before():
    for build in ("27.0.0+2486695", "27.1.0+2505117", "27.1.1+2511875"):
        layout = find_training_layout(TRAINING_SCHEMA, build)
        assert layout.week_lead_byte == 0x0B
        assert layout.week_record_fixed_bytes == 80
        assert layout.block_tail_bytes == 32
