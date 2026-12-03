import argparse
import math
import statistics
import sys
import time

KOLOM = ["ms", "T_hulu", "T_hilir", "Selisih", "P_W", "V_baterai",
         "Debit_Lmin", "v_ms", "Arah", "Q_ref", "Vol_L", "Status"]
TEKS = ("Arah", "Status")


def parse_baris(baris):
    bagian = baris.strip().split(",")
    if len(bagian) != len(KOLOM):
        return None
    try:
        d = dict(zip(KOLOM, bagian))
        for k in KOLOM:
            if k not in TEKS:
                d[k] = float(d[k])
        return d
    except ValueError:
        return None


def pilih_port():
    from serial.tools import list_ports
    daftar = sorted(list_ports.comports(), key=lambda p: p.device)
    if not daftar:
        sys.exit("Tidak ada port COM terdeteksi. Colokkan ESP32 lalu jalankan lagi.")
    print("Port yang terdeteksi:")
    for i, p in enumerate(daftar, start=1):
        print(f"  {i}. {p.device}  - {p.description}")
    while True:
        s = input(f"Pilih nomor (1-{len(daftar)}) atau ketik nama port (mis. COM15): ").strip()
        if s.isdigit() and 1 <= int(s) <= len(daftar):
            return daftar[int(s) - 1].device
        if s.upper().startswith("COM") or s.startswith("/dev/"):
            return s
        print("  Pilihan tidak dikenal.")


def buka_port(serial, port, baud):
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, baud, 1
    ser.dtr = False
    ser.rts = False
    try:
        ser.open()
    except serial.SerialException as e:
        sys.exit(f"Port {port} tidak bisa dibuka: {e}\n"
                 "-> Tutup Serial Monitor PlatformIO, dan pastikan nama port benar.")
    return ser


def cek_koneksi(ser):
    print("Menunggu data dari alat ...")
    t0, semua = time.time(), []
    while time.time() - t0 < 8:
        b = ser.readline().decode(errors="ignore").strip()
        if not b:
            continue
        semua.append(b)
        d = parse_baris(b)
        if d:
            return d
    print("\n!! Data dari alat tidak dikenali.")
    if not semua:
        print("   Tidak ada data sama sekali: cek port (colokan USB yang benar), firmware sudah di-upload,")
        print("   atau tekan tombol RST di board lalu jalankan lagi.")
    elif any("Hulu" in b and "|" in b for b in semua):
        print("   Alat masih MODE_SERIAL 0. Ubah config.h -> #define MODE_SERIAL 1, upload, jalankan lagi.")
    else:
        print("   Contoh baris yang diterima:")
        for b in semua[-5:]:
            print("     " + b)
    sys.exit(1)


def rekam_titik(ser, jumlah):
    ser.reset_input_buffer()
    data, t0, t_ok, status_terakhir = [], time.time(), time.time(), "-"
    while len(data) < jumlah:
        d = parse_baris(ser.readline().decode(errors="ignore"))
        if not d:
            if time.time() - t_ok > 15:
                print(f"\n  Tidak ada data OK selama 15 detik (status terakhir: {status_terakhir}).")
                return data
            continue
        status_terakhir = d["Status"]
        if d["Status"] != "OK":
            if time.time() - t_ok > 15:
                print(f"\n  Status alat bukan OK selama 15 detik: {status_terakhir}.")
                return data
            continue
        t_ok = time.time()
        d["t"] = round(time.time() - t0, 1)
        data.append(d)
        print(f"\r  {len(data):2d}/{jumlah}  S {d['Selisih']:+.4f} C/W | debit {d['Debit_Lmin']:.3f} L/menit | "
              f"v {d['v_ms']:.4f} m/s | {d['Arah']:<6}", end="", flush=True)
    print()
    return data


def ringkas(titik, v_ref, q_ref, data):
    dt = [d["Selisih"] for d in data]
    v = [d["v_ms"] for d in data]
    return {
        "titik": titik, "v_ref": v_ref, "q_ref": q_ref, "n": len(data),
        "dt": statistics.mean(dt), "dt_sd": statistics.stdev(dt) if len(dt) > 1 else 0,
        "q": statistics.mean(d["Debit_Lmin"] for d in data),
        "v": statistics.mean(v), "v_sd": statistics.stdev(v) if len(v) > 1 else 0,
        "p": statistics.mean(d["P_W"] for d in data),
        "t_air": statistics.mean(d["T_hulu"] for d in data),
    }


def usulan_cal(hasil):
    pts = sorted((r["q_ref"], abs(r["dt"])) for r in hasil)
    if len(pts) < 3:
        return None
    i_puncak = max(range(len(pts)), key=lambda i: pts[i][1])
    turun = pts[i_puncak:]
    naik = pts[:i_puncak + 1]
    if len(turun) >= len(naik):
        arah, cabang, dibuang = "turun", [], []
        for q, dt in turun:
            if not cabang or dt < cabang[-1][1] - 1e-4:
                cabang.append((q, dt))
            else:
                dibuang.append(q)
    else:
        arah, cabang, dibuang = "naik", [], []
        for q, dt in naik:
            if not cabang or dt > cabang[-1][1] + 1e-4:
                cabang.append((q, dt))
            else:
                dibuang.append(q)
    cabang.sort(key=lambda p: p[1])
    return {"arah": arah, "q_puncak": pts[i_puncak][0],
            "dt_tab": [p[1] for p in cabang], "q_tab": [p[0] for p in cabang],
            "dibuang": dibuang}


def regresi_linear(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    a = sxy / sxx
    b = my - a * mx
    ss_tot = sum((yi - my) ** 2 for yi in y)
    ss_res = sum((yi - (a * xi + b)) ** 2 for xi, yi in zip(x, y))
    return a, b, (1 - ss_res / ss_tot) if ss_tot > 0 else 1.0


def regresi_kuadrat(x, y):
    s = [sum(xi ** k for xi in x) for k in range(5)]
    t = [sum(yi * xi ** k for xi, yi in zip(x, y)) for k in range(3)]
    m = [[s[4], s[3], s[2], t[2]], [s[3], s[2], s[1], t[1]], [s[2], s[1], s[0], t[0]]]
    for i in range(3):
        p = max(range(i, 3), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(3):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [m[r][k] - f * m[i][k] for k in range(4)]
    a, b, c = (m[i][3] / m[i][i] for i in range(3))
    my = sum(y) / len(y)
    ss_tot = sum((yi - my) ** 2 for yi in y)
    ss_res = sum((yi - (a * xi * xi + b * xi + c)) ** 2 for xi, yi in zip(x, y))
    return a, b, c, (1 - ss_res / ss_tot) if ss_tot > 0 else 1.0


def buat_excel(nama, semua_data, hasil, d_mm):
    from openpyxl import Workbook
    from openpyxl.chart import ScatterChart, Reference, Series
    from openpyxl.chart.trendline import Trendline
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = Workbook()
    tebal = Font(bold=True)
    kepala_isi = PatternFill("solid", fgColor="DDEBF7")
    input_isi = PatternFill("solid", fgColor="FFF2CC")

    def gaya_kepala(ws, tinggi=45):
        for c in ws[1]:
            c.font, c.fill = tebal, kepala_isi
            c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        ws.row_dimensions[1].height = tinggi
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "Data"
    ws.append(["Titik", "No", "Waktu (s)", "T hulu (C)", "T hilir (C)", "S (C/W)",
               "Daya heater (W)", "Debit alat (L/menit)", "Kecepatan alat (m/s)", "Arah"])
    for titik, data in semua_data:
        for i, d in enumerate(data, start=1):
            ws.append([titik, i, d["t"], d["T_hulu"], d["T_hilir"], d["Selisih"],
                       d["P_W"], d["Debit_Lmin"], d["v_ms"], d["Arah"]])
    gaya_kepala(ws, 32)
    for kol, w in zip("ABCDEFGHIJ", [7, 6, 10, 11, 11, 10, 13, 15, 15, 9]):
        ws.column_dimensions[kol].width = w

    wr = wb.create_sheet("Ringkasan")
    wr.append(["Titik", "v acuan (m/s)", "Q acuan (L/menit)", "Jumlah data",
               "S rata-rata (C/W)", "Simpangan S (C/W)", "Debit alat (L/menit)",
               "v alat (m/s)", "Simpangan v (m/s)", "Galat v (%)",
               "Daya heater (W)", "Suhu air (C)"])
    n = len(hasil)
    akhir = n + 1
    sel_d = f"$B${akhir + 3}"
    for i, r in enumerate(hasil, start=2):
        wr.append([r["titik"], r["v_ref"], None, r["n"], round(r["dt"], 4), round(r["dt_sd"], 4),
                   round(r["q"], 4), round(r["v"], 5), round(r["v_sd"], 5), None,
                   round(r["p"], 3), round(r["t_air"], 2)])
        wr[f"C{i}"] = f"=B{i}*PI()*({sel_d}/1000)^2/4*60000"
        wr[f"J{i}"] = f"=IF(B{i}>0,(H{i}-B{i})/B{i}*100,\"-\")"
        wr[f"B{i}"].fill = input_isi
        wr[f"C{i}"].number_format = "0.000"
        wr[f"J{i}"].number_format = "+0.0;-0.0"
    gaya_kepala(wr)
    for kol in "ABCDEFGHIJKL":
        wr.column_dimensions[kol].width = 13
    wr.column_dimensions["A"].width = 26

    b = akhir + 3
    baris = [
        ("Diameter dalam pipa (mm)", d_mm, "0.0"),
        ("Rata-rata galat mutlak v (%)",
         f"=SUMPRODUCT(ABS((H2:H{akhir}-B2:B{akhir})/B2:B{akhir}))/COUNTIF(B2:B{akhir},\">0\")*100"
         if all(r["v_ref"] > 0 for r in hasil) else "isi manual (ada v acuan = 0)", "0.0"),
        ("R kuadrat v alat vs v acuan", f"=RSQ(H2:H{akhir},B2:B{akhir})", "0.0000"),
        ("Slope v alat vs v acuan", f"=SLOPE(H2:H{akhir},B2:B{akhir})", "0.0000"),
    ]
    for j, (label, isi, fmt) in enumerate(baris):
        wr[f"A{b + j}"] = label
        wr[f"A{b + j}"].font = tebal
        wr[f"B{b + j}"] = isi
        wr[f"B{b + j}"].number_format = fmt
    wr[f"B{b}"].fill = input_isi
    wr[f"A{b + 5}"] = "Kuning = boleh diedit (v acuan, diameter). Rumus lain ikut berubah."

    g1 = ScatterChart()
    g1.title = "S (dT per watt) vs kecepatan acuan"
    g1.x_axis.title = "v acuan (m/s)"
    g1.y_axis.title = "S (C/W)"
    g1.style = 13
    g1.scatterStyle = "marker"
    s1 = Series(Reference(wr, min_col=5, min_row=2, max_row=akhir),
                Reference(wr, min_col=2, min_row=2, max_row=akhir), title="S rata-rata")
    s1.marker.symbol = "circle"
    s1.marker.size = 8
    s1.marker.graphicalProperties.solidFill = "1F5FA8"
    s1.marker.graphicalProperties.line.solidFill = "1F5FA8"
    s1.graphicalProperties.line.noFill = True
    s1.trendline = Trendline(trendlineType="power", dispRSqr=True, dispEq=True)
    g1.series.append(s1)
    g1.legend = None
    g1.x_axis.delete = False
    g1.y_axis.delete = False
    g1.width, g1.height = 16, 9
    wr.add_chart(g1, f"A{b + 7}")

    g2 = ScatterChart()
    g2.title = "Kecepatan terbaca alat vs acuan"
    g2.x_axis.title = "v acuan (m/s)"
    g2.y_axis.title = "v alat (m/s)"
    g2.style = 13
    x = Reference(wr, min_col=2, min_row=2, max_row=akhir)
    ideal = Series(Reference(wr, min_col=2, min_row=2, max_row=akhir), x, title="Ideal (alat = acuan)")
    ideal.marker.symbol = "none"
    ideal.graphicalProperties.line.solidFill = "999999"
    ideal.graphicalProperties.line.dashStyle = "dash"
    ukur = Series(Reference(wr, min_col=8, min_row=2, max_row=akhir), x, title="Hasil alat")
    ukur.marker.symbol = "circle"
    ukur.marker.size = 8
    ukur.marker.graphicalProperties.solidFill = "C0392B"
    ukur.marker.graphicalProperties.line.solidFill = "C0392B"
    ukur.graphicalProperties.line.noFill = True
    ukur.trendline = Trendline(trendlineType="linear", dispRSqr=True, dispEq=True)
    g2.series.append(ideal)
    g2.series.append(ukur)
    g2.x_axis.delete = False
    g2.y_axis.delete = False
    g2.width, g2.height = 16, 9
    wr.add_chart(g2, f"F{b + 7}")

    wb.save(nama)


def minta_kecepatan(teks, luas=None):
    while True:
        s = input(teks).strip().replace(",", ".")
        if s.lower() == "q":
            return None
        bagian = s.split()
        try:
            if bagian and bagian[0].lower() == "e":
                if luas is None or len(bagian) != 3:
                    raise ValueError
                liter, detik = float(bagian[1]), float(bagian[2])
                if liter <= 0 or detik <= 0:
                    raise ValueError
                q = liter / detik * 60
                v = q / (luas * 60000)
                print(f"  -> debit acuan {q:.3f} L/menit = {v:.4f} m/s")
                return v
            v = float(s)
            if v >= 0:
                return v
        except ValueError:
            pass
        if luas is None:
            print("  Masukkan angka >= 0 dalam m/s (contoh 0.05), atau q untuk selesai.")
        else:
            print("  Masukkan kecepatan dalam m/s (contoh 0.05), atau e <liter> <detik> (contoh e 1.5 45),"
                  " atau q untuk selesai.")


def main():
    ap = argparse.ArgumentParser(description="Rekam debit & kecepatan air ke Excel")
    ap.add_argument("--port", default=None)
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--titik", type=int, default=7)
    ap.add_argument("--jumlah", type=int, default=40)
    ap.add_argument("--d", type=float, default=22.0, help="diameter dalam pipa (mm)")
    ap.add_argument("--file", default=None)
    a = ap.parse_args()

    try:
        import serial
        import openpyxl
    except ImportError:
        sys.exit("Library belum lengkap. Jalankan:  pip install pyserial openpyxl")

    port = a.port or pilih_port()
    nama = a.file or time.strftime("data_kecepatan_%Y%m%d_%H%M.xlsx")
    luas = math.pi * (a.d / 1000) ** 2 / 4

    ser = buka_port(serial, port, a.baud)
    d0 = cek_koneksi(ser)
    print(f"Terhubung ke {port}. Status alat sekarang: {d0['Status']}")
    print(f"Rencana: {a.titik} titik x {a.jumlah} data, pipa {a.d:g} mm. File: {nama}\n")

    semua_data, hasil = [], []
    titik = 1
    while titik <= a.titik:
        print("=" * 64)
        print(f"TITIK {titik}/{a.titik}  -  atur keran, tunggu aliran stabil & status OK")
        v_ref = minta_kecepatan("  Kecepatan acuan (m/s), atau e <liter> <detik>, atau q = selesai: ", luas)
        if v_ref is None:
            break
        q_ref = v_ref * luas * 60000
        print(f"  -> debit acuan {q_ref:.3f} L/menit. Merekam {a.jumlah} data ...")

        data = rekam_titik(ser, a.jumlah)
        if len(data) < 5:
            print("  Data terlalu sedikit. Titik ini diulang.\n")
            continue

        r = ringkas(titik, v_ref, q_ref, data)
        galat = (r["v"] - v_ref) / v_ref * 100 if v_ref > 0 else float("nan")
        print(f"  Ringkasan: S {r['dt']:+.4f} C/W (+-{r['dt_sd']:.4f}) | debit alat {r['q']:.3f} L/menit | "
              f"v alat {r['v']:.4f} m/s | galat {galat:+.1f} %")
        print(f"             daya heater {r['p']:.2f} W | suhu air {r['t_air']:.2f} C")
        if hasil:
            p0 = hasil[0]["p"]
            if p0 > 0 and abs(r["p"] - p0) / p0 > 0.10:
                print(f"  ! Daya heater berubah {(r['p'] - p0) / p0 * 100:+.0f}% dari titik pertama "
                      f"({p0:.2f} W). Cek PSU sebelum lanjut.")

        pilih = input("  Enter = simpan & lanjut | u = ulangi titik ini | q = simpan & selesai: ").strip().lower()
        if pilih == "u":
            print()
            continue
        semua_data.append((titik, data))
        hasil.append(r)
        buat_excel(nama, semua_data, hasil, a.d)
        print(f"  Tersimpan ke {nama}\n")
        if pilih == "q":
            break
        titik += 1

    ser.close()
    if not hasil:
        print("Tidak ada data yang disimpan.")
        return

    print("=" * 64)
    print(f"Selesai: {len(hasil)} titik tersimpan di {nama}")
    daya = [r["p"] for r in hasil]
    suhu = [r["t_air"] for r in hasil]
    print(f"Daya heater {min(daya):.2f} - {max(daya):.2f} W | suhu air {min(suhu):.2f} - {max(suhu):.2f} C")

    cal = usulan_cal(hasil)
    if not cal:
        print("Titik terlalu sedikit untuk membuat persamaan (minimal 3).")
        return

    luas = math.pi * (a.d / 1000) ** 2 / 4
    v_pakai = [q / (luas * 60000) for q in cal["q_tab"]]
    dt_pakai = cal["dt_tab"]
    print(f"\nKurva S {cal['arah'].upper()} saat aliran naik. S terbesar pada {cal['q_puncak']:.3f} L/menit.")
    if cal["dibuang"]:
        print("Titik dibuang (melawan arah kurva), debit L/menit: "
              + ", ".join(f"{q:.3f}" for q in cal["dibuang"]))
    print(f"Rentang kalibrasi: {min(cal['q_tab']):.3f} - {max(cal['q_tab']):.3f} L/menit "
          f"({min(v_pakai):.4f} - {max(v_pakai):.4f} m/s), {len(v_pakai)} titik")

    print("\n--- Salin ke include/config.h ---\n")
    print(f"constexpr int   N_CAL = {len(dt_pakai)};")
    print("constexpr float CAL_S[N_CAL] = {" + ", ".join(f"{v:.4f}f" for v in dt_pakai) + "};")
    print("constexpr float CAL_Q[N_CAL] = {" + ", ".join(f"{v:.3f}f" for v in cal["q_tab"]) + "};")
    if len(v_pakai) >= 2 and min(v_pakai) > 0 and min(dt_pakai) > 0:
        ka, kb, kr2 = regresi_linear([math.log(v) for v in v_pakai], [math.log(x) for x in dt_pakai])
        print(f"\n// Pangkat: S = {math.exp(kb):.5f} v^{ka:.4f}   (R2 = {kr2:.3f}, skala log)")
        print(f"constexpr float PANGKAT_A = {ka:.4f}f;")
        print(f"constexpr float PANGKAT_B = {math.exp(kb):.5f}f;")

    if len(v_pakai) >= 2 and min(v_pakai) > 0:
        la, lb, lr2 = regresi_linear([math.log(v) for v in v_pakai], dt_pakai)
        print(f"\n// Logaritma: S = {la:.4f} ln(v) + {lb:.4f}   (R2 = {lr2:.3f})")
        print(f"constexpr float LOG_A  = {lb:.4f}f;")
        print(f"constexpr float LOG_B  = {-la:.4f}f;")
    if len(v_pakai) >= 4:
        pa, pb, pc, pr2 = regresi_kuadrat(v_pakai, dt_pakai)
        print(f"\n// Polinomial: S = {pa:.3f} v^2 + {pb:.4f} v + {pc:.4f}   (R2 = {pr2:.3f})")
        print(f"constexpr float POLI_A = {pa:.3f}f;")
        print(f"constexpr float POLI_B = {pb:.4f}f;")
        print(f"constexpr float POLI_C = {pc:.4f}f;")
    else:
        print("\n(Polinomial butuh minimal 4 titik pada bagian kurva yang monoton.)")
    print("\nCatatan: angka di atas hanya berlaku selama posisi sensor dan daya heater"
          " tidak berubah. Lanjutkan dengan verifikasi.py di debit lain.")


if __name__ == "__main__":
    main()
