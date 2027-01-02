#include "ad9854.h"
#include <stdio.h>
#include <string.h>
#include <stdbool.h>
/*Функция	PIN Black Pill (STM32)	N%  PIN AD9854
ДАННЫЕ D0	PB0     	                 Pin 8	D0
ДАННЫЕ D1	PB1     	                 Pin 7	D1
ДАННЫЕ D2	PB2	                         Pin 6	D2
ДАННЫЕ D3	PB3     	                 Pin 5	D3
ДАННЫЕ D4	PB4     	                 Pin 4	D4
ДАННЫЕ D5	PB5     	                 Pin 3	D5
ДАННЫЕ D6	PB6	                         Pin 2	D6
ДАННЫЕ D7	PB7	                         Pin 1	D7
---	---	---	---
АДРЕС A0	PA2	                         Pin 19	A0
АДРЕС A1	PA3	                         Pin 18	A1
АДРЕС A2	PA4                          Pin 17	A2
АДРЕС A3	PA5	                         Pin 16	A3
АДРЕС A4	PA6	                         Pin 15	A4
АДРЕС A5	PA7	                         Pin 14	A5
---	---	---	---
ЗАПИСЬ (WR)	PB8	                         Pin 21	WRB / SCLK
ОБНОВЛЕНИЕ	PB10     	                 Pin 20	I/O UD(UCLK)
СБРОС(RES)  PB9	                         Pin 71	Master Reset
---	---	---	---
	        PA0	                         Pin 30	SHAPED KEYING (OSK)
ТРЕУГОЛЬНИК	PA1	                         Pin 29	FSK / HOLD

  */

/* Слово частоты на 1 MHz: 2^48 / такт AD9854 в MHz, округлённое до целого.
   Раньше здесь стояли константы с суффиксом f (float): float хранит только
   7 знаков, и F1 уходила на единицы герц. */
volatile uint64_t coeff;
volatile uint32_t f_Rate;          /* было uint64_t здесь и uint32_t в main.c */
float    step_hz;
float    real_BW;
static uint32_t sys_mhz = 200;     /* такт AD9854, MHz */

/* ===================================================================== */
/*  Шина и выводы. В тесте на компьютере их подменяет заглушка.           */
/* ===================================================================== */
#ifndef AD9854_HOST_TEST
extern TIM_HandleTypeDef htim4;

static inline void Led_on(void)  { GPIOC->BSRR = (uint32_t)LED_Pin << 16; }
static inline void Led_off(void) { GPIOC->BSRR = LED_Pin; }

/* После сброса у AD9854 включён внутренний такт обновления, и вывод I/O UD
   становится ВЫХОДОМ микросхемы. Пока PB10 тоже выход, они спорят. */
static void io_ud_release(void) { GPIOB->MODER &= ~(3u << (10 * 2)); }
static void io_ud_drive(void)
{
    GPIOB->BSRR = GPIO_PIN_10 << 16;
    GPIOB->MODER = (GPIOB->MODER & ~(3u << (10 * 2))) | (1u << (10 * 2));
}

void AD9854_HardReset(void) {
    GPIOB->BSRR = GPIO_PIN_9;
    HAL_Delay(1);                  /* нужно не меньше 10 тактов AD9854, было ~0,1 us */
    GPIOB->BSRR = GPIO_PIN_9 << 16;
}

void AD9854_Write(uint8_t addr, uint8_t data) {
     GPIOB->BSRR = GPIO_PIN_8;
     GPIOA->ODR = (GPIOA->ODR & ~(0x3F << 2)) | ((uint32_t)(addr & 0x3F) << 2);
     GPIOB->ODR = (GPIOB->ODR & ~0xFF) | (uint32_t)data;
     GPIOB->BSRR = GPIO_PIN_8 << 16;
     HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_SET);
}

void AD9854_Update(void) {
     GPIOB->BSRR = GPIO_PIN_10;
     HAL_GPIO_WritePin(GPIOB, GPIO_PIN_10, GPIO_PIN_RESET);
}

/* TIM4 считает микросекунды. ARR у него с буфером (ARPE): новое значение
   начинает действовать только со следующего периода. Поэтому длительность
   следующего куска кладётся заранее, а первый кусок грузится сразу через UG. */
static void tim_start(uint32_t first_us, uint32_t next_us)
{
    TIM4->CR1  &= ~TIM_CR1_CEN;
    TIM4->DIER &= ~TIM_DIER_UIE;
    TIM4->ARR   = first_us - 1;
    TIM4->CNT   = 0;
    TIM4->EGR   = TIM_EGR_UG;          /* ARR и делитель загружаются сейчас */
    TIM4->SR    = ~TIM_SR_UIF;         /* UG поднял флаг: он не нужен */
    TIM4->ARR   = next_us - 1;         /* длительность следующего куска */
    HAL_NVIC_ClearPendingIRQ(TIM4_IRQn);
    TIM4->DIER |= TIM_DIER_UIE;
    TIM4->CR1  |= TIM_CR1_CEN;
}
static void tim_next(uint32_t us) { TIM4->ARR = us - 1; }
static void tim_stop(void)
{
    TIM4->CR1  &= ~TIM_CR1_CEN;
    TIM4->DIER &= ~TIM_DIER_UIE;
    TIM4->SR    = ~TIM_SR_UIF;
    HAL_NVIC_ClearPendingIRQ(TIM4_IRQn);
}
#else
/* заглушки теста: test/host/sim.c */
void Led_on(void);
void Led_off(void);
void io_ud_release(void);
void io_ud_drive(void);
void HAL_Delay(uint32_t ms);
void tim_start(uint32_t first_us, uint32_t next_us);
void tim_next(uint32_t us);
void tim_stop(void);
#endif

/* Режимы 0x1F: 0x06 пила (chirp), 0x24 треугольник (ramped FSK), 0x00 тон */
static void Start_SAW(void) { AD9854_Write(0x1F, 0x06); AD9854_Update(); }
static void Start_TRI(void) { AD9854_Write(0x1F, 0x24); AD9854_Update(); }
static void Stop(void)      { AD9854_Write(0x1F, 0x00); AD9854_Update(); }

/* ===================================================================== */
/*  Регистры                                                             */
/* ===================================================================== */
void AD9854_Clk_Set(uint8_t clk) {
    uint8_t reg;
    if (clk >= 4 && clk <= 15) {
        sys_mhz = 20u * clk;
        /* Бит 6 (PLL range) нужен при такте 200..300 MHz, то есть PLL 10..15 */
        reg = clk | (sys_mhz >= 200 ? 0x40 : 0x00);
    } else {
        sys_mhz = 20;                  /* PLL в обход: такт = опора 20 MHz */
        reg = 0x20;                    /* было 0x00: множитель 0 при включённой PLL */
    }
    coeff = ((1ULL << 48) + sys_mhz / 2) / sys_mhz;
    AD9854_Write(0x1e, reg);
    AD9854_Update();
    HAL_Delay(1);                      /* PLL захватывает частоту */
}

/* Шаг рампы 100 ns: счётчик 0x1A..0x1C считает такты AD9854 */
void AD9854_Set_Rate(void) {
    f_Rate = (28147497UL / (uint32_t)(coeff / 1000000ULL)) - 1;
    AD9854_Write(0x1a, (uint8_t)((f_Rate >> 16) & 0x0f));
    AD9854_Write(0x1b, (uint8_t)(f_Rate >> 8));
    AD9854_Write(0x1c, (uint8_t)f_Rate);
    AD9854_Update();
}

static void write48(uint8_t addr, uint64_t w)
{
    for (int i = 0; i < 6; i++) AD9854_Write(addr + i, (uint8_t)(w >> (8 * (5 - i))));
}

void AD9854_SetFrequency(uint32_t f_mhz) {
    write48(0x04, (uint64_t)f_mhz * coeff);
    AD9854_Update();
}

void AD9854_Set_Amplitude(uint16_t ampl) {
    if (ampl > 4095) ampl = 4095;
    AD9854_Write(0x21, (ampl >> 8) & 0x0F);
    AD9854_Write(0x22, ampl & 0xFF);
    AD9854_Write(0x23, (ampl >> 8) & 0x0F);
    AD9854_Write(0x24, ampl & 0xFF);
    AD9854_Update();
}

void AD9854_Apply_Phase(uint16_t phase1) {
    uint16_t phase_va1 = (uint32_t)(phase1 % 360) * 16384 / 360;
    AD9854_Write(0x00, phase_va1 >> 8);
    AD9854_Write(0x01, (uint8_t)(phase_va1 & 0xFF));
    AD9854_Write(0x02, phase_va1 >> 8);
    AD9854_Write(0x03, (uint8_t)(phase_va1 & 0xFF));
    AD9854_Update();
}

static uint8_t clk_now = 10;

void AD9854_Init(void) {
    io_ud_release();                   /* пусть AD9854 сам держит I/O UD, пока он выход */
    AD9854_HardReset();
    AD9854_Write(0x1f, 0x00);          /* внешний такт обновления: I/O UD снова вход */
    AD9854_Write(0x1d, 0x00);
    AD9854_Write(0x20, 0x60);
    HAL_Delay(1);                      /* внутренний такт обновления переносит запись */
    io_ud_drive();
    AD9854_Update();
    AD9854_Clk_Set(clk_now);
    AD9854_Apply_Phase(0);
    AD9854_Set_Amplitude(4095);
}

/* Пила и треугольник: F1, полоса в kHz, время подъёма в us */
static void load_ramp(uint32_t f1, uint32_t bw_khz, uint32_t t_us, bool tri)
{
    uint64_t ftw1 = (uint64_t)f1 * coeff;
    uint64_t delta_ftw = (uint64_t)bw_khz * coeff / 1000ULL;
    uint64_t delfw = delta_ftw / ((uint64_t)t_us * 10);
    step_hz = (float)delfw * (1000000.0f / (float)coeff);
    real_BW = (step_hz * (float)t_us * 10.0f) / 1000.0f;
    write48(0x04, ftw1);                          /* старт */
    if (tri) write48(0x0a, ftw1 + delta_ftw);     /* вершина */
    write48(0x10, delfw);                         /* шаг */
    AD9854_Set_Rate();
}

/* ===================================================================== */
/*  Генератор серий: всё время отсчитывает TIM4, главный цикл свободен    */
/* ===================================================================== */
/* Порядок как в осциллографе пульта:
     серия = зуб, пауза ДИСТАН., зуб, ..., зуб (ПРОХОД зубьев, паузы только между ними)
     ручной ПУСК: одна серия, потом AD9854 стоит на F1
     АВТО: серия, пауза АВТОПРОХОД от КОНЦА серии, следующая серия с новым шагом
     НЕПРЕРЫВНЫЙ: зубья вплотную, шаги не действуют
   Шаги: n = число прибавок, циклы вложены: АВТОПРОХОД { F1 { полоса { Tпрох. } } } */

typedef enum { ACT_NONE, ACT_TOOTH, ACT_GAP, ACT_WAIT, ACT_END, ACT_SIN_OFF } act_t;

#define CHUNK_US   50000u   /* TIM4 16 бит: длинные паузы идут кусками */
#define MIN_T_US   50u      /* короче прерывание не успевает */

typedef struct {
    uint32_t f1, bw, t, ms, pll, fire, range;
    uint32_t st_f1, st_bw, st_t, st_ms;
    uint32_t n_f1, n_bw, n_t, n_ms;
} params_t;

static params_t P;                 /* параметры последнего ПУСКА */
static volatile char repeat_mode;  /* 0 ручной, 'a' АВТО, 'c' НЕПРЕРЫВНЫЙ */
static volatile bool running;
static char wave;                  /* 's', 't', 'h' */
static uint32_t i_f1, i_bw, i_t, i_ms;      /* номера шагов */
static uint32_t seg;               /* место в серии: чётные зубья, нечётные паузы */
static bool next_series_new;       /* следующая серия берёт новый шаг */
static uint32_t chunk_left;        /* остаток длинного куска */
static act_t pend_act;             /* кусок, который начнётся со следующего периода */

static uint32_t cur_f1(void) { return P.f1 + P.st_f1 * i_f1; }
static uint32_t cur_bw(void) { return P.bw + P.st_bw * i_bw; }
static uint32_t cur_t(void)  { return P.t  + P.st_t  * i_t; }
static uint32_t cur_ms(void) { return P.ms + P.st_ms * i_ms; }

/* F1 + полоса не выше половины такта, как проверяет пульт */
static bool pair_ok(uint32_t f1, uint32_t bw_khz)
{
    return (uint64_t)f1 * 1000u + bw_khz <= (uint64_t)sys_mhz * 500u;
}

static void steps_advance(void)
{
    if (i_t < P.n_t) { i_t++; return; }
    i_t = 0;
    /* пары (F1, полоса) выше предела пропускаются, как в пульте */
    if (i_bw < P.n_bw && pair_ok(cur_f1(), P.bw + P.st_bw * (i_bw + 1))) { i_bw++; return; }
    i_bw = 0;
    if (i_f1 < P.n_f1 && pair_ok(P.f1 + P.st_f1 * (i_f1 + 1), P.bw)) { i_f1++; return; }
    i_f1 = 0;
    i_ms = (i_ms < P.n_ms) ? i_ms + 1 : 0;
}

static uint32_t tooth_us(void)
{
    return wave == 't' ? 2 * cur_t() : cur_t();
}

/* Кусок длинного отрезка: не длиннее CHUNK_US и не короче CHUNK_US / 2 */
static uint32_t take_chunk(void)
{
    uint32_t take = chunk_left > 2 * CHUNK_US ? CHUNK_US
                  : chunk_left > CHUNK_US     ? chunk_left / 2 : chunk_left;
    chunk_left -= take;
    return take;
}

/* Следующий кусок времени и что сделать в его начале */
static act_t piece_next(uint32_t *us)
{
    if (chunk_left) { *us = take_chunk(); return ACT_NONE; }
    act_t act;
    uint32_t len;
    if (wave == 'h') {                          /* одиночный синус: 8 x Tпрох., потом тишина */
        if (seg == 0) { seg = 1; act = ACT_TOOTH; len = 8 * P.t; }
        else          { act = ACT_SIN_OFF; len = 1000; }
    } else if (repeat_mode == 'c') {
        act = ACT_TOOTH; len = tooth_us();
    } else {
        uint32_t last = 2 * P.fire - 1;          /* зубья и паузы серии */
        if (seg == 0 && next_series_new) {       /* идёт пауза АВТОПРОХОД: новый шаг */
            next_series_new = false;
            steps_advance();
            load_ramp(cur_f1(), cur_bw(), cur_t(), wave == 't');
        }
        if (seg < last && (seg & 1) && P.range == 0) seg++;   /* ДИСТАН. 0: зубья вплотную */
        if (seg < last) {
            act = (seg & 1) ? ACT_GAP : ACT_TOOTH;
            len = (seg & 1) ? P.range * tooth_us() : tooth_us();
            seg++;
        } else if (repeat_mode == 'a') {
            act = ACT_WAIT; len = cur_ms() * 1000u;
            seg = 0; next_series_new = true;
        } else {
            act = ACT_END; len = 1000;
        }
    }
    chunk_left = len;
    *us = take_chunk();
    return act;
}

static void do_action(act_t act)
{
    switch (act) {
    case ACT_TOOTH:
        if (wave == 'h') { Led_on(); break; }
        Stop();
        if (wave == 's') Start_SAW(); else Start_TRI();
        Led_on();
        break;
    case ACT_GAP:
    case ACT_WAIT:
        Stop(); Led_off();
        break;
    case ACT_END:                               /* ручной ПУСК кончился: AD9854 стоит на F1 */
        Stop(); Led_off();
        running = false; tim_stop();
        break;
    case ACT_SIN_OFF:
        AD9854_Set_Amplitude(0); Led_off();
        running = false; tim_stop();
        break;
    default:
        break;
    }
}

void AD9854_Timer_Isr(void)
{
    if (!running) { tim_stop(); return; }
    do_action(pend_act);
    if (!running) return;
    uint32_t us;
    pend_act = piece_next(&us);
    tim_next(us);
}

static void gen_begin(void)
{
    uint32_t us0, us1;
    seg = 0; chunk_left = 0; next_series_new = false;
    running = true;
    act_t a0 = piece_next(&us0);
    pend_act = piece_next(&us1);
    do_action(a0);
    tim_start(us0, us1);
}

void AD9854_Gen_Stop(void)
{
    running = false;
    tim_stop();
    Led_off();
}

/* ===================================================================== */
/*  Команды пульта                                                        */
/* ===================================================================== */
/* <буква> F1 BW T AUTO PLL FIRE RANGE ST_F1 ST_BW ST_T ST_AUTO N_F1 N_BW N_T N_AUTO */
static const char *check(char cmd, const params_t *p)
{
    if (p->pll < 4 || p->pll > 15)          return "PLL 4..15";
    if (p->fire < 1 || p->fire > 255)       return "FIRE 1..255";
    if (p->range > 255)                     return "RANGE 0..255";
    if (p->t < MIN_T_US || p->t > 60000)    return "T 50..60000 us";
    if (p->ms < 1 && cmd != 'h')            return "AUTO >= 1 ms";
    if (p->n_t > 100000 || p->n_bw > 100000 || p->n_f1 > 100000 || p->n_ms > 100000) return "n too big";
    if (p->t + (uint64_t)p->st_t * p->n_t > 60000)               return "T + steps > 60000 us";
    if (p->ms + (uint64_t)p->st_ms * p->n_ms > 4000000)           return "AUTO + steps too long";
    if ((uint64_t)p->f1 * 1000u + (cmd == 'h' ? 0 : p->bw) > (uint64_t)p->pll * 20u * 500u)
        return "F1 + BW above limit";
    return NULL;
}

void AD9854_Command(const char *line)
{
    char cmd = 0;
    unsigned long v[15];
    while (*line == ' ' || *line == '\t') line++;
    if (*line == 0) return;                    /* пустая строка: \r\n из терминала */

    int n = sscanf(line, "%c %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu %lu",
                   &cmd, &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6],
                   &v[7], &v[8], &v[9], &v[10], &v[11], &v[12], &v[13], &v[14]);
    if (n != 16) { printf("error: cannot read \"%.60s\"\r\n", line); return; }   /* что пришло */

    params_t p = { v[0], v[1], v[2], v[3], v[4], v[5], v[6],
                   v[7], v[8], v[9], v[10], v[11], v[12], v[13], v[14] };

    switch (cmd) {
    case 'x':
        AD9854_Gen_Stop();
        repeat_mode = 0;
        AD9854_Init();
        AD9854_Set_Amplitude(0);               /* тишина после СБРОСА */
        printf("R E S E T:\r\n");
        return;
    case 'a':
        AD9854_Gen_Stop(); Stop();
        repeat_mode = 'a';
        printf("Auto mode OK: Ընտրեք՝SAW կամ TRI և սեղմեք TRIGGER\r\n");
        return;
    case 'c':
        AD9854_Gen_Stop(); Stop();
        repeat_mode = 'c';
        printf("Contin_s mode OK:Ընտրեք՝SAW կամ TRI և սեղմեք TRIGGER\r\n");
        return;
    case 's': case 't': case 'h':
        break;
    default:
        printf("error: unknown command \"%.60s\"\r\n", line);
        return;
    }

    const char *bad = check(cmd, &p);
    if (bad) { printf("error: %s\r\n", bad); return; }

    AD9854_Gen_Stop();                          /* старая серия больше не пишет в AD9854 */
    P = p;
    /* шаг 0: параметр не меняется, и его n не в счёт (как в пульте) */
    if (!P.st_f1) P.n_f1 = 0;
    if (!P.st_bw) P.n_bw = 0;
    if (!P.st_t)  P.n_t  = 0;
    if (!P.st_ms) P.n_ms = 0;
    wave = cmd;
    clk_now = (uint8_t)p.pll;
    i_f1 = i_bw = i_t = i_ms = 0;
    AD9854_Init();

    if (cmd == 'h') {
        AD9854_SetFrequency(P.f1);
        Led_on();
        if (repeat_mode) printf("SIN_AUTO OK: F1=%luMHz  P=%d \r\n", (unsigned long)P.f1, 4095);
        else { gen_begin(); printf("SIN mode OK: F1=%luMHz  P=%d \r\n", (unsigned long)P.f1, 4095); }
        return;
    }

    load_ramp(P.f1, P.bw, P.t, cmd == 't');
    gen_begin();
    if (cmd == 's')
        printf("SAW: Rate=%lutic  Step=%.1fHz  BW=%.1fkHz Ts=%luus\r\n",
               (unsigned long)f_Rate, step_hz, real_BW, (unsigned long)P.t);
    else
        printf("TRI: Rate=%lutic  Step=%.1fHz  BW=%.1fkHz Ts=%luus\r\n",
               (unsigned long)f_Rate, step_hz, real_BW, (unsigned long)(2 * P.t));
}
