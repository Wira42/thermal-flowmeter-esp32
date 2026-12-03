import argparse
import math
import statistics
import sys
import time

D_PIPA_MM = 22.0
PANGKAT_A, PANGKAT_B = -0.9651, 0.00217244
POLI_A, POLI_B, POLI_C = 5.8538, -1.24017, 0.086415
CAL_DT = [0.02259, 0.02799, 0.03207, 0.03968]
CAL_Q = [2.015, 1.614, 1.402, 1.124]

KOLOM = ["ms", "T_hulu", "T_hilir", "Selisih", "P_W", "V_baterai",
         "Debit_Lmin", "v_ms", "Arah", "Q_ref", "Vol_L", "Status"]
TEKS = ("Arah", "Status")
LUAS = math.pi * (D_PIPA_MM / 1000) ** 2 / 4


def parse_baris(baris):
    b = baris.strip().split(",")
    if len(b) != len(KOLOM):
        return None
    try:
        d = dict(zip(KOLOM, b))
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
                 "-> Tutup Serial Monitor PlatformIO / script lain yang memakai port ini.")
    return ser


def cek_koneksi(ser):
    print("Menunggu data dari alat ...")
    t0, semua = time.time(), []
    while time.time() - t0 < 8:
        b = ser.readline().decode(errors="ignore").strip()
        if not b:
            continue
        semua.append(b)
        if parse_baris(b):
            return parse_baris(b)
    print("\n!! Data dari alat tidak dikenali.")
    if not semua:
        print("   Tidak ada data: cek port, firmware, atau tekan RST lalu jalankan lagi.")
    elif any("Hulu" in b and "|" in b for b in semua):
        print("   Alat masih MODE_SERIAL 0. Ubah config.h -> #define MODE_SERIAL 1, upload, jalankan lagi.")
    else:
        for b in semua[-5:]:
            print("     " + b)
    sys.exit(1)


def rekam_titik(ser, jumlah):
    ser.reset_input_buffer()
    data, t0, t_ok, st_akhir = [], time.time(), time.time(), "-"
    while len(data) < jumlah:
        d = parse_baris(ser.readline().decode(errors="ignore"))
        if not d:
            if time.time() - t_ok > 15:
                print(f"\n  Tidak ada data OK selama 15 detik (status terakhir: {st_akhir}).")
                return data
            continue
        st_akhir = d["Status"]
        if d["Status"] != "OK":
            if time.time() - t_ok > 15:
                print(f"\n  Status alat bukan OK selama 15 detik: {st_akhir}.")
                return data
            continue
        t_ok = time.time()
        d["t"] = round(time.time() - t0, 1)
        data.append(d)
        print(f"\r  {len(data):2d}/{jumlah}  S {d['Selisih']:+.5f} C/W | v alat {d['v_ms']:.4f} m/s | "
              f"{d['Arah']:<12}", end="", flush=True)
    print()
    return data


def v_log(dt):
    return (dt / PANGKAT_B) ** (1 / PANGKAT_A) if dt > 0 else float("nan")


def v_poli(dt):
    d = max(POLI_B ** 2 - 4 * POLI_A * (POLI_C - dt), 0)
    return (-POLI_B - math.sqrt(d)) / (2 * POLI_A)


def v_tabel(dt):
    if dt <= CAL_DT[0]:
        q = CAL_Q[0]
    elif dt >= CAL_DT[-1]:
        q = CAL_Q[-1]
    else:
        i = max(j for j in range(len(CAL_DT)) if CAL_DT[j] <= dt)
        f = (dt - CAL_DT[i]) / (CAL_DT[i + 1] - CAL_DT[i])
        q = CAL_Q[i] + f * (CAL_Q[i + 1] - CAL_Q[i])
    return q / (LUAS * 60000)


def buat_excel(nama, semua, hasil):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.chart import ScatterChart, Reference, Series

    F = "Arial"
    f_n, f_b = Font(name=F, size=11), Font(name=F, size=11, bold=True)
    f_in, f_ln = Font(name=F, size=11, color="0000FF"), Font(name=F, size=11, color="008000")
    f_t, f_note = Font(name=F, size=13, bold=True), Font(name=F, size=10, italic=True, color="595959")
    head, key = PatternFill("solid", fgColor="DDEBF7"), PatternFill("solid", fgColor="FFFF00")
    ctr = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sd = Side(style="thin", color="BFBFBF")
    box = Border(left=sd, right=sd, top=sd, bottom=sd)

    def put(ws, ref, val, font=f_n, fmt=None, fill=None):
        c = ws[ref]
        c.value, c.font, c.border = val, font, box
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill

    def header(ws, row, labels, h=40):
        for j, t in enumerate(labels):
            c = ws.cell(row=row, column=1 + j, value=t)
            c.font, c.fill, c.alignment, c.border = f_b, head, ctr, box
        ws.row_dimensions[row].height = h

    wb = Workbook()

    wd = wb.active
    wd.title = "Data"
    header(wd, 1, ["Titik", "No", "Waktu (s)", "T hulu (C)", "T hilir (C)", "dT (C)",
                   "Daya (W)", "Debit alat (L/menit)", "v alat (m/s)", "Arah"], h=32)
    rentang = {}
    r = 2
    for titik, data in semua:
        a = r
        for i, d in enumerate(data, start=1):
            wd.append([titik, i, d["t"], d["T_hulu"], d["T_hilir"], d["Selisih"], d["P_W"],
                       d["Debit_Lmin"], d["v_ms"], d["Arah"]])
            for c in wd[r]:
                c.font = f_in
            r += 1
        rentang[titik] = (a, r - 1)
    for col, w in zip("ABCDEFGHIJ", [7, 6, 10, 11, 11, 10, 10, 14, 12, 14]):
        wd.column_dimensions[col].width = w
    wd.freeze_panes = "A2"

    wk = wb.create_sheet("Konstanta")
    wk["A1"] = "Konstanta kalibrasi (harus sama dengan include/config.h)"
    wk["A1"].font = f_t
    kons = [("Diameter dalam pipa (mm)", D_PIPA_MM), ("PANGKAT_A", PANGKAT_A), ("PANGKAT_B", PANGKAT_B),
            ("POLI_A", POLI_A), ("POLI_B", POLI_B), ("POLI_C", POLI_C)]
    for j, (lab, val) in enumerate(kons):
        put(wk, f"A{3 + j}", lab, f_b)
        put(wk, f"B{3 + j}", val, f_in, "0.0000")
    put(wk, "A10", "Indeks", f_b)
    put(wk, "B10", "CAL_S (C/W)", f_b)
    put(wk, "C10", "CAL_Q (L/menit)", f_b)
    for j, (a, b) in enumerate(zip(CAL_DT, CAL_Q)):
        put(wk, f"A{11 + j}", j)
        put(wk, f"B{11 + j}", a, f_in, "0.000")
        put(wk, f"C{11 + j}", b, f_in, "0.000")
    nC = len(CAL_DT)
    dtR, qR = f"Konstanta!$B$11:$B${10 + nC}", f"Konstanta!$C$11:$C${10 + nC}"
    r_luas = 10 + nC + 2
    luas_ref = f"Konstanta!$B${r_luas}"
    put(wk, f"A{r_luas}", "Luas pipa (m2)", f_b)
    put(wk, f"B{r_luas}", "=PI()*(B3/1000)^2/4", fmt="0.000000")
    wk.column_dimensions["A"].width = 26
    wk.column_dimensions["B"].width = 12
    wk.column_dimensions["C"].width = 16

    wv = wb.create_sheet("Verifikasi", 0)
    wv["A1"] = "Uji verifikasi akurasi (titik uji BUKAN titik kalibrasi)"
    wv["A1"].font = f_t
    header(wv, 3, ["Titik", "v acuan (m/s)", "Q acuan (L/menit)", "Jumlah data", "S rata-rata (C/W)",
                   "Simpangan S (C/W)", "v alat (m/s)", "Galat alat (%)",
                   "v pangkat (m/s)", "Galat pangkat (%)", "v polinomial (m/s)", "Galat poli (%)",
                   "v tabel (m/s)", "Galat tabel (%)", "Data LUAR RENTANG"])
    n = len(hasil)
    r0, rE = 4, 3 + n
    pct = "+0.0%;-0.0%;0.0%"
    for k, h in enumerate(hasil):
        r = r0 + k
        a, b = rentang[h["titik"]]
        dtc = f"E{r}"
        put(wv, f"A{r}", h["titik"])
        put(wv, f"B{r}", h["v_ref"], f_in, "0.0000", key)
        put(wv, f"C{r}", f"=B{r}*{luas_ref}*60000", fmt="0.000")
        put(wv, f"D{r}", f"=COUNT(Data!F{a}:F{b})", fmt="0")
        put(wv, f"E{r}", f"=AVERAGE(Data!F{a}:F{b})", f_ln, "0.000")
        put(wv, f"F{r}", f"=STDEV(Data!F{a}:F{b})", f_ln, "0.000")
        put(wv, f"G{r}", f"=AVERAGE(Data!I{a}:I{b})", f_ln, "0.0000")
        put(wv, f"H{r}", f"=(G{r}-B{r})/B{r}", fmt=pct)
        put(wv, f"I{r}", f"=({dtc}/Konstanta!$B$5)^(1/Konstanta!$B$4)", fmt="0.0000")
        put(wv, f"J{r}", f"=(I{r}-B{r})/B{r}", fmt=pct)
        put(wv, f"K{r}", f"=(-Konstanta!$B$7-SQRT(MAX(Konstanta!$B$7^2-4*Konstanta!$B$6*(Konstanta!$B$8-{dtc}),0)))"
                         f"/(2*Konstanta!$B$6)", fmt="0.0000")
        put(wv, f"L{r}", f"=(K{r}-B{r})/B{r}", fmt=pct)
        i_ = f"MATCH({dtc},{dtR},1)"
        interp = (f"INDEX({qR},{i_})+({dtc}-INDEX({dtR},{i_}))*(INDEX({qR},{i_}+1)-INDEX({qR},{i_}))"
                  f"/(INDEX({dtR},{i_}+1)-INDEX({dtR},{i_}))")
        q_tab = (f"IF({dtc}<=INDEX({dtR},1),INDEX({qR},1),IF({dtc}>=INDEX({dtR},{nC}),INDEX({qR},{nC}),{interp}))")
        put(wv, f"M{r}", f"=({q_tab})/({luas_ref}*60000)", fmt="0.0000")
        put(wv, f"N{r}", f"=(M{r}-B{r})/B{r}", fmt=pct)
        put(wv, f"O{r}", f'=COUNTIF(Data!J{a}:J{b},"LUAR RENTANG")', fmt="0")

    rs = rE + 3
    header(wv, rs, ["Ukuran", "", "", "", "", "", "Alat", "", "Pangkat", "", "Polinomial", "",
                    "Tabel"], h=24)
    wv.merge_cells(f"A{rs}:F{rs}")
    ukuran = [
        ("Rata-rata galat mutlak", "SUMPRODUCT(ABS({c}))/COUNT({c})"),
        ("Galat maksimum (mutlak)", "MAX(MAX({c}),-MIN({c}))"),
        ("Bias (rata-rata galat bertanda)", "AVERAGE({c})"),
    ]
    for j, (lab, f) in enumerate(ukuran):
        rr = rs + 1 + j
        wv.merge_cells(f"A{rr}:F{rr}")
        put(wv, f"A{rr}", lab, f_b)
        for col_out, col_g in (("G", "H"), ("I", "J"), ("K", "L"), ("M", "N")):
            put(wv, f"{col_out}{rr}", "=" + f.format(c=f"{col_g}{r0}:{col_g}{rE}"), fmt="0.0%",
                fill=key if j == 0 else None)
    wv[f"A{rs + 5}"] = ("Galat = (v hitung - v acuan) / v acuan. Akurasi dilaporkan sebagai rata-rata galat "
                        "mutlak (kuning) beserta galat maksimum. Kuning di kolom B = acuan yang dimasukkan.")
    wv[f"A{rs + 6}"] = ("Kolom 'Alat' = output firmware (metode yang aktif saat merekam). Kolom lain dihitung "
                        "ulang dari S rata-rata dengan konstanta di sheet Konstanta.")
    wv[f"A{rs + 7}"] = "Data LUAR RENTANG > 0 berarti sebagian data di titik itu di luar rentang kalibrasi."
    for j in range(3):
        wv[f"A{rs + 5 + j}"].font = f_note
    for col, w in zip("ABCDEFGHIJKLMNO", [7, 11, 11, 9, 11, 11, 11, 10, 11, 10, 11, 10, 11, 10, 11]):
        wv.column_dimensions[col].width = w
    wv.freeze_panes = "B4"

    ch = ScatterChart()
    ch.title = "Kecepatan terukur vs kecepatan acuan"
    ch.x_axis.title = "v acuan (m/s)"
    ch.y_axis.title = "v terukur (m/s)"
    ch.style = 13
    x = Reference(wv, min_col=2, min_row=r0, max_row=rE)
    ideal = Series(Reference(wv, min_col=2, min_row=r0, max_row=rE), x, title="Ideal (terukur = acuan)")
    ideal.marker.symbol = "none"
    ideal.graphicalProperties.line.solidFill = "999999"
    ideal.graphicalProperties.line.dashStyle = "dash"
    ch.series.append(ideal)
    for col, judul, warna, simbol in ((7, "Alat (firmware)", "C0392B", "circle"),
                                      (9, "Pangkat", "1F5FA8", "diamond"),
                                      (11, "Polinomial", "2E8B57", "triangle"),
                                      (13, "Tabel", "7F7F7F", "square")):
        s = Series(Reference(wv, min_col=col, min_row=r0, max_row=rE), x, title=judul)
        s.marker.symbol = simbol
        s.marker.size = 7
        s.marker.graphicalProperties.solidFill = warna
        s.marker.graphicalProperties.line.solidFill = warna
        s.graphicalProperties.line.noFill = True
        ch.series.append(s)
    ch.roundedCorners = False
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    ch.legend.position = "b"
    ch.legend.overlay = False
    ch.title.overlay = False
    ch.x_axis.title.overlay = False
    ch.y_axis.title.overlay = False
    ch.width, ch.height = 17, 10
    wv.add_chart(ch, f"A{rs + 9}")

    wb.save(nama)


def angka(s):
    return float(s.strip().replace(",", "."))


def minta_acuan(mode):
    while True:
        try:
            if mode == "v":
                s = input("  Kecepatan acuan (m/s), q = selesai: ").strip()
                if s.lower() == "q":
                    return None
                v = angka(s)
            else:
                s = input("  Volume air di ember (L), q = selesai: ").strip()
                if s.lower() == "q":
                    return None
                vol = angka(s)
                dt = angka(input("  Waktu isi ember (detik): "))
                q = vol / dt * 60
                v = q / (LUAS * 60000)
                print(f"  -> debit acuan {q:.3f} L/menit = {v:.4f} m/s")
            if v > 0:
                return v
        except (ValueError, ZeroDivisionError):
            pass
        print("  Masukkan angka > 0 (contoh 0.05 atau 0,05).")


def main():
    ap = argparse.ArgumentParser(description="Uji verifikasi akurasi alat ukur aliran")
    ap.add_argument("--port", default=None)
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--titik", type=int, default=5)
    ap.add_argument("--jumlah", type=int, default=40)
    ap.add_argument("--file", default=None)
    a = ap.parse_args()

    if PANGKAT_A == 0 or PANGKAT_B == 0 or len(CAL_DT) < 2 or len(CAL_DT) != len(CAL_Q):
        print("Angka kalibrasi di bagian atas verifikasi.py belum diisi.")
        print("Isi PANGKAT_A/B, POLI_A/B/C, CAL_DT, CAL_Q dari hasil kalibrasi.py (sama dengan config.h).")
        sys.exit(1)

    try:
        import serial
        import openpyxl
    except ImportError:
        sys.exit("Library belum lengkap. Jalankan:  pip install pyserial openpyxl")

    port = a.port or pilih_port()
    nama = a.file or time.strftime("verifikasi_%Y%m%d_%H%M.xlsx")
    print("\nAcuan dimasukkan sebagai:\n  1. kecepatan (m/s)\n  2. volume ember (L) + waktu isi (s)")
    mode = "e" if input("Pilih 1/2 [2]: ").strip() != "1" else "v"

    ser = buka_port(serial, port, a.baud)
    d0 = cek_koneksi(ser)
    print(f"Terhubung ke {port}. Status alat: {d0['Status']}. File: {nama}")
    print(f"Konstanta: PANGKAT_A={PANGKAT_A} PANGKAT_B={PANGKAT_B} | pastikan sama dengan config.h\n")

    semua, hasil = [], []
    titik = 1
    while titik <= a.titik:
        print("=" * 64)
        print(f"TITIK UJI {titik}/{a.titik} - atur keran (debit BARU), tunggu stabil +-2 menit")
        v_ref = minta_acuan(mode)
        if v_ref is None:
            break
        print(f"  Merekam {a.jumlah} data ...")
        data = rekam_titik(ser, a.jumlah)
        if len(data) < 5:
            print("  Data terlalu sedikit, titik ini diulang.\n")
            continue

        dt = statistics.mean(d["Selisih"] for d in data)
        v_alat = statistics.mean(d["v_ms"] for d in data)
        luar = sum(d["Arah"] == "LUAR RENTANG" for d in data)
        g = lambda v: (v - v_ref) / v_ref * 100
        print(f"  S rata-rata {dt:+.4f} C/W | v acuan {v_ref:.4f} m/s")
        print(f"  alat {v_alat:.4f} ({g(v_alat):+.1f}%) | pangkat {v_log(dt):.4f} ({g(v_log(dt)):+.1f}%) | "
              f"poli {v_poli(dt):.4f} ({g(v_poli(dt)):+.1f}%) | tabel {v_tabel(dt):.4f} ({g(v_tabel(dt)):+.1f}%)")
        if luar:
            print(f"  ! {luar} dari {len(data)} data LUAR RENTANG kalibrasi.")

        pilih = input("  Enter = simpan & lanjut | u = ulangi | q = simpan & selesai: ").strip().lower()
        if pilih == "u":
            print()
            continue
        semua.append((titik, data))
        hasil.append({"titik": titik, "v_ref": v_ref})
        buat_excel(nama, semua, hasil)
        print(f"  Tersimpan ke {nama}\n")
        if pilih == "q":
            break
        titik += 1

    ser.close()
    print(f"Selesai: {len(hasil)} titik uji. Buka {nama}, sheet 'Verifikasi' untuk akurasi tiap metode.")


if __name__ == "__main__":
    main()
