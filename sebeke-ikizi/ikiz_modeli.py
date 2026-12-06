"""İkiz modeli: dijital ikizin kendi fizik modeli.

Her saniye Ditto'dan şebekenin ölçülen sınır koşullarını (simülasyon saati, depo
seviyesi, hangi pompaların çalıştığı) okur, aynı şebekeyi ARIZASIZ varsayarak
hidrolik olarak çözer ve her ikizin 'beklenen' özelliğine yazar. Ölçüm ile beklenen
arasındaki fark (kalıntı) arızaların izini taşır: kaçak, pompa aşınması, sensör sorunları.

Çalıştırma:  python ikiz_modeli.py
"""
import time

import requests

import ayarlar as A
import sebeke as S

oturum = requests.Session()
oturum.auth = A.DITTO_AUTH


def olcum(ikiz_id):
    r = oturum.get(f"{A.DITTO_URL}/things/{ikiz_id}/features/olcum/properties", timeout=3)
    return r.json() if r.status_code == 200 else None


def yaz(ikiz_id, deger):
    # özelliğin tamamını yaz: yoksa oluşturur, varsa değiştirir
    oturum.put(f"{A.DITTO_URL}/things/{ikiz_id}/features/beklenen", json={"properties": deger}, timeout=3)


def main():
    wn = S.model_olustur()              # arızasız şebeke: ikizin "olması gereken" hâli
    print("İkiz modeli çalışıyor. Durdurmak için Ctrl+C.")
    while True:
        bas = time.time()
        try:
            saat = olcum("sebeke:saat")
            depo = olcum("sebeke:depo-T1")
            pompalar = {p: olcum(f"sebeke:pompa-{p}") for p in S.POMPALAR}
            if not (saat and depo and all(pompalar.values())):
                print("Ditto'da henüz yeterli ölçüm yok, bekleniyor...")
                time.sleep(2)
                continue

            durum = {p: bool(v.get("calisiyor")) for p, v in pompalar.items()}
            r = S.anlik_coz(wn, saat["sim_saniye"] % 86400, depo["seviye_m"], durum)
            girdi_yasi = round(time.time() - min(saat["ts"], depo["ts"]), 1)
            ortak = {"model_ts": round(time.time(), 3), "girdi_yasi_sn": girdi_yasi}

            for p in S.POMPALAR:
                yaz(f"sebeke:pompa-{p}", dict(ortak, debi_Ls=r["pompa_debi_Ls"][p]))
            yaz("sebeke:debimetre-F1", dict(ortak, debi_Ls=r["ana_hat_debi_Ls"]))
            yaz("sebeke:debimetre-F2", dict(ortak, debi_Ls=r["depo_debi_Ls"]))
            for s, dugum in S.BASINC_SENSORLERI.items():
                yaz(f"sebeke:basinc-{s}", dict(ortak, basinc_bar=r["basinc_bar"][dugum]))
        except requests.RequestException as e:
            print(f"Ditto'ya ulaşılamadı: {e}")
        time.sleep(max(0.0, A.ADIM_SN - (time.time() - bas)))


if __name__ == "__main__":
    main()
