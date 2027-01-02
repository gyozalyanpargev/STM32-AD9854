import tkinter as tk
import serial
import serial.tools.list_ports
import threading
import time
import winsound
import math
import codecs
import queue

# ==============================================================================
# 1. ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ И СОСТОЯНИЯ СИСТЕМЫ
# ==============================================================================
ser = None
rx_queue = queue.Queue()  # поток приёма кладёт сюда данные, окно их забирает

root = tk.Tk()
root.title("ЛЧМ(SUPER) - 26")
root.geometry("500x600")
root.configure(bg='#777')

port_var = tk.StringVar()
mode_var = tk.StringVar(value="")  # пусто: режим ещё не выбран, ни одна лампа не горит
pll_var = tk.IntVar(value=10)
fir_var = tk.IntVar(value=1)
rng_var = tk.IntVar(value=0)

btn_connect = None
btn_disconnect = None
led_auto = None
led_cont = None
repeat = ''  # как повторяются зубья: '' одиночный ПУСК, 'a' АВТО, 'c' НЕПРЕРЫВНЫЙ
scope = None  # окно осциллографа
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
    'SIN': '#003311', 'SAW': '#443300', 'TRI': '#002244'
}
hole_bright = {
    'SIN': '#00FF00', 'SAW': '#FFD700', 'TRI': '#00FFFF'
}
MODE_HINT = "Выбирайте режим: SIN, SAW или TRI"
MODE_COMMANDS = {'SIN': 'h', 'SAW': 's', 'TRI': 't'}  # что отправляет ПУСК

# Пределы карманов (те же, что у стрелок ▲▼) и опорный генератор AD9854
PLL_MIN, PLL_MAX = 4, 15
FIR_MIN, FIR_MAX = 1, 15
RNG_MIN, RNG_MAX = 0, 15
REF_CLK_MHZ = 20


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
    slider_obj.set_value(slider_obj.get_value() + step)
    return "break"


# ==============================================================================
# 4. АРХИТЕКТУРА СЛАЙДЕРА 
# ==============================================================================
def follow_mouse(scale):
    """Щелчок по полю двигает ползунок к стрелке мыши на 5% поля. Кнопку держат: он бежит, пока не дойдёт. Ролик — по 1."""
    timer = None  # следующий шаг, пока кнопка нажата

    def step(x, y, delay):
        nonlocal timer
        timer = None
        side = scale.identify(x, y)
        if side not in ('trough1', 'trough2'): return  # дошёл до стрелки
        size = max(1, int((scale.cget('to') - scale.cget('from')) * 0.05 + 0.5))
        scale.set(scale.get() + (size if side == 'trough2' else -size))
        timer = scale.after(delay, step, x, y, 80)

    def press(event):
        if scale.identify(event.x, event.y) == 'slider': return None  # взялись за сам ползунок: обычное перетаскивание
        release()
        step(event.x, event.y, 350)
        return 'break'

    def drag(event):
        return 'break' if timer else None

    def release(event=None):
        nonlocal timer
        if timer: scale.after_cancel(timer)
        timer = None

    def roll(event):
        scale.set(scale.get() + (1 if event.delta > 0 else -1))
        return 'break'

    scale.bind("<Button-1>", press)
    scale.bind("<B1-Motion>", drag)
    scale.bind("<ButtonRelease-1>", release)
    if not scale.bind_class('Scale', '<MouseWheel>'):  # в новых версиях Tk ролик уже работает сам
        scale.bind("<MouseWheel>", roll)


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

        self.scale = tk.Scale(self.frame, from_=from_v, to=to_v,  # слева меньше, справа больше
                              orient=tk.HORIZONTAL, length=105, width=10,
                              bg='#333', fg='#fff', highlightthickness=1,
                              highlightbackground='#555', troughcolor='#111',
                              activebackground=color, label="", showvalue=0,
                              command=self.update_from_scale)
        self.scale.set(start_v)
        self.scale.pack()
        follow_mouse(self.scale)

        self.ent_val = tk.Entry(self.frame, textvariable=self.entry_var, bg='#000', fg=color,
                                font=('Arial', 10, 'bold'), width=6, relief=tk.SUNKEN,
                                justify='center', insertbackground=color, bd=2)
        self.ent_val.pack(pady=3)

        # Набранное число проверяется по Enter и при уходе из поля
        self.ent_val.bind("<Return>", lambda e: self.get_value())
        self.ent_val.bind("<KP_Enter>", lambda e: self.get_value())
        self.ent_val.bind("<FocusOut>", lambda e: self.get_value())

    def update_from_scale(self, v):
        if self._updating: return
        self._show(int(float(v)))

    def update_from_entry_live(self, *args):
        """Пока число набирают, ползунок идёт за ним только в допустимых пределах."""
        if self._updating: return
        val_str = self.entry_var.get()
        if val_str.isdecimal() and self.from_v <= int(val_str) <= self.to_v:
            self.scale.set(int(val_str))

    def _show(self, val):
        """Пишет число в поле, если там сейчас другое."""
        if self.entry_var.get() != str(val):
            self._updating = True
            try:
                self.entry_var.set(str(val))
            finally:
                self._updating = False

    def set_value(self, val):
        val = max(int(self.from_v), min(int(self.to_v), int(val)))
        self.scale.set(val)
        self._show(val)

    def get_value(self):
        """Значение для отправки. Поле, ползунок и команда всегда показывают одно и то же число."""
        val_str = self.entry_var.get().strip()
        self.set_value(val_str if val_str.isdecimal() else self.scale.get())
        return int(self.scale.get())


# ==============================================================================
# 5. БЛОЧНЫЙ КОНСТРУКТОР КАРМАНОВ (SPIN POCKET)
# ==============================================================================
def read_pocket(variable, from_v, to_v):
    """Число из кармана в допустимых пределах. Пустое или неверное поле заменяется минимумом."""
    try:
        val = int(variable.get())
    except (tk.TclError, ValueError):
        val = from_v
    val = max(from_v, min(to_v, val))
    variable.set(val)
    return val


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
        val = read_pocket(variable, from_v, to_v)
        if val < to_v:
            variable.set(val + 1)
            winsound.Beep(4000, 2)

    def down():
        val = read_pocket(variable, from_v, to_v)
        if val > from_v:
            variable.set(val - 1)
            winsound.Beep(4000, 2)

    tk.Button(btns, text="▲", command=up, bg='#222', fg='#fff', bd=0, font=('Arial', 7), height=1, width=2).pack(pady=0)
    tk.Button(btns, text="▼", command=down, bg='#222', fg='#fff', bd=0, font=('Arial', 7), height=1, width=2).pack(
        pady=0)

    ent.bind("<MouseWheel>", lambda e: up() if e.delta > 0 else down())
    ent.bind("<Return>", lambda e: read_pocket(variable, from_v, to_v))
    ent.bind("<FocusOut>", lambda e: read_pocket(variable, from_v, to_v))
    return ent


# ==============================================================================
# 6. МОДУЛЬ СНАЙПЕРСКОГО ПЕРЕКЛЮЧЕНИЯ ДЫРОК (КЛАССИЧЕСКОЕ ИСКЛЮЧЕНИЕ)
# ==============================================================================
def refresh_mode_holes():
    current_mode = mode_var.get()
    for m in MODE_COMMANDS:
        if m in hole_objs:
            is_selected = (m == current_mode)
            color = hole_bright[m] if is_selected else hole_dim[m]
            canvas_obj, text_obj = hole_objs[m]
            canvas_obj.itemconfig(text_obj, fill=color)


def select_mode_via_hole(mode_name):
    mode_var.set(mode_name)
    refresh_mode_holes()
    if scope: scope.preview()
    winsound.Beep(2000, 10)


def clear_mode(kind):
    """Гасит все режимы: на осциллографе остаётся только луч, пока режим не выберут."""
    mode_var.set("")
    refresh_mode_holes()
    set_repeat(kind)
    if scope: scope.preview()


def back_to_start():
    """Начальный момент: включение, СБРОС, отключение."""
    clear_mode('')


def set_repeat(kind):
    """АВТО и НЕПРЕРЫВНЫЙ: горит лампа только одного из них."""
    global repeat
    repeat = kind
    led_auto.config(fg='#00FF00' if kind == 'a' else '#222')
    led_cont.config(fg='#00FFFF' if kind == 'c' else '#222')


# ==============================================================================
# 7. УЗЕЛ ПОДКЛЮЧЕНИЯ И СВЯЗИ
# ==============================================================================
def connect_serial():
    global ser
    selected_port = port_var.get()
    if ser and ser.is_open:
        log_to_console(f"{ser.port} УЖЕ ПОДКЛЮЧЁН\n", "system")
        winsound.Beep(1000, 20)
        winsound.Beep(1000, 20)
        return
    try:
        ser = serial.Serial(selected_port, 115200, timeout=0.2, write_timeout=1)
        btn_connect.config(text=" ПОДКЛЮЧЁН ", bg='#006400', fg='white')
        btn_disconnect.config(state=tk.NORMAL)
        log_to_console(f" {selected_port} ПОДКЛЮЧЁН \n", "system")
        if not mode_var.get(): log_to_console(MODE_HINT + "\n", "system")
        winsound.Beep(1000, 100)
    except (serial.SerialException, OSError, ValueError) as exc:
        btn_connect.config(text=" ЗАНЯТО ", bg='#DC143C', fg='black')
        log_to_console(f"ОШИБКА: {selected_port} занят или не найден ({exc})\n", "error")
        for _ in range(3):
            winsound.Beep(1400, 50)


def show_disconnected():
    """Возвращает кнопки и лампы в состояние «не подключено»."""
    btn_connect.config(text="В Х О Д", bg='#777', fg='red')
    btn_disconnect.config(state=tk.DISABLED)
    back_to_start()


def close_port():
    global ser
    port, ser = ser, None
    if port:
        try:
            port.close()
        except (serial.SerialException, OSError):
            pass


def connection_lost(reason):
    """Кабель выдернули или порт пропал: пульт это показывает и даёт подключиться заново."""
    if ser is None: return
    close_port()
    show_disconnected()
    log_to_console(f"СВЯЗЬ ПОТЕРЯНА: {reason}\n", "error")
    for _ in range(3):
        winsound.Beep(1400, 50)


def disconnect_serial():
    if ser and ser.is_open:
        send_command('x')
        if ser is None: return  # порт пропал во время отправки
        try:
            ser.flush()  # дождаться, пока сброс действительно уйдёт в прибор
        except (serial.SerialException, OSError):
            pass
        close_port()
        show_disconnected()
        log_to_console("ПОРТ ОТКЛЮЧЁН.\n", "system")
        winsound.Beep(800, 50)
        winsound.Beep(600, 50)


def close_window():
    """Крестик делает то же, что кнопка ВЫХОД: СБРОС на плату, порт закрыт. Потом закрывается окно."""
    try:
        disconnect_serial()
    finally:
        root.destroy()


def frequency_error(mode_char, f1, bw, pll):
    """AD9854 не может выдать частоту выше половины своего такта (опора × PLL)."""
    limit = REF_CLK_MHZ * pll / 2
    top = f1 if mode_char == 'h' else f1 + bw / 1000
    if top > limit:
        return f"ОШИБКА: {top:g} MHz выше предела {limit:g} MHz при PLL {pll}. Уменьшите F1 или поднимите PLL.\n"
    return None


# ФОРМАТ КОМАНД НЕ МЕНЯЛСЯ: буква режима и 15 чисел
def start_mode():
    """ПУСК запускает выбранный режим."""
    send_command(MODE_COMMANDS.get(mode_var.get()))


def send_command(mode_char):
    connected = ser and ser.is_open
    if not connected and not scope:
        log_to_console("Сначала подключитесь к порту (В Х О Д).\n", "error")
        return
    if mode_char not in ('x', 'a', 'c') and not mode_var.get():
        log_to_console(MODE_HINT + "\n", "system")  # без режима ПУСК ничего не делает
        return

    if mode_char == 'x':  # RESET
        values = [0] * 15
    else:
        # --- СБОР ДАННЫХ ИЗ ИНТЕРФЕЙСА ---
        f1, bw = slider_f1.get_value(), slider_bw.get_value()
        pll = read_pocket(pll_var, PLL_MIN, PLL_MAX)
        fir = read_pocket(fir_var, FIR_MIN, FIR_MAX)
        rng = read_pocket(rng_var, RNG_MIN, RNG_MAX)
        values = [f1, bw, slider_t.get_value(), slider_ms.get_value(), pll, fir, rng,
                  slider_st_f1.get_value(), slider_st_bw.get_value(),
                  slider_st_time.get_value(), slider_st_auto.get_value(),
                  slider_n_f1.get_value(), slider_n_bw.get_value(),
                  slider_n_time.get_value(), slider_n_auto.get_value()]
        error = frequency_error(mode_char, f1, bw, pll) if mode_char in 'sth' else None
        if error:
            log_to_console(error, "error")
            return

    if connected:
        command = f"{mode_char} {' '.join(map(str, values))}\n"
        try:
            ser.write(command.encode('ascii'))
        except (serial.SerialException, OSError) as exc:
            connection_lost(exc)
            return
    else:
        log_to_console("Порт не подключён: работает только осциллограф.\n", "system")

    if mode_char in ('a', 'c'):  # AUTO, CONTINUOUS
        clear_mode(mode_char)  # порядок: АВТО или НЕПРЕРЫВНЫЙ, потом режим, потом ПУСК
        if not connected: log_to_console(MODE_HINT + "\n", "system")  # с прибором это пишет сам STM
    elif mode_char == 'x':  # RESET
        back_to_start()
    elif scope:  # ПУСК
        scope.run()


# ==============================================================================
# 8. ПРИЁМНИК СВЯЗИ RX
# ==============================================================================
def read_console():
    """Фоновый поток только читает порт. Окно трогать отсюда нельзя: tkinter не потокобезопасен."""
    current, decoder = None, None
    while True:
        port = ser
        if port is not current:
            # Декодер помнит половину русской буквы, если она пришла двумя кусками
            current, decoder = port, codecs.getincrementaldecoder('utf-8')('ignore')
        if port and port.is_open:
            try:
                waiting = port.in_waiting
                if waiting > 0:
                    data = decoder.decode(port.read(waiting))
                    if data:
                        rx_queue.put(("data", port, data))
            except Exception as exc:
                rx_queue.put(("lost", port, exc))
                time.sleep(0.5)
        time.sleep(0.05)


def colour_line(line_no):
    """Красит принятую строку по её началу. Выбранный режим при этом не меняется."""
    text = console_text.get(f"{line_no}.0", f"{line_no}.end").strip()
    for prefix, tag in (("SAW", "saw"), ("TRI", "tri"), ("SIN", "sin"), ("error", "error")):
        if text.startswith(prefix):
            console_text.tag_add(tag, f"{line_no}.0", f"{line_no}.end")
    if "R E S E T" in text:
        set_repeat('')


def process_rx():
    """Выводит всё принятое. Работает в главном потоке окна."""
    while not rx_queue.empty():
        kind, port, payload = rx_queue.get()
        if port is not ser: continue  # остаток от уже закрытого порта
        if kind == "lost":
            connection_lost(payload)
            continue
        first = int(console_text.index("end-1c").split('.')[0])
        log_to_console(payload.replace('\r', ''), "system")
        last = int(console_text.index("end-1c").split('.')[0])
        for line_no in range(first, last + 1):
            colour_line(line_no)
    root.after(50, process_rx)


# ==============================================================================
# 9. ОСЦИЛЛОГРАФ-ИМИТАТОР: КАРТИНА В ЭФИРЕ ПО НАСТРОЙКАМ ПУЛЬТА
# ==============================================================================
# Прибор здесь не участвует: картина считается по тем же правилам, по которым работает прошивка.

def peek_pocket(variable, from_v, to_v):
    """Число из кармана без вмешательства в набор."""
    try:
        return max(from_v, min(to_v, int(variable.get())))
    except (tk.TclError, ValueError):
        return from_v


def read_settings():
    return {
        'f1': int(slider_f1.scale.get()), 'bw': int(slider_bw.scale.get()),
        't': int(slider_t.scale.get()), 'ms': int(slider_ms.scale.get()),
        'pll': peek_pocket(pll_var, PLL_MIN, PLL_MAX),
        'fire': peek_pocket(fir_var, FIR_MIN, FIR_MAX), 'range': peek_pocket(rng_var, RNG_MIN, RNG_MAX),
        'st_f1': int(slider_st_f1.scale.get()), 'st_bw': int(slider_st_bw.scale.get()),
        'st_t': int(slider_st_time.scale.get()), 'st_ms': int(slider_st_auto.scale.get()),
        'n_f1': int(slider_n_f1.scale.get()), 'n_bw': int(slider_n_bw.scale.get()),
        'n_t': int(slider_n_time.scale.get()), 'n_ms': int(slider_n_auto.scale.get()),
    }


def step_values(start, step, count):
    """Значение и все его шаги: 400, шаг 34, n = 2 даёт 400, 434, 468."""
    return [start + step * i for i in range(count + 1)] if step else [start]


def cycle_plan(mode, base):
    """Какие формирования идут друг за другом: вложенные циклы по F1, внутри по полосе, внутри по Tпрох.

    Шаг делается при повторе, после паузы АВТОПРОХОД, поэтому шаги есть только в АВТО.
    Возвращает пары (F1, полоса) и список Tпрох. Пары выше предела AD9854 пропускаются.
    """
    if mode == 'SIN' or repeat != 'a':
        return [(base['f1'], base['bw'])], [base['t']]
    pairs = [(f1, bw)
             for f1 in step_values(base['f1'], base['st_f1'], base['n_f1'])
             for bw in step_values(base['bw'], base['st_bw'], base['n_bw'])
             if not frequency_error('s', f1, bw, base['pll'])]
    return pairs, step_values(base['t'], base['st_t'], base['n_t'])


def tooth_us(mode, cfg):
    """Длительность одного зуба: пила — один проход, треугольник — вверх и вниз."""
    return cfg['t'] * {'SAW': 1, 'TRI': 2, 'SIN': 8}[mode]


def pack_teeth(cfg):
    """Длина формирования в зубьях: сами зубья и паузы ДИСТАН. между ними."""
    if repeat == 'c': return 1  # в НЕПРЕРЫВНОМ ПРОХОД и ДИСТАН. не действуют
    return cfg['fire'] + cfg['range'] * (cfg['fire'] - 1)


def formation(mode, cfg):
    """Одно формирование по порядку: (что, сколько us, номер зуба, параметры). Что: tooth, pause, auto, tail.

    ПРОХОД — сколько зубьев, ДИСТАН. — пауза между соседними зубьями, измеренная в таких же зубьях.
    3 и 2: зуб, 2 паузы, зуб, 2 паузы, зуб. ДИСТАН. 0: зубья вплотную.
    АВТО: после последнего зуба идёт тишина АВТОПРОХОД. Одиночный ПУСК: то же один раз, потом линия,
    AD9854 не молчит, а стоит на F1. НЕПРЕРЫВНЫЙ: зубья вплотную без конца.
    """
    tooth, items = tooth_us(mode, cfg), []
    if repeat == 'c':
        return [('tooth', tooth, 0, cfg)]
    for number in range(1, cfg['fire'] + 1):
        if number > 1 and cfg['range']:
            items.append(('pause', tooth * cfg['range'], 0, cfg))
        items.append(('tooth', tooth, number, cfg))
    items.append(('auto', cfg['ms'] * 1000, 0, cfg) if repeat else ('tail', 0, 0, cfg))
    return items


class Oscilloscope:
    """Всё на одном экране: сверху точка бежит по графику частоты, снизу волна: у треугольника дышит,
    как гармошка, у пилы встаёт синус за синусом слева направо."""
    LEFT, RIGHT, TOP, BOTTOM = 62, 16, 30, 48
    # Скорость шарика: Тпрох. умножается на SLOWER, поэтому весь ползунок 300..2000 us даёт подъём за 0.24..1.6 с
    SLOWER = 800
    # АВТОПРОХОД: пока тишина короче WAIT_TRUE_S, она идёт с той же скоростью, что и зубья, дальше растёт медленно
    WAIT_TRUE_S, WAIT_S = 1.5, 0.0015  # 500 ms это 2,2 с, 3000 ms это 6 с
    # Время на весь экран, us. Оно не меняется, поэтому зуб тем шире, чем больше Tпрох.
    SCREEN_US = {'SAW': 12000, 'TRI': 24000}
    ZOOMS = (0.125, 0.25, 0.5, 1, 2, 4, 8)  # положения ползунка МАСШТАБ: вправо зубья крупнее
    LONG_PACK = 16  # пачка длиннее стольких проходов играет быстрее, чтобы долго не ждать
    # Периодов волны на экране: F1 задаёт, сколько их в начале зуба, полоса добавляет свои к его вершине
    WAVES_F1 = (3, 15)  # при самой низкой и самой высокой F1
    WAVES_BAND = 28  # добавляет самая широкая полоса
    SAW_STEP = 1.25  # шаг формирования синусов: конец экрана достигается за 1/1.25 = 80% зуба
    SAW_SLOWER = 1.4  # пила рисуется медленнее треугольника, чтобы глаз видел каждый синус
    SAW_LEAST_S = 0.3  # быстрее этого зуб пилы не рисуется, даже в длинной пачке
    SAW_HOLD_S = 0.1  # дорисованный до конца экрана зуб стоит столько секунд, потом прыжок в начало
    SAW_TIGHT = 5  # самый узкий синус пилы у правого края, в точках экрана
    START_ZONE = 0.4  # нижняя часть графика: по ней поднимается старт от 1 до 100 MHz, остальное — для зуба
    LOWEST = 0.2  # доля высоты зуба для самой узкой полосы, иначе зуб был бы не виден
    FRAME_MS = 25

    def __init__(self):
        self.state = 'show'  # show: картинка стоит и ждёт ПУСК, once: один ПУСК, auto: пачки
        self.speed = 1.0
        self.frozen = False
        self.drawn = None  # размер нарисованного экрана, None: пора взять параметры с пульта
        self.mode = ""
        self.changed = False  # ползунки уже не те, с которыми идёт картинка
        self.parts = []  # участки на экране: (начало us, конец us, частота от, до в MHz, вид: on, pause, auto, off, параметры)
        self.number, self.done = 0, 0.0
        self.clock = time.perf_counter()

        self.win = tk.Toplevel(root, bg='#777')
        self.win.title("ОСЦИЛЛОГРАФ: имитатор эфира  (клик или HOLD: стоп, колесо: скорость)")
        x = root.winfo_x() + root.winfo_width() + 12
        if x + 660 > self.win.winfo_screenwidth():
            x = max(0, root.winfo_x() - 672)
        self.win.geometry(f"660x540+{x}+{root.winfo_y()}")
        self.win.minsize(580, 400)
        self.canvas = tk.Canvas(self.win, bg='#020a06', highlightthickness=2, highlightbackground='#aaa')
        self.create_zoom()  # раньше экрана, чтобы в маленьком окне ползунок не пропадал
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 2))
        self.canvas.bind("<Button-1>", self.toggle_freeze)
        self.canvas.bind("<MouseWheel>", self.change_speed)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.job = self.win.after(self.FRAME_MS, self.tick)

    def create_zoom(self):
        """Ручка «время на клетку»: действует сразу, без ПУСКА, на плату ничего не посылает."""
        self.zoom = 1
        bar = tk.Frame(self.win, bg='#777')
        bar.pack(side=tk.BOTTOM, pady=(0, 6))
        self.hold_button = tk.Button(bar, text="HOLD", width=6, font=('Consolas', 10, 'bold'), command=self.toggle_freeze)
        self.hold_button.pack(side=tk.LEFT, padx=(0, 24))
        self.show_hold()
        style = {'bg': '#777', 'fg': 'white', 'font': ('Consolas', 10, 'bold')}
        tk.Label(bar, text="МАСШТАБ", **style).pack(side=tk.LEFT, padx=(0, 8))
        self.zoom_scale = tk.Scale(bar, from_=0, to=len(self.ZOOMS) - 1, orient=tk.HORIZONTAL, length=220, width=12,
                                   bg='#333', highlightthickness=1, highlightbackground='#555', troughcolor='#111',
                                   activebackground='#00FF66', showvalue=0)
        self.zoom_scale.set(self.ZOOMS.index(self.zoom))
        self.zoom_scale.config(command=lambda v: self.set_zoom(self.ZOOMS[int(float(v))]))
        follow_mouse(self.zoom_scale)
        for sign, step in (("−", -1), ("+", 1)):
            button = tk.Button(bar, text=sign, width=2, bg='#333', fg='white', font=('Consolas', 11, 'bold'),
                               command=lambda step=step: self.zoom_scale.set(self.zoom_scale.get() + step))
            button.pack(side=tk.LEFT)
            if step < 0: self.zoom_scale.pack(side=tk.LEFT, padx=6)
        self.zoom_label = tk.Label(bar, text="", width=14, anchor='w', **style)
        self.zoom_label.pack(side=tk.LEFT, padx=(10, 0))

    def set_zoom(self, zoom):
        """Меняет масштаб, а шарик остаётся на том же зубе."""
        if zoom == self.zoom: return
        self.zoom = zoom
        if self.drawn is None or not self.parts or self.mode == 'SIN': return
        item, half = self.places[self.number]
        done, drift, hold, finished = self.done, self.drift, self.hold, self.finished
        size = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.rest, self.turn = list(self.page_start[0]), self.page_start[1]
        self.start_picture(*size)
        if finished:  # после одиночного ПУСКА: смотрим зубья, ничего не проигрываем заново
            self.finished, self.number, self.done = True, len(self.parts) - 1, 1.0
            return
        if (item, half) not in self.places:  # этот зуб больше не помещается: экран начинается с него
            self.rest, self.turn = list(self.page_start[0]), self.page_start[1]
            for _ in range(item):
                self.next_item()
                self.rest.pop(0)
            self.start_picture(*size)
            item = 0
        self.number, self.done = self.places.index((item, half)), done
        self.drift, self.hold = drift, hold
        if self.state == 'show': return
        self.show_pack(self.parts[self.number][5])

    def close(self):
        global scope
        self.win.after_cancel(self.job)
        scope = None
        self.win.destroy()

    # --- что делают кнопки пульта и мышь ---
    def set_state(self, state):
        self.state, self.frozen, self.drawn = state, False, None
        self.show_hold()

    def preview(self):
        """Выбран режим или включён АВТО: картинка стоит, пока не нажат ПУСК."""
        self.set_state('show')

    def run(self):
        self.set_state('auto' if repeat else 'once')

    def toggle_freeze(self, event=None):
        """HOLD: первое нажатие останавливает картинку, второе пускает дальше с того же места. Плата не затронута."""
        if self.state == 'show': return  # до ПУСКА картинка и так стоит
        self.frozen = not self.frozen
        self.show_hold()

    def show_hold(self):
        """Кнопка горит, пока картинка остановлена."""
        look = {'bg': '#FFA500', 'fg': 'black', 'relief': tk.SUNKEN} if self.frozen else \
               {'bg': '#333', 'fg': 'white', 'relief': tk.RAISED}
        self.hold_button.config(activebackground=look['bg'], activeforeground=look['fg'], **look)

    def change_speed(self, event):
        self.speed = max(0.25, min(4.0, self.speed * (1.25 if event.delta > 0 else 0.8)))
        self.show_rate()

    # --- кадр ---
    def tick(self):
        now = time.perf_counter()
        elapsed, self.clock = min(0.1, now - self.clock), now
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width > 100:
            base = read_settings()
            if self.drawn is None:
                # Как плата: параметры берутся только с ПУСКОМ (или при выборе режима), а не на ходу
                self.changed = False
                self.prepare(base)
                self.rest, self.turn = [], 0
                self.start_picture(width, height)
            elif self.drawn != (width, height):
                self.draw_screen(width, height)
            self.drawn = (width, height)
            if self.changed != (base != self.base):
                self.changed = not self.changed
                self.show_rate()
            if self.parts and self.state != 'show':
                if not self.frozen: self.advance(elapsed * self.speed)
                self.draw_wave()
        self.job = self.win.after(self.FRAME_MS, self.tick)

    def prepare(self, base):
        """Разворачивает настройки пульта в план одного цикла."""
        self.base, self.mode = base, mode_var.get()
        self.error = self.mode and frequency_error(MODE_COMMANDS[self.mode], base['f1'], base['bw'], base['pll'])
        self.pairs, self.times = ([], []) if self.error or not self.mode else cycle_plan(self.mode, base)
        self.count = len(self.pairs) * len(self.times)


    def pack(self, turn):
        """Параметры формирования номер turn от ПУСКА. Когда все шаги пройдены, ШАГ_AUTO меняет паузу, и шаги идут снова."""
        turn_of_steps, index = divmod(turn, self.count)
        f1, bw = self.pairs[index // len(self.times)]
        pauses = step_values(self.base['ms'], self.base['st_ms'], self.base['n_ms'])
        return {**self.base, 'f1': f1, 'bw': bw, 't': self.times[index % len(self.times)],
                'ms': pauses[turn_of_steps % len(pauses)], 'index': index}

    def start_picture(self, width, height):
        """Ставит на экран столько зубьев и пауз, сколько поместится. Остаток идёт на следующем экране."""
        self.parts, self.marks, self.places, self.span, self.finished = [], [], [], 0, False
        if self.count and self.mode == 'SIN':
            cfg = self.pack(0)
            f, t = cfg['f1'], cfg['t']
            self.parts = [(0, 8 * t, f, f, 'on', cfg)] + ([] if repeat else [(8 * t, 9 * t, f, f, 'off', cfg)])
            self.span = self.parts[-1][1]
        elif self.count:
            self.fill_screen()
        self.number, self.done, self.drift, self.hold = 0, 0.0, 0.0, 0.0
        self.draw_screen(width, height)

    def next_item(self):
        """Следующий по порядку зуб или пауза. None: одиночный ПУСК закончился."""
        if not self.rest:
            if self.turn and not repeat: return None
            self.rest = formation(self.mode, self.pack(self.turn))
            self.turn += 1
        return self.rest[0]

    def fill_screen(self):
        self.page_start = list(self.rest), self.turn
        now, item, self.span = 0, 0, self.SCREEN_US[self.mode] / self.zoom
        while self.next_item():
            kind, us, number, cfg = self.rest[0]
            f1, f2 = cfg['f1'], cfg['f1'] + cfg['bw'] / 1000
            if kind == 'tooth' and not now: self.span = max(self.span, us)  # шаги могут сделать зуб шире экрана
            room = self.span - now
            if room <= 0: break
            if kind == 'tooth':
                if us > room: break  # зуб не режем: он целиком на следующем экране
                middle = now + us / 2
                self.places += [(item, 0)] if self.mode == 'SAW' else [(item, 0), (item, 1)]
                self.parts += [(now, now + us, f1, f2, 'on', cfg)] if self.mode == 'SAW' else [
                    (now, middle, f1, f2, 'on', cfg), (middle, now + us, f2, f1, 'on', cfg)]
            elif kind == 'pause' and us > room:  # пауза ДИСТАН. продолжится на следующем экране
                self.parts.append((now, self.span, f1, f1, 'pause', cfg))
                self.places.append((item, 0))
                self.rest[0] = (kind, us - room, number, cfg)
                break
            else:
                if kind == 'tail': us = room
                if us > room:  # тишина длиннее экрана: линия до края со знаком разрыва
                    if now and not (us > self.span and room >= self.span / 4): break
                    us = room
                self.parts.append((now, now + us, f1, f1, 'auto' if kind == 'auto' else 'pause', cfg))
                self.places.append((item, 0))
            self.marks.append((kind, now, us, number, cfg))
            now += us
            item += 1
            self.rest.pop(0)

    def part_seconds(self, part):
        """Сколько секунд участок длится на экране."""
        if part[4] == 'auto':
            ms = part[5]['ms']
            true = ms / 1000 * self.slowdown()
            return true if true < self.WAIT_TRUE_S else self.WAIT_TRUE_S + ms * self.WAIT_S
        seconds = (part[1] - part[0]) / 1e6 * self.slowdown()
        return max(seconds, self.SAW_LEAST_S) if self.mode == 'SAW' and part[4] == 'on' else seconds

    def slowdown(self):
        """Во сколько раз показ медленнее жизни. От Тпрох. не зависит, поэтому скорость шарика ему пропорциональна."""
        if self.mode == 'SIN':
            return self.SLOWER / 4  # тон длится 8 проходов, полный масштаб был бы слишком долгим
        ramps = pack_teeth(self.base) * tooth_us(self.mode, self.base) / self.base['t']
        slower = self.SLOWER * (self.SAW_SLOWER if self.mode == 'SAW' else 1)
        return slower * max(0.1, min(1.0, self.LONG_PACK / ramps))

    def advance(self, seconds):
        if self.finished: return
        if self.mode == 'SIN':
            self.drift += seconds * 0.8  # частота постоянная: волна просто бежит
        size = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.hold > 0:  # пила дошла до конца экрана и стоит, чтобы её было видно целиком
            self.hold -= seconds
            if self.hold > 0: return
            seconds = -self.hold
        while seconds > 0:
            left = self.part_seconds(self.parts[self.number]) * (1 - self.done)
            if seconds < left:
                self.done += seconds / self.part_seconds(self.parts[self.number])
                return
            if self.mode == 'SAW' and self.parts[self.number][4] == 'on' and self.done < 1:
                self.done, self.hold = 1.0, self.SAW_HOLD_S * self.speed
                return
            seconds -= left
            if self.number + 1 < len(self.parts):
                self.number, self.done = self.number + 1, 0.0
            elif self.state == 'once' and not self.rest:
                self.done, self.finished = 1.0, True  # проход закончен: стоим на F1 (у синуса тишина)
                return
            elif self.mode != 'SIN':
                self.start_picture(*size)
            else:
                self.number, self.done = 0, 0.0

    # --- неподвижная часть экрана ---
    def draw_screen(self, width, height):
        c = self.canvas
        c.delete('all')
        self.cfg = self.parts[0][5] if self.parts else self.base
        self.color = hole_bright.get(self.mode, '#00FF66')
        self.x0, self.x1 = self.LEFT, width - self.RIGHT
        split = self.TOP + (height - self.TOP - self.BOTTOM) * 0.46
        self.freq_box = (self.TOP, split)
        self.wave_box = (split + 26, height - self.BOTTOM)
        ticks = self.tooth_ticks()
        self.zoom_label.config(text=f"{round(self.cell, 1):g} us/дел" if self.parts and self.mode != 'SIN' else "")
        self.draw_grid(*self.freq_box, ticks)
        self.draw_grid(*self.wave_box, ticks if self.state == 'show' else None)
        font, bold = ('Consolas', 9), ('Consolas', 10, 'bold')
        text = lambda x, y, value, **kw: c.create_text(x, y, text=value, **{'fill': '#9ab', 'font': font, **kw})
        text(self.x0, 15, f"{self.mode}{dict(a='  АВТО', c='  НЕПРЕРЫВНЫЙ').get(repeat, '')}", fill=self.color, font=bold, anchor='w')
        text(9, sum(self.freq_box) / 2, "ЧАСТОТА MHz", angle=90)
        text(9, sum(self.wave_box) / 2, "СИГНАЛ (условно)", angle=90)

        c.create_text(self.x0, height - 14, text="", fill='#9ab', font=font, anchor='w', tags='rate')
        self.show_rate()
        if not self.parts:
            # Только луч
            y = sum(self.wave_box) / 2
            c.create_line(self.x0, y, self.x1, y, fill=dim_color(self.color), width=6)
            c.create_line(self.x0, y, self.x1, y, fill=self.color, width=2)
            text((self.x0 + self.x1) / 2, sum(self.freq_box) / 2,
                 self.error.strip() if self.error else MODE_HINT,
                 fill='#FF5555' if self.error else '#9ab', font=bold, width=self.x1 - self.x0 - 30, justify='center')
            return

        text(self.x1, 15, "", fill='#dde', anchor='e', tags='head')
        free = self.x0 - 60
        for us in ticks:
            x = self.time_x(us)
            if x - free > 50:  # подписи не налезают друг на друга
                free = x
                text(x, self.freq_box[1] + 11, f"{round(us):g}", anchor='e' if x > self.x1 - 15 else 'center')
        text(self.x0, height - 32, "", fill='#dde', anchor='w', tags='caption')
        c.create_text(self.x1, height - 14, text="", fill='white', font=bold, anchor='e', tags='value')

        text(self.x0 - 5, 0, "", fill='#dde', anchor='e', tags='low')
        text(self.x0 - 5, 0, "", fill='#dde', anchor='e', tags='high')
        # Уровень старта через весь экран: отсюда начинается каждый зуб
        c.create_line(0, 0, 0, 0, fill='#345', dash=(2, 4), tags='level')
        self.number_teeth(text)
        previous = None
        for a, b, fa, fb, kind, cfg in self.parts:
            self.cfg = cfg
            if kind == 'off': continue
            xa, xb, ya, yb = self.time_x(a), self.time_x(b), self.freq_y(fa), self.freq_y(fb)
            manual = self.marks and self.marks[-1][:2] == ('tail', a)  # линия после одиночного ПУСКА
            if kind == 'auto' or manual:
                label = "РУЧНОЙ РЕЖИМ" if manual else f"АВТОПРОХОД {cfg['ms']} ms"
                if xb - xa > 7 * len(label) + 8:  # в узкую паузу подпись не помещается, она есть внизу
                    text((xa + xb) / 2, ya - 14, label, fill='#FFA500')
                if not manual and b - a < cfg['ms'] * 1000 - 1:
                    text((xa + xb) / 2, ya + 1, "//", fill='#FFA500', font=bold)
            if previous is not None and abs(previous - ya) > 1:  # мгновенный возврат на F1
                c.create_line(xa, previous, xa, ya, fill='#667', dash=(3, 3))
            c.create_line(xa, ya, xb, yb, fill=self.color if kind == 'on' else '#889', width=2)
            previous = yb

        # Волна: широкая тусклая линия под яркой даёт свечение, как на экране трубки
        c.create_line(0, 0, 0, 0, tags=('wave', 'glow'), width=6)
        c.create_line(0, 0, 0, 0, tags=('wave', 'ray'), width=2)
        c.create_text(self.x0 + 82, 15, text="", fill='#FFA500', font=font, anchor='w', tags='wait')
        c.create_oval(0, 0, 0, 0, fill='white', outline='', tags='dot')
        self.show_pack(self.parts[self.number][5])
        if self.state == 'show': self.draw_still()

    def show_pack(self, cfg):
        """Подписи к формированию, которое сейчас играет."""
        c, self.cfg = self.canvas, cfg
        band = f"  ПП {cfg['bw']} kHz" if self.mode != 'SIN' else ""
        c.itemconfig('head', text=f"F1 {cfg['f1']} MHz{band}  T {cfg['t']} us  {round(self.cell, 1):g} us/дел")
        c.itemconfig('caption', text=self.caption())
        self.show_rate()
        low, top = self.freq_y(cfg['f1']), cfg['f1'] + cfg['bw'] / 1000
        c.coords('low', self.x0 - 5, low)
        c.itemconfig('low', text=f"{cfg['f1']:g}")
        c.coords('level', self.x0, low, self.x1, low)
        if self.mode != 'SIN':
            c.coords('high', self.x0 - 5, self.freq_y(top))
            c.itemconfig('high', text=f"{top:g}")

    def draw_still(self):
        """Картинка выбранного режима до ПУСКА: вся пачка целиком, под графиком частоты в том же времени."""
        c = self.canvas
        y0, y1 = self.wave_box
        centre, size = (y0 + y1) / 2, (y1 - y0) / 2 - 12
        ramps = sum(1 for part in self.parts if part[4] == 'on')
        tightest = 1
        for part in self.parts:
            self.cfg = part[5]
            tightest = max(tightest, self.waves(part[2]), self.waves(part[3]))
        filled = sum(part[1] - part[0] for part in self.parts if part[4] == 'on') / self.span
        density = min((1 + 0.75 * (ramps - 1)) / filled, 110 / tightest) / (self.x1 - self.x0)
        phase, lines = 0.0, []
        for a, b, fa, fb, kind, self.cfg in self.parts:
            xa, length = self.time_x(a), self.time_x(b) - self.time_x(a)
            waves_a, waves_b = density * length * self.waves(fa), density * length * self.waves(fb)
            count, points = max(2, int(length * 2)), []
            for i in range(count + 1):
                k = i / count
                turn = phase + waves_a * k + (waves_b - waves_a) * k * k / 2
                points += [xa + length * k, centre - (size * math.sin(2 * math.pi * turn) if kind == 'on' else 0)]
            phase += (waves_a + waves_b) / 2
            lines.append((points, self.color))
        for points, color in lines:
            c.create_line(points, fill=dim_color(color), width=6)
        for points, color in lines:
            c.create_line(points, fill=color, width=2)
        self.cfg = self.parts[0][5]
        x, y = self.time_x(0), self.freq_y(self.parts[0][2])
        c.coords('dot', x - 5, y - 5, x + 5, y + 5)
        c.itemconfig('value', text="ЖДЁТ ПУСК")

    def show_rate(self):
        """Нижняя строка: скорость показа или напоминание, что новые параметры ждут ПУСКА."""
        text, color = "", '#9ab'
        if self.mode and self.changed:
            text, color = "Параметры изменены: нажмите ПУСК", '#FFA500'
        elif self.parts:
            rate = "" if self.mode == 'SIN' else f"Скорость прохода {self.cfg['bw'] / self.cfg['t']:.2f} kHz/us, "
            text = f"{rate}показ медленнее в {self.slowdown() / self.speed:.0f} раз"
        self.canvas.itemconfig('rate', text=text, fill=color)

    def caption(self):
        cfg = self.cfg
        if self.mode == 'SIN':
            return "Синус звучит постоянно" if repeat else f"Тон {8 * cfg['t']} us, потом тишина"
        if repeat == 'c':
            return "Непрерывный: зубья идут без остановки"
        pause = f"между ними пауза {cfg['range']}" if cfg['range'] else "без паузы"
        text = f"зубьев {cfg['fire']}, {pause}"
        if not repeat:
            return f"Один ПУСК: {text}, потом линия"
        step = f" {cfg['index'] + 1} из {self.count}" if self.count > 1 else ""
        return f"Формирование{step}: {text}, потом АВТОПРОХОД {cfg['ms']} ms"

    def tooth_ticks(self):
        """Клетка сетки — 1/15 экрана, время на клетку не зависит от параметров."""
        if not self.parts: return None
        self.cell = self.span / (9 if self.mode == 'SIN' and not repeat else 8 if self.mode == 'SIN' else 15)
        return [self.cell * i for i in range(int(self.span / self.cell + 1e-6) + 1)]

    def number_teeth(self, text):
        """Номера зубьев, длина паузы в зубьях и то, что изменил шаг в этом формировании."""
        y = self.freq_box[0] + 9
        width = lambda us: self.time_x(us) - self.x0
        for kind, begin, us, number, cfg in self.marks:
            if kind == 'pause' and width(us) > 32:
                text(self.time_x(begin + us / 2), y, f"×{cfg['range']}", fill='#99a')
            if kind != 'tooth' or not number: continue  # в непрерывном режиме зубья не нумеруются
            pitch = width(us * (1 + cfg['range']))
            if pitch >= 17 or number == 1 or number % 5 == 0 and pitch * 5 >= 17:  # иначе номера слипаются
                text(self.time_x(begin + us * (0.5 if self.mode == 'SAW' else 0.12)), y, str(number), fill='#dde')
            if number > 1 or repeat != 'a': continue  # шаги бывают только в АВТО
            note = [f"{cfg[key]} {unit}" for key, unit in (('f1', 'MHz'), ('bw', 'kHz'), ('t', 'us'))
                    if self.base['st_' + key] and self.base['n_' + key]]
            if note and width(pack_teeth(cfg) * us + cfg['ms'] * 1000) > 7 * max(map(len, note)):
                text(self.time_x(begin) + 3, y + 8, "\n".join(note), fill='#FFA500', anchor='nw')

    def draw_grid(self, y0, y1, ticks=None):
        lines = [self.time_x(us) for us in ticks] if ticks else [self.x0 + (self.x1 - self.x0) * i / 10 for i in range(11)]
        for i, x in enumerate(lines + [self.x1]):
            self.canvas.create_line(x, y0, x, y1, fill='#1d5a3c' if i == 5 and not ticks else '#0f3323')
        for i in range(5):
            y = y0 + (y1 - y0) * i / 4
            self.canvas.create_line(self.x0, y, self.x1, y, fill='#1d5a3c' if i == 2 else '#0f3323')

    def time_x(self, us):
        return self.x0 + (self.x1 - self.x0) * us / self.span

    def share(self, value, slider, step, count):
        """Где значение стоит в диапазоне своего ползунка: 0 — слева, 1 — справа."""
        # Шаги могут вывести значение за пределы ползунка
        high = max(slider.to_v, value, self.base[step[3:]] + self.base[step] * self.base[count])
        return (value - slider.from_v) / (high - slider.from_v)

    def start_level(self):
        """Высота старта F1 в долях: весь ползунок F1 от 0 до 1."""
        return self.share(self.cfg['f1'], slider_f1, 'st_f1', 'n_f1')

    def rise(self, f):
        """На сколько частота f ушла от F1, в долях самой широкой полосы. От этого зависят и точка, и гармошка."""
        if self.mode == 'SIN': return 0
        height = self.LOWEST + (1 - self.LOWEST) * self.share(self.cfg['bw'], slider_bw, 'st_bw', 'n_bw')
        return (f - self.cfg['f1']) / (self.cfg['bw'] / 1000) * height

    def waves(self, f):
        """Сколько периодов волны на экране при частоте f."""
        low, high = self.WAVES_F1
        start = low + (high - low) * self.start_level()
        if self.mode == 'SAW':
            # К концу экрана синусы пилы собираются: у самой широкой полосы до SAW_TIGHT точек на синус
            return start + ((self.x1 - self.x0) / self.SAW_TIGHT - start) * self.rise(f) ** 0.4
        return start + self.WAVES_BAND * self.rise(f)

    def freq_y(self, f):
        y0, y1 = self.freq_box
        level = self.START_ZONE * self.start_level() + (1 - self.START_ZONE) * self.rise(f)
        return y1 - 10 - level * (y1 - y0 - 28)

    # --- живая часть экрана ---
    def saw_wave(self, width, centre, size):
        """Пила: синусы встают слева направо один за другим, каждый уже предыдущего.

        Готовый синус больше не меняется. Зуб кончился у правого края — следующий начинается слева с широкого.
        """
        first = self.waves(self.cfg['f1'])
        extra = self.waves(self.cfg['f1'] + self.cfg['bw'] / 1000) - first
        points = []
        for i in range(max(1, int(2 * width * min(1, self.done * self.SAW_STEP))) + 1):  # две точки на пиксель, чтобы тесные синусы были ровными
            k = i / 2 / width
            points += [self.x0 + i / 2, centre - size * math.sin(2 * math.pi * (first * k + extra * k * k / 2))]
        return points

    def draw_wave(self):
        c = self.canvas
        a, b, fa, fb, kind, cfg = self.parts[self.number]
        if self.finished and kind == 'on':
            fb, kind = cfg['f1'], 'pause'  # один ПУСК отыграл: стоим на F1
            fa = fb
        if cfg is not self.cfg: self.show_pack(cfg)
        f = fa + (fb - fa) * self.done
        x = self.time_x(a + (b - a) * self.done)
        left = f"до повтора {cfg['ms'] * (1 - self.done):.0f} ms" if kind == 'auto' else ""
        c.itemconfig('wait', text=left)
        y0, y1 = self.wave_box
        centre, size = (y0 + y1) / 2, (y1 - y0) / 2 - 12

        if kind != 'on':  # пауза, ожидание повтора, тишина: только луч
            points = [self.x0, centre, self.x1, centre]
        if kind == 'off':
            c.coords('dot', -20, -20, -10, -10)
            value = "тишина"
        elif kind in ('pause', 'auto'):
            y = self.freq_y(f)
            c.coords('dot', x - 5, y - 5, x + 5, y + 5)
            value = "пауза" if kind == 'pause' else "АВТОПРОХОД"
        else:
            # Настоящее изменение частоты около процента глазом не видно, поэтому сжатие усилено.
            width = int(self.x1 - self.x0)
            if self.mode == 'SAW':
                points = self.saw_wave(width, centre, size)
            else:
                # Треугольник дышит от середины экрана в обе стороны, как мехи гармошки
                points, turn = [], 2 * math.pi * self.waves(f) / width
                shift = 2 * math.pi * self.drift
                for i in range(width + 1):
                    points += [self.x0 + i, centre - size * math.sin((i - width / 2) * turn - shift)]
            y = self.freq_y(f)
            c.coords('dot', x - 5, y - 5, x + 5, y + 5)
            value = f"{f:.3f} MHz"

        lit = self.color
        c.coords('ray', *points)
        # Свечению хватает каждой второй точки: толстая линия рисуется медленно
        c.coords('glow', *(points if len(points) < 1000 else
                           [v for i in range(0, len(points), 4) for v in points[i:i + 2]] + points[-2:]))
        c.itemconfig('ray', fill=lit)
        c.itemconfig('glow', fill=dim_color(lit))
        c.itemconfig('value', text=("HOLD  " if self.frozen else "") + value)


def dim_color(color):
    """Тот же цвет, но тусклый: для свечения вокруг луча."""
    r, g, b = (v // 256 for v in root.winfo_rgb(color))
    return f"#{r // 4:02x}{g // 4:02x}{b // 4:02x}"


def open_scope():
    global scope
    if scope:
        scope.win.deiconify()
        scope.win.lift()
    else:
        scope = Oscilloscope()


# ==============================================================================
# 10. ИНТЕРФЕЙС GUI
# ==============================================================================
def build_entire_ui():
    global btn_connect, btn_disconnect, led_auto, led_cont, console_text
    global slider_f1, slider_bw, slider_t, slider_ms
    global slider_st_f1, slider_st_bw, slider_st_time, slider_st_auto
    global slider_n_f1, slider_n_bw, slider_n_time, slider_n_auto
    global hole_objs

    #  БЛОК ПОРТОВ
    port_frame = tk.Frame(root, bg='#000', padx=4, pady=1)
    port_frame.pack(fill=tk.X)

    ports = get_ports()
    port_var.set(ports[0] if ports else "No Ports")

    # Классическое чистое меню выбора Tkinter без сбоев словарей
    menu = tk.OptionMenu(port_frame, port_var, *ports)

    def refresh_ports():
        """Список портов обновляется при каждом открытии меню."""
        menu['menu'].delete(0, tk.END)
        for port in get_ports():
            menu['menu'].add_command(label=port, command=lambda p=port: port_var.set(p))

    menu['menu'].config(postcommand=refresh_ports)
    menu.config(bg='#222', fg='#0F0', bd=0, width=7)
    menu.pack(side=tk.LEFT, padx=7)

    btn_connect = tk.Button(port_frame, text="В Х О Д", command=connect_serial, bg='#777', bd=2, fg='red',
                            font=('Arial', 8, 'bold'))
    btn_connect.pack(side=tk.LEFT, padx=2)

    tk.Label(port_frame, text="", bg='#000', width=1).pack(side=tk.LEFT)

    create_spin_pocket(port_frame, "УСТ PLL", pll_var, PLL_MIN, PLL_MAX)
    create_spin_pocket(port_frame, "ПРОХОД", fir_var, FIR_MIN, FIR_MAX)
    create_spin_pocket(port_frame, "ДИСТАН.", rng_var, RNG_MIN, RNG_MAX)

    btn_disconnect = tk.Button(port_frame, text="ВЫХОД", command=disconnect_serial, bd=2, bg='#666', fg='white',
                               font=('Consolas', 10, 'bold'), state=tk.DISABLED, disabledforeground='#aaa')
    btn_disconnect.pack(side=tk.RIGHT, padx=20)

    mode_frame = tk.Frame(root, bg='#777')
    mode_frame.pack(pady=(6, 4))
    for column, mode_name in enumerate(MODE_COMMANDS):
        mode_frame.columnconfigure(column, minsize=168)
        lbl = tk.Label(mode_frame, text=mode_name, bg='#777', fg='#eee', font=('Consolas', 10, 'bold'), cursor='hand2')
        lbl.grid(row=0, column=column)
        can = tk.Canvas(mode_frame, width=22, height=18, bg='#777', highlightthickness=0, cursor='hand2')
        can.grid(row=1, column=column)
        txt = can.create_text(11, 9, text="●", font=('Arial', 16), fill=hole_dim[mode_name])
        hole_objs[mode_name] = (can, txt)
        can.bind("<Button-1>", lambda e, m=mode_name: select_mode_via_hole(m))
        lbl.bind("<Button-1>", lambda e, m=mode_name: select_mode_via_hole(m))

    # --- 🏢 ЭТАЖ 1: БАЗОВЫЕ ОПОРНЫЕ ЗНАЧЕНИЯ ---
    knobs_frame = tk.Frame(root, bg='#777')
    knobs_frame.pack(pady=0)
    slider_f1 = CompactSlider(knobs_frame, "F1 СТАРТ(MHz)", 1, 100, 22, "springgreen", 1)
    slider_bw = CompactSlider(knobs_frame, "ПОЛ.ПРОП.(kHz)", 100, 3000, 200, "#FF650f", 1)
    slider_t = CompactSlider(knobs_frame, " Тпрох.(us)", 300, 2000, 400, "#fff", 1)
    slider_ms = CompactSlider(knobs_frame, "АВТОПРОХОД(ms)", 1, 3000, 1, "#FFD700", 1)

    # --- 🏢 ЭТАЖ 2: ШАГИ ИЗМЕНЕНИЯ (ST_ ВЗВОДЫ) ---
    knobs_frame_2 = tk.Frame(root, bg='#777')
    knobs_frame_2.pack(pady=6)
    slider_st_f1 = CompactSlider(knobs_frame_2, "ШАГ_F1(MHz)", 0, 50, 0, "springgreen", 1)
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

    # Лампы стоят над своими кнопками, ОСЦИЛЛОГРАФ между ними
    btn_frame = tk.Frame(root, bg='#777')
    btn_frame.pack(pady=(2, 3))
    buttons = [
        ("П У С К", start_mode, '#b30000', 9),
        ("А В Т О", lambda: send_command('a'), '#006400', 12),
        ("С Б Р О С", lambda: send_command('x'), '#0000CD', 11),
        ("НЕПРЕРЫВНЫЙ", lambda: send_command('c'), '#555', 13),
        ("CLR", clear_console, '#333', 5),
    ]
    for column, (text, action, color, width) in enumerate(buttons):
        tk.Button(btn_frame, text=text, command=action, bg=color, bd=2, fg='yellow',
                  font=('Consolas', 8, 'bold'), width=width).grid(row=1, column=column, padx=3)
    led_auto = tk.Label(btn_frame, text="● АВТО", bg='#777', fg='#222', font=('Arial', 11, 'bold'))
    led_auto.grid(row=0, column=1)
    led_cont = tk.Label(btn_frame, text="● НЕПРЕР.", bg='#777', fg='#222', font=('Arial', 11, 'bold'))
    led_cont.grid(row=0, column=3)
    tk.Button(btn_frame, text="ОСЦИЛЛОГРАФ", command=open_scope, bg='#00707F', bd=2, fg='yellow',
              font=('Consolas', 8, 'bold'), width=13).grid(row=0, column=2, padx=3, pady=(0, 4))

    console_text = tk.Text(root, height=12, width=60, bg='#000', highlightthickness=2, highlightbackground='#aaa',
                           font=('Consolas', 10))
    console_text.tag_config("sin", foreground="#0f0")
    console_text.tag_config("saw", foreground="#FFD700")
    console_text.tag_config("tri", foreground="cyan")
    console_text.tag_config("system", foreground="#FFF000")  # Ярко-жёлтый приборный цвет
    console_text.tag_config("error", foreground="#FF5555")
    for tag in ("saw", "tri", "sin", "error"):
        console_text.tag_raise(tag, "system")  # цвет режима поверх обычного жёлтого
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
# 11. АВТОМАТИЧЕСКИЙ СИНХРОННЫЙ СТАРТ СИСТЕМЫ ПРИБОРА
# ==============================================================================
build_entire_ui()
root.protocol("WM_DELETE_WINDOW", close_window)
threading.Thread(target=read_console, daemon=True).start()
process_rx()
root.mainloop()
