"""Проверка прошивки STM32 на компьютере, без платы.

Прошивка (Core/Src/ad9854.c) собирается обычным gcc вместе с моделью AD9854 и
таймера TIM4 (test/host/sim.c). Зубья, которые она выдаёт, сравниваются с тем,
что рисует осциллограф-имитатор пульта (функции cycle_plan, formation и pack
берутся прямо из LFM_RUS.py, без окна и без COM-порта).

Запуск: python -m unittest -v test_firmware   (из папки test)
Нужен gcc в PATH (на Windows: MSYS2 / MinGW-w64 или WinLibs).
"""
import ast
import os
import random
import re
import shutil
import subprocess
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TWO48 = 1 << 48


# ---------------------------------------------------------------------------
# Модель из пульта
# ---------------------------------------------------------------------------
def load_model():
    src = open(os.path.join(ROOT, "LFM_RUS.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    want = {"step_values", "frequency_error", "cycle_plan", "tooth_us", "formation"}
    body = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in want:
            body.append(node)
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "REF_CLK_MHZ" for t in node.targets):
            body.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "Oscilloscope":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "pack":
                    item.name = "osc_pack"
                    body.append(item)
    ns = {"repeat": ""}
    exec(compile(ast.Module(body=body, type_ignores=[]), "LFM_RUS.py", "exec"), ns)
    missing = (want | {"osc_pack", "REF_CLK_MHZ"}) - set(ns)
    if missing:
        raise RuntimeError(f"в LFM_RUS.py нет {missing}")
    return ns


MODEL = load_model()
MODE_NAME = {"s": "SAW", "t": "TRI", "h": "SIN"}


def model_teeth(cmd, base, rep, count):
    """Зубья, которые рисует осциллограф: (начало us, длительность us, F1 MHz, полоса kHz)."""
    MODEL["repeat"] = rep
    mode = MODE_NAME[cmd]
    pairs, times = MODEL["cycle_plan"](mode, base)
    osc = types.SimpleNamespace(base=base, pairs=pairs, times=times, count=len(pairs) * len(times))
    now, teeth, turn = 0, [], 0
    while len(teeth) < count:
        cfg = MODEL["osc_pack"](osc, turn)
        for kind, us, _number, c in MODEL["formation"](mode, cfg):
            if kind == "tooth":
                teeth.append((now, us, c["f1"], c["bw"]))
            if kind == "tail":
                return teeth, now
            now += us
        if not rep:
            return teeth, now
        turn += 1
    return teeth[:count], now


def base_of(v):
    keys = ["f1", "bw", "t", "ms", "pll", "fire", "range", "st_f1", "st_bw", "st_t", "st_ms",
            "n_f1", "n_bw", "n_t", "n_ms"]
    return dict(zip(keys, v))


# ---------------------------------------------------------------------------
# Прошивка в модели
# ---------------------------------------------------------------------------
class Sim:
    exe = None

    @classmethod
    def build(cls):
        cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("cc")
        if not cc:
            raise unittest.SkipTest("нет gcc: установите MSYS2 или WinLibs и добавьте gcc в PATH")
        out = os.path.join(tempfile.mkdtemp(prefix="ad9854_"), "sim.exe" if os.name == "nt" else "sim")
        cmd = [cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-DAD9854_HOST_TEST", "-D__USE_MINGW_ANSI_STDIO=1",
               "-I", os.path.join(ROOT, "Core", "Inc"),
               os.path.join(HERE, "host", "sim.c"), os.path.join(ROOT, "Core", "Src", "ad9854.c"),
               "-o", out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("прошивка не собралась:\n" + r.stdout + r.stderr)
        cls.exe = out

    @classmethod
    def run(cls, lines):
        r = subprocess.run([cls.exe], input="\n".join(lines) + "\n", capture_output=True,
                           text=True, encoding="utf-8")
        replies, states, errors = [], [], []
        for line in r.stdout.splitlines():
            if line.startswith("@st "):
                parts = line.split()
                st = {"t": int(parts[1]), "why": parts[2]}
                for kv in parts[3:]:
                    k, v = kv.split("=")
                    st[k] = int(v)
                states.append(st)
            elif line.startswith("@err"):
                errors.append(line)
            elif not line.startswith("@"):
                replies.append(line)
        return replies, states, errors


def fw_teeth(states, t0=0):
    """Зубья из записи регистров: (начало, длительность, F1 MHz, полоса kHz, время подъёма us)."""
    teeth, cur = [], None
    for st in states:
        if st["why"] != "upd" or st["t"] < t0:
            continue
        ramp = st["mode"] in (0x06, 0x24)
        if cur and not ramp:
            cur["end"] = st["t"]
            teeth.append(cur)
            cur = None
        elif ramp and cur is None:
            cur = dict(st)
    out = []
    for c in teeth:
        sys_hz = (c["pll"] & 0x1F) * 20e6 if not c["pll"] & 0x20 else 20e6
        dur = c["end"] - c["t"]
        f1 = c["ftw1"] * sys_hz / TWO48 / 1e6
        step_s = (c["rate"] + 1) / sys_hz
        if c["mode"] == 0x06:                        # пила: частота растёт, пока зуб не кончится
            bw = c["dfw"] * (dur * 1e-6 / step_s) * sys_hz / TWO48 / 1e3
            rise = dur
        else:                                        # треугольник: от F1 до вершины и назад
            bw = (c["ftw2"] - c["ftw1"]) * sys_hz / TWO48 / 1e3
            rise = (c["ftw2"] - c["ftw1"]) / c["dfw"] * step_s * 1e6
        out.append((c["t"] - t0, dur, f1, bw, rise))
    return out


def cmd_line(cmd, v):
    return "cmd " + cmd + " " + " ".join(map(str, v))


class FirmwareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Sim.build()

    @classmethod
    def tearDownClass(cls):
        if Sim.exe:
            shutil.rmtree(os.path.dirname(Sim.exe), ignore_errors=True)

    def compare(self, cmd, v, rep, count=40):
        base = base_of(v)
        want, _ = model_teeth(cmd, base, rep, count)
        lines = []
        if rep:
            lines.append(cmd_line(rep, v))
        lines.append(cmd_line(cmd, v))
        span = want[-1][0] + want[-1][1] + 10 if want else 1000
        lines.append(f"run {span}")
        replies, states, errors = Sim.run(lines)
        self.assertEqual(errors, [], f"{cmd} {v} {rep}")
        t0 = next(s["t"] for s in states if s["why"] == "cmd" and s["mode"] in (6, 0x24))
        got = fw_teeth(states, t0)[:len(want)]
        self.assertEqual(len(got), len(want), f"число зубьев {cmd} {v} {rep!r}")
        for i, (w, g) in enumerate(zip(want, got)):
            where = f"зуб {i + 1}, {cmd} {v} {rep!r}"
            self.assertEqual(g[0], w[0], "начало " + where)
            self.assertEqual(g[1], w[1], "длительность " + where)
            self.assertAlmostEqual(g[2], w[2], delta=1e-6, msg="F1 " + where)
            self.assertAlmostEqual(g[3], w[3], delta=w[3] * 2e-3 + 0.01, msg="полоса " + where)
            rise = w[1] if cmd == "s" else w[1] / 2
            self.assertAlmostEqual(g[4], rise, delta=rise * 5e-3, msg="время подъёма " + where)
        return replies, states

    # --- ручной ПУСК: одна серия по ПРОХОД с паузами ДИСТАН. ---
    def test_manual_saw_series(self):
        self.compare("s", [22, 200, 400, 5, 10, 3, 2, 0, 0, 0, 0, 0, 0, 0, 0], "")

    def test_manual_tri_back_to_back(self):
        self.compare("t", [40, 1500, 700, 5, 12, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0], "")

    def test_manual_ends_on_f1_tone(self):
        _, states = self.compare("s", [22, 200, 400, 5, 10, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0], "")
        last = states[-1]
        self.assertEqual(last["mode"], 0, "после серии AD9854 стоит на F1, как рисует пульт")
        self.assertEqual(last["led"], 0)

    # --- АВТО: пауза от конца серии, вложенные шаги, n = число прибавок ---
    def test_auto_nested_steps(self):
        v = [22, 200, 400, 3, 10, 2, 1, 5, 100, 34, 2, 2, 1, 2, 1]
        self.compare("s", v, "a", count=2 * 3 * 2 * 3 * 2 * 2)

    def test_auto_tri_steps(self):
        v = [10, 500, 300, 2, 8, 3, 2, 3, 250, 50, 1, 1, 2, 1, 2]
        self.compare("t", v, "a", count=3 * 2 * 3 * 2 * 3 * 2)

    def test_auto_skips_pairs_over_limit(self):
        # PLL 4: предел 40 MHz. Часть пар (F1, полоса) выше него, пульт их пропускает.
        v = [30, 3000, 300, 1, 4, 1, 0, 4, 1000, 0, 0, 4, 3, 0, 0]
        self.compare("s", v, "a", count=30)

    def test_auto_long_pauses(self):
        # пауза ДИСТАН. 15 x 4000 us и АВТОПРОХОД 1233 ms длиннее 16-битного таймера
        self.compare("t", [5, 100, 2000, 1233, 10, 2, 15, 0, 0, 0, 0, 0, 0, 0, 0], "a", count=6)

    # --- НЕПРЕРЫВНЫЙ: зубья вплотную, ПРОХОД, ДИСТАН. и шаги не действуют ---
    def test_continuous(self):
        self.compare("s", [22, 200, 400, 5, 10, 5, 3, 5, 100, 34, 2, 2, 1, 2, 1], "c", count=25)
        self.compare("t", [22, 200, 400, 5, 10, 5, 3, 0, 0, 0, 0, 0, 0, 0, 0], "c", count=25)

    def test_random_settings(self):
        rnd = random.Random(9854)
        for _ in range(150):
            pll = rnd.randint(4, 15)
            f1 = rnd.randint(1, pll * 10 - 4)
            bw = rnd.randint(100, min(3000, (pll * 10 - f1) * 1000))
            v = [f1, bw, rnd.randint(300, 2000), rnd.randint(1, 30), pll,
                 rnd.randint(1, 15), rnd.choice([0, 0, 1, 2, 5, 15]),
                 rnd.choice([0, 1, 5]), rnd.choice([0, 50, 300]), rnd.choice([0, 10, 34]),
                 rnd.choice([0, 3]), rnd.randint(0, 3), rnd.randint(0, 3), rnd.randint(0, 3),
                 rnd.randint(0, 2)]
            with self.subTest(v=v):
                self.compare(rnd.choice("st"), v, rnd.choice(["", "a", "c"]), count=30)

    # --- синус ---
    def test_sin_manual_then_silence(self):
        replies, states, errors = Sim.run([cmd_line("h", [50, 200, 400, 5, 10, 1, 0] + [0] * 8),
                                           "run 10000"])
        self.assertEqual(errors, [])
        self.assertTrue(replies[0].startswith("SIN mode OK:"), replies)
        on = [s for s in states if s["amp"] == 4095 and s["ftw1"]]
        off = [s for s in states if s["why"] == "upd" and s["amp"] == 0 and s["t"] > 0]
        self.assertTrue(on and off)
        self.assertEqual(off[0]["t"], 8 * 400, "тон длится 8 x Tпрох., как в пульте")
        self.assertAlmostEqual(on[0]["ftw1"] * 200e6 / TWO48, 50e6, delta=0.01)

    def test_sin_auto_stays_on(self):
        replies, states, errors = Sim.run(["cmd a " + " ".join(["0"] * 15),
                                           cmd_line("h", [50, 200, 400, 5, 10, 1, 0] + [0] * 8),
                                           "run 100000"])
        self.assertEqual(errors, [])
        self.assertTrue(replies[-1].startswith("SIN_AUTO OK:"), replies)
        self.assertEqual(states[-1]["amp"], 4095)

    # --- команды и ответы ---
    def test_crlf_and_empty_lines_are_ignored(self):
        replies, _, _ = Sim.run(["raw ", "raw    "])
        self.assertEqual(replies, [])

    def test_bad_line_keeps_running_settings(self):
        v = [22, 200, 400, 5, 10, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        replies, states, errors = Sim.run(["cmd c 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0",
                                           cmd_line("s", v), "run 1000",
                                           "cmd s 99 3000 900 5 10", "run 1000"])
        self.assertEqual(errors, [])
        self.assertEqual(replies[-1], "error: cannot read \"s 99 3000 900 5 10\"")
        teeth = fw_teeth(states)
        self.assertTrue(len(teeth) >= 4)
        self.assertTrue(all(t[1] == 400 and abs(t[2] - 22) < 1e-6 for t in teeth))

    def test_mode_buttons_stop_generation(self):
        v = [22, 200, 400, 5, 10, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        for button in "ac":
            replies, states, errors = Sim.run(["cmd c " + " ".join(["0"] * 15), cmd_line("s", v),
                                               "run 1000", f"cmd {button} " + " ".join(map(str, v)),
                                               "run 5000"])
            self.assertEqual(errors, [])
            stop_at = [s["t"] for s in states if s["why"] == "cmd"][-1]
            after = [s for s in states if s["t"] > stop_at and s["why"] == "upd"]
            self.assertEqual(after, [], f"после {button} генерация должна стоять")
            self.assertEqual(states[-1]["mode"], 0)

    def test_reset_silences(self):
        replies, states, errors = Sim.run(["cmd c " + " ".join(["0"] * 15),
                                           cmd_line("t", [22, 200, 400, 5, 10, 1, 0] + [0] * 8),
                                           "run 3000", "cmd x " + " ".join(["0"] * 15), "run 5000"])
        self.assertEqual(errors, [])
        self.assertEqual(replies[-1], "R E S E T:")
        self.assertEqual((states[-1]["mode"], states[-1]["amp"]), (0, 0))

    def test_limits_are_checked(self):
        cases = {
            "s 95 6000 400 5 10 1 0 0 0 0 0 0 0 0 0": "F1 + BW",    # 101 MHz при пределе 100
            "s 22 200 400 5 3 1 0 0 0 0 0 0 0 0 0": "PLL",
            "s 22 200 0 5 10 1 0 0 0 0 0 0 0 0 0": "T ",          # раньше деление на ноль
            "h 101 0 400 5 10 1 0 0 0 0 0 0 0 0 0": "F1 + BW",
            "q 22 200 400 5 10 1 0 0 0 0 0 0 0 0 0": "error:",
        }
        for line, word in cases.items():
            replies, states, errors = Sim.run(["raw " + line])
            self.assertEqual(errors, [])
            self.assertTrue(replies and replies[0].startswith("error:") and word in replies[0],
                            (line, replies))
        replies, _, _ = Sim.run(["raw s 95 5000 400 5 10 1 0 0 0 0 0 0 0 0 0"])  # ровно 100 MHz
        self.assertTrue(replies[0].startswith("SAW:"), replies)

    def test_frequency_words_are_exact(self):
        """F1 с точностью лучше 1 мГц при любом PLL (раньше float давал ошибку в герцах)."""
        for pll in range(4, 16):
            f1 = pll * 10 - 1
            _, states, errors = Sim.run([cmd_line("s", [f1, 100, 400, 5, pll, 1, 0] + [0] * 8)])
            self.assertEqual(errors, [])
            st = [s for s in states if s["why"] == "cmd"][-1]
            self.assertEqual(st["pll"], pll | (0x40 if pll >= 10 else 0), "бит PLL range")
            got = st["ftw1"] * pll * 20e6 / TWO48
            self.assertAlmostEqual(got, f1 * 1e6, delta=1e-3, msg=f"PLL {pll}")
            self.assertEqual(st["rate"] + 1, pll * 2, "шаг рампы 100 ns")

    def test_replies_match_console_colours(self):
        v = [22, 200, 400, 5, 10, 1, 0] + [0] * 8
        replies, _, _ = Sim.run([cmd_line("s", v), cmd_line("t", v), cmd_line("h", v),
                                 "cmd a " + " ".join(map(str, v)), "cmd c " + " ".join(map(str, v)),
                                 "cmd x " + " ".join(["0"] * 15)])
        starts = ["SAW: Rate=", "TRI: Rate=", "SIN mode OK:", "Auto mode OK:", "Contin_s mode OK:",
                  "R E S E T:"]
        for reply, start in zip(replies, starts):
            self.assertTrue(reply.startswith(start), (reply, start))
        self.assertIn("Step=50.0Hz  BW=200.0kHz Ts=400us", replies[0])


if __name__ == "__main__":
    unittest.main()
