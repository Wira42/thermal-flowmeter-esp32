# Alat Ukur Aliran Air Metode Kalorimetri (ESP32-S3)

Alat ukur kecepatan dan debit air di dalam pipa tanpa bagian yang bergerak. Sebuah pemanas kecil dipasang di antara dua termistor NTC. Saat air mengalir, panas terbawa ke sisi hilir. Dari selisih suhu kedua NTC, alat menghitung **besar** aliran (kecepatan dan debit) sekaligus **arahnya** (maju, mundur, diam).

Proyek tugas akhir mata kuliah Sistem Sensor, S1 Elektronika dan Instrumentasi, FMIPA Universitas Gadjah Mada.

```
aliran  -->  [ NTC hulu ]   [ PEMANAS ]   [ NTC hilir ]  -->
                 A0                            A1
```

## Daftar isi

- [Prinsip kerja](#prinsip-kerja)
- [Perangkat keras](#perangkat-keras)
- [Struktur folder](#struktur-folder)
- [Memasang firmware](#memasang-firmware)
- [Konfigurasi (`include/config.h`)](#konfigurasi-includeconfigh)
- [Perintah Serial Monitor](#perintah-serial-monitor)
- [Tampilan dan status](#tampilan-dan-status)
- [Alur kalibrasi](#alur-kalibrasi)
- [Hasil kalibrasi saat ini](#hasil-kalibrasi-saat-ini)
- [Batasan](#batasan)

## Prinsip kerja

Setiap 100 ms firmware menjalankan langkah berikut:

1. Kedua NTC dibaca beberapa kali lewat ADS1115, dirata-rata, lalu diubah ke °C dengan persamaan Beta.
2. Pembacaan dikoreksi dengan kalibrasi termometer: `T = (T_baca − INTERCEPT) / SLOPE`, ditambah offset `o` untuk NTC hilir.
3. Selisih suhu `ΔT = T_hilir − T_hulu` difilter.
4. Besaran ukur utama adalah **S = ΔT / P** (°C per watt), dengan P daya pemanas yang diukur INA219. Karena dibagi daya, hasil tidak bergantung pada daya pemanas yang sedikit berubah, dan tidak perlu titik nol saat air diam.
5. S dikompensasi suhu air (opsional), lalu dikurangi geseran kalibrasi satu titik `k`.
6. Kecepatan `v` (m/s) dihitung dari S dengan model kalibrasi (tabel, logaritma, polinomial, atau pangkat). Debit dihitung dari `Q = v × A`, dengan A luas penampang dalam pipa.

Tanda S menunjukkan arah aliran: positif berarti **MAJU**, negatif berarti **MUNDUR**, dan |S| di bawah ambang berarti **DIAM**.

S **turun** saat aliran makin deras. Air panas dari pemanas makin cepat tercampur sebelum sampai ke NTC hilir.

## Perangkat keras

| Komponen | Keterangan |
|---|---|
| ESP32-S3 DevKitC-1 | Mikrokontroler. Serial lewat port UART (`ARDUINO_USB_CDC_ON_BOOT=0`) |
| ADS1115 (0x48) | ADC 16-bit untuk kedua NTC |
| INA219 (0x40) | Mengukur tegangan, arus, dan daya pemanas (*high-side*) |
| OLED SSD1306 0,96" (0x3C) | Menampilkan debit, kecepatan, suhu, dan daya |
| 2 × NTC 10K B3950 | Sensor suhu hulu dan hilir, masing-masing dengan resistor seri 10 kΩ |
| Pemanas *cartridge* ±4,3 Ω | Dicatu PSU 5 V, sekitar 5,8 W |
| Pipa PVC Ø dalam 22 mm | Mendatar dan selalu penuh air. Ujung keluaran dibuat lebih tinggi dari bagian sensor |
| Flowmeter ZJ-S201 (opsional) | Pembanding debit, aktif jika `PAKAI_FLOW_REF 1` |

### Sambungan pin

| Dari | Ke |
|---|---|
| SDA / SCL (ADS1115, INA219, OLED) | GPIO8 / GPIO9 |
| VCC / VDD semua modul | 3V3 |
| ADS1115 ADDR | GND |
| ADS1115 A0 / A1 / A2 | NTC hulu / NTC hilir / 3V3 (acuan rasio) |
| Tiap NTC | 3V3 → 10 kΩ → titik ukur (A0/A1) → NTC → GND |
| PSU (+) → INA219 VIN+, INA219 VIN− → pemanas → PSU (−) | Jalur pemanas |
| PSU (−) | GND ESP32 (**ground bersama wajib**) |
| ZJ-S201 kuning (opsional) | Pembagi tegangan 3 × 100 kΩ → GPIO4 |
| Gate MOSFET (opsional) | GPIO5, hanya jika `PAKAI_MOSFET 1` |

> Jangan nyalakan pemanas saat pipa kosong.

## Struktur folder

```
alat_aliran_s3/
├── platformio.ini        Board ESP32-S3, library, port upload
├── include/
│   └── config.h          Semua pengaturan dan angka kalibrasi
├── src/
│   ├── main.cpp          Firmware alat
│   ├── kalibrasi.py      Merekam S vs kecepatan acuan → Excel + angka untuk config.h
│   └── uji.py            Uji dua suhu air → ALPHA_SUHU (kompensasi suhu)
├── verifikasi.py         Uji akurasi di debit baru → Excel
└── *.xlsx                Data hasil rekaman (kalibrasi, verifikasi)
```

PlatformIO hanya meng-compile file C/C++ di `src/`, jadi script Python di folder itu tidak ikut di-compile.

## Memasang firmware

1. Pasang [VS Code](https://code.visualstudio.com/) dan ekstensi PlatformIO IDE.
2. Buka folder `alat_aliran_s3` di VS Code.
3. Sesuaikan `upload_port` dan `monitor_port` di `platformio.ini` (bawaan `COM15`) dengan port board.
4. Klik **Upload**, lalu **Serial Monitor** (115200 baud).

Library (Adafruit ADS1X15, INA219, SSD1306, GFX) diunduh otomatis oleh PlatformIO.

Untuk script Python:

```bash
pip install pyserial openpyxl
```

## Konfigurasi (`include/config.h`)

Semua pengaturan ada di satu file ini. Pengaturan yang paling sering diubah:

| Nama | Nilai sekarang | Arti |
|---|---|---|
| `PAKAI_MOSFET` | `0` | `0` = pemanas langsung dari PSU. `1` = lewat MOSFET di GPIO5, daya dijaga sama dengan `P_SET` |
| `PAKAI_INA219` | `1` | Ukur daya pemanas. **Wajib 1** agar S benar |
| `PAKAI_FLOW_REF` | `0` | `1` jika ZJ-S201 disambung ke GPIO4 |
| `MODE_SERIAL` | `1` | `0` = teks ringkas untuk dibaca manusia. `1` = CSV untuk script Python |
| `D_PIPA_MM` | `22.0` | Diameter dalam pipa (mm) |
| `R_HEATER` | `4.3` | Resistansi pemanas (Ω) |
| `DAYA_NOMINAL` | `0.0` | Daya acuan untuk cek `DAYA TDK SESUAI`. `0` = otomatis, diambil saat pemanasan selesai |
| `DAYA_TOL` | `0.25` | Toleransi perubahan daya (±25%) |
| `V_NOMINAL` | `5.0` | Tegangan PSU, hanya dipakai jika `PAKAI_INA219 0` |
| `T_MAX` | `50.0` | Batas suhu NTC (°C) sebelum status `SUHU LEBIH!` |
| `WARMUP_MS` | `60000` | Waktu pemanasan sebelum alat mengukur (ms) |
| `SLOPE_*`, `INTERCEPT_*` | lihat file | Kalibrasi termometer tiap NTC: `Pembacaan = SLOPE × T_ref + INTERCEPT` |
| `S_DEADBAND` | `0.002` | \|S\| (°C/W) di bawah nilai ini dianggap DIAM |
| `N_RATA_NTC` | `6` | Jumlah pembacaan tiap NTC per siklus (maks. 6 agar siklus tetap 100 ms) |
| `ALPHA_SELISIH` | `0.1` | Kekuatan filter selisih suhu (0,1 ≈ 1 s; 0,05 ≈ 2 s; 0,02 ≈ 5 s) |
| `SUDAH_KALIBRASI` | `1` | `0` = belum ada kalibrasi, sehingga kecepatan dan debit = 0 (S tetap terbaca) |
| `METODE_KALIBRASI` | `3` | `0` tabel, `1` logaritma, `2` polinomial, `3` pangkat |
| `CAL_S`, `CAL_Q`, `N_CAL` | lihat file | Tabel titik kalibrasi. `CAL_S` urut naik (°C/W), `CAL_Q` debit (L/menit). Juga menentukan batas rentang |
| `CAL_TOL` | `0.0005` | Toleransi batas rentang (°C/W) |
| `BATASI_RENTANG` | `0` | `1` = di luar rentang kalibrasi tampil `LUAR RENTANG`. `0` = tetap dihitung dengan tanda `*` |
| `PANGKAT_A/B`, `LOG_A/B`, `POLI_A/B/C` | lihat file | Koefisien model dari `kalibrasi.py` |
| `ALPHA_SUHU`, `T_KAL` | `0.0`, `27.70` | Kompensasi suhu air: `S / (1 + ALPHA × (T_air − T_KAL))`. Biarkan 0 sampai diuji dengan `uji.py` |
| `ZJ_SLOPE`, `ZJ_INTERCEPT` | `1.0832`, `0.0104` | Kalibrasi ZJ-S201: `Q_sensor = ZJ_SLOPE × Q_acuan + ZJ_INTERCEPT` |

Model kalibrasi, dengan v dalam m/s dan S dalam °C/W:

| Metode | Persamaan |
|---|---|
| Logaritma | `S = −LOG_B · ln(v) + LOG_A` |
| Polinomial | `S = POLI_A · v² + POLI_B · v + POLI_C` |
| Pangkat | `S = PANGKAT_B · v^PANGKAT_A` |

## Perintah Serial Monitor

Ketik perintah lalu tekan Enter:

| Perintah | Fungsi |
|---|---|
| `?` | Tampilkan semua pengaturan dan kalibrasi |
| `o` | **Nol NTC.** Pemanas MATI, air diam, lalu rata-rata selisih selama 10 detik. Lakukan di awal setiap sesi |
| `k <v>` | **Kalibrasi satu titik.** Air mengalir pada kecepatan acuan v (m/s), contoh `k 0.0438`. Rata-rata 20 detik untuk menggeser kurva |
| `r` | Reset total volume |
| `x` | Hapus kalibrasi tersimpan (`o` dan `k`) |
| `h` / `t` | Pemanas ON/OFF, tes pemanas 10 detik (hanya `PAKAI_MOSFET 1`) |

Nilai `o` dan `k` tersimpan di flash, jadi tidak hilang saat upload ulang atau mati listrik.

### Format keluaran CSV (`MODE_SERIAL 1`)

```
ms,T_hulu,T_hilir,Selisih,P_W,V_baterai,Debit_Lmin,v_ms,Arah,Q_ref,Vol_L,Status
```

- **`Selisih` berisi S (°C/W)**, bukan ΔT.
- `V_baterai` adalah tegangan sumber pemanas yang terbaca INA219.

## Tampilan dan status

Baris atas OLED menampilkan arah (saat status OK) atau status alat, serta daya pemanas.

| Tampilan | Arti |
|---|---|
| `MAJU` / `MUNDUR` / `DIAM` | Alat mengukur normal |
| `MAJU*` / `MUNDUR*` | Di luar rentang kalibrasi (`BATASI_RENTANG 0`), nilainya ekstrapolasi dan belum teruji |
| `LUAR RENTANG` | Di luar rentang kalibrasi (`BATASI_RENTANG 1`), kecepatan dan debit = 0 |
| `BELUM KAL` | `SUDAH_KALIBRASI 0` |
| `PEMANASAN` | Pemanas baru menyala, tunggu `WARMUP_MS` |
| `HEATER OFF` | Daya pemanas di bawah 0,3 W |
| `DAYA TDK SESUAI` | Daya berubah lebih dari `DAYA_TOL` dari daya acuan sesi. Cek kabel dan PSU |
| `SUHU LEBIH!` | NTC di atas `T_MAX`. **Matikan PSU pemanas** |
| `SENSOR ERROR` | ADS1115 atau INA219 tidak terbaca, atau NTC putus |
| `KALIBRASI o` / `KALIBRASI k` | Sedang merata-rata untuk perintah `o` / `k` |
| `SUMBER 0V`, `HEATER NO ARUS`, `TES HEATER` | Hanya di mode MOSFET |

## Alur kalibrasi

Semua script Python membaca data CSV dari alat. Sebelum menjalankannya, atur `MODE_SERIAL 1`, upload, lalu **tutup Serial Monitor PlatformIO** (port tidak bisa dipakai dua program sekaligus).

### 1. Kalibrasi termometer NTC

Bandingkan kedua NTC dengan termometer acuan di beberapa suhu air. Masukkan hasil regresinya ke `SLOPE_HULU`, `INTERCEPT_HULU`, `SLOPE_HILIR`, dan `INTERCEPT_HILIR`.

### 2. Nol NTC (`o`), setiap sesi

Pipa penuh, air diam, pemanas MATI, tunggu sekitar 2 menit, lalu ketik `o`.

### 3. Kalibrasi kecepatan: `src/kalibrasi.py`

```bash
python src/kalibrasi.py --port COM15
```

Opsi: `--titik 7` (jumlah titik), `--jumlah 40` (data per titik, 1 data = 0,5 s), `--d 22` (diameter pipa, mm), `--file nama.xlsx`.

Untuk setiap titik:
1. Atur keran dan tunggu sampai status alat OK.
2. Masukkan acuan, bisa kecepatan dalam m/s (untuk pipa 22 mm, v = Q (L/menit) × 0,04385), atau `e <liter> <detik>` dari pengukuran wadah, misalnya `e 1.5 45` untuk botol 1,5 L yang penuh dalam 45 detik.
3. Script merekam data berstatus OK.
4. Pilih Enter (simpan dan lanjut), `u` (ulangi titik), atau `q` (simpan dan selesai).

Hasilnya:
- File Excel berisi sheet **Data** (data mentah) dan **Ringkasan** (per titik, galat, R², 2 grafik).
- Di layar tercetak koefisien model pangkat, logaritma, dan polinomial, serta tabel `CAL_S`/`CAL_Q`, siap disalin ke `config.h`.
- Pilih model dengan R² terbesar di `METODE_KALIBRASI`, set `SUDAH_KALIBRASI 1`, lalu upload ulang.

Rekam titik berurutan dari debit kecil ke besar dalam satu sesi, dengan daya pemanas tetap.

### 4. Verifikasi akurasi: `verifikasi.py`

```bash
python verifikasi.py --port COM15 --titik 5 --jumlah 40
```

- **Sebelum menjalankan,** pastikan konstanta di bagian atas `verifikasi.py` (`D_PIPA_MM`, `PANGKAT_A/B`, `POLI_A/B/C`, `CAL_DT`, `CAL_Q`) sama dengan `config.h`. Saat ini sudah diisi dengan kalibrasi 2 Des. Setiap kali kalibrasi diulang, perbarui keduanya.
- Ukur di debit **baru**, bukan titik kalibrasi. Acuannya bisa kecepatan (m/s) atau volume ember (L) + waktu isi (s).
- Hasilnya file Excel dengan sheet **Verifikasi**, berisi galat tiap metode (alat, pangkat, polinomial, tabel), rata-rata galat mutlak, galat maksimum, bias, dan grafik.

### 5. Kompensasi suhu air (opsional): `src/uji.py`

Script ini mencari `ALPHA_SUHU` dari pengukuran pada suhu air yang berbeda dari `T_KAL`, minimal 2 °C, lebih baik 3–5 °C.

1. Di `config.h`, set `ALPHA_SUHU = 0.0f`.
2. Pastikan `PANGKAT_A`, `PANGKAT_B`, dan `T_KAL` di bagian atas `src/uji.py` sama dengan `config.h`. Saat ini sudah diisi dengan kalibrasi 2 Des.
3. Jalankan:

   ```bash
   python src/uji.py --port COM15
   ```

Untuk tiap titik, acuannya bisa kecepatan (m/s) atau `e <liter> <detik>`. Script menghitung `ALPHA_SUHU = Σ(x·y) / Σx²`, dengan `x = T_air − T_KAL` dan `y = S_ukur / S_model − 1`, lalu mencetak baris yang bisa langsung disalin ke `config.h`.

## Hasil kalibrasi saat ini

Kalibrasi 2 Desember 2026: daya pemanas 5,78 W, suhu air rata-rata 27,7 °C.

| Besaran | Nilai |
|---|---|
| Rentang kalibrasi | 0,049–0,088 m/s (1,12–2,02 L/menit), 4 titik |
| Model aktif | Pangkat: `S = 0,00217244 · v^−0,9651` (R² 0,999) |
| Kalibrasi termometer NTC | R² 0,9998 |
| Kalibrasi ZJ-S201 | `Q_sensor = 1,0832 · Q_acuan + 0,0104` (R² 0,9969) |

## Batasan

- **Di atas ±2 L/menit nilai S hampir datar,** lalu sedikit naik lagi sekitar 3,4 L/menit. Aliran di atas ±2 L/menit akan terbaca sekitar 2 L/menit.
- **Kalibrasi hanya berlaku** untuk posisi sensor, tegangan PSU, dan fluida saat kalibrasi. Kalau sensor dipasang ulang atau PSU diganti, ulangi kalibrasi.
- **Pipa harus selalu penuh air.** Firmware tidak mendeteksi pipa kosong.
- **Kalibrasi dilakukan untuk aliran maju.** Pembacaan aliran mundur hanya menunjukkan arah, dan besarnya belum terverifikasi.
- **Respons tidak instan.** Pembacaan butuh beberapa detik untuk stabil setelah debit berubah.
