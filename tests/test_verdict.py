import copy
import unittest

from memgov import FORMAT
from memgov import verdict as V

E_NOTIMPL, E_INVALIDARG = 0x80004001, 0x80070057


def steps(empty=10, filled=266, after=10, hr=0, back=True, restore_hr=0, slow=None, **restored):
    s = {"empty": {"mb": [empty]}, "filled": {"mb": [filled]}, "released": {"hr": hr, "mb": slow or [filled] + [after] * 5, "at_s": [0, 1, 5, 10, 15, 20]}, "done": {}}
    if back:
        s["restored"] = {"hr": restore_hr, "count": 16, "answered": 16, "changed": 0, "damaged": 0, **restored}
    return s


class JudgeTest(unittest.TestCase):
    def test_verdicts(self):
        cases = [
            ("offer_texture", steps(), V.OK, "gave the memory back"),
            ("offer_texture", steps(after=266), V.BETTER, "gives nothing back"),
            ("offer_texture", steps(after=140), V.UNKNOWN, "a part"),
            ("offer_texture", steps(after=266, answered=0), V.BROKEN, "does not say"),
            ("offer_texture", steps(after=266, answered=15), V.BROKEN, "1 of 16"),
            ("offer_buffer", steps(changed=2), V.BROKEN, "changed"),
            # si la capa rechaza la llamada, la prueba termina sin intentar recuperar
            ("offer_buffer", steps(hr=E_NOTIMPL, back=False), V.ABSENT, "0x80004001"),
            ("offer_buffer", steps(hr=E_INVALIDARG, back=False), V.BROKEN, "refuses"),
            ("evict12", steps(hr=E_NOTIMPL, back=False), V.ABSENT, "0x80004001"),
            ("evict12", steps(back=False), V.UNKNOWN, "restored"),
            ("offer_buffer", steps(filled=12, after=12), V.UNKNOWN, "cannot be seen"),
            ("mem_reset", steps(damaged=1), V.BROKEN, "had to keep"),
            # sin memoria o sin gráfica: le pasa al Mac, no es culpa de la capa
            ("offer_texture", steps(hr=0x8007000E, back=False), V.UNKNOWN, "0x8007000e"),
            ("offer_texture", steps(restore_hr=0x887A0005), V.UNKNOWN, "0x887a0005"),
            ("evict12", steps(restore_hr=E_INVALIDARG), V.UNKNOWN, "asking the content back"),
            ("destroy11", steps(back=False), V.OK, "gave the memory back"),
            ("destroy12", steps(back=False, after=140), V.BETTER, "keeps 130"),
            ("destroy11", steps(back=False, slow=[500, 400, 300, 200, 100, 20]), V.OK, "in 20 s"),
            ("destroy11", steps(back=False, slow=[500, 450, 400, 350, 300, 250]), V.UNKNOWN, "slowly"),
            # guardar más de lo que se destruyó sigue siendo legal
            ("destroy12", steps(back=False, after=700), V.BETTER, "keeps 690"),
        ]
        for probe, s, verdict, why in cases:
            with self.subTest(probe=probe, why=why):
                got = V.judge(probe, 256, s, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, got[1])

    def test_answers_that_do_not_blame_the_layer(self):
        for codes, verdict in (((0x80004001, 0x80004002, 0x887A0004, 0x80070032), V.ABSENT),
                               ((0x8007000E, 0x80070008, 0x800705AF, 0x887A0005, 0x887A0006, 0x887A0007), V.UNKNOWN)):
            for hr in codes:
                with self.subTest(hex(hr)):
                    self.assertEqual(V.judge("offer_texture", 256, steps(hr=hr, back=False), 16384)[0], verdict)
                    self.assertEqual(V.judge("offer_texture", 256, steps(restore_hr=hr), 16384)[0], verdict)

    def test_exact_limits(self):
        # con 160 MB, el 90 % son 144 y el 10 % son 16
        cases = [
            ("offer_texture", steps(empty=10, filled=154, after=10), V.OK, "gave"),
            ("offer_texture", steps(empty=10, filled=170, after=26), V.OK, "gave"),
            ("offer_texture", steps(empty=10, filled=170, after=27), V.UNKNOWN, "a part"),
            ("offer_texture", steps(empty=10, filled=170, after=154), V.BETTER, "gives nothing back"),
            ("offer_texture", steps(empty=300, filled=400, after=300), V.UNKNOWN, "(+100 MB)"),
            ("destroy11", steps(empty=10, filled=170, after=26, back=False), V.OK, "gave"),
            ("destroy11", steps(empty=10, filled=170, after=27, back=False), V.BETTER, "keeps 17"),
            # bajar 2 MB en el último tramo todavía es bajar; 1 MB es ruido
            ("destroy11", steps(back=False, slow=[300, 102, 101, 101, 101, 100]), V.UNKNOWN, "slowly"),
            ("destroy11", steps(back=False, slow=[300, 101, 101, 101, 101, 100]), V.BETTER, "keeps 90"),
        ]
        for probe, s, verdict, why in cases:
            with self.subTest(probe=probe, s=s):
                got = V.judge(probe, 160, s, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, got[1])

    def test_a_broken_exam_never_blames_the_layer(self):
        for s in ({}, {"empty": {"mb": [1]}}, {"error": {"what": "CreateTexture2D", "hr": 0x8007000E}},
                  {k: v for k, v in steps(answered=0).items() if k != "done"},
                  {**steps(), "released": {"hr": 0, "mb": [None]}},
                  {**steps(), "filled": {"mb": [300, 266], "restless": True}}):
            with self.subTest(s):
                self.assertEqual(V.judge("offer_texture", 256, s, 16384)[0], V.UNKNOWN)

    def test_layer_without_that_direct3d(self):
        self.assertEqual(V.judge("evict12", 256, {"error": {"what": "D3D12CreateDevice", "hr": 0x887A0004}}, 16384)[0], V.ABSENT)

    def test_budget(self):
        for change, verdict in (({}, V.OK), ({"budget_mb": 0}, V.BROKEN), ({"hr": E_INVALIDARG}, V.BROKEN), ({"hr": E_NOTIMPL}, V.ABSENT),
                                ({"budget_mb": 16384}, V.OK), ({"budget_mb": 24248}, V.BETTER), ({"notice_hr": E_NOTIMPL}, V.ABSENT),
                                ({"budget_mb": 24248, "notice_hr": E_INVALIDARG}, V.BROKEN), ({"notice_hr": 168}, V.OK)):
            with self.subTest(change):
                s = {"budget": {"hr": 0, "budget_mb": 8000, "notice_hr": 0, **change}, "done": {}}
                self.assertEqual(V.judge("budget", 256, s, 16384)[0], verdict)

    def test_repeats_must_agree(self):
        self.assertEqual(V.together([(V.OK, "a")] * 5)[0], V.OK)
        self.assertEqual(V.together([(V.OK, "a")] * 4 + [(V.BROKEN, "b")])[0], V.UNKNOWN)
        self.assertEqual(V.together([])[0], V.UNKNOWN)

    def test_exit_code(self):
        for verdicts, code in (([V.OK, V.BETTER, V.ABSENT], 0), ([V.OK, V.UNKNOWN], 3), ([V.UNKNOWN, V.BROKEN], 1)):
            self.assertEqual(V.exit_code(verdicts), code)


class MessageTest(unittest.TestCase):
    def test_contract(self):
        good = {"v": 1, "probe": "budget", "step": "budget", "hr": 0, "budget_mb": 1, "notice_hr": 0}
        self.assertEqual(V.check(good, "budget"), "budget")
        for bad in ([], {}, {**good, "v": 2}, {**good, "probe": "evict12"}, {**good, "step": "x"}, {**good, "step": []}, {**good, "hr": -1},
                    {**good, "hr": True}, {**good, "extra": 1}, {k: v for k, v in good.items() if k != "hr"}):
            with self.subTest(bad), self.assertRaises(V.MessageError):
                V.check(bad, "budget")

    def test_error_says_what_failed(self):
        error = {"v": 1, "probe": "budget", "step": "error", "hr": 1, "what": "Map"}
        self.assertEqual(V.check(error, "budget"), "error")
        with self.assertRaises(V.MessageError):
            V.check({**error, "what": 7}, "budget")

    def test_wine_version_is_text(self):
        done = {"v": 1, "probe": "budget", "step": "done", "wine": "11.0"}
        for good in ("11.0", "12.0-rc1", "", "x" * 64):
            self.assertEqual(V.check({**done, "wine": good}, "budget"), "done")
        for bad in (11, None, ["11.0"], "x" * 65):
            with self.subTest(bad), self.assertRaises(V.MessageError):
                V.check({**done, "wine": bad}, "budget")


class DiffTest(unittest.TestCase):
    A = {"v": FORMAT, "memgov": "0.3", "layer": "a", "graphics_version": "1", "wine_version": "w", "wine_reported": "11.0", "size_mb": 256, "runs": 5, "interrupted": False,
         "mac": {"macos": "27", "chip": "M1", "ram_mb": 16384, "battery": False},
         "probes": {"budget": {"verdict": V.OK}, "mem_reset": {"verdict": V.BETTER}}}

    def test_changes(self):
        b = copy.deepcopy(self.A)
        b["graphics_version"], b["probes"] = "2", {"mem_reset": {"verdict": V.OK}}
        self.assertEqual(V.diff(self.A, b), ([("mem_reset", V.BETTER, V.OK), ("budget", V.OK, None)], []))

    def test_other_layer_with_its_own_wine_is_comparable_with_a_note(self):
        b = {**self.A, "layer": "b", "wine_version": "z", "wine_reported": "12.0"}
        self.assertEqual(len(V.diff(self.A, b)[1]), 1)

    def test_warns_about_weak_reports(self):
        self.assertEqual(V.diff(self.A, {**self.A, "runs": 3})[1], [])
        for change in ({"interrupted": True}, {"runs": 2}, {"mac": {**self.A["mac"], "battery": True}}):
            with self.subTest(change):
                self.assertEqual(len(V.diff(self.A, {**self.A, **change})[1]), 1)

    def test_refuses(self):
        for b in ({}, [], {**self.A, "v": 1}, {**self.A, "wine_version": "z"}, {**self.A, "wine_reported": "12.0"}, {**self.A, "size_mb": 64}, {**self.A, "memgov": "9"},
                  {**self.A, "mac": {**self.A["mac"], "macos": "28"}}):
            with self.subTest(b), self.assertRaises(V.NotComparable):
                V.diff(self.A, b)

    def test_an_old_report_is_told_from_a_broken_one(self):
        for b, why in (({"v": 1}, "another version"), ({"v": FORMAT}, "lacks")):
            with self.subTest(b), self.assertRaisesRegex(V.NotComparable, why):
                V.diff(self.A, b)

    def test_unknown_wine_is_not_a_different_wine(self):
        self.assertEqual(V.diff(self.A, {**self.A, "wine_reported": None})[1], [])


class ReloadTest(unittest.TestCase):
    def test_tells_old_levels_from_what_a_healthy_layer_keeps(self):
        for size, live, peak, verdict in ((256, 276, 340, V.OK), (256, 276, 404, V.OK), (256, 276, 405, V.BETTER), (512, 540, 1113, V.BETTER), (256, 276, 270, V.OK), (512, 540, 788, V.OK), (512, 540, 789, V.BETTER),
                                          # 64 MB guardados para la siguiente carga no son un nivel viejo, por pequeña que sea la prueba
                                          (16, 100, 100, V.OK), (256, 100, 700, V.UNKNOWN), (256, None, 700, V.UNKNOWN), (256, 276, None, V.UNKNOWN)):
            with self.subTest(size=size, live=live, peak=peak):
                steps = {"empty": {"mb": [90, 20]}, "filled": {"mb": [live], "peak_mb": peak}, "done": {}}
                self.assertEqual(V.judge("reload11", size, steps, 16384)[0], verdict)
        self.assertEqual(V.judge("reload11", 256, {"empty": {"mb": [20]}}, 16384)[0], V.UNKNOWN)
        moving = {"empty": {"mb": [20], "restless": True}, "filled": {"mb": [276], "peak_mb": 700}, "done": {}}
        self.assertEqual(V.judge("reload11", 256, moving, 16384)[0], V.UNKNOWN)
        busy = {"empty": {"mb": [300]}, "filled": {"mb": [400], "peak_mb": 900}, "done": {}}
        self.assertIn("(+100 MB)", V.judge("reload11", 256, busy, 16384)[1])


class GateTest(unittest.TestCase):
    def test_only_getting_worse_fails(self):
        for before, after, code in ((V.OK, V.OK, 0), (V.BROKEN, V.BROKEN, 0), (V.BETTER, V.OK, 0), (V.ABSENT, V.BETTER, 0), (V.BROKEN, V.ABSENT, 0),
                                    (V.OK, V.BETTER, 1), (V.BETTER, V.ABSENT, 1), (V.ABSENT, V.BROKEN, 1), (V.BETTER, V.BROKEN, 1),
                                    # sin medida de algún lado no se puede decir que siga igual
                                    (V.UNKNOWN, V.OK, 3), (V.OK, V.UNKNOWN, 3), (V.OK, None, 3), (None, V.BROKEN, 0)):
            with self.subTest(before=before, after=after):
                self.assertEqual(V.gate([("budget", before, after)])[0], code)

    def test_worse_wins_over_unknown(self):
        self.assertEqual(V.gate([("a", V.OK, V.UNKNOWN), ("b", V.OK, V.BROKEN)]), (1, ["b"], ["a"]))
        with self.assertRaises(V.NotComparable):
            V.gate([("a", "great", V.OK)])


if __name__ == "__main__":
    unittest.main()
