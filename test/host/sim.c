/* Проверка прошивки на компьютере.
   Вместо STM32 и AD9854 здесь модель: регистры AD9854 с буфером и I/O UD,
   таймер TIM4 с буфером ARR (как ARPE=1 в CubeMX) и часы в микросекундах.
   Читает со стандартного входа строки:
       cmd <строка пульта>     команда, как её шлёт LFM_RUS.py
       run <us>                пропустить столько микросекунд
   Пишет ответы платы как есть, а события модели строками, начинающимися с @. */
#ifndef AD9854_HOST_TEST
#define AD9854_HOST_TEST
#endif
#include "../../Core/Inc/ad9854.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>

static uint64_t now_us;
static uint8_t io_buf[0x30], act[0x30];
static int io_ud_out = 1;          /* PB10 как выход */
static int led = 0;
static int errors = 0;

static void err(const char *what) { printf("@err %llu %s\n", (unsigned long long)now_us, what); errors++; }

static uint64_t rd48(const uint8_t *r, int a) {
    uint64_t v = 0; for (int i = 0; i < 6; i++) v = (v << 8) | r[a + i]; return v;
}
static void log_state(const char *why) {
    printf("@st %llu %s mode=%u ftw1=%llu ftw2=%llu dfw=%llu rate=%lu amp=%u pll=%u led=%d\n",
           (unsigned long long)now_us, why, act[0x1f],
           (unsigned long long)rd48(act, 0x04), (unsigned long long)rd48(act, 0x0a),
           (unsigned long long)rd48(act, 0x10),
           (unsigned long)(((act[0x1a] & 0x0f) << 16) | (act[0x1b] << 8) | act[0x1c]),
           (unsigned)(((act[0x21] & 0x0f) << 8) | act[0x22]), act[0x1e], led);
}

void AD9854_Write(uint8_t addr, uint8_t data) {
    addr &= 0x3f;
    if ((act[0x1f] & 0x0e) && addr != 0x1f && addr != 0x1e)
        err("write during ramp");          /* запись посреди зуба портит его */
    io_buf[addr] = data;
}
void AD9854_Update(void) {
    if (!io_ud_out) err("update while I/O UD released");
    if (act[0x1f] & 1) err("update pulse while AD9854 drives I/O UD");
    memcpy(act, io_buf, sizeof act);
    log_state("upd");
}
void AD9854_HardReset(void) {
    if (io_ud_out) err("reset while PB10 drives I/O UD");
    memset(io_buf, 0, sizeof io_buf);
    io_buf[0x1d] = 0x10; io_buf[0x1e] = 0x64; io_buf[0x1f] = 0x01; io_buf[0x20] = 0x20;
    io_buf[0x17] = 0x40;
    memcpy(act, io_buf, sizeof act);
}
static int delayed_after_release = 0;
void HAL_Delay(uint32_t ms) {
    /* за 1 мс внутренний такт обновления переносит запись в рабочие регистры */
    if (!io_ud_out && (io_buf[0x1f] & 1) == 0) { memcpy(act, io_buf, sizeof act); delayed_after_release = 1; }
    (void)ms;
}
void io_ud_release(void) { io_ud_out = 0; delayed_after_release = 0; }
void io_ud_drive(void) {
    if (act[0x1f] & 1) err("PB10 drives I/O UD while AD9854 drives it");
    io_ud_out = 1;
}
void Led_on(void)  { led = 1; }
void Led_off(void) { led = 0; }

/* TIM4: 1 us, ARR с буфером */
static int t_run = 0;
static uint64_t next_uev;
static uint32_t preload, shadow;
static int in_isr = 0;
void tim_start(uint32_t first, uint32_t next) {
    if (first < 1 || next < 1 || first > 65536 || next > 65536) err("bad ARR");
    shadow = first; preload = next; t_run = 1; next_uev = now_us + first;
}
void tim_next(uint32_t us) {
    if (!in_isr) err("tim_next outside ISR");
    if (us < 1 || us > 65536) err("bad ARR");
    preload = us;
}
void tim_stop(void) { t_run = 0; }

static void run(uint64_t us) {
    uint64_t end = now_us + us;
    while (t_run && next_uev <= end) {
        now_us = next_uev;
        shadow = preload;                 /* событие обновления: буфер ARR в рабочий */
        next_uev = now_us + shadow;
        in_isr = 1; AD9854_Timer_Isr(); in_isr = 0;
    }
    now_us = end;
}

int main(void) {
    char line[512];
    setvbuf(stdout, NULL, _IOLBF, 0);
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!strncmp(line, "cmd ", 4)) {
            printf("@cmd %llu %s\n", (unsigned long long)now_us, line + 4);
            AD9854_Command(line + 4);
            log_state("cmd");
        } else if (!strncmp(line, "raw ", 4)) {   /* строка без разбора на части */
            AD9854_Command(line + 4);
        } else if (!strncmp(line, "run ", 4)) {
            run(strtoull(line + 4, NULL, 10));
        }
    }
    log_state("fin");
    printf("@end %llu errors=%d\n", (unsigned long long)now_us, errors);
    return errors ? 1 : 0;
}
