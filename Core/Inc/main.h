/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32f4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */
void button(void);
/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */
/* Опрос физических кнопок прибора на Black Pill */
#define But_S (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_12) == GPIO_PIN_RESET)
#define But_T (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_13) == GPIO_PIN_RESET)
#define But_X (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_14) == GPIO_PIN_RESET)
#define AUTO  (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_15) == GPIO_PIN_RESET)

/* Прямое скоростное управление регистрами AD9854 по параллельной шине */
#define Start_SAW  { AD9854_Write(0x1F, 0x06); AD9854_Update(); }
#define Start_TRI  { AD9854_Write(0x1F, 0x24); AD9854_Update(); }
#define Stop       { AD9854_Write(0x1F, 0x00); AD9854_Update(); }

/* Управление светодиодом индикации PC13 (с инверсией для Black Pill) */
#define Led_on   GPIOC->BSRR = (uint32_t)LED_Pin << 16;
#define Led_off  GPIOC->BSRR = LED_Pin;

/* Быстрый запуск и остановка аппаратных таймеров проходов */
#define T4_start HAL_TIM_Base_Start_IT(&htim4)
#define T4_stop  HAL_TIM_Base_Stop_IT(&htim4)
#define T2_stop  HAL_TIM_Base_Stop_IT(&htim2)
#define T2_start HAL_TIM_Base_Start_IT(&htim2)

/* Исправленный макрос атомарной инициализации шагов взвода автоматики ЛЧМ */
#define c_init  { c_t = t; c_n_t = 0;c_a = 10 * avto;c_n_a = 0;c_avto = 10 * st_auto;c_n_b = 0;c_b = f_bw;c_n_f1 = 0;c_f1 = f1;}



/* USER CODE END EM */

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define LED_Pin GPIO_PIN_13
#define LED_GPIO_Port GPIOC
#define TIM3_Pin GPIO_PIN_0
#define TIM3_GPIO_Port GPIOA
#define TIM4_Pin GPIO_PIN_1
#define TIM4_GPIO_Port GPIOA

/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
