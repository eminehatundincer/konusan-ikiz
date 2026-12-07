"""Tüm servislerin ortak ayarları. Bağlantı adresleri ortam değişkenleriyle değiştirilebilir."""
import os
from pathlib import Path

KLASOR = Path(__file__).resolve().parent

# Eclipse Ditto (pilot ile aynı kurulum)
DITTO_URL = os.environ.get("DITTO_URL", "http://localhost:8080/api/2")
DITTO_AUTH = ("ditto", "ditto")

# MQTT broker (docker compose ile gelen Mosquitto)
MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", 1883))
MQTT_KOK = "sebeke"                 # konu yapısı: sebeke/<ikiz>/telemetri

# Zaman: 1 gerçek saniye = ZAMAN_OLCEGI simülasyon saniyesi (60 -> 1 gün = 24 dakika)
ZAMAN_OLCEGI = 60
BASLANGIC_SAATI = 6 * 3600          # simülasyon 06:00'da başlar
ADIM_SN = 1.0                       # gerçek zamanda yayın aralığı

# Saha simülatörünün gerçek durumu yazdığı veritabanı (arayüze ve LLM'e gösterilmez)
GERCEK_DB = KLASOR / "veri" / "saha_gercek.db"
# Arka ucun ölçüm geçmişini tuttuğu veritabanı
GECMIS_DB = KLASOR / "veri" / "ikiz_gecmis.db"
SENARYO = KLASOR / "senaryo.json"

# Alarm kuralları
BAYAT_ESIK_SN = 10                  # gerçek saniye: bu kadar süre veri gelmezse "veri yok"
# Ölçüm ile modelin beklentisi arasındaki fark bu değerleri aşarsa "sapma" uyarısı
SAPMA_ESIK = {"basinc": 0.25, "debi": 5.0, "pompa": 5.0}   # bar, L/s, L/s
DEPO_DUSUK_M = 1.5
# Alarm salınımını önlemek için gecikme ve histerezis (gerçek saniye)
ALARM_ACMA_SN = 3                   # eşik bu kadar süre üst üste aşılınca alarm açılır
ALARM_KAPAMA_ORAN = 0.8             # sapma eşiğin %80'inin altına inmeli...
ALARM_KAPAMA_SN = 5                 # ...ve bu kadar süre orada kalmalı ki alarm kapansın

# Yapay zekâ asistanı (Claude Code CLI ile çalışır)
CLAUDE_KOMUTU = os.environ.get("CLAUDE_KOMUTU", "claude")
ASISTAN_MODELI = os.environ.get("ASISTAN_MODELI")          # boşsa Claude Code'un varsayılanı
TAZELIK_MODU = os.environ.get("TAZELIK_MODU", "yas")       # yok / ham / yas / uyari (bkz. mcp_sunucu.py)
ASISTAN_ZAMAN_ASIMI_SN = 180

# Arayüz
SUNUCU_PORT = int(os.environ.get("SUNUCU_PORT", 3100))   # 3000 sık kullanıldığı için 3100
