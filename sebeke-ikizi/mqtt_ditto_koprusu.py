"""MQTT -> Ditto köprüsü.

Sahadan gelen telemetri mesajlarını dinler ve ilgili Ditto ikizinin 'olcum'
özelliğine yazar. Gerçek kurulumlarda bu iş Ditto'nun kendi MQTT bağlantısıyla da
yapılabilir; burada okunabilirlik için ayrı ve küçük bir servis olarak tutuldu.

Çalıştırma:  python mqtt_ditto_koprusu.py
"""
import json
import time

import paho.mqtt.client as mqtt
import requests

import ayarlar as A

oturum = requests.Session()
oturum.auth = A.DITTO_AUTH
sayac = {"ok": 0, "hata": 0}


def mesaj(client, userdata, msg):
    try:
        _, ikiz, _ = msg.topic.split("/")
        veri = json.loads(msg.payload)
    except ValueError:
        return
    veri["alinma_ts"] = round(time.time(), 3)
    try:
        # özelliğin tamamını yaz: yoksa oluşturur, varsa değiştirir
        r = oturum.put(f"{A.DITTO_URL}/things/sebeke:{ikiz}/features/olcum",
                       json={"properties": veri}, timeout=3)
        sayac["ok" if r.status_code < 300 else "hata"] += 1
        if r.status_code >= 300:
            print(f"Ditto hatası {r.status_code} ({ikiz}): {r.text[:120]}")
    except requests.RequestException as e:
        sayac["hata"] += 1
        print(f"Ditto'ya ulaşılamadı: {e}")


def main():
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="mqtt-ditto-koprusu")
    c.on_message = mesaj
    c.connect(A.MQTT_HOST, A.MQTT_PORT)
    c.subscribe(f"{A.MQTT_KOK}/+/telemetri")
    c.loop_start()
    print("Köprü çalışıyor: MQTT -> Ditto. Durdurmak için Ctrl+C.")
    while True:
        time.sleep(10)
        print(f"Son 10 sn: {sayac['ok']} mesaj Ditto'ya yazıldı, {sayac['hata']} hata")
        sayac.update(ok=0, hata=0)


if __name__ == "__main__":
    main()
