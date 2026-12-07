"""Saha simülatörü: 'gerçek dünya'.

Şebekenin arızalı hâlini hidrolik olarak çözer, sensör ölçümlerine gürültü ve sensör
arızaları ekler ve her ölçümü MQTT ile yayınlar (gerçek bir sahadaki RTU/PLC gibi).
Hangi arızanın ne zaman aktif olduğunu yalnızca bu servis bilir; bunu ayrı bir
veritabanına yazar (deneylerde doğru cevap olarak kullanılır).

Çalıştırma:  python saha_simulatoru.py
"""
import json
import random
import sqlite3
import time

import paho.mqtt.client as mqtt

import ayarlar as A
import sebeke as S

random.seed(42)


def saat_sn(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 3600 + int(m) * 60


def aktif_arizalar(senaryo, gun_sn):
    return [a for a in senaryo["arizalar"]
            if saat_sn(a["baslangic"]) <= gun_sn < saat_sn(a["bitis"])]


class Saha:
    def __init__(self):
        self.senaryo = json.loads(A.SENARYO.read_text(encoding="utf-8"))
        self.sim_sn = A.BASLANGIC_SAATI
        self.depo = S.TANK["baslangic"]
        self.p2_acik = False
        self.elle = {}                   # pompa -> True/False: operatörün elle verdiği komut (yoksa otomatik)
        self.takili = {}                 # sensör -> takıldığı değer
        self.modeller = {}               # arıza kombinasyonu -> WNTR modeli (önbellek)
        self.depo_alan = 3.14159 * (S.TANK["cap"] / 2) ** 2

        A.GERCEK_DB.parent.mkdir(exist_ok=True)
        self.db = sqlite3.connect(A.GERCEK_DB)
        self.db.execute("CREATE TABLE IF NOT EXISTS gercek "
                        "(ts REAL, sim_sn INTEGER, arizalar TEXT, depo_m REAL, durum TEXT)")

        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="saha-simulatoru")
        self.mqtt.on_message = self._komut
        self.mqtt.connect(A.MQTT_HOST, A.MQTT_PORT)
        self.mqtt.subscribe(f"{A.MQTT_KOK}/komut/#")
        self.mqtt.loop_start()

    # -- operatör komutları: sebeke/komut/pompa-P2  {"mod": "acik" | "kapali" | "otomatik"} --
    def _komut(self, client, userdata, msg):
        try:
            veri = json.loads(msg.payload)
            pompa = msg.topic.rsplit("pompa-", 1)[1]
        except (json.JSONDecodeError, IndexError):
            return
        if pompa not in S.POMPALAR:
            return
        mod = veri.get("mod")
        if mod == "otomatik":
            self.elle.pop(pompa, None)
        elif mod in ("acik", "kapali"):
            self.elle[pompa] = mod == "acik"
        else:
            return
        print(f"KOMUT: {pompa} -> {mod}")

    def _model(self, arizalar):
        asinma = {a["hedef"]: a["oran"] for a in arizalar if a["tip"] == "pompa_asinma"}
        kacak = {a["hedef"]: a["siddet"] for a in arizalar if a["tip"] == "kacak"}
        anahtar = json.dumps([asinma, kacak], sort_keys=True)
        if anahtar not in self.modeller:
            self.modeller[anahtar] = S.model_olustur(pompa_asinma=asinma, kacaklar=kacak)
        return self.modeller[anahtar]

    def _yayinla(self, ikiz, deger, ts):
        govde = dict(deger, ts=round(ts, 3), sim_zaman=self.sim_saat())
        self.mqtt.publish(f"{A.MQTT_KOK}/{ikiz}/telemetri", json.dumps(govde), qos=0)

    def sim_saat(self):
        g = self.sim_sn % 86400
        return f"{g // 3600:02d}:{(g % 3600) // 60:02d}"

    def adim(self):
        gun_sn = self.sim_sn % 86400
        arizalar = aktif_arizalar(self.senaryo, gun_sn)

        # pompa kontrolü (sahadaki PLC mantığı): P2 depo seviyesine göre
        if self.depo < S.P2_AC_SEVIYE:
            self.p2_acik = True
        elif self.depo > S.P2_KAPA_SEVIYE:
            self.p2_acik = False
        durum = {"P1": True, "P2": self.p2_acik, "P3": False}   # otomatik kontrol
        durum.update(self.elle)                                  # elle verilen komutlar önceliklidir

        r = S.anlik_coz(self._model(arizalar), gun_sn, self.depo, durum)

        # depo seviyesini zamanda ilerlet
        self.depo += r["depo_debi_Ls"] / 1000 * A.ZAMAN_OLCEGI / self.depo_alan
        self.depo = max(S.TANK["min"], min(S.TANK["max"], self.depo))

        ts = time.time()
        sustu = {a["hedef"] for a in arizalar if a["tip"] == "sensor_sustu"}
        takildi = {a["hedef"] for a in arizalar if a["tip"] == "sensor_takildi"}
        kayma = {a["hedef"]: a for a in arizalar if a["tip"] == "sensor_kaymasi"}

        for p in S.POMPALAR:
            self._yayinla(f"pompa-{p}", {"calisiyor": durum[p], "mod": "elle" if p in self.elle else "otomatik",
                                         "debi_Ls": round(r["pompa_debi_Ls"][p] * random.gauss(1, 0.01), 2)}, ts)
        self._yayinla("depo-T1", {"seviye_m": round(self.depo + random.gauss(0, 0.01), 3)}, ts)
        self._yayinla("debimetre-F1", {"debi_Ls": round(r["ana_hat_debi_Ls"] * random.gauss(1, 0.01), 2)}, ts)
        self._yayinla("debimetre-F2", {"debi_Ls": round(r["depo_debi_Ls"] + random.gauss(0, 0.5), 2)}, ts)

        for s, dugum in S.BASINC_SENSORLERI.items():
            if s in sustu:
                continue                                   # sensör susar: hiç mesaj yok
            deger = r["basinc_bar"][dugum] + random.gauss(0, 0.02)
            if s in takildi:
                deger = self.takili.setdefault(s, deger)   # aynı değer, taze zaman damgası
            else:
                self.takili.pop(s, None)
            if s in kayma:
                gecen_saat = (gun_sn - saat_sn(kayma[s]["baslangic"])) / 3600
                deger += kayma[s]["bar_saat"] * gecen_saat
            self._yayinla(f"basinc-{s}", {"basinc_bar": round(deger, 3)}, ts)

        self._yayinla("saat", {"sim_saniye": self.sim_sn}, ts)

        self.db.execute("INSERT INTO gercek VALUES (?,?,?,?,?)",
                        (ts, self.sim_sn, json.dumps([f"{a['tip']}:{a['hedef']}" for a in arizalar]),
                         round(self.depo, 3), json.dumps(durum)))
        self.db.commit()
        etiket = ", ".join(f"{a['tip']}:{a['hedef']}" for a in arizalar) or "normal"
        print(f"[{self.sim_saat()}] depo {self.depo:4.2f} m | pompalar "
              f"{''.join('●' if durum[p] else '○' for p in S.POMPALAR)} | {etiket}")
        self.sim_sn += A.ZAMAN_OLCEGI


def main():
    saha = Saha()
    print("Saha simülatörü çalışıyor. Durdurmak için Ctrl+C.")
    sonraki = time.time()
    while True:
        saha.adim()
        sonraki += A.ADIM_SN
        time.sleep(max(0, sonraki - time.time()))


if __name__ == "__main__":
    main()
