"""Çalışan sistemden demo için bir simülasyon günü kaydeder.

Sistem calistir.py ile açıkken çalıştırın (simülasyon 06:00'da başlar). Her simülasyon
dakikasında bir kare alınır; gece yarısına gelince kayıt biter (~18 dakika sürer).
Kayıt demo/kayit/ klasörüne yazılır; ardından demo_olustur.py demo sayfasını üretir.

Kullanım:  python demo/demo_kaydet.py
"""
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ayarlar as A  # noqa: E402

API = f"http://127.0.0.1:{A.SUNUCU_PORT}/api"
KLASOR = Path(__file__).resolve().parent / "kayit"


def main():
    KLASOR.mkdir(exist_ok=True)
    (KLASOR / "harita.json").write_text(json.dumps(requests.get(f"{API}/harita").json(), ensure_ascii=False),
                                        encoding="utf-8")
    son, adet = None, 0
    with (KLASOR / "kareler.jsonl").open("w", encoding="utf-8") as f:
        while True:
            try:
                d = requests.get(f"{API}/durum", timeout=3).json()
            except requests.RequestException:
                time.sleep(0.3)
                continue
            saat = d.get("sim_zaman")
            if saat and saat != son:
                d.pop("oneriler", None)
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
                son, adet = saat, adet + 1
                if adet % 60 == 0:
                    print(f"{saat}  ({adet} kare)", flush=True)
                if saat >= "23:59" or (adet > 60 and saat < "06:00"):
                    break
            time.sleep(0.25)
    print(f"Bitti: {adet} kare")


if __name__ == "__main__":
    main()
