"""Ditto'da şebekenin tüm ikizlerini (pompalar, depo, sensörler, saat) oluşturur.

Bir kez çalıştırmak yeterli; tekrar çalıştırmak ikizleri sıfırlar.
Çalıştırma:  python ikizleri_olustur.py
"""
import requests

import ayarlar as A
import sebeke as S


def main():
    for ikiz_id, oznitelik in S.ikiz_listesi().items():
        r = requests.put(f"{A.DITTO_URL}/things/{ikiz_id}", auth=A.DITTO_AUTH, timeout=10,
                         json={"attributes": oznitelik, "features": {}})
        durum = {201: "oluşturuldu", 204: "güncellendi"}.get(r.status_code, f"HATA {r.status_code}")
        print(f"{ikiz_id:28s} {durum}")
        if r.status_code >= 300:
            print("   ", r.text[:200])


if __name__ == "__main__":
    main()
