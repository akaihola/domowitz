import numpy as np

from score import Strike, extract


def test_window_owns_attack_and_keeps_release_across_boundary():
    frames = np.zeros((1001, 1))
    frames[749:765] = 0.9
    result = {
        "est_note_events": [
            {"onset_time": t, "offset_time": t + 1, "midi_note": 60, "velocity": 88}
            for t in (2.49, 2.5, 7.25, 7.5)
        ],
        "output_dict": {"pedal_frame_output": frames},
    }
    part = extract(result, 5, 2.5)
    assert part.notes == [Strike(5, 60, 88, 6), Strike(9.75, 60, 88, 10.75)]
    assert part.sustain == bytes(499) + b"\x01"
