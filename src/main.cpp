#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <Preferences.h>
#include <Adafruit_ADS1X15.h>
#include <Adafruit_INA219.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "config.h"
#ifndef BATASI_RENTANG
#define BATASI_RENTANG 1
#endif

Adafruit_ADS1115 ads;
Adafruit_INA219  ina;
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
Preferences      pref;

enum Status {
  ST_OK, ST_PEMANASAN, ST_TES, ST_HEATER_OFF, ST_TANPA_12V,
  ST_TANPA_ARUS, ST_DAYA_BEDA, ST_SUHU_LEBIH, ST_SENSOR_ERROR
};

const char *teksStatus(Status s) {
  switch (s) {
    case ST_OK:           return "OK";
    case ST_PEMANASAN:    return "PEMANASAN";
    case ST_TES:          return "TES HEATER";
    case ST_HEATER_OFF:   return "HEATER OFF";
    case ST_TANPA_12V:    return "SUMBER 0V";
    case ST_TANPA_ARUS:   return "HEATER NO ARUS";
    case ST_DAYA_BEDA:    return "DAYA TDK SESUAI";
    case ST_SUHU_LEBIH:   return "SUHU LEBIH!";
    case ST_SENSOR_ERROR: return "SENSOR ERROR";
  }
  return "?";
}

bool adsOk = false, inaOk = false, oledOk = false;
bool heaterAktif = true;
bool heaterNyala = false;
bool heaterNyalaSebelum = false;
bool suhuLebih = false;

float offsetHilir = DEF_OFFSET_HILIR;
float geserDT     = 0;

float tHulu = 0, tHilir = 0;
float selisihF    = 0;
float selisihS    = 0;
float selisihNorm = 0;
float pFilt = 0, vBus = 0;
float dayaAcuan = 0;
float duty = 0, koreksi = 0;
float debit = 0, kecepatan = 0;
float volume = 0;
const char *arah = "-";
Status status = ST_PEMANASAN;

uint32_t tLoop = 0, tTampil = 0, tDetik = 0;
uint32_t tHeaterNyala = 0, tTesSelesai = 0, tDayaRendah = 0;

enum Rata { RATA_TIDAK, RATA_O, RATA_K };
Rata     rataMode = RATA_TIDAK;
uint32_t rataMulai = 0, rataLama = 0;
double   rataJumlah = 0;
uint32_t rataN = 0;
float    kAcuan = 0;

volatile uint32_t pulsaRef = 0;
volatile uint32_t tPulsaTerakhir = 0;
float qRef = 0;

const float DT_LOOP  = 0.1f;
const int   PWM_FREQ = 100;
const int   PWM_RES  = 10;
const int   PWM_MAXV = (1 << PWM_RES) - 1;

const float LUAS_PIPA = PI * (D_PIPA_MM / 1000.0f) * (D_PIPA_MM / 1000.0f) / 4.0f;

float ntcCelsius(float rasio) {
  rasio = constrain(rasio, 0.001f, 0.999f);
  float r = R_SERI * rasio / (1.0f - rasio);
  return 1.0f / (logf(r / NTC_R0) / NTC_BETA + 1.0f / 298.15f) - 273.15f;
}

float debitDariKecepatan(float v) { return v * LUAS_PIPA * 60000.0f; }
float kecepatanDariDebit(float q) { return q / (LUAS_PIPA * 60000.0f); }

float kecepatanDariSelisih(float s) {
#if METODE_KALIBRASI == 1
  return expf((LOG_A - s) / LOG_B);
#elif METODE_KALIBRASI == 3
  return powf(s / PANGKAT_B, 1.0f / PANGKAT_A);
#elif METODE_KALIBRASI == 2
  float d = POLI_B * POLI_B - 4.0f * POLI_A * (POLI_C - s);
  if (d < 0) d = 0;
  return (-POLI_B - sqrtf(d)) / (2.0f * POLI_A);
#else
  float q;
  if (s <= CAL_S[0]) q = CAL_Q[0];
  else if (s >= CAL_S[N_CAL - 1]) q = CAL_Q[N_CAL - 1];
  else {
    q = CAL_Q[N_CAL - 1];
    for (int i = 1; i < N_CAL; i++) {
      if (s <= CAL_S[i]) {
        float f = (s - CAL_S[i - 1]) / (CAL_S[i] - CAL_S[i - 1]);
        q = CAL_Q[i - 1] + f * (CAL_Q[i] - CAL_Q[i - 1]);
        break;
      }
    }
  }
  return kecepatanDariDebit(q);
#endif
}

float selisihDariKecepatan(float v) {
#if METODE_KALIBRASI == 1
  return LOG_A - LOG_B * logf(v);
#elif METODE_KALIBRASI == 3
  return PANGKAT_B * powf(v, PANGKAT_A);
#elif METODE_KALIBRASI == 2
  return POLI_A * v * v + POLI_B * v + POLI_C;
#else
  float q = debitDariKecepatan(v);
  for (int i = 1; i < N_CAL; i++) {
    float q0 = CAL_Q[i - 1], q1 = CAL_Q[i];
    if ((q >= fminf(q0, q1)) && (q <= fmaxf(q0, q1))) {
      float f = (q - q0) / (q1 - q0);
      return CAL_S[i - 1] + f * (CAL_S[i] - CAL_S[i - 1]);
    }
  }
  return NAN;
#endif
}

const char *namaMetode() {
#if METODE_KALIBRASI == 1
  return "logaritma";
#elif METODE_KALIBRASI == 3
  return "pangkat";
#elif METODE_KALIBRASI == 2
  return "polinomial";
#else
  return "tabel";
#endif
}

#if PAKAI_MOSFET
void pwmMulai() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(PIN_PWM_HEATER, PWM_FREQ, PWM_RES);
#else
  ledcSetup(0, PWM_FREQ, PWM_RES);
  ledcAttachPin(PIN_PWM_HEATER, 0);
#endif
}

void pwmTulis(float d) {
  int nilai = (int)(constrain(d, 0.0f, 1.0f) * PWM_MAXV + 0.5f);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_PWM_HEATER, nilai);
#else
  ledcWrite(0, nilai);
#endif
}
#endif

void simpanKalibrasi() {
  pref.putFloat("offh", offsetHilir);
  pref.putFloat("geser", geserDT);
}

bool bacaSuhu() {
  if (!adsOk) return false;
  int32_t jum0 = 0, jum1 = 0;
  for (int i = 0; i < N_RATA_NTC; i++) {
    jum0 += ads.readADC_SingleEnded(0);
    jum1 += ads.readADC_SingleEnded(1);
  }
  float a0 = (float)jum0 / N_RATA_NTC;
  float a1 = (float)jum1 / N_RATA_NTC;
  int16_t a2 = ads.readADC_SingleEnded(2);
  float vref = a2;
  if (vref < 20000) vref = 3.3f / 4.096f * 32768.0f;
  tHulu  = (ntcCelsius(a0 / vref) - INTERCEPT_HULU)  / SLOPE_HULU;
  tHilir = (ntcCelsius(a1 / vref) - INTERCEPT_HILIR) / SLOPE_HILIR + offsetHilir;
  return tHulu > -10 && tHulu < 100 && tHilir > -10 && tHilir < 100;
}

void IRAM_ATTR onPulsaRef() {
  uint32_t t = micros();
  if (t - tPulsaTerakhir < GLITCH_US) return;
  tPulsaTerakhir = t;
  pulsaRef++;
}

float hitungS(float selisih) {
  return (pFilt > P_MIN_NYALA) ? (selisih / pFilt) : 0.0f;
}

float faktorSuhu() {
  float f = 1.0f + ALPHA_SUHU * (tHulu - T_KAL);
  return (f > 0.5f) ? f : 0.5f;
}

#include "respon.h"

void bantuan() {
  Serial.println();
  Serial.println("=========== Alat Ukur Aliran ===========");
  Serial.printf ("Heater     : %s, P_SET %.2f W, R %.1f ohm\n",
                 PAKAI_MOSFET ? "MOSFET" : "PSU langsung", P_SET, R_HEATER);
  if (DAYA_NOMINAL > 0)
    Serial.printf ("Daya acuan : %.2f W (dari config) +-%.0f%%\n", DAYA_NOMINAL, DAYA_TOL * 100);
  else if (dayaAcuan > 0)
    Serial.printf ("Daya acuan : %.2f W (otomatis, sesi ini) +-%.0f%%\n", dayaAcuan, DAYA_TOL * 100);
  else
    Serial.printf ("Daya acuan : otomatis, diambil saat pemanasan selesai +-%.0f%%\n", DAYA_TOL * 100);
  Serial.printf ("NTC hulu   : T = (T_baca - %.4f) / %.4f\n", INTERCEPT_HULU, SLOPE_HULU);
  Serial.printf ("NTC hilir  : T = (T_baca - %.4f) / %.4f  + offset %+.3f C\n",
                 INTERCEPT_HILIR, SLOPE_HILIR, offsetHilir);
  Serial.printf ("Besaran    : S = dT / daya (C/W)   Geseran k: %+.5f C/W\n", geserDT);
#if !SUDAH_KALIBRASI
  Serial.println("Kalibrasi  : BELUM (SUDAH_KALIBRASI 0) -> kecepatan & debit = 0, S tetap terbaca");
#else
  Serial.printf ("Metode     : %s", namaMetode());
#if METODE_KALIBRASI == 1
  Serial.printf ("  dT = -%.4f ln(v) %+.4f\n", LOG_B, LOG_A);
#elif METODE_KALIBRASI == 3
  Serial.printf ("  dT = %.6f v^%.4f\n", PANGKAT_B, PANGKAT_A);
#elif METODE_KALIBRASI == 2
  Serial.printf ("  dT = %.3f v^2 %+.4f v %+.4f\n", POLI_A, POLI_B, POLI_C);
#else
  Serial.printf ("  %d titik tabel\n", N_CAL);
#endif
  Serial.printf ("Rentang S  : %.5f - %.5f C/W   (%.4f - %.4f m/s)\n",
                 CAL_S[0] - CAL_TOL, CAL_S[N_CAL - 1] + CAL_TOL,
                 kecepatanDariDebit(CAL_Q[N_CAL - 1]), kecepatanDariDebit(CAL_Q[0]));
#endif
  Serial.printf ("Komp. suhu : ALPHA %.4f per C, T_KAL %.1f C\n", ALPHA_SUHU, T_KAL);
#if PAKAI_FLOW_REF
  Serial.printf ("ZJ-S201    : K %.2f, Q = (Q_baca - %.4f) / %.4f\n", K_FLOW_REF, ZJ_INTERCEPT, ZJ_SLOPE);
#endif
  Serial.print("Perintah   : ?  o  k <v m/s>  r  x  s");
#if PAKAI_MOSFET
  Serial.print("  h  t");
#endif
  Serial.println();
  Serial.println("========================================\n");
}

void mulaiRata(Rata m, uint32_t lama) {
  rataMode = m;
  rataMulai = millis();
  rataLama = lama;
  rataJumlah = 0;
  rataN = 0;
}

void prosesPerintah() {
  if (!Serial.available()) return;
  String s = Serial.readStringUntil('\n');
  s.trim();
  if (s.length() == 0) return;
  char c = s.charAt(0);
  String sisa = s.substring(1);
  sisa.trim();
  sisa.replace(',', '.');

  if (rataMode != RATA_TIDAK && c != '?') {
    Serial.println(">> Sedang merata-rata, tunggu selesai dulu.");
    return;
  }

  if (responAktif() && c != 's' && c != '?') {
    Serial.println(">> Sedang uji respons, ketik 's' untuk batal.");
    return;
  }

  switch (c) {
#if PAKAI_MOSFET
    case 'h':
      heaterAktif = !heaterAktif;
      Serial.printf(">> Heater %s\n", heaterAktif ? "ON" : "OFF");
      break;
    case 't':
      tTesSelesai = millis() + 10000;
      Serial.println(">> TES: heater 100% selama 10 detik.");
      break;
#endif
    case 'o':
      if (heaterNyala) {
        Serial.println(">> Matikan heater dulu, air diam, tunggu +-2 menit.");
      } else {
        mulaiRata(RATA_O, RATA_O_MS);
        Serial.println(">> 'o': merata-rata selisih NTC 10 detik, jangan sentuh pipa...");
      }
      break;
    case 'z':
      Serial.println(">> 'z' tidak dipakai lagi. Nol cukup dengan 'o' (heater MATI, air diam).");
      break;
    case 'k': {
      float v = sisa.toFloat();
      if (!SUDAH_KALIBRASI) {
        Serial.println(">> 'k' butuh kalibrasi. Isi config.h lalu SUDAH_KALIBRASI 1.");
      } else if (v <= 0) {
        Serial.println(">> Contoh: k 0.0438   (kecepatan acuan dalam m/s)");
      } else if (status != ST_OK) {
        Serial.println(">> Status harus OK (heater menyala & aliran stabil).");
      } else if (isnan(selisihDariKecepatan(v))) {
        Serial.println(">> Kecepatan acuan di luar rentang kalibrasi.");
      } else {
        kAcuan = v;
        mulaiRata(RATA_K, RATA_K_MS);
        Serial.printf(">> 'k': aliran acuan %.4f m/s, merata-rata 20 detik, jangan ubah keran...\n", v);
      }
      break;
    }
    case 's':
      perintahRespon();
      break;
    case 'r':
      volume = 0;
      Serial.println(">> Total volume direset.");
      break;
    case 'x':
      offsetHilir = DEF_OFFSET_HILIR;
      geserDT = 0;
      simpanKalibrasi();
      Serial.println(">> Kalibrasi o dan k dikembalikan ke nilai awal.");
      break;
    default:
      bantuan();
  }
}

void prosesRata(uint32_t now) {
  if (rataMode == RATA_TIDAK) return;

  if (rataMode == RATA_O) {
    rataJumlah += (tHulu - tHilir);
    rataN++;
  } else if (status == ST_OK) {
    rataJumlah += selisihS / faktorSuhu();
    rataN++;
  }
  if (now - rataMulai < rataLama) return;

  if (rataN < 10) {
    Serial.println(">> Data terlalu sedikit (status bukan OK?), dibatalkan.");
    rataMode = RATA_TIDAK;
    return;
  }
  float rata = rataJumlah / rataN;
  if (rataMode == RATA_O) {
    offsetHilir += rata;
    Serial.printf(">> Offset hilir disimpan: %+.3f C\n", offsetHilir);
  } else {
    float model = selisihDariKecepatan(kAcuan);
    geserDT = rata - model;
    Serial.printf(">> S terukur %.5f C/W, model %.5f C/W -> geseran disimpan: %+.5f C/W\n",
                  rata, model, geserDT);
  }
  simpanKalibrasi();
  rataMode = RATA_TIDAK;
}

void tampilOLED() {
  if (!oledOk) return;
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);

  oled.setTextSize(1);
  oled.setCursor(0, 0);
  if (rataMode != RATA_TIDAK) oled.print(rataMode == RATA_O ? "KALIBRASI o" : "KALIBRASI k");
  else if (status == ST_OK)   oled.print(arah);
  else                        oled.print(teksStatus(status));
  char teksDaya[10];
  if (heaterNyala) snprintf(teksDaya, sizeof(teksDaya), "%.2fW", pFilt);
  else             snprintf(teksDaya, sizeof(teksDaya), "H:--");
  oled.setCursor(128 - 6 * strlen(teksDaya), 0);
  oled.print(teksDaya);
  oled.drawFastHLine(0, 10, 128, SSD1306_WHITE);

  oled.setTextSize(2);
  oled.setCursor(0, 14);
  oled.printf("%.2f", fabsf(debit));
  oled.setTextSize(1);
  oled.print(" L/min");

  oled.setCursor(0, 34); oled.printf("v     : %.4f m/s", kecepatan);
  oled.setCursor(0, 45); oled.printf("Hulu  : %.2f C", tHulu);
  oled.setCursor(0, 56); oled.printf("Hilir : %.2f C", tHilir);
  oled.display();
}

void tampilSerial() {
#if MODE_SERIAL == 0
  Serial.printf("Hulu %.2f C | Hilir %.2f C | dT %+.3f C | S %+.5f C/W | v %.4f m/s | Debit %.2f L/min (%s) | "
                "Heater %.2f W %.2f V | %s\n",
                tHulu, tHilir, selisihF, selisihNorm, kecepatan, fabsf(debit), arah,
                pFilt, vBus, teksStatus(status));
#else
  Serial.printf("%lu,%.3f,%.3f,%+.5f,%.3f,%.2f,%.3f,%.4f,%s,%.2f,%.3f,%s\n",
                (unsigned long)millis(), tHulu, tHilir, selisihNorm, pFilt, vBus,
                debit, kecepatan, arah, qRef, volume, teksStatus(status));
#endif
}

void setup() {
  Serial.begin(115200);
  delay(800);

#if PAKAI_MOSFET
  pwmMulai();
  pwmTulis(0);
#endif

  pref.begin("aliran", false);
  offsetHilir = pref.getFloat("offh", DEF_OFFSET_HILIR);
  geserDT     = pref.getFloat("geser", 0.0f);

  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);

  adsOk = ads.begin(0x48);
  if (adsOk) {
    ads.setGain(GAIN_ONE);
    ads.setDataRate(RATE_ADS1115_250SPS);
  }

#if PAKAI_INA219
  inaOk = ina.begin();
  if (inaOk) {
    Wire.beginTransmission(0x40);
    Wire.write(0x00); Wire.write(0x3F); Wire.write(0xFF);
    Wire.endTransmission();
    vBus = ina.getBusVoltage_V();
  }
#endif

  oledOk = oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  const char *teksIna = PAKAI_INA219 ? (inaOk ? "OK" : "X") : "-";
  if (oledOk) {
    oled.clearDisplay();
    oled.setTextSize(1);
    oled.setTextColor(SSD1306_WHITE);
    oled.setCursor(0, 0);
    oled.println("Alat Ukur Aliran");
    oled.printf("Metode  : %s\n", SUDAH_KALIBRASI ? namaMetode() : "BELUM KAL");
    oled.printf("ADS1115 : %s\n", adsOk ? "OK" : "X");
    oled.printf("INA219  : %s\n", teksIna);
    oled.display();
  }

#if PAKAI_FLOW_REF
  pinMode(PIN_FLOW_REF, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_REF), onPulsaRef, FALLING);
#endif

  Serial.printf("ADS1115:%s  INA219:%s  OLED:%s  Sumber heater:%.2f V\n",
                adsOk ? "OK" : "X", teksIna, oledOk ? "OK" : "X", vBus);
  bantuan();
#if MODE_SERIAL == 1
  Serial.println("ms,T_hulu,T_hilir,Selisih,P_W,V_baterai,Debit_Lmin,v_ms,Arah,Q_ref,Vol_L,Status");
#endif

  delay(2000);
  tLoop = tTampil = tDetik = millis();
}

void loop() {
  prosesPerintah();

  uint32_t now = millis();
  if (now - tLoop < (uint32_t)(DT_LOOP * 1000)) return;
  float dtNyata = (now - tLoop) / 1000.0f;
  tLoop = now;

  bool suhuOk = bacaSuhu();
#if PAKAI_INA219
  if (inaOk) {
    vBus = ina.getBusVoltage_V();
    pFilt += (ina.getPower_mW() / 1000.0f - pFilt) * 0.1f;
  }
#elif PAKAI_MOSFET
  vBus = V_NOMINAL;
  pFilt += (duty * V_NOMINAL * V_NOMINAL / R_HEATER - pFilt) * 0.1f;
#else
  vBus = V_NOMINAL;
  pFilt = V_NOMINAL * V_NOMINAL / R_HEATER;
#endif

#if PAKAI_FLOW_REF
  if (now - tDetik >= 1000) {
    float detik = (now - tDetik) / 1000.0f;
    tDetik = now;
    noInterrupts();
    uint32_t n = pulsaRef;
    pulsaRef = 0;
    interrupts();
    float qBaca = (n / detik) / K_FLOW_REF;
    qRef = (n > 0) ? fmaxf((qBaca - ZJ_INTERCEPT) / ZJ_SLOPE, 0.0f) : 0.0f;
  }
#endif

  if (tHulu > T_MAX || tHilir > T_MAX) suhuLebih = true;
  if (suhuLebih && tHulu < T_MAX - 10 && tHilir < T_MAX - 10) suhuLebih = false;
  bool sensorError = !adsOk || !suhuOk || (PAKAI_INA219 && !inaOk);

#if PAKAI_MOSFET
  bool tesAktif = (tTesSelesai != 0) && (int32_t)(tTesSelesai - now) > 0;
  if (!tesAktif && tTesSelesai != 0) {
    tTesSelesai = 0;
    Serial.println(">> TES selesai.");
  }
  bool bolehNyala = !sensorError && !suhuLebih && heaterAktif &&
                    !(PAKAI_INA219 && vBus < 2.0f);
  if (tesAktif && !sensorError && !suhuLebih) {
    duty = 1.0f;
  } else if (!bolehNyala) {
    duty = 0;
    koreksi = 0;
  } else {
    float pPenuh = vBus * vBus / R_HEATER;
#if PAKAI_INA219
    koreksi = constrain(koreksi + 0.5f * (P_SET - pFilt) * DT_LOOP, -1.0f, 1.0f);
#endif
    duty = constrain(P_SET / pPenuh + koreksi * 0.1f, 0.0f, 1.0f);
  }
  pwmTulis(duty);
  heaterNyala = duty > 0.0f;
  if (heaterNyala && !heaterNyalaSebelum) tHeaterNyala = now;
  heaterNyalaSebelum = heaterNyala;

  if (sensorError)                           status = ST_SENSOR_ERROR;
  else if (suhuLebih)                        status = ST_SUHU_LEBIH;
  else if (tesAktif)                         status = ST_TES;
  else if (PAKAI_INA219 && vBus < 2.0f)      status = ST_TANPA_12V;
  else if (!heaterAktif)                     status = ST_HEATER_OFF;
  else if (now - tHeaterNyala < WARMUP_MS)   status = ST_PEMANASAN;
  else                                       status = ST_OK;
#if PAKAI_INA219
  if (bolehNyala && !tesAktif && duty > 0.2f && pFilt < 0.3f * P_SET) {
    if (tDayaRendah == 0) tDayaRendah = now;
    if (now - tDayaRendah > 5000) status = ST_TANPA_ARUS;
  } else {
    tDayaRendah = 0;
  }
#endif

#else
  heaterNyala = PAKAI_INA219 ? (pFilt > P_MIN_NYALA) : true;
  if (heaterNyala && !heaterNyalaSebelum) tHeaterNyala = now;
  heaterNyalaSebelum = heaterNyala;
  if (DAYA_NOMINAL > 0) {
    dayaAcuan = DAYA_NOMINAL;
  } else if (!heaterNyala) {
    dayaAcuan = 0;
  } else if (dayaAcuan == 0 && now - tHeaterNyala >= WARMUP_MS) {
    dayaAcuan = pFilt;
    Serial.printf(">> Daya acuan otomatis: %.2f W (+-%.0f%% boleh)\n", dayaAcuan, DAYA_TOL * 100);
  }
  bool dayaBeda = PAKAI_INA219 && dayaAcuan > 0 &&
                  fabsf(pFilt - dayaAcuan) > DAYA_TOL * dayaAcuan;

  if (sensorError)                           status = ST_SENSOR_ERROR;
  else if (suhuLebih)                        status = ST_SUHU_LEBIH;
  else if (!heaterNyala)                     status = ST_HEATER_OFF;
  else if (dayaBeda)                         status = ST_DAYA_BEDA;
  else if (now - tHeaterNyala < WARMUP_MS)   status = ST_PEMANASAN;
  else                                       status = ST_OK;
#endif

  selisihF   += ((tHilir - tHulu) - selisihF) * ALPHA_SELISIH;
  selisihS    = hitungS(selisihF);
  selisihNorm = selisihS / faktorSuhu() - geserDT;
  prosesRata(now);
  prosesRespon(now);

  float sAbs = fabsf(selisihNorm);
  bool dalamRentang = sAbs >= CAL_S[0] - CAL_TOL && sAbs <= CAL_S[N_CAL - 1] + CAL_TOL;

  if (status != ST_OK)            { arah = "-";            kecepatan = 0; }
  else if (!SUDAH_KALIBRASI)      { arah = "BELUM KAL";    kecepatan = 0; }
  else if (sAbs < S_DEADBAND)     { arah = "DIAM";         kecepatan = 0; }
  else if (!dalamRentang && BATASI_RENTANG) { arah = "LUAR RENTANG"; kecepatan = 0; }
  else {
    if (dalamRentang) arah = (selisihNorm > 0) ? "MAJU"  : "MUNDUR";
    else              arah = (selisihNorm > 0) ? "MAJU*" : "MUNDUR*";
    kecepatan = kecepatanDariSelisih(sAbs);
    if (!isfinite(kecepatan) || kecepatan < 0) kecepatan = 0;
  }
  debit = debitDariKecepatan(kecepatan);
  if (selisihNorm < 0 && debit > 0) debit = -debit;
  volume += debit * dtNyata / 60.0f;

  if (now - tTampil >= 500) {
    tTampil = now;
    tampilSerial();
    tampilOLED();
    if (status == ST_SUHU_LEBIH && !PAKAI_MOSFET)
      Serial.println("!! SUHU LEBIH: MATIKAN PSU HEATER SEKARANG !!");
  }
}
