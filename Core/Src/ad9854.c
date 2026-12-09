#include "main.h"
#include <ad9854.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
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
volatile uint64_t coeff;
volatile uint64_t f_Rate;
extern   uint32_t clk,fire,range,f1, f_bw, c_t,c_b,c_f1;
extern   char count_fire;
extern   bool c,k,pr;
float    step_hz;
float    real_BW ;

extern   TIM_HandleTypeDef htim2;
extern   TIM_HandleTypeDef htim3;
extern   TIM_HandleTypeDef htim4;
extern   UART_HandleTypeDef huart1;

void AD9854_HardReset(void) {
	 GPIOB->BSRR = GPIO_PIN_9;
     HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_RESET);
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
void AD9854_Clk_Set(uint8_t clk){
                 switch(clk){

        case 4:  AD9854_Write(0x1e,4);  coeff = 3518437208883.0f; break;
        case 5:  AD9854_Write(0x1e,5);  coeff = 2814749767107.0f; break;
        case 6:  AD9854_Write(0x1e,6);  coeff = 2345624805922.0f; break;
        case 7:  AD9854_Write(0x1e,7);  coeff = 2010535547933.0f; break;
        case 8:  AD9854_Write(0x1e,8);  coeff = 1759218604442.0f; break;
        case 9:  AD9854_Write(0x1e,9);  coeff = 1563749870615.0f; break;
        case 10: AD9854_Write(0x1e,10); coeff = 1407374883553.0f; break;
        case 11: AD9854_Write(0x1e,11); coeff = 1279431712321.0f; break;
        case 12: AD9854_Write(0x1e,12); coeff = 1172812402961.0f; break;
        case 13: AD9854_Write(0x1e,13); coeff = 1082596064272.0f; break;
        case 14: AD9854_Write(0x1e,14); coeff = 1005267773967.0f; break;
        case 15: AD9854_Write(0x1e,15); coeff = 938249922369.0f;  break;
        default: AD9854_Write(0x1e,0);  coeff = 14073748835532.0f; break;
        }
        AD9854_Update();
        HAL_Delay(1);
}
void  AD9854_Set_Rate(void){

	  f_Rate=(28147497UL / (uint32_t)(coeff / 1000000ULL)) - 1;
	  AD9854_Write(0x1a, (uint8_t)((f_Rate >> 16) & 0x0f));
	  AD9854_Write(0x1b, (uint8_t)(f_Rate >> 8));
	  AD9854_Write(0x1c, (uint8_t)f_Rate);
	  AD9854_Update();
}

void AD9854_SetFrequency(void) {
	 uint64_t ftw0 = (uint64_t)f1 * coeff;
	 for (int i = 0; i < 6; i++) {AD9854_Write(0x04 + i, (ftw0 >> (8 * (5 - i))) & 0xFF);}
	 AD9854_Update();
	}

void  AD9854_Set_Amplitude(uint16_t ampl) {

      if (ampl > 4095) ampl = 4095;
      AD9854_Write(0x21, (ampl >> 8) & 0x0F);
      AD9854_Write(0x22, ampl & 0xFF);
      AD9854_Write(0x23, (ampl >> 8) & 0x0F);
      AD9854_Write(0x24, ampl & 0xFF);
      AD9854_Update();
}

void AD9854_Apply_Phase(uint16_t phase1) {

	  uint16_t phase_va1 = (uint32_t)phase1 * 16384 / 360;
      AD9854_Write(0x00, phase_va1 >> 8);
      AD9854_Write(0x01, (uint8_t)(phase_va1 & 0xFF));
      AD9854_Write(0x02,  phase_va1 >> 8);
      AD9854_Write(0x03, (uint8_t)(phase_va1 & 0xFF));
      AD9854_Update();
}

void AD9854_Init(void) {

	  AD9854_HardReset();
	  AD9854_Apply_Phase(0);
	  AD9854_Set_Amplitude(4095);
	  AD9854_Clk_Set(clk);
      AD9854_Write(0x1d,0x00);
      AD9854_Write(0x1f,0x00);
      AD9854_Write(0x20,0x60);
      AD9854_Update();
}
void AD9854_Apply_SIN(void){
	 Led_off;T2_stop;T4_stop;
	 AD9854_SetFrequency();
	 AD9854_Apply_Phase(0);
	 AD9854_Set_Amplitude(4095);
	 Led_on;TIM3->CNT = 0;
	 while(TIM3->CNT <= 8*c_t){}
	 if(c||k)return;else
	 {AD9854_Set_Amplitude(0);Led_off;}
}
void AD9854_Apply_TRI(void) {

      uint64_t ftw1 = (uint64_t)c_f1 * coeff;
      uint64_t delta_ftw = (uint64_t)c_b * coeff / 1000ULL;
      uint64_t ftw2 = ftw1 + delta_ftw;
      uint64_t delfw = delta_ftw / (c_t * 10);
      step_hz = (float)delfw * (1000000.0f / (float)coeff);
      real_BW = (step_hz * (float)c_t * 10.0f) / 1000.0f;
      for (int i = 0; i < 6; i++) {
      AD9854_Write(0x04 + i, (ftw1 >> (8 * (5 - i))) & 0xFF);  // Старт
      AD9854_Write(0x0a + i, (ftw2 >> (8 * (5 - i))) & 0xFF);  // ВЕРШИНА
      AD9854_Write(0x10 + i, (delfw >> (8 * (5 - i))) & 0xFF);} // Шаг
      AD9854_Set_Rate();
      if(k||c)
      {
      pr=1;count_fire=0;TIM4->ARR=2*c_t;T4_start;Start_TRI;Led_on;return;
      }
      Start_TRI;Led_on;TIM3->CNT = 0;while(TIM3->CNT <= 2*c_t){} Stop;Led_off;
}

void AD9854_Apply_SAW(void) {

      uint64_t ftw1= (uint64_t)c_f1 * coeff;
      uint64_t delfw = ((uint64_t)c_b* coeff / 1000ULL) / (c_t * 10);
      step_hz = (float)delfw * (1000000.0f / (float)coeff);
      real_BW = (step_hz * (float)c_t * 10.0f) / 1000.0f;
      for (int i = 0; i < 6; i++) {
      AD9854_Write(0x04 + i, (ftw1 >> (8 * (5 - i))) & 0xFF);
      AD9854_Write(0x10 + i, (delfw >> (8 * (5 - i))) & 0xFF);}
      AD9854_Set_Rate();
      if(k||c)
      {
      count_fire=0;pr=1;TIM4->ARR=c_t;T4_start;Start_SAW;Led_on;return;
      }
      Start_SAW;Led_on;TIM3->CNT = 0;while(TIM3->CNT <= c_t){} Stop;Led_off;
}


//printf("magic: %08X%08X\r\n", (unsigned int)(coeff >> 32), (unsigned int)coeff);
