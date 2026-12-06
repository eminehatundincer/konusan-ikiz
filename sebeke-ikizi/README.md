# Su Şebekesi Dijital İkizi

Pompa istasyonu, depo ve beş mahalle bölgesinden oluşan küçük bir içme suyu şebekesinin dijital ikizi. Gerçek tesislerdeki gibi sahadan MQTT ile veri toplar, ikizi Eclipse Ditto'da tutar, kendi hidrolik modeliyle "olması gereken" değerleri hesaplar ve sapmaları bir SCADA arayüzünde gösterir.

![SCADA arayüzü](../docs/img/sebeke_arayuz.png)

## Mimari

```
                 ┌──────────────────────┐  MQTT   ┌───────────┐  MQTT   ┌──────────────────┐  HTTP  ┌───────────────┐
 senaryo.json -> │ saha_simulatoru.py   │ ──────> │ Mosquitto │ ──────> │ mqtt_ditto_      │ ─────> │ Eclipse Ditto │
 (arızalar)      │ "gerçek dünya":      │         └───────────┘         │ koprusu.py       │        │ 12 ikiz       │
                 │ arızalı hidrolik +   │                               └──────────────────┘        │ olcum +       │
                 │ sensör gürültüsü     │                                                           │ beklenen      │
                 └──────────────────────┘                               ┌──────────────────┐  HTTP  │               │
                                                                        │ ikiz_modeli.py   │ <────> │               │
                                                                        │ arızasız hidrolik│        └───────┬───────┘
                                                                        │ model (WNTR)     │                │ HTTP
                                                                        └──────────────────┘        ┌───────┴───────┐
                                                                                                     │ sunucu.py     │ WebSocket
                                                                                                     │ tazelik,      │ ─────────> tarayıcı
                                                                                                     │ alarmlar,     │            (arayuz/)
                                                                                                     │ geçmiş        │
                                                                                                     └───────────────┘
```

| Bileşen | Görevi |
|---|---|
| `sebeke.py` | Şebekenin tanımı: düğümler, borular, pompalar, depo, talep deseni ve Ditto ikizlerinin listesi |
| `saha_simulatoru.py` | "Gerçek dünya": şebekeyi arızalarıyla birlikte [WNTR](https://github.com/USEPA/WNTR)/EPANET ile çözer, depo seviyesini zamanda ilerletir, sensör ölçümlerini gürültü ve sensör arızalarıyla MQTT'ye yayınlar |
| `mqtt_ditto_koprusu.py` | MQTT telemetrisini ilgili Ditto ikizinin `olcum` özelliğine yazar |
| `ikiz_modeli.py` | İkizin kendi fizik modeli: ölçülen depo seviyesi ve pompa durumlarıyla şebekeyi **arızasız** varsayarak çözer, sonucu `beklenen` özelliğine yazar |
| `sunucu.py` | Ölçüm ile modeli karşılaştırır, veri tazeliğini ve alarmları hesaplar, geçmişi SQLite'a kaydeder, arayüze WebSocket ile gönderir |
| `arayuz/` | SCADA ekranı: şebeke şeması, alarm listesi, varlık ayrıntısı ve trend grafiği |
| `senaryo.json` | Günün hangi saatinde hangi arızanın olacağı. Yalnızca saha simülatörü okur |
| `calistir.py` | Dört servisi tek komutla başlatır ve çıktılarını tek pencerede toplar |

### İkizler

Ditto'da 12 ikiz bulunur: 3 pompa (`P1` ana, `P2` depo seviyesine göre çalışan, `P3` yedek), depo `T1`, 5 basınç sensörü (`S1`–`S5`), 2 debimetre (`F1` ana hat, `F2` depo hattı) ve simülasyon saati. Her ikizin `olcum` (sahadan gelen) ve `beklenen` (modelin hesapladığı) özellikleri vardır.

### Arıza senaryoları

| Arıza | Fiziksel etkisi | Arayüzde nasıl görünür |
|---|---|---|
| Boru kaçağı (`kacak`) | Talep artar, depo beklenenden hızlı boşalır, basınçlar düşer | F2 depo debisinde ve basınçlarda sapma |
| Pompa aşınması (`pompa_asinma`) | Pompanın basma yüksekliği ve debisi düşer | Pompa debisinde ve F1'de sapma |
| Sensör susması (`sensor_sustu`) | Sensör mesaj göndermez | Mor kesik çerçeve, "N sn'dir veri yok" |
| Sensör takılması (`sensor_takildi`) | Aynı değer, taze zaman damgasıyla gelmeye devam eder | Tazelik kontrolü yakalayamaz; yalnızca model sapması büyüdükçe görünür |
| Kalibrasyon kayması (`sensor_kaymasi`) | Ölçüm zamanla gerçekten uzaklaşır | Basınç sapması zamanla artar |

### Alarm kuralları

`ayarlar.py` içinde tanımlıdır: veri `BAYAT_ESIK_SN` (10 sn) boyunca gelmezse kritik; basınç 2–8 bar dışına çıkarsa kritik; ölçüm ile model arasındaki fark basınçta 0,25 bar, debide 5 L/s'yi aşarsa uyarı; depo 1,5 m'nin altına inerse uyarı. Simülasyonda 1 gerçek saniye 1 dakikaya karşılık gelir (bir gün 24 dakika sürer).

### Arayüz tasarımı

Ekran, proses endüstrisindeki operatör ekranları için yaygın olarak kullanılan ISA-101 "yüksek performanslı HMI" yaklaşımını izler: gri zemin, sade ekipman çizimleri, renk yalnızca anormal durumlar için (sarı uyarı, kırmızı kritik, mor veri yok/şüpheli). Pompa çalışıyorsa içi dolu, duruyorsa içi boş çizilir.

## Kurulum

Ön koşullar: Docker Desktop, Python 3.11+, çalışan bir Eclipse Ditto kurulumu (`http://localhost:8080`, kullanıcı `ditto` / `ditto`; kurulum için [`pilot/README.md`](../pilot/README.md)).

```powershell
cd sebeke-ikizi
docker compose up -d                                   # Mosquitto MQTT broker
python -m venv ..\.venv                                # repo kökünde ortak ortam (pilot ile aynı)
..\.venv\Scripts\python -m pip install -r requirements.txt
..\.venv\Scripts\python calistir.py                    # ikizleri oluşturur, servisleri başlatır, arayüzü açar
```

Arayüz `http://localhost:3100` adresinde açılır. Servisleri ayrı ayrı çalıştırmak isterseniz `ikizleri_olustur.py`, `saha_simulatoru.py`, `mqtt_ditto_koprusu.py`, `ikiz_modeli.py` ve `sunucu.py` dosyalarını ayrı terminallerde başlatabilirsiniz.

Bağlantı adresleri ortam değişkenleriyle değiştirilebilir: `DITTO_URL`, `MQTT_HOST`, `MQTT_PORT`, `SUNUCU_PORT`.

### API

| Uç nokta | Açıklama |
|---|---|
| `GET /api/durum` | Tüm ikizlerin son durumu, veri yaşı, sapma ve aktif alarmlar |
| `GET /api/gecmis/{ikiz}` | Bir ikizin son ölçümleri ve model beklentileri |
| `GET /api/harita` | Şebeke yerleşimi |
| `WS /ws` | Saniyede bir durum güncellemesi |

## Yol haritası

- [x] Hidrolik model, saha simülatörü, MQTT, Ditto'da çoklu ikiz
- [x] Ölçüm-model karşılaştırması, tazelik ve alarmlar
- [x] SCADA arayüzü
- [ ] Yapay zekâ asistanı: MCP sunucusu ve arayüzdeki sohbet paneli; komut önerileri operatör onayıyla
- [ ] Kontrollü deney: tazelik bilgisinin biçimi × bayatlık süresi × model, tekrarlı denemeler ve önceden belirlenmiş puanlama
- [ ] Gerçek rulman/pompa arıza verisiyle (NASA IMS) daha gerçekçi arıza modelleri
