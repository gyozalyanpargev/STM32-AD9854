#ifndef AD9854_GEN_H
#define AD9854_GEN_H

#include "stm32f4xx_hal.h"
#include  "main.h"

void AD9854_Init();
void AD9854_Update();
void AD9854_Set_Rate();
void AD9854_HardReset();
void AD9854_Apply_TRI();
void AD9854_Apply_SAW();
void AD9854_Apply_SIN();
void AD9854_SetFrequency();
void AD9854_Clk_Set(uint8_t clk);
void AD9854_Set_Amplitude(uint16_t ampl);
void AD9854_Apply_Phase(uint16_t phase1);
void AD9854_Write(uint8_t addr, uint8_t data);
#endif


