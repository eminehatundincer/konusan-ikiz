"""Çalışan sistemden deney sahnesi kaydeder.

Simülasyon saati istenen saate geldiğinde arayüz sunucusunun gördüğü durumu
(/api/durum) ve tüm ikizlerin geçmişini bir JSON dosyasına dondurur. Deneyde
asistan canlı sistem yerine bu dondurulmuş sahneyi görür; böylece her deneme
aynı veriyle yapılır ve deney tekrarlanabilir olur.

Kullanım (sistem calistir.py ile açıkken):
    python deney/sahne_kaydet.py 13:12=s3_sustu_kisa 14:25=s3_sustu_uzun
"""
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ayarlar as A  # noqa: E402

API = f"http://127.0.0.1:{A.SUNUCU_PORT}/api"
KLASOR = Path(__file__).resolve().parent / "sahneler"
GECMIS_NOKTA = 180          # sahne başına ikiz geçmişi (son 180 ölçüm = 3 simülasyon saati)


def dakika(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def kaydet(ad):
    durum = requests.get(f"{API}/durum", timeout=5).json()
    durum.pop("oneriler", None)
    gecmis = {i: requests.get(f"{API}/gecmis/{i}", params={"n": GECMIS_NOKTA}, timeout=5).json()
              for i in durum["ikizler"]}
    KLASOR.mkdir(exist_ok=True)
    yol = KLASOR / f"{ad}.json"
    yol.write_text(json.dumps({"sahne": ad, "kayit_ts": durum["ts"], "sim_zaman": durum["sim_zaman"],
                               "durum": durum, "gecmis": gecmis}, ensure_ascii=False), encoding="utf-8")
    print(f"Kaydedildi: {yol.name} (sim {durum['sim_zaman']}, {len(durum['alarmlar'])} alarm)")


def main():
    hedefler = sorted((dakika(s), ad) for s, ad in (a.split("=") for a in sys.argv[1:]))
    if not hedefler:
        sys.exit(__doc__)
    while hedefler:
        sim = requests.get(f"{API}/durum", timeout=5).json().get("sim_zaman")
        if sim and dakika(sim) >= hedefler[0][0]:
            kaydet(hedefler.pop(0)[1])
        time.sleep(0.3)


if __name__ == "__main__":
    main()
