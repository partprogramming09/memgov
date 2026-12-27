import json
import unittest

from memgov.trace import NotMeasured, TraceError, parse

START = '{"v":1,"t":"start","qpc":1000,"freq":1000,"unix_ms":50000}\n'
END = '{"v":1,"t":"end"}\n'


def memory(**change):
    return json.dumps({"made": 0, "made_bytes": 0, "gone": 0, "gone_bytes": 0, "unsized": 0, "untagged": 0,
                       "offered": 0, "reclaimed": 0, "evicted": 0, "resident": 0, **change})


def tick(frames, queries=0, dropped=0, lowered="null", memory="null"):
    return '{"v":1,"t":"tick","frames":%s,"budget_queries":%d,"lowered":%s,"dropped":%d,"memory":%s}\n' % (frames, queries, lowered, dropped, memory)


class ParseTest(unittest.TestCase):
    def test_converts_frames_to_wall_clock(self):
        t = parse(START + tick([1016, 1032], 3) + tick([1048], 5) + END)
        self.assertEqual(t.frames_ms, [50016.0, 50032.0, 50048.0])
        self.assertEqual((t.budget_queries, t.clean_end), (5, True))

    def test_loaded_without_frames_is_zero_not_missing(self):
        self.assertEqual(parse(START + END).frames_ms, [])

    def test_unhooked_budget_is_unknown_not_zero(self):
        line = '{"v":1,"t":"tick","frames":[],"budget_queries":null,"lowered":null,"dropped":0,"memory":null}\n'
        self.assertIsNone(parse(START + line + END).budget_queries)

    def test_lowered_answers(self):
        for value, expected in (("null", None), ("0", 0), ("2", 2)):
            with self.subTest(value):
                self.assertEqual(parse(START + tick([], lowered=value) + END).lowered, expected)

    def test_memory_made_and_destroyed(self):
        mb = 1 << 20
        t = parse(START + tick([]) + tick([], memory=memory(made=3, made_bytes=300 * mb))
                  + tick([], memory=memory(made=4, made_bytes=310 * mb, gone=2, gone_bytes=200 * mb)) + END)
        self.assertEqual((t.memory["made"], t.memory["gone_bytes"], t.live_peak), (4, 200 * mb, 300 * mb))

    def test_memory_over_time_uses_the_frame_clock(self):
        made = lambda n: memory(made=n, made_bytes=n)
        t = parse(START + tick([1000], memory=made(1)) + tick([6000], memory=made(2)) + tick([], memory=made(3))
                  + tick([12000], memory=made(4)) + tick([40000], memory=made(5))
                  + tick([42000], memory=made(6)) + END)
        self.assertEqual(t.memory_at, [(0.0, 1, 0), (11.0, 4, 0), (39.0, 5, 0), (41.0, 6, 0)])

    def test_unhooked_memory_is_unknown_not_zero(self):
        t = parse(START + tick([]) + END)
        self.assertEqual((t.memory, t.live_peak), (None, None))
        self.assertEqual(parse(START + tick([], memory=memory()) + END).live_peak, 0)

    def test_killed_game_is_kept_and_flagged(self):
        self.assertFalse(parse(START + tick([1016])).clean_end)

    def test_wrapper_never_loaded_is_not_measured(self):
        with self.assertRaises(NotMeasured):
            parse("")

    def test_bad_traces_are_rejected(self):
        cases = {
            "cut line": START + tick([1016])[:-9],
            "not json": START + "hello\n",
            "no start": tick([1016]),
            "second start": START + START,
            "unknown type": START + '{"v":1,"t":"x"}\n',
            "unknown version": START.replace('"v":1', '"v":2'),
            "missing field": START + '{"v":1,"t":"tick","frames":[]}\n',
            "zero frequency": START.replace('"freq":1000', '"freq":0'),
            "time goes back": START + tick([1032, 1016]),
            "text as frame": START + tick('["1016"]'),
            "lost frames": START + tick([1016], dropped=1),
            "destroyed more than made": START + tick([], memory=memory(gone=1)),
            "memory without a field": START + tick([], memory='{"made":1}'),
            "negative memory": START + tick([], memory=memory(made=-1)),
            "memory goes back": START + tick([], memory=memory(made=2)) + tick([], memory=memory(made=1)),
            "data after end": START + END + tick([1016]),
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(TraceError):
                parse(text)


if __name__ == "__main__":
    unittest.main()
