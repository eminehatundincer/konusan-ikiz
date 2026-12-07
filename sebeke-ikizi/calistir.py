"""Tüm servisleri tek komutla başlatır ve çıktılarını tek pencerede toplar.

    python calistir.py              # ikizleri oluşturur, 4 servisi başlatır, tarayıcıyı açar
    python calistir.py --ikizleri-koru   # Ditto'daki mevcut ikizlere dokunmaz

Ön koşul: Eclipse Ditto (http://localhost:8080) ve Mosquitto (docker compose up -d) çalışıyor olmalı.
Durdurmak için Ctrl+C.
"""
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import ayarlar as A

SERVISLER = [
    ("saha  ", "saha_simulatoru.py"),
    ("köprü ", "mqtt_ditto_koprusu.py"),
    ("model ", "ikiz_modeli.py"),
    ("sunucu", "sunucu.py"),
]


def aktar(ad, surec):
    for satir in iter(surec.stdout.readline, ""):
        print(f"[{ad}] {satir}", end="", flush=True)


def on_kontrol():
    """Ditto ve Mosquitto erişilebilir mi? Değilse ne yapılacağını söyle."""
    sorunlar = []
    for ad, host, port, cozum in [
        ("Eclipse Ditto", "localhost", 8080,
         "Docker Desktop'ı açın, sonra ditto/deployment/docker klasöründe: docker compose up -d  (1-2 dk bekleyin)"),
        ("Mosquitto (MQTT)", A.MQTT_HOST, A.MQTT_PORT, "sebeke-ikizi klasöründe: docker compose up -d"),
    ]:
        try:
            socket.create_connection((host, port), timeout=2).close()
        except OSError:
            sorunlar.append(f"  - {ad} ({host}:{port}) çalışmıyor.\n    Çözüm: {cozum}")
    if sorunlar:
        print("Başlatılamadı:\n" + "\n".join(sorunlar))
        sys.exit(1)


def main():
    on_kontrol()
    if "--ikizleri-koru" not in sys.argv:
        subprocess.run([sys.executable, "ikizleri_olustur.py"], cwd=A.KLASOR, check=True)

    ortam = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")   # Windows'ta Türkçe karakterler
    surecler = []
    for ad, dosya in SERVISLER:
        p = subprocess.Popen([sys.executable, "-u", dosya], cwd=A.KLASOR, text=True, encoding="utf-8",
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ortam)
        threading.Thread(target=aktar, args=(ad, p), daemon=True).start()
        surecler.append((ad, p))
        time.sleep(1)

    adres = f"http://localhost:{A.SUNUCU_PORT}"
    time.sleep(2)
    print(f"\nArayüz: {adres}  (durdurmak için Ctrl+C)\n")
    webbrowser.open(adres)
    try:
        while True:
            for ad, p in surecler:
                if p.poll() is not None:
                    raise RuntimeError(f"'{ad.strip()}' servisi durdu (çıkış kodu {p.returncode})")
            time.sleep(1)
    except (KeyboardInterrupt, RuntimeError) as e:
        if isinstance(e, RuntimeError):
            print(f"\nHATA: {e}")
        print("Servisler durduruluyor...")
        for _, p in surecler:
            p.terminate()


if __name__ == "__main__":
    main()
