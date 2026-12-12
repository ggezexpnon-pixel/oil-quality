import os, csv, requests

url = os.environ["SHEETS_URL"] + "?limit=5000"
rows = requests.get(url, timeout=60).json()["rows"]
if rows:
    os.makedirs("data", exist_ok=True)
    with open("data/export.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
print("exported", len(rows), "rows")