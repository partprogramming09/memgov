import unittest

from memgov.judge import Sample, judge


def frames(stalls=(), count=400, step=16.0):
    t, out = 0.0, [0.0]
    for i in range(1, count):
        t += stalls[i] if i in stalls else step
        out.append(t)
    return out


def samples(until_ms, swap=(), disk=None, every=50, bytes_read=1 << 20):
    """swap y disk: tramos (desde, hasta) en ms en que el Mac lee del swap y el juego lee del disco."""
    disk = swap if disk is None else disk
    out, pages, read = [], 0, 0
    for t in range(-200, int(until_ms) + 400, every):
        pages += 10 * any(a <= t <= b for a, b in swap)
        read += bytes_read * any(a <= t <= b for a, b in disk)
        out.append(Sample(float(t), read, pages, 1, 500))
    return out


class JudgeTest(unittest.TestCase):
    def test_labels(self):
        f = frames({200: 150.0})
        at, always = f[199], [(-200, 1e9)]
        stall = [(at, at + 150)]
        cases = [
            ("no swap", samples(f[-1]), "does not coincide"),
            ("the game reads swap during the stall", samples(f[-1], stall), "coincides"),
            ("another program swaps", samples(f[-1], stall, []), "does not coincide"),
            ("another program swaps all the time", samples(f[-1], always, []), "does not coincide"),
            ("the game loads files", samples(f[-1], [], stall), "does not coincide"),
            ("swap long after", samples(f[-1], [(at + 1500, at + 1700)]), "does not coincide"),
            ("swap all the time says nothing", samples(f[-1], always), "inconclusive"),
            ("the game's disk is unknown", [s._replace(disk_bytes=None) for s in samples(f[-1], stall)], "inconclusive"),
            ("no samples", [], "inconclusive"),
            ("samples stop before the stall", samples(at - 900), "inconclusive"),
        ]
        for name, s, expected in cases:
            with self.subTest(name):
                self.assertEqual([x.label for x in judge(f, s).stutters], [expected])

    def test_long_and_frequent_swap_stutters_are_not_taken_for_chance(self):
        f = frames({i: 1000.0 for i in range(100, 400, 50)})
        stalls = [(a, b) for a, b in zip(f, f[1:]) if b - a > 500]
        self.assertEqual([x.label for x in judge(f, samples(f[-1], stalls)).stutters], ["coincides"] * 6)

    def test_healthy_runs_have_no_stutters(self):
        cases = {
            "steady 60": frames(),
            "steady 20 fps is slow, not a stutter": frames(step=50.0),
            "one frame late at 60": frames({200: 32.0}),
            "slow start": frames({3: 2000.0}),
        }
        for name, f in cases.items():
            with self.subTest(name):
                self.assertEqual(judge(f, samples(f[-1])).stutters, [])

    def test_how_late_a_frame_must_be(self):
        for step, late, found in ((8.0, 32.0, 0), (8.0, 33.0, 1), (16.0, 39.0, 0), (16.0, 40.0, 1)):
            with self.subTest(step=step, late=late):
                f = frames({200: late}, step=step)
                self.assertEqual(len(judge(f, samples(f[-1])).stutters), found)

    def test_missing_readings_never_accuse_nor_clear(self):
        f = frames({200: 500.0})
        at = f[199]
        full = samples(f[-1], [(at, at + 500)])
        last = next(i for i, s in enumerate(full) if s.t_ms >= at + 500)
        cases = [
            ("readings every 250 ms are enough", samples(f[-1], [(at, at + 500)], every=250), "coincides"),
            ("readings every 251 ms are not", samples(f[-1], [(at, at + 500)], every=251), "inconclusive"),
            ("one gap in the middle", [s for s in full if not at + 100 < s.t_ms < at + 400], "inconclusive"),
            ("the first reading is the one before the stall", [s for s in full if s.t_ms > at - 50], "coincides"),
            ("the readings begin inside the stall", [s for s in full if s.t_ms > at], "inconclusive"),
            ("swap right after the stall", samples(f[-1], [(at + 510, at + 530)], every=5), "does not coincide"),
            ("the disk of the last one is unknown", [s._replace(disk_bytes=None) if i == last else s for i, s in enumerate(full)], "inconclusive"),
        ]
        for name, s, expected in cases:
            with self.subTest(name):
                self.assertEqual([x.label for x in judge(f, s).stutters], [expected])

    def test_reading_too_little_to_explain_the_stutter_accuses_nobody(self):
        # medido el 29 dic 2026: en paradas de 150 ms sin relación, el juego leyó de 4 a 36 KB; en las de verdad, 65 MB
        f = frames({200: 150.0})
        stall = [(f[199] + 40, f[199] + 80)]
        for name, read, expected in (("one page", 4096, "inconclusive"), ("36 KB", 36 << 10, "inconclusive"), ("just under 1 KB per ms", 150_000, "inconclusive"),
                                     ("1 KB per ms", 154_000, "coincides"), ("a real one", 65 << 20, "coincides")):
            with self.subTest(name):
                self.assertEqual([x.label for x in judge(f, samples(f[-1], stall, bytes_read=read)).stutters], [expected])

    def test_small_reads_all_the_time_do_not_hide_a_real_one(self):
        f = frames({200: 150.0})
        quiet = samples(f[-1], [(-200, 1e9)], bytes_read=4096)
        late = [s._replace(disk_bytes=s.disk_bytes + (65 << 20)) if s.t_ms > f[199] + 50 else s for s in quiet]
        self.assertEqual([x.label for x in judge(f, late).stutters], ["coincides"])

    def test_too_few_frames_is_inconclusive(self):
        for n, enough in ((0, False), (1, False), (61, False), (62, True)):
            with self.subTest(n):
                self.assertEqual(judge(frames(count=n) if n else [], []).enough, enough)


if __name__ == "__main__":
    unittest.main()
