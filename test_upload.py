# test_upload.py
import requests
fp = r"C:\Users\Admin\Downloads\Book1.xlsx"  # EDIT if your file is located elsewhere
url = "http://127.0.0.1:8000/upload"
with open(fp, "rb") as f:
    files = {"file": (fp.split("\\")[-1], f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = requests.post(url, files=files, timeout=60)
    print("STATUS:", r.status_code)
    print(r.text)
