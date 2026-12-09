import tkinter as tk
import serial
import serial.tools.list_ports
import threading
import time
import winsound
import math

# ==============================================================================
# 1. ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ И СОСТОЯНИЯ СИСТЕМЫ
# ==============================================================================
ser = None
is_running = False

root = tk.Tk()
root.title("ЛЧМ(SUPER) - 26")
root.geometry("500x600")
root.configure(bg='#777')

port_var = tk.StringVar()
mode_var = tk.StringVar(value="SAW")
pll_var = tk.IntVar(value=10)
fir_var = tk.IntVar(value=1)
rng_var = tk.IntVar(value=0)

# Флаги независимого состояния каждой дырки
saw_active = tk.BooleanVar(value=True)
auto_saw_active = tk.BooleanVar(value=False)
tri_active = tk.BooleanVar(value=False)
auto_tri_active = tk.BooleanVar(value=False)

btn_connect = None
btn_disconnect = None
led_auto = None
led_cont = None
console_text = None

# ТРЁХЭТАЖНАЯ МАТРИЦА СЛАЙДЕРОВ
slider_f1 = None
slider_bw = None
slider_t = None
slider_ms = None

slider_st_f1 = None
slider_st_bw = None
slider_st_time = None
slider_st_auto = None

slider_n_f1 = None
slider_n_bw = None
slider_n_time = None
slider_n_auto = None

# ==============================================================================
# 2. ПАЛИТРА ДЛЯ ПРИБОРНЫХ ДЫРОК ВЫБОРА (ТУСКЛЫЙ / ЯРКИЙ)
# ==============================================================================
hole_objs = {}
hole_dim = {
    'SAW': '#443300', 'TRI': '#002244'
}
hole_bright = {
    'SAW': '#FFD700', 'TRI': '#00FFFF'
}
led_dim = {
    's': '#442200', 't': '#002244', 'h': '#003300', 'a': '#002244', 'c': '#330033'
}
led_bright = {
    's': '#FFA500', 't': '#00FFFF', 'h': '#00FF00', 'a': '#00AFFF', 'c': '#DF00FF'
}


# ==============================================================================
# 3. АВТОНОМНЫЕ СИСТЕМНЫЕ УТИЛИТЫ ДАННЫХ
# ==============================================================================
def get_ports():
    ports = serial.tools.list_ports.comports()
    return [port.device for port in ports] if ports else ["No Ports"]


def log_to_console(text, tag=None):
    if console_text:
        console_text.insert(tk.END, text, tag)
        console_text.see(tk.END)


def clear_console():
    if console_text:
        console_text.delete('1.0', tk.END)


def on_mouse_wheel(event, slider_obj):
    step = 1 if event.delta > 0 else -1
    slider_obj.scale.set(slider_obj.scale.get() + step)


# ==============================================================================
# 4. АРХИТЕКТУРА СЛАЙДЕРА С ТВОИМИ ЛЮБИМЫМИ ЦВЕТОВЫМИ ВЗВОДАМИ
# ==============================================================================
class CompactSlider:
    def __init__(self, parent, label, from_v, to_v, start_v, color, step):
        self.from_v = float(from_v)
        self.to_v = float(to_v)
        self.step = float(step)
        self.color = color
        self._updating = False

        self.frame = tk.Frame(parent, bg='#777')
        self.frame.pack(side=tk.LEFT, padx=2)

        tk.Label(self.frame, text=label, bg='#777', fg=color, font=('Consolas', 10, 'bold')).pack()

        self.entry_var = tk.StringVar(value=str(int(start_v)))
        self.entry_var.trace_add("write", self.update_from_entry_live)

        self.scale = tk.Scale(self.frame, from_=to_v, to=from_v,
                              orient=tk.HORIZONTAL, length=105, width=10,
                              bg='#333', fg='#fff', highlightthickness=1,
                              highlightbackground='#555', troughcolor='#111',
                              activebackground=color, label="", showvalue=0,
                              command=self.update_from_scale)
        self.scale.set(start_v)
        self.scale.pack()

        self.ent_val = tk.Entry(self.frame, textvariable=self.entry_var, bg='#000', fg=color,
                                font=('Arial', 10, 'bold'), width=6, relief=tk.SUNKEN,
                                justify='center', insertbackground=color, bd=2)
        self.ent_val.pack(pady=3)

    def update_from_scale(self, v):
        if self._updating: return
        self._updating = True
        try:
            self.entry_var.set(str(int(float(v))))
        finally:
            self._updating = False

    def update_from_entry_live(self, *args):
        if self._updating: return
        self._updating = True
        try:
            val_str = self.entry_var.get()
            if val_str.isdigit():
                val = int(val_str)
                bounded_val = max(int(self.from_v), min(int(self.to_v), val))
                self.scale.set(bounded_val)
        except Exception:
            pass
        finally:
            self._updating = False


# ==============================================================================
# 5. БЛОЧНЫЙ КОНСТРУКТОР КАРМАНОВ (SPIN POCKET)
# ==============================================================================
def create_spin_pocket(parent, label, variable, from_v, to_v):
    f = tk.Frame(parent, bg='#111')
    f.pack(side=tk.LEFT, padx=(2, 1))
    tk.Label(f, text=label, bg='#000', fg='#eee', font=('Consolas', 9, 'bold')).pack(anchor='center')

    body = tk.Frame(f, bg='#000')
    body.pack(anchor='center', padx=(5, 5))

    ent = tk.Entry(body, textvariable=variable, width=2, bg='#000', fg='#af0',
                   font=('Arial', 12, 'bold'), relief=tk.SUNKEN, bd=4, justify='center')
    ent.pack(side=tk.LEFT)

    btns = tk.Frame(body, bg='#000')
    btns.pack(side=tk.LEFT, padx=(0, 0))

    def up():
        try:
            val = int(variable.get())
            if val < to_v:
                variable.set(val + 1)
                winsound.Beep(4000, 2)
        except Exception:
            variable.set(from_v)

    def down():
        try:
            val = int(variable.get())
            if val > from_v:
                variable.set(val - 1)
                winsound.Beep(4000, 2)
        except Exception:
            variable.set(from_v)

    tk.Button(btns, text="▲", command=up, bg='#222', fg='#fff', bd=0, font=('Arial', 7), height=1, width=2).pack(pady=0)
    tk.Button(btns, text="▼", command=down, bg='#222', fg='#fff', bd=0, font=('Arial', 7), height=1, width=2).pack(
        pady=0)

    ent.bind("<MouseWheel>", lambda e: up() if e.delta > 0 else down())
    return ent


# ==============================================================================
# 6. МОДУЛЬ СНАЙПЕРСКОГО ПЕРЕԿԼՅՈՒՉԵՆԻՅԱ ДЫРОК (КЛАССИЧЕСКОЕ ИСКЛЮЧЕНИЕ)
# ==============================================================================
def refresh_mode_holes():
    current_mode = mode_var.get()
    for m in ['SAW', 'TRI']:
        if m in hole_objs:
            is_selected = (m == current_mode)
            color = hole_bright[m] if is_selected else hole_dim[m]
            canvas_obj, text_obj = hole_objs[m]
            canvas_obj.itemconfig(text_obj, fill=color)


def select_mode_via_hole(mode_name):
    mode_var.set(mode_name)
    refresh_mode_holes()
    winsound.Beep(2000, 10)


# ==============================================================================
# 7. УЗЕЛ ПОДКЛЮЧЕНИЯ И СВЯЗИ
# ==============================================================================
def connect_serial():
    global ser, btn_connect, btn_disconnect
    selected_port = port_var.get()
    if ser and ser.is_open:
        log_to_console(f"{selected_port}-Ը УЖЕ ПОДКЛЮЧЁН:\n", "system")
        btn_connect.config(text=" ПОДКЛЮЧЁН ", bg='#006400', fg='white')
        winsound.Beep(1000, 20);
        winsound.Beep(1000, 20)
        return
    try:
        ser = serial.Serial(selected_port, 115200, timeout=0.2)
        btn_connect.config(text=" ПОДКЛЮЧЁН ", bg='#006400', fg='white')
        btn_disconnect.config(state=tk.NORMAL)
        log_to_console(f" {selected_port} ПОДКЛЮЧЁН \n", "system")
        winsound.Beep(1000, 100)
    except Exception:
        btn_connect.config(text=" ЗАНЯТО ", bg='#DC143C', fg='black')
        log_to_console(f"ՍԽԱԼ: {selected_port} ՊՈՐՏԸ ԶԲԱՂՎԱԾ Է !!!\n", "error")
        winsound.Beep(1400, 50);
        winsound.Beep(1400, 50);
        winsound.Beep(1400, 50)


def disconnect_serial():
    global ser, btn_connect, btn_disconnect
    if ser and ser.is_open:
        send_command('x')
        ser.close()
        btn_connect.config(text="ВХОД", bg='#777', fg='red')
        btn_disconnect.config(state=tk.DISABLED)
        log_to_console("ПОРТ ОТКЛЮЧЁН.\n", "system")
        winsound.Beep(800, 50);
        winsound.Beep(600, 50)


# ТВОЯ ОРИГИНАЛЬНАЯ, РОДНАЯ СТРУКТУРА ФУНКЦИИ ОТПРАВКИ (КОМАНДЫ НЕ МЕНЯЛИСЬ!)
def send_command(mode_char):
    global ser, led_auto, led_cont, is_running
    if not ser or not ser.is_open: return
    if mode_char in ['s', 't', 'h', 'a', 'c']:
        is_running = True
    elif mode_char == 'x':
        is_running = False

    # --- 1. СБОР ДАННЫХ ИЗ ИНТЕРФЕЙСА ---
    f1, bw, t_us, p_ms = int(slider_f1.scale.get()), int(slider_bw.scale.get()), int(slider_t.scale.get()), int(
        slider_ms.scale.get())

    pll, fir, rng = int(pll_var.get()), int(fir_var.get()), int(rng_var.get())

    st_f1, st_bw, st_time, st_auto = int(slider_st_f1.scale.get()), int(slider_st_bw.scale.get()), int(
        slider_st_time.scale.get()), int(slider_st_auto.scale.get())

    n_f1, n_bw, n_time, n_auto = int(slider_n_f1.scale.get()), int(slider_n_bw.scale.get()), int(
        slider_n_time.scale.get()), int(slider_n_auto.scale.get())

    # --- ТВОИ ОРИГИНАЛЬНЫЕ УСЛОВИЯ КНОПОК И ЦВЕТОВ ---
    if mode_char == 's':  # ПИЛА (SAW)
        mode_var.set("SAW")
        command = f"s {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    elif mode_char == 't':  # ТРЕУГОЛЬНИК (TRI)
        mode_var.set("TRI")
        command = f"t {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    elif mode_char == 'h':  # SINGLETONE (SIN)
        mode_var.set("SIN")
        #  led_auto.config(fg='#222'); led_cont.config(fg='#222')
        command = f"h {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    elif mode_char == 'a':  # AUTO
        led_auto.config(fg='#00FF00');
        led_cont.config(fg='#222')
        mode_var.set("SAW")
        refresh_mode_holes()
        command = f"a {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    elif mode_char == 'c':  # CONTINUOUS
        led_auto.config(fg='#222');
        led_cont.config(fg='#00FFFF')
        command = f"c {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    elif mode_char == 'x':  # RESET
        led_auto.config(fg='#222');
        led_cont.config(fg='#222')
        command = f"x 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n"

    else:
        cmd_char = 's' if mode_var.get() == "TRI" else 't'
        command = f"{cmd_char} {f1} {bw} {t_us} {p_ms} {pll} {fir} {rng} {st_f1} {st_bw} {st_time} {st_auto} {n_f1} {n_bw} {n_time} {n_auto}\n"

    try:
        ser.write(command.encode('ascii'))
        self.log.insert(tk.END, f">> {msg.strip()}\n", log_tag)
    except:
        pass
    root.update_idletasks()


# ==============================================================================
# 8. ТВОЙ СТОПРОЦЕНТНО ОРИГИНАЛЬНЫЙ ПРИЁМНИК СВЯЗИ RX (ИЗ 3 КУСОЧКА)
# ==============================================================================
def read_console():
    """Фоновый приёмник связи RX: выводит абсолютно все сообщения без барьеров"""
    global ser, led_auto, led_cont
    while True:
        if ser and ser.is_open:
            try:
                waiting = ser.in_waiting
                if waiting > 0:
                    data = ser.read(waiting).decode('utf-8', errors='ignore')
                    if data:
                        # 1. 🔓 БЕЗБАЛЬЕРНЫЙ ВЫВОД: Сначала выводим абсолютно все данные на экран!
                        log_to_console(data, "system")

                        # 2. 🎨 МЯГКАЯ ПОДСВЕТКА: Красим текст, если внутри строки есть маркеры
                        if "SAW" in data:
                            console_text.tag_add("saw", "end - 2c linestart", "end - 1c")
                            mode_var.set("SAW")
                        elif "TRI" in data:
                            console_text.tag_add("tri", "end - 2c linestart", "end - 1c")
                            mode_var.set("TRI")
                        elif "SIN" in data:
                            console_text.tag_add("sin", "end - 2c linestart", "end - 1c")
                            mode_var.set("SIN")

                            # 3. 🛡️ ОБРАТНАЯ СВЯЗЬ ПО СВЕТУ ДЛЯ РЕСЕТА
                        if "R E S E T" in data or "RESET" in data:
                            led_auto.config(fg='#222')
                            led_cont.config(fg='#222')
            except Exception:
                pass
        time.sleep(0.1)


# ==============================================================================
# 9. ИНТЕРФЕЙС GUI
# ==============================================================================
def build_entire_ui():
    global btn_connect, btn_disconnect, led_auto, led_cont, console_text
    global slider_f1, slider_bw, slider_t, slider_ms
    global slider_st_f1, slider_st_bw, slider_st_time, slider_st_auto
    global slider_n_f1, slider_n_bw, slider_n_time, slider_n_auto
    global hole_objs

    # ТВОЙ РОДНОЙ ВЕРХНИЙ БЛОК ПОРТОВ (ИСПРАВЛЕННЫЙ И СТАБИЛЬНЫЙ!)
    port_frame = tk.Frame(root, bg='#000', padx=4, pady=1)
    port_frame.pack(fill=tk.X)

    ports = get_ports()
    port_var.set(ports[0] if ports else "No Ports")

    # Классическое чистое меню выбора Tkinter без сбоев словарей
    menu = tk.OptionMenu(port_frame, port_var, port_var.get(), *ports)
    menu.config(bg='#222', fg='#0F0', bd=0, width=7)
    menu.pack(side=tk.LEFT, padx=7)

    btn_connect = tk.Button(port_frame, text="В Х О Д", command=connect_serial, bg='#777', bd=2, fg='red',
                            font=('Arial', 8, 'bold'))
    btn_connect.pack(side=tk.LEFT, padx=2)

    tk.Label(port_frame, text="", bg='#000', width=1).pack(side=tk.LEFT)

    create_spin_pocket(port_frame, "УСТ PLL", pll_var, 4, 15)
    create_spin_pocket(port_frame, "ПРОХОД", fir_var, 1, 15)
    create_spin_pocket(port_frame, "ДИСТАН.", rng_var, 0, 15)

    btn_disconnect = tk.Button(port_frame, text="ВЫХОД", command=disconnect_serial, bd=2, bg='#666', fg='white',
                               font=('Consolas', 10, 'bold'), state=tk.DISABLED)
    btn_disconnect.pack(side=tk.RIGHT, padx=20)

    mode_frame = tk.Frame(root, bg='#777')
    mode_frame.pack(pady=10)
    mode_frame.columnconfigure(0, weight=1, minsize=200)
    mode_frame.columnconfigure(1, weight=1, minsize=200)

    modes_layout = [
        ("SAW (ПИЛА)", "SAW", 0, 0), ("TRI (ТРЕУГОЛ.)", "TRI", 0, 1)
    ]

    for label_text, mode_name, r, c in modes_layout:
        f = tk.Frame(mode_frame, bg='#777')
        f.grid(row=r, column=c, padx=30, pady=2, sticky='w')
        can = tk.Canvas(f, width=18, height=18, bg='#777', highlightthickness=0)
        can.pack(side=tk.LEFT)
        txt = can.create_text(9, 9, text="●", font=('Arial', 16), fill=hole_dim[mode_name])
        lbl = tk.Label(f, text=label_text, bg='#777', fg='#eee', font=('Tahoma', 9, 'bold'), cursor='hand2')
        lbl.pack(side=tk.LEFT, padx=5)
        hole_objs[mode_name] = (can, txt)
        can.bind("<Button-1>", lambda e, m=mode_name: select_mode_via_hole(m))
        lbl.bind("<Button-1>", lambda e, m=mode_name: select_mode_via_hole(m))

    # --- 🏢 ЭТАЖ 1: БАЗОВЫЕ ОПОРНЫЕ ЗНАЧЕНИЯ ---
    knobs_frame = tk.Frame(root, bg='#777')
    knobs_frame.pack(pady=0)
    slider_f1 = CompactSlider(knobs_frame, "F1 СТАРТ(mHz)", 1, 100, 22, "springgreen", 1)
    slider_bw = CompactSlider(knobs_frame, "ПОЛ.ПРОП.(kHz)", 100, 3000, 200, "#FF650f", 1)
    slider_t = CompactSlider(knobs_frame, " Тпрох.(us)", 300, 2000, 400, "#fff", 1)
    slider_ms = CompactSlider(knobs_frame, "АВТОПРОХОД(ms)", 100, 3000, 100, "#FFD700", 1)

    # --- 🏢 ЭТАЖ 2: ШАГИ ИЗМЕНЕНИЯ (ST_ ВЗВОДЫ) ---
    knobs_frame_2 = tk.Frame(root, bg='#777')
    knobs_frame_2.pack(pady=6)
    slider_st_f1 = CompactSlider(knobs_frame_2, "ШАГ_F1(mHz)", 0, 50, 0, "springgreen", 1)
    slider_st_bw = CompactSlider(knobs_frame_2, "ШАГ_ПП(kHz)", 0, 500, 0, "#FF650f", 1)
    slider_st_time = CompactSlider(knobs_frame_2, "ШАГ_Tпрох.(us)", 0, 100, 0, "#fff", 1)
    slider_st_auto = CompactSlider(knobs_frame_2, "ШАГ_AUTO(ms)", 0, 100, 0, "#FFD700", 1)

    # --- 🏢 ЭТАЖ 3: СЧЕТЧИКИ ПРОХОДОВ (N_ ВЗВОДЫ) ---
    knobs_frame_3 = tk.Frame(root, bg='#777')
    knobs_frame_3.pack(pady=4)
    slider_n_f1 = CompactSlider(knobs_frame_3, "n(ШАГОВ_F1)", 0, 200, 0, "springgreen", 1)
    slider_n_bw = CompactSlider(knobs_frame_3, "n(ШАГОВ_ПП)", 0, 200, 0, "#FF650f", 1)
    slider_n_time = CompactSlider(knobs_frame_3, "n(ШАГОВ_Tпрох.)", 0, 200, 0, "#fff", 1)
    slider_n_auto = CompactSlider(knobs_frame_3, "n(ШАГОВ_AUTO)", 0, 200, 0, "#FFD700", 1)

    led_frame = tk.Frame(root, bg='#777')
    led_frame.pack(pady=(2, 0), padx=(0, 0))
    led_auto = tk.Label(led_frame, text=" ● ", bg='#777', fg='#222', font=('Arial', 15))
    led_auto.pack(side=tk.LEFT, padx=120, pady=0, anchor='s')
    led_cont = tk.Label(led_frame, text=" ● ", bg='#777', fg='#222', font=('Arial', 15))
    led_cont.pack(side=tk.LEFT, padx=90, pady=0, anchor='s')

    btn_frame = tk.Frame(root, bg='#777')
    btn_frame.pack(pady=3)
    tk.Button(btn_frame, text="П У С К", command=lambda: send_command('s' if mode_var.get() == "SAW" else 't'),
              bg='#b30000', bd=2, fg='yellow', font=('Consolas', 8, 'bold'), width=8).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_frame, text="А В Т О", command=lambda: send_command('a'), bg='#006400', bd=2, fg='yellow',
              font=('Consolas', 8, 'bold'), width=12).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_frame, text="С Б Р О С", command=lambda: send_command('x'), bg='#0000CD', bd=2, fg='yellow',
              font=('Consolas', 8, 'bold'), width=10).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_frame, text="С И Н У С", command=lambda: send_command('h'), bg='#00707F', bd=2, fg='yellow',
              font=('Consolas', 8, 'bold'), width=11).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_frame, text="НЕПРЕРЫВНЫЙ", command=lambda: send_command('c'), bg='#555', bd=2, fg='yellow',
              font=('Consolas', 8, 'bold'), width=11).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_frame, text="CLR", command=clear_console, bd=2, bg='#333', fg='yellow', font=('Consolas', 8, 'bold'),
              width=4).pack(side=tk.LEFT, padx=1)

    console_text = tk.Text(root, height=12, width=60, bg='#000', highlightthickness=2, highlightbackground='#aaa',
                           font=('Consolas', 10))
    console_text.tag_config("sin", foreground="#0f0")
    console_text.tag_config("saw", foreground="#FFD700")
    console_text.tag_config("tri", foreground="cyan")
    console_text.tag_config("Auto", foreground="#00f")
    #    console_text.tag_config("reset", foreground="#0f0")
    console_text.tag_config("system", foreground="#FFF000")  # Ярко-жёлтый приборный цвет
    console_text.pack(pady=3)

    all_sliders = [
        slider_f1, slider_bw, slider_t, slider_ms,
        slider_st_f1, slider_st_bw, slider_st_time, slider_st_auto,
        slider_n_f1, slider_n_bw, slider_n_time, slider_n_auto
    ]
    for sl in all_sliders:
        sl.scale.bind("<MouseWheel>", lambda e, s=sl: on_mouse_wheel(e, s))
        sl.ent_val.bind("<MouseWheel>", lambda e, s=sl: on_mouse_wheel(e, s))

    refresh_mode_holes()


# ==============================================================================
# 10. АВТОМАТИЧЕСКИЙ СИНХРОННЫЙ СТАРТ СИСТЕМЫ ПРИБОРА
# ==============================================================================
build_entire_ui()
# pll_var.trace_add("write", lambda *a: send_command('p'))
# fir_var.trace_add("write", lambda *a: send_command('r'))
# rng_var.trace_add("write", lambda *a: send_command('l'))
threading.Thread(target=read_console, daemon=True).start()
root.mainloop()
