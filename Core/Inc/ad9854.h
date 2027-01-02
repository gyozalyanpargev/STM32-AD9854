#ifndef AD9854_GEN_H
#define AD9854_GEN_H

#include <stdint.h>
#ifndef AD9854_HOST_TEST
#include "stm32f4xx_hal.h"
#include "main.h"
#endif

/* Шина AD9854 */
void AD9854_Init(void);
void AD9854_Update(void);
void AD9854_HardReset(void);
void AD9854_Write(uint8_t addr, uint8_t data);
void AD9854_Clk_Set(uint8_t clk);
void AD9854_Set_Rate(void);
void AD9854_SetFrequency(uint32_t f_mhz);
void AD9854_Set_Amplitude(uint16_t ampl);
void AD9854_Apply_Phase(uint16_t phase1);

/* Строка команды с пульта без \r\n. Ответ уходит в UART через printf. */
void AD9854_Command(const char *line);

/* Вызывать из HAL_TIM_PeriodElapsedCallback для TIM4 */
void AD9854_Timer_Isr(void);

/* Остановить генерацию: ручной запуск, АВТО, НЕПРЕРЫВНЫЙ */
void AD9854_Gen_Stop(void);

#endif
