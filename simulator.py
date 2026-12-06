"""Sanal pompa sensörleri: her saniye ikizi günceller, geçmişi SQLite'a yazar.

Senaryo döngüsü (yaklaşık 6 dakika):
  normal (120 sn) -> yatak_arizasi (titreşim yavaşça artar, 120 sn)
  -> normal (60 sn) -> asiri_isinma (sıcaklık sıçrar, 60 sn) -> başa dön

'senaryo' sütunu yalnızca değerlendirme içindir; MCP sunucusu bunu LLM'e GÖSTERMEZ.
Böylece LLM'in arızayı veriden doğru teşhis edip etmediğini ölçebilirsin.
"""
import random
import sqlite3
import time

import requests
from config import DITTO_URL, AUTH, THING_ID, DB_PATH

SENARYOLAR = [("normal", 120), ("yatak_arizasi", 120), ("normal", 60), ("asiri_isinma", 60)]


def db_hazirla():
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS olcumler "
        "(ts REAL, sicaklik REAL, titresim REAL, rpm REAL, senaryo TEXT)"
    )
    con.commit()
    return con


def olcum_uret(senaryo: str, t: int) -> dict:
    """t: senaryo başladığından beri geçen saniye."""
    sicaklik = 45 + random.gauss(0, 0.8)
    titresim = 2.3 + random.gauss(0, 0.2)
    rpm = 1450 + random.gauss(0, 10)

    if senaryo == "yatak_arizasi":
        titresim += t * 0.05            # 120 sn sonunda ~ +6 mm/s -> eşik aşılır
        sicaklik += t * 0.03
    elif senaryo == "asiri_isinma":
        sicaklik += 40 if t > 10 else t * 4
    return {"sicaklik": round(sicaklik, 2), "titresim": round(titresim, 2), "rpm": round(rpm)}


def ikizi_guncelle(olcum: dict):
    for ad, deger in olcum.items():
        requests.put(
            f"{DITTO_URL}/{THING_ID}/features/{ad}/properties/deger",
            json=deger, auth=AUTH, timeout=5,
        )


def main():
    con = db_hazirla()
    print("Simülatör çalışıyor (durdurmak için Ctrl+C)")
    while True:
        for senaryo, sure in SENARYOLAR:
            for t in range(sure):
                o = olcum_uret(senaryo, t)
                try:
                    ikizi_guncelle(o)
                except requests.RequestException as e:
                    print("Ditto'ya ulaşılamadı:", e)
                con.execute(
                    "INSERT INTO olcumler VALUES (?,?,?,?,?)",
                    (time.time(), o["sicaklik"], o["titresim"], o["rpm"], senaryo),
                )
                con.commit()
                print(f"[{senaryo:14}] {o}")
                time.sleep(1)


if __name__ == "__main__":
    main()
