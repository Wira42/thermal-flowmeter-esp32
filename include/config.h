#pragma once
#include <stdint.h>

#define PIN_SDA          8
#define PIN_SCL          9
#define PIN_PWM_HEATER   5
#define PIN_FLOW_REF     4

#define PAKAI_MOSFET     0

#define PAKAI_INA219     1
#define PAKAI_FLOW_REF   0

#define MODE_SERIAL      1

constexpr float D_PIPA_MM = 22.0f;

constexpr float    R_HEATER    = 4.3f;
constexpr float    P_SET       = 2.0f;
constexpr float    P_MIN_NYALA = 0.3f;
constexpr float    DAYA_NOMINAL = 0.0f;
constexpr float    DAYA_TOL     = 0.25f;
constexpr float    V_NOMINAL   = 5.0f;
constexpr float    T_MAX       = 50.0f;
constexpr uint32_t WARMUP_MS   = 60000;

constexpr float NTC_BETA = 3950.0f;
constexpr float NTC_R0   = 10000.0f;
constexpr float R_SERI   = 10000.0f;

constexpr float SLOPE_HULU      = 1.0162f;
constexpr float INTERCEPT_HULU  = 0.4966f;
constexpr float SLOPE_HILIR     = 1.0164f;
constexpr float INTERCEPT_HILIR = 0.6027f;

constexpr float DEF_OFFSET_HILIR = 0.0f;
constexpr float S_DEADBAND       = 0.002f;
constexpr uint32_t RATA_O_MS     = 10000;
constexpr uint32_t RATA_K_MS     = 20000;
#define N_RATA_NTC       6
constexpr float ALPHA_SELISIH    = 0.1f;

#define SUDAH_KALIBRASI  1

constexpr int   N_CAL = 4;
constexpr float CAL_S[N_CAL] = {0.02259f, 0.02799f, 0.03207f, 0.03968f};
constexpr float CAL_Q[N_CAL] = {2.015f, 1.614f, 1.402f, 1.124f};
constexpr float CAL_TOL = 0.0005f;
#define BATASI_RENTANG   0

#define METODE_KALIBRASI 3
constexpr float LOG_A     = -0.04870f;
constexpr float LOG_B     = 0.02916f;
constexpr float POLI_A    = 5.8538f;
constexpr float POLI_B    = -1.24017f;
constexpr float POLI_C    = 0.086415f;
constexpr float PANGKAT_A = -0.9651f;
constexpr float PANGKAT_B = 0.00217244f;

constexpr float ALPHA_SUHU = 0.0f;
constexpr float T_KAL      = 27.70f;

constexpr float    K_FLOW_REF   = 7.5f;
constexpr float    ZJ_SLOPE     = 1.0832f;
constexpr float    ZJ_INTERCEPT = 0.0104f;
constexpr uint32_t GLITCH_US    = 1000;
