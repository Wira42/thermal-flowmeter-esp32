// =============================================================
//  UJI RESPONS STEP  (perintah 's')
//  10 detik aliran awal -> UBAH KERAN -> rekam 90 detik -> hitung t10, t63, t90, ts
//  Include di main.cpp SETELAH variabel & fungsi kalibrasi.
// =============================================================
#pragma once

#define R_N_AWAL   100          // 10 detik (100 ms per sampel)
#define R_N_REKAM  900          // 90 detik
#define R_N_AKHIR  150          // 15 detik terakhir = nilai akhir

enum FaseRespon { R_MATI, R_AWAL, R_REKAM };
FaseRespon faseRespon = R_MATI;
float    rS[R_N_REKAM];
uint32_t rT[R_N_REKAM];         // ms sejak aba-aba ubah keran
int      rN = 0;
double   rJum = 0, rJum2 = 0;
float    rAwal = 0, rDerau = 0;
uint32_t rT0 = 0;

bool responAktif() { return faseRespon != R_MATI; }

// 's' pertama = mulai, 's' lagi = batal
void perintahRespon() {
  if (responAktif()) {
    faseRespon = R_MATI;
    Serial.println(">> Uji respons dibatalkan.");
  } else if (status != ST_OK) {
    Serial.println(">> Status harus OK dulu.");
  } else {
    faseRespon = R_AWAL;
    rN = 0;
    rJum = rJum2 = 0;
    Serial.println(">> UJI RESPONS: jangan ubah keran, merekam kondisi awal 10 detik...");
  }
}

// Cetak t10, t63, t90, waktu tunak. rS boleh berisi S atau kecepatan.
void analisisRespon(const char *nama, float y0, float y1) {
  float t10 = -1, t63 = -1, t90 = -1, ts = 0;
  for (int i = 0; i < R_N_REKAM; i++) {
    float f = (rS[i] - y0) / (y1 - y0);        // 0 = awal, 1 = akhir
    float t = rT[i] / 1000.0f;
    if (t10 < 0 && f >= 0.10f)  t10 = t;
    if (t63 < 0 && f >= 0.632f) t63 = t;
    if (t90 < 0 && f >= 0.90f)  t90 = t;
    if (fabsf(f - 1.0f) > 0.05f) ts = t + 0.1f;
  }
  Serial.printf(">> [%s] awal %.5f -> akhir %.5f\n", nama, y0, y1);
  Serial.printf(">>   t10 (mulai bereaksi) : %.1f s\n", t10);
  Serial.printf(">>   t63 (tau, dari aba2) : %.1f s\n", t63);
  Serial.printf(">>   t90 (waktu respons)  : %.1f s\n", t90);
  Serial.printf(">>   waktu naik t10-t90   : %.1f s\n", t90 - t10);
  Serial.printf(">>   waktu tunak (+-5%%)   : %.1f s\n", ts);
}

void selesaiRespon() {
  faseRespon = R_MATI;

  double a = 0, b = 0;                          // dua paruh jendela akhir
  int paruh = R_N_AKHIR / 2;
  for (int i = 0; i < paruh; i++) {
    a += rS[R_N_REKAM - R_N_AKHIR + i];
    b += rS[R_N_REKAM - paruh + i];
  }
  a /= paruh;
  b /= paruh;
  float akhir = (a + b) / 2;
  float delta = akhir - rAwal;

  // Data mentah untuk grafik di Excel
  Serial.println("RESPON,t_s,S_CperW");
  for (int i = 0; i < R_N_REKAM; i++)
    Serial.printf("RESPON,%.2f,%.5f\n", rT[i] / 1000.0f, rS[i]);

  if (fabsf(delta) < fmaxf(5 * rDerau, 0.001f)) {
    Serial.println(">> GAGAL: perubahan terlalu kecil dibanding derau. Ubah keran lebih besar.");
    return;
  }
  if (fabsf((float)(b - a)) > 0.05f * fabsf(delta))
    Serial.println(">> PERINGATAN: nilai akhir belum tunak, hasil bisa terlalu kecil.");

  analisisRespon("S (C/W)", rAwal, akhir);

  // Versi kecepatan: hanya jika awal & akhir di dalam rentang kalibrasi
  float lo = CAL_S[0] - CAL_TOL, hi = CAL_S[N_CAL - 1] + CAL_TOL;
  if (SUDAH_KALIBRASI && rAwal * akhir > 0 &&
      fabsf(rAwal) >= lo && fabsf(rAwal) <= hi && fabsf(akhir) >= lo && fabsf(akhir) <= hi) {
    for (int i = 0; i < R_N_REKAM; i++)
      rS[i] = kecepatanDariSelisih(fmaxf(fabsf(rS[i]), 0.001f));
    analisisRespon("v (m/s)", kecepatanDariSelisih(fabsf(rAwal)), kecepatanDariSelisih(fabsf(akhir)));
  } else {
    Serial.println(">> Analisis v dilewati (awal/akhir di luar rentang kalibrasi).");
  }
}

// Dipanggil tiap siklus 100 ms
void prosesRespon(uint32_t now) {
  if (faseRespon == R_MATI) return;
  if (status != ST_OK) {
    faseRespon = R_MATI;
    Serial.printf(">> Uji respons dibatalkan: %s\n", teksStatus(status));
    return;
  }
  if (faseRespon == R_AWAL) {
    rJum  += selisihNorm;
    rJum2 += (double)selisihNorm * selisihNorm;
    if (++rN < R_N_AWAL) return;
    rAwal = rJum / rN;
    rDerau = sqrt(fmax(rJum2 / rN - (double)rAwal * rAwal, 0.0));
    faseRespon = R_REKAM;
    rN = 0;
    rT0 = now;
    Serial.println(">> ===== UBAH KERAN SEKARANG, lalu jangan disentuh 90 detik =====");
    return;
  }
  rS[rN] = selisihNorm;
  rT[rN] = now - rT0;
  if (++rN >= R_N_REKAM) selesaiRespon();
}
