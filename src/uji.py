import argparse
import math
import statistics
import sys
import time

PANGKAT_A = -0.9651
PANGKAT_B = 0.00217244
T_KAL = 27.70

BEDA_MIN = 2.0

try:
    import kalibrasi as kal
except ImportError:
    sys.exit("kalibrasi.py tidak ditemukan. Taruh uji.py di folder yang sama dengan kalibrasi.py.")


def s_model(v):
    return PANGKAT_B * v ** PANGKAT_A


def v_dari_s(s):
    return (s / PANGKAT_B) ** (1 / PANGKAT_A) if s > 0 else 0.0


def hitung_alpha(hasil):
    x = [h["t_air"] - T_KAL for h in hasil]
    y = [h["r"] - 1 for h in hasil]
    sxx = sum(i * i for i in x)
    return sum(i * j for i, j in zip(x, y)) / sxx if sxx > 0 else float("nan")


def buat_excel(nama, semua_data, hasil):
    from openpyxl import Workbook
    from openpyxl.chart import ScatterChart, Reference, Series
    from openpyxl.chart.trendline import Trendline
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = Workbook()
    f = Font(name="Arial", size=10)
    fb = Font(name="Arial", size=10, bold=True)
    fbiru = Font(name="Arial", size=10, color="0000FF")
    kuning = PatternFill("solid", start_color="FFFF00")

    ws = wb.active
    ws.title = "Data"
    ws.append(["Titik", "Waktu (s)", "T hulu (C)", "T hilir (C)", "S (C/W)", "Daya (W)", "Status"])
    for titik, data in semua_data:
        for d in data:
            ws.append([titik, d["t"], d["T_hulu"], d["T_hilir"], d["Selisih"], d["P_W"], d["Status"]])
    for row in ws.iter_rows():
        for c in row:
            c.font = fb if c.row == 1 else f
    for col in "ABCDEFG":
        ws.column_dimensions[col].width = 13

    wh = wb.create_sheet("Hasil")
    wh["A1"] = "Uji dua suhu - mencari ALPHA_SUHU"
    wh["A1"].font = Font(name="Arial", size=12, bold=True)
    konst = [("PANGKAT_A", PANGKAT_A), ("PANGKAT_B", PANGKAT_B), ("T_KAL (C)", T_KAL)]
    for i, (k, v) in enumerate(konst, start=3):
        wh.cell(i, 1, k).font = fb
        c = wh.cell(i, 2, v)
        c.font = fbiru
    wh["C3"] = "dari config.h (hasil kalibrasi)"
    wh["C3"].font = f

    kepala = ["Titik", "v acuan (m/s)", "S ukur (C/W)", "T air (C)", "S model (C/W)",
              "r = S ukur / S model", "x = T air - T_KAL", "y = r - 1", "ALPHA titik (per C)",
              "v alat tanpa koreksi", "Galat tanpa (%)", "v alat dengan koreksi", "Galat dengan (%)"]
    r0 = 7
    for j, k in enumerate(kepala, start=1):
        c = wh.cell(r0, j, k)
        c.font = fb
        c.alignment = Alignment(wrap_text=True, vertical="center")
    awal = r0 + 1
    for i, h in enumerate(hasil):
        r = awal + i
        wh.cell(r, 1, h["titik"])
        wh.cell(r, 2, round(h["v_ref"], 5)).font = fbiru
        wh.cell(r, 3, round(h["s"], 5)).font = fbiru
        wh.cell(r, 4, round(h["t_air"], 3)).font = fbiru
        wh.cell(r, 5, f"=$B$4*B{r}^$B$3")
        wh.cell(r, 6, f"=C{r}/E{r}")
        wh.cell(r, 7, f"=D{r}-$B$5")
        wh.cell(r, 8, f"=F{r}-1")
        wh.cell(r, 9, f"=IFERROR(H{r}/G{r},\"\")")
        wh.cell(r, 10, f"=(C{r}/$B$4)^(1/$B$3)")
        wh.cell(r, 11, f"=(J{r}-B{r})/B{r}*100")
        wh.cell(r, 12, f"=((C{r}/(1+$B${awal + len(hasil) + 1}*G{r}))/$B$4)^(1/$B$3)")
        wh.cell(r, 13, f"=(L{r}-B{r})/B{r}*100")
    akhir = awal + len(hasil) - 1
    ra = akhir + 2
    wh.cell(ra, 1, "ALPHA_SUHU").font = fb
    c = wh.cell(ra, 2, f"=SUMPRODUCT(G{awal}:G{akhir},H{awal}:H{akhir})/SUMSQ(G{awal}:G{akhir})")
    c.font = fb
    c.fill = kuning
    wh.cell(ra, 3, "per C  = sum(x*y) / sum(x^2)  (garis lewat titik nol)").font = f
    wh.cell(ra + 1, 1, "Rata-rata |galat| tanpa koreksi (%)").font = f
    wh.cell(ra + 1, 2, f"=SUMPRODUCT(ABS(K{awal}:K{akhir}))/COUNT(K{awal}:K{akhir})")
    wh.cell(ra + 2, 1, "Rata-rata |galat| dengan koreksi (%)").font = f
    wh.cell(ra + 2, 2, f"=SUMPRODUCT(ABS(M{awal}:M{akhir}))/COUNT(M{awal}:M{akhir})")
    wh.cell(ra + 4, 1, "Salin ke config.h:  constexpr float ALPHA_SUHU = <angka kuning>f;").font = f

    for row in wh.iter_rows(min_row=awal, max_row=ra + 2):
        for c in row:
            if c.font != fb and c.font != fbiru:
                c.font = f
    formats = {2: "0.0000", 3: "0.0000", 4: "0.00", 5: "0.0000", 6: "0.0000", 7: "0.00",
               8: "0.0000", 9: "0.0000", 10: "0.0000", 11: "0.0", 12: "0.0000", 13: "0.0"}
    for r in range(awal, akhir + 1):
        for col, fm in formats.items():
            wh.cell(r, col).number_format = fm
    wh.cell(ra, 2).number_format = "0.0000"
    wh.cell(ra + 1, 2).number_format = "0.0"
    wh.cell(ra + 2, 2).number_format = "0.0"
    wh.column_dimensions["A"].width = 34
    for col in "BCDEFGHIJKLM":
        wh.column_dimensions[col].width = 13
    wh.row_dimensions[r0].height = 42

    g = ScatterChart()
    g.title = "Perubahan S vs selisih suhu air"
    g.x_axis.title = "T air - T_KAL (C)"
    g.y_axis.title = "S ukur / S model - 1"
    g.style = 13
    xs = Reference(wh, min_col=7, min_row=awal, max_row=akhir)
    ys = Reference(wh, min_col=8, min_row=awal, max_row=akhir)
    s = Series(ys, xs, title="Titik uji")
    s.marker.symbol = "circle"
    s.marker.size = 7
    s.graphicalProperties.line.noFill = True
    s.trendline = Trendline(trendlineType="linear", intercept=0, dispEq=True, dispRSqr=False)
    g.series.append(s)
    g.roundedCorners = False
    g.legend = None
    g.x_axis.delete = False
    g.y_axis.delete = False
    g.title.overlay = False
    g.height, g.width = 8, 15
    wh.add_chart(g, f"A{ra + 6}")

    wb.save(nama)


def main():
    ap = argparse.ArgumentParser(description="Uji dua suhu -> ALPHA_SUHU")
    ap.add_argument("--port", default=None)
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--titik", type=int, default=3)
    ap.add_argument("--jumlah", type=int, default=40)
    ap.add_argument("--d", type=float, default=22.0, help="diameter dalam pipa (mm)")
    ap.add_argument("--file", default=None)
    a = ap.parse_args()

    if PANGKAT_A == 0 or PANGKAT_B == 0 or T_KAL == 0:
        sys.exit("Isi dulu PANGKAT_A, PANGKAT_B, dan T_KAL di bagian atas uji.py (sama dengan config.h).")

    try:
        import serial
        import openpyxl
    except ImportError:
        sys.exit("Library belum lengkap. Jalankan:  pip install pyserial openpyxl")

    print("PASTIKAN di config.h: ALPHA_SUHU = 0.0f dan sudah 'x' lalu 'o' di awal sesi.")
    print(f"Rumus kalibrasi: S = {PANGKAT_B:.5f} v^{PANGKAT_A:.4f}, T_KAL = {T_KAL:.2f} C\n")

    port = a.port or kal.pilih_port()
    nama = a.file or time.strftime("uji_suhu_%Y%m%d_%H%M.xlsx")
    luas = math.pi * (a.d / 1000) ** 2 / 4

    ser = kal.buka_port(serial, port, a.baud)
    d0 = kal.cek_koneksi(ser)
    print(f"Terhubung ke {port}. Status alat: {d0['Status']}. Suhu air sekarang {d0['T_hulu']:.2f} C "
          f"(beda {d0['T_hulu'] - T_KAL:+.2f} C dari T_KAL)")
    if abs(d0["T_hulu"] - T_KAL) < BEDA_MIN:
        print(f"!! Beda suhu masih di bawah {BEDA_MIN:g} C. ALPHA dari data ini kurang bisa dipercaya.")
    print(f"Rencana: {a.titik} titik x {a.jumlah} data. File: {nama}\n")

    semua_data, hasil = [], []
    titik = 1
    while titik <= a.titik:
        print("=" * 64)
        print(f"TITIK {titik}/{a.titik}  -  atur keran, tunggu stabil & status OK")
        v_ref = kal.minta_kecepatan("  Acuan: kecepatan m/s, atau e <liter> <detik>, atau q = selesai: ", luas)
        if v_ref is None:
            break
        if v_ref <= 0:
            print("  Kecepatan acuan harus > 0.\n")
            continue
        print(f"  Merekam {a.jumlah} data ...")
        data = kal.rekam_titik(ser, a.jumlah)
        if len(data) < 5:
            print("  Data terlalu sedikit. Titik ini diulang.\n")
            continue

        s = statistics.mean(d["Selisih"] for d in data)
        t_air = statistics.mean(d["T_hulu"] for d in data)
        sm = s_model(v_ref)
        r = s / sm
        x = t_air - T_KAL
        print(f"  S ukur {s:.4f} | S model {sm:.4f} | r = {r:.4f} | suhu air {t_air:.2f} C (beda {x:+.2f} C)")
        if abs(x) >= 0.5:
            print(f"  ALPHA titik ini = (r - 1) / beda suhu = {(r - 1) / x:+.4f} per C")
        else:
            print("  Beda suhu < 0,5 C -> titik ini hampir tidak memberi informasi soal ALPHA.")

        pilih = input("  Enter = simpan & lanjut | u = ulangi | q = simpan & selesai: ").strip().lower()
        if pilih == "u":
            print()
            continue
        semua_data.append((titik, data))
        hasil.append({"titik": titik, "v_ref": v_ref, "s": s, "t_air": t_air, "r": r})
        buat_excel(nama, semua_data, hasil)
        print(f"  Tersimpan ke {nama}\n")
        if pilih == "q":
            break
        titik += 1

    ser.close()
    if not hasil:
        print("Tidak ada data yang disimpan.")
        return

    alpha = hitung_alpha(hasil)
    print("=" * 64)
    print(f"{'Titik':>5} {'v acuan':>8} {'T air':>7} {'beda T':>7} {'r':>7} {'galat tanpa':>12} {'galat dengan':>13}")
    for h in hasil:
        x = h["t_air"] - T_KAL
        v0 = v_dari_s(h["s"])
        v1 = v_dari_s(h["s"] / (1 + alpha * x)) if not math.isnan(alpha) else float("nan")
        print(f"{h['titik']:>5} {h['v_ref']:>8.4f} {h['t_air']:>7.2f} {x:>+7.2f} {h['r']:>7.4f} "
              f"{(v0 - h['v_ref']) / h['v_ref'] * 100:>+11.1f}% {(v1 - h['v_ref']) / h['v_ref'] * 100:>+12.1f}%")
    beda = max(abs(h["t_air"] - T_KAL) for h in hasil)
    print(f"\nALPHA_SUHU = {alpha:+.4f} per C  ({alpha * 100:+.2f}% per C)")
    if beda < BEDA_MIN:
        print(f"!! Beda suhu terbesar cuma {beda:.2f} C (< {BEDA_MIN:g} C). Angka ini kurang bisa dipercaya.")
    print("\n--- Salin ke include/config.h ---")
    print(f"constexpr float ALPHA_SUHU = {alpha:.4f}f;")
    print(f"constexpr float T_KAL      = {T_KAL:.2f}f;")
    print(f"\nExcel: {nama}")


if __name__ == "__main__":
    main()
