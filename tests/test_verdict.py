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
            ("mem_reset", {**steps(damaged=1), "rewritten": {"mb": [266], "unlocked": 0}}, V.BROKEN, "had to keep"),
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

    def test_memory_of_command_lists(self):
        for probe, s, verdict, why in (
                ("record12", steps(back=False, empty=40, filled=240, after=45), V.OK, "gave the memory back, 200 MB in 20 s"),
                ("record12", steps(back=False, empty=40, filled=240, after=60), V.OK, "gave the memory back"),
                ("record12", steps(back=False, empty=40, filled=240, after=61), V.BETTER, "keeps 21 of the 200 MB"),
                ("record12", steps(back=False, empty=40, filled=240, slow=[240, 200, 180, 160, 140, 120]), V.UNKNOWN, "slowly"),
                # una capa que gasta poco no tiene nada que devolver, aunque se lo quede
                ("record12", steps(back=False, empty=40, filled=71, after=71), V.OK, "31 MB"),
                ("record12", steps(back=False, empty=40, filled=72, after=72), V.BETTER, "keeps 32"),
                ("indirect12", steps(back=False, empty=40, filled=103, after=103), V.OK, "63 MB"),
                # devolverlo al soltar las listas no quita que ocupara mientras el juego las tenía
                ("indirect12", steps(back=False, empty=40, filled=290, after=65), V.BETTER, "hold 250 MB for indirect draws while the game has them, and it gives them back"),
                ("indirect12", steps(back=False, empty=40, filled=290, after=66), V.BETTER, "it keeps 26 MB"),
                ("indirect12", steps(back=False, empty=40, filled=None, after=40), V.UNKNOWN, "could not be read"),
                ("record12", {k: v for k, v in steps(back=False).items() if k != "released"}, V.UNKNOWN, "released"),
                ("record12", {"error": {"what": "CreateCommandAllocator", "hr": 0x8007000E}}, V.UNKNOWN, "CreateCommandAllocator"),
                ("indirect12", {"error": {"what": "CreateCommandSignature", "hr": E_NOTIMPL}}, V.ABSENT, "CreateCommandSignature")):
            with self.subTest(probe=probe, why=why):
                got = V.judge(probe, 256, s, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, str(got[1]))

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

    def test_what_keeps_growing_and_what_stops(self):
        for mb, verdict, why in (([50, 50, 50, 50], V.OK, "less than 10 KB"), ([50, 90, 90, 91], V.OK, "stops growing"),
                                 # llena una reserva con tope y para: sano
                                 ([50, 90, 110, 110], V.OK, "stops growing"), ([50, 90, 110, 113], V.OK, "stops growing"),
                                 # un solo salto al final puede ser una fuga o una reserva que se amplió
                                 ([50, 50, 50, 80], V.UNKNOWN, "only grew at the end"), ([50, 50, 53, 57], V.UNKNOWN, "only grew at the end"), ([47, 55, 58, 70], V.BETTER, "19 KB"),
                                 ([50, 60, 70, 80], V.BETTER, "25 KB"), ([50, 54, 58, 62], V.BETTER, "10 KB"), ([50, 53, 56, 59], V.OK, "less than 10 KB"),
                                 ([50, 60, 70, None], V.UNKNOWN, "could not be read")):
            for probe in ("cycles11", "cycles12", "shaders11", "shaders12"):
                with self.subTest(probe=probe, mb=mb):
                    s = {k: {"mb": [m], "count": 400} for k, m in zip(V.LAPS, mb)}
                    got = V.judge(probe, 256, {**s, "done": {}}, 16384)
                    self.assertEqual(got[0], verdict)
                    self.assertIn(why, got[1])
        restless = {k: {"mb": [50], "count": 400} for k in V.LAPS}
        restless["lap2"]["restless"] = True
        self.assertEqual(V.judge("cycles12", 256, {**restless, "done": {}}, 16384)[0], V.UNKNOWN)
        del restless["lap3"]
        self.assertEqual(V.judge("cycles12", 256, {**restless, "done": {}}, 16384)[0], V.UNKNOWN)

    def test_pipelines12_bloat_and_leak(self):
        base = {
            "empty": {"mb": [50]},
            "plain": {"mb": [54], "count": 6144},
            "filled": {"mb": [58]},
            "lap1": {"mb": [58], "count": 12288},
            "lap2": {"mb": [58], "count": 12288},
            "lap3": {"mb": [59], "count": 12288},
            "done": {},
        }
        got = V.judge("pipelines12", 256, base, 16384)
        self.assertEqual(got[0], V.OK)
        self.assertIn("6144 live pipelines", got[1])
        self.assertIn("stayed flat after release", got[1])

        bloat = {**base, "filled": {"mb": [84]}}
        got = V.judge("pipelines12", 256, bloat, 16384)
        self.assertEqual(got[0], V.BETTER)
        self.assertIn("an input layout adds 26 MB", got[1])

        leaked = {**base, "lap1": {"mb": [60], "count": 12288}, "lap2": {"mb": [76], "count": 12288}, "lap3": {"mb": [92], "count": 12288}}
        got = V.judge("pipelines12", 256, leaked, 16384)
        self.assertEqual(got[0], V.BETTER)
        self.assertIn("it keeps some", got[1])

        restless = {**base, "plain": {"mb": [54], "count": 6144, "restless": True}}
        self.assertEqual(V.judge("pipelines12", 256, restless, 16384)[0], V.UNKNOWN)

        missing_plain = {k: v for k, v in base.items() if k != "plain"}
        self.assertEqual(V.judge("pipelines12", 256, missing_plain, 16384)[0], V.UNKNOWN)

    def test_memory_written_again_counts_again(self):
        for again, after, verdict, why in ((266, 10, V.OK, "gave the memory back"), (241, 10, V.OK, "gave"), (12, 10, V.BETTER, "written again"),
                                           (266, 266, V.BETTER, "gives nothing back"), (None, 10, V.UNKNOWN, "could not be read")):
            with self.subTest(again=again, after=after):
                got = V.judge("mem_reset", 256, {**steps(after=after), "rewritten": {"mb": [again], "unlocked": 0}}, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, got[1])
        for change, verdict in (({"restless": True}, V.UNKNOWN), ({"unlocked": 1}, V.BROKEN)):
            with self.subTest(change):
                s = {**steps(after=10), "rewritten": {"mb": [12], "unlocked": 0, **change}}
                self.assertEqual(V.judge("mem_reset", 256, s, 16384)[0], verdict)
        self.assertEqual(V.judge("mem_reset", 256, steps(), 16384)[0], V.UNKNOWN)

    def test_a_shader_compiler_is_not_the_layer(self):
        for what in ("D3DCompile", "d3dcompiler_47"):
            with self.subTest(what):
                self.assertEqual(V.judge("samplers12", 256, {"error": {"what": what, "hr": E_NOTIMPL}}, 16384)[0], V.UNKNOWN)

    def test_budget(self):
        for change, verdict in (({}, V.OK), ({"budget_mb": 0}, V.BROKEN), ({"hr": E_INVALIDARG}, V.BROKEN), ({"hr": E_NOTIMPL}, V.ABSENT),
                                ({"budget_mb": 16384}, V.OK), ({"budget_mb": 24248}, V.BETTER),
                                # en un Mac es la misma RAM: contarla dos veces promete memoria que no hay
                                ({"budget_mb": 12124, "other_mb": 12124}, V.BETTER), ({"budget_mb": 6062, "other_mb": 6062}, V.OK), ({"budget_mb": 8192, "other_mb": 8192}, V.OK),
                                ({"cookie": 0, "told_at_once": 0}, V.OK), ({"notice_hr": E_NOTIMPL}, V.ABSENT),
                                ({"budget_mb": 24248, "notice_hr": E_INVALIDARG}, V.BROKEN), ({"notice_hr": 168}, V.OK)):
            with self.subTest(change):
                s = {"budget": {"hr": 0, "budget_mb": 8000, "other_mb": 0, "cookie": 1, "told_at_once": 1, "notice_hr": 0, "other_hr": 0, **change}, "done": {}}
                self.assertEqual(V.judge("budget", 256, s, 16384)[0], verdict)

    def test_samplers(self):
        for change, verdict, why in (({}, V.OK, "2048"), ({"wrong": 1}, V.BROKEN, "1 of 2048"), ({"wrong": 1024}, V.BROKEN, "1024 of 2048"),
                                     # si ya falla con pocos, no es que se le acaben: la prueba no sabe qué pasa
                                     ({"few_wrong": 1, "wrong": 1024}, V.UNKNOWN, "even with few"), ({"few_wrong": 1}, V.UNKNOWN, "even with few"),
                                     ({"hr": E_INVALIDARG}, V.BROKEN, "refuses"), ({"hr": E_NOTIMPL, "made": 0}, V.ABSENT, "0x80004001"),
                                     # si admite 256 sí tiene samplers: negarse a 2048 no es «no lo tengo»
                                     ({"hr": E_NOTIMPL, "made": 256}, V.BROKEN, "refuses"), ({"hr": 0x8007000E, "spare_hr": 0x8007000E}, V.UNKNOWN, "0x8007000e"),
                                     # «sin memoria» habiendo 64 MB libres: es otro tope, y Microsoft promete 2048
                                     ({"hr": 0x8007000E}, V.BROKEN, "refuses"), ({"hr": 0x887A0005}, V.UNKNOWN, "0x887a0005")):
            with self.subTest(change):
                s = {"samplers": {"hr": 0, "spare_hr": 0, "made": 2048, "count": 2048, "few_wrong": 0, "wrong": 0, **change}, "done": {}}
                got = V.judge("samplers12", 256, s, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, got[1])

    def test_timestamps(self):
        out = {"hr": 0x8007000E, "made": 16}
        for change, verdict, why in (({}, V.OK, "40"), (out, V.BETTER, "16 of 40"), ({**out, "spare_hr": 0x8007000E}, V.UNKNOWN, "0x8007000e"),
                                     ({"hr": E_INVALIDARG, "made": 16}, V.BETTER, "16 of 40"), ({"hr": 0x887A0005, "made": 16}, V.UNKNOWN, "0x887a0005"),
                                     ({"hr": E_NOTIMPL, "made": 0}, V.ABSENT, "0x80004001"), ({"hr": E_INVALIDARG, "made": 0}, V.BROKEN, "refuses"),
                                     # ni el primero, y caben 64 MB: el «sin memoria» es falso
                                     ({"hr": 0x8007000E, "made": 0}, V.BROKEN, "refuses"), ({"hr": 0x8007000E, "made": 0, "spare_hr": 0x8007000E}, V.UNKNOWN, "0x8007000e"),
                                     ({**out, "spare_hr": 0x8007000E, "blank": 1}, V.UNKNOWN, "0x8007000e"), ({"hr": E_INVALIDARG, "made": 16, "spare_hr": 0x8007000E}, V.UNKNOWN, "0x80070057"),
                                     ({"blank": 3}, V.BROKEN, "3 of 40"), ({**out, "blank": 1}, V.BROKEN, "1 of 16")):
            with self.subTest(change):
                s = {"heaps": {"hr": 0, "count": 40, "made": 40, "spare_hr": 0, "blank": 0, **change}, "done": {}}
                got = V.judge("timestamps12", 256, s, 16384)
                self.assertEqual(got[0], verdict)
                self.assertIn(why, got[1])

    def test_one_step_probes_need_their_step(self):
        for probe in ("budget", "samplers12", "timestamps12"):
            with self.subTest(probe):
                self.assertEqual(V.judge(probe, 256, {"done": {}}, 16384)[0], V.UNKNOWN)

    def test_repeats_must_agree(self):
        self.assertEqual(V.together([(V.OK, "a")] * 5)[0], V.OK)
        self.assertEqual(V.together([(V.OK, "a")] * 4 + [(V.BROKEN, "b")])[0], V.UNKNOWN)
        self.assertEqual(V.together([])[0], V.UNKNOWN)

    def test_exit_code(self):
        for verdicts, code in (([V.OK, V.BETTER, V.ABSENT], 0), ([V.OK, V.UNKNOWN], 3), ([V.UNKNOWN, V.BROKEN], 1)):
            self.assertEqual(V.exit_code(verdicts), code)


class MessageTest(unittest.TestCase):
    def test_contract(self):
        good = {"v": 1, "probe": "budget", "step": "budget", "hr": 0, "budget_mb": 1, "other_mb": 0, "cookie": 0, "told_at_once": 0, "notice_hr": 0, "other_hr": 0}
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

    def test_a_limit_set_by_hand_is_told_only_if_both_reports_know_it(self):
        for before, after, notes in ((None, 0, 0), (0, 0, 0), (0, 12288, 1), (None, None, 0)):
            with self.subTest(before=before, after=after):
                a, b = ({**self.A, "mac": {**self.A["mac"], "gpu_limit_mb": mb}} for mb in (before, after))
                self.assertEqual(len(V.diff(a, b)[1]), notes)
        self.assertEqual(V.diff(self.A, {**self.A, "mac": {**self.A["mac"], "gpu_limit_mb": 0}})[1], [])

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
