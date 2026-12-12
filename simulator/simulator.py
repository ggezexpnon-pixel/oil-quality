import os, csv, math, time, random, argparse
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv

load_dotenv()
URL = os.getenv("SHEETS_URL")
TOKEN = os.getenv("TOKEN")

# ลำดับคอลัมน์ ต้องตรงกับหัวตารางใน Google Sheets และ Apps Script
COLS = ["ts", "device_id", "batch_id", "fry_hours", "temp_c", "rtd_ohm",
        "capacitance_pf", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8",
        "clear", "nir", "bme_temp_c", "bme_hum", "bme_press_hpa",
        "bme_gas_ohm", "tpm_true", "status"]

# สัมประสิทธิ์การดูดกลืนแสง: คลื่นสั้น (F1=415nm) ดูดกลืนมากกว่าคลื่นยาว
K = {"f1": 3.0, "f2": 2.6, "f3": 1.8, "f4": 1.0, "f5": 0.6,
     "f6": 0.35, "f7": 0.2, "f8": 0.12, "nir": 0.05}
LED_COUNTS = 40000


def status_from_tpm(tpm):
    # เกณฑ์ปรับได้ตามที่คุณใช้จริง
    if tpm < 18:
        return "good"
    if tpm < 25:
        return "warning"
    return "replace"


def make_reading(fry_hours, batch_id, device_id="sim-01"):
    tpm = max(3.0, 4.0 + 0.75 * fry_hours + random.gauss(0, 0.4))
    temp = random.gauss(170, 2.0)
    # MAX31865 + PT100: ความต้านทานตามสมการ Callendar-Van Dusen
    rtd = 100 * (1 + 3.9083e-3 * temp - 5.775e-7 * temp ** 2)
    # FDC2214: capacitance เพิ่มตาม TPM และเปลี่ยนเล็กน้อยตามอุณหภูมิ
    cap = 52.0 + 0.45 * tpm + 0.03 * (temp - 170) + random.gauss(0, 0.15)

    # AS7341: นับแสงที่ผ่านน้ำมัน (กฎ Beer-Lambert แบบง่าย)
    conc = 0.05 + 0.02 * tpm
    ch = {}
    for name, k in K.items():
        trans = 10 ** (-k * conc)
        ch[name] = max(0, int(LED_COUNTS * trans * random.gauss(1, 0.01)))
    ch["clear"] = int(sum(ch[f"f{i}"] for i in range(1, 9)) / 8 * 1.3)

    # BME688: อากาศรอบเครื่องทอด + ค่าความต้านทานแก๊ส (ลดลงเมื่อ VOC เพิ่ม)
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "device_id": device_id,
        "batch_id": batch_id,
        "fry_hours": round(fry_hours, 2),
        "temp_c": round(temp, 2),
        "rtd_ohm": round(rtd, 2),
        "capacitance_pf": round(cap, 3),
        "bme_temp_c": round(32 + 0.03 * tpm + random.gauss(0, 0.3), 2),
        "bme_hum": round(55 + random.gauss(0, 1.0), 1),
        "bme_press_hpa": round(1008 + random.gauss(0, 0.5), 1),
        "bme_gas_ohm": int(120000 * math.exp(-0.05 * tpm) * random.gauss(1, 0.03)),
        "tpm_true": round(tpm, 2),
        "status": status_from_tpm(tpm),
    }
    row.update(ch)
    return row


def send(rows):
    r = requests.post(URL, json={"token": TOKEN, "rows": rows}, timeout=30)
    r.raise_for_status()
    res = r.json()
    if not res.get("ok"):
        raise RuntimeError(res.get("error"))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=3, help="วินาทีต่อรอบ")
    ap.add_argument("--step", type=float, default=0.25, help="ชั่วโมงทอดที่เพิ่มต่อรอบ")
    ap.add_argument("--count", type=int, default=0, help="จำนวนรอบ (0 = ไม่จำกัด)")
    ap.add_argument("--dry-run", action="store_true", help="พิมพ์อย่างเดียว ไม่ส่งขึ้น Sheets")
    args = ap.parse_args()

    os.makedirs("data", exist_ok=True)
    csv_path = f"data/sim_{datetime.now():%Y%m%d}.csv"
    new_file = not os.path.exists(csv_path)

    batch_no, hours, n = 1, 0.0, 0
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new_file:
            w.writeheader()
        while args.count == 0 or n < args.count:
            row = make_reading(hours, f"B{batch_no:03d}")
            w.writerow(row)
            f.flush()
            print(f"{row['batch_id']} h={row['fry_hours']:5.2f} "
                  f"TPM={row['tpm_true']:5.2f} cap={row['capacitance_pf']} {row['status']}")
            if not args.dry_run:
                try:
                    send([row])
                except Exception as e:
                    print("ส่งไม่สำเร็จ:", e)
            hours += args.step
            if row["tpm_true"] >= 28:       # น้ำมันเสียแล้ว → เริ่ม batch ใหม่
                batch_no, hours = batch_no + 1, 0.0
            n += 1
            time.sleep(args.interval)


if __name__ == "__main__":
    main()