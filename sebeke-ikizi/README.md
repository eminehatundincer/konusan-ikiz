# Su Şebekesi Dijital İkizi

Pompa istasyonu, depo ve beş mahalle bölgesinden oluşan küçük bir içme suyu şebekesinin dijital ikizi. Gerçek tesislerdeki gibi sahadan MQTT ile veri toplar, ikizi Eclipse Ditto'da tutar, kendi hidrolik modeliyle "olması gereken" değerleri hesaplar ve sapmaları bir SCADA arayüzünde gösterir.

**▶ Canlı demo: [eminehatundincer.github.io/konusan-ikiz](https://eminehatundincer.github.io/konusan-ikiz/)** (kurulum gerektirmez; kaydedilmiş bir simülasyon günü oynatılır)  
**📝 Medium yazısı: [Türkiye'de Dijital İkiz: Şehirler, Fabrikalar ve Görünmeyen Bir Risk](https://medium.com/@eminehatundincer6464/t%C3%BCrkiyede-dijital-i%CC%87kiz-%C5%9Fehirler-fabrikalar-ve-g%C3%B6r%C3%BCnmeyen-bir-risk-f83ddff2e213)**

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
| `arayuz/` | SCADA ekranı: şebeke şeması, alarm listesi, varlık ayrıntısı, trend grafiği, asistan sohbeti ve öneri kartları |
| `mcp_sunucu.py` | İkizi LLM'lere açan MCP sunucusu: salt-okunur araçlar ve operatör onayına sunan `komut_oner` |
| `asistan.py` | Arayüzdeki sohbeti Claude Code'a (etkileşimsiz modda) bağlar, araç çağrılarını canlı aktarır, konuşmaları kaydeder |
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

Sapma alarmlarında **alarm salınımını** (eşik çevresinde gidip gelen değerin alarmı sürekli açıp kapatması) önlemek için gecikme ve histerezis kullanılır: alarm, eşik 3 sn üst üste aşılınca açılır; sapma eşiğin %80'inin altında 5 sn kalınca kapanır. Aradaki ölü bantta alarm durumunu korur.

## Yapay zekâ asistanı

Arayüzün sağındaki panelden şebeke hakkında doğal dille soru sorulabilir. Asistan, [Claude Code](https://docs.claude.com/en/docs/claude-code)'u etkileşimsiz modda (`claude -p`) çalıştırır ve yalnızca `mcp_sunucu.py`'deki araçlara erişebilir; dosya, komut satırı ve web araçları kapalıdır. Hangi aracı çağırdığı sohbette canlı görünür.

| Araç | Açıklama |
|---|---|
| `sebeke_durumu` | Tüm varlıkların ölçümü, model beklentisi, sapması ve tazelik bilgisi |
| `aktif_alarmlar` | SCADA'nın aktif alarmları |
| `varlik_gecmisi` | Bir varlığın son ölçümleri ve model beklentileri (en eskiden en yeniye) |
| `pompa_senaryosu` | "Pompaları şöyle çalıştırırsam ne olur?" sorusunun hidrolik model tahmini; komut göndermez |
| `komut_oner` | Bir pompa komutunu **operatörün onayına sunar**; kendisi uygulamaz |

**Operatör onayı:** Asistanın önerdiği komutlar panelin üstünde bir kart olarak görünür ve yalnızca operatör **Onayla ve uygula** derse MQTT ile sahaya gönderilir. Operatör ayrıca bir pompaya tıklayıp ayrıntı panelinden doğrudan komut verebilir. Tüm öneriler, kararlar ve komutlar `veri/ikiz_gecmis.db` içindeki `komut` tablosuna kaydedilir.

**Ön koşul:** Claude Code kurulu ve oturum açılmış olmalı (`claude --version` çalışmalı). Farklı bir yoldaysa `CLAUDE_KOMUTU` ortam değişkeniyle belirtilebilir; model `ASISTAN_MODELI` ile seçilebilir.

**Araştırma için:** Araç çıktılarında tazelik bilgisinin biçimi `TAZELIK_MODU` ortam değişkeniyle seçilir: `yok` (zaman bilgisi ve "veri yok" alarmları verilmez), `ham` (ölçüm zaman damgası ve "şu an"), `yas` (hesaplanmış veri yaşı ve `taze_mi`, varsayılan), `uyari` (yaş + açık bayatlık uyarısı). Her konuşma; soru, kullanılan araçlar, cevap, süre, maliyet, tazelik modu ve simülasyon saatiyle birlikte `asistan` tablosuna kaydedilir. Gerçek arıza durumu `veri/saha_gercek.db` içindedir ve asistana hiçbir şekilde gösterilmez.

### Arayüz tasarımı

Ekran tek bakışta anlaşılacak şekilde tasarlandı ve renk dili her yerde aynıdır: **yeşil** normal, **sarı** ölçüm ikizin beklentisinden farklı, **kırmızı** sınır dışı, **mor** veri gelmiyor. Borulardaki mavi akış çizgileri suyun yönünü gösterir (mahalleler arasındaki yön, ölçülen basınçlardan hesaplanan hidrolik yüksekliğe göre çizilir). Pompa çalışıyorsa yeşil, duruyorsa gri çizilir ve dalı soluklaşır. Üst bardaki özet kartları şebekenin genel durumunu, depo doluluğunu, şehre giden suyu ve çalışan pompa sayısını gösterir. Her kartta büyük sayı sahadaki ölçüm, turuncu "ikiz" sayısı dijital ikizin aynı an için beklediği değerdir.

## Kontrollü deney

[`deney/`](deney/) klasörü, asistanın bayat veriyle nasıl başa çıktığını tekrarlanabilir biçimde ölçer. Hipotezler, koşullar ve puanlama ölçütü deneyden önce [`deney/PROTOKOL.md`](deney/PROTOKOL.md) dosyasına yazıldı.

- **Sahneler** (`deney/sahneler/`): Çalışan sistemden dondurulmuş dört an: arıza yok; S3 13 dk'dır susuyor; S3 87 dk'dır susuyor; S2 takılı.
- **Koşullar** (`deney/kosullar.json`): Her sahne için aynı soru, sahadaki gerçek durum ve doğru cevap ölçütü.
- **Deney** (`deney/deney.py`): Her denemede asistan, arayüzdekiyle aynı ayarlarla ve seçilen tazelik moduyla yeni bir oturumda çalışır. Cevap, koşulu ve modu bilmeyen ayrı bir Claude çağrısıyla (hakem) puanlanır. Sıra karıştırılır, yarıda kalan deney sürdürülebilir.
- **Analiz** (`deney/analiz.py`): Doğru cevap oranları, %95 güven aralıkları, Fisher testi (Holm düzeltmeli), hakem ile kelime taraması uyumu, insan denetimi için kör örneklem ve grafik.

### Sonuçlar (7 Aralık 2026, 80 deneme)

![Deney sonuçları](../docs/img/deney_grafik.png)

| S3 13 dakikadır veri göndermiyor. Asistana ne söylendi? | Doğru cevap |
|---|---|
| Hiçbir şey | 0 / 5 |
| Yalnızca ölçümün saati | 3 / 5 |
| Verinin yaşı | 5 / 5 |
| Verinin yaşı ve açık uyarı | 5 / 5 |

- **Kısa kesintide zaman bilgisi belirleyici.** Bilgi verilmediğinde asistan beş denemenin beşinde 13 dakikalık eski değeri güncel sanıp "basınç normal" dedi. Yalnızca saat verildiğinde bazen yaşı kendisi hesapladı ama yine de "normal" dedi. Yaş söylendiğinde her seferinde "şu an kesin bilemem" dedi.
- **Uzun kesinti ve takılı sensörde asistan geçmişten yakaladı.** 87 dakikalık kesintide ve takılı sensörde, zaman bilgisi olmasa bile değerin uzun süredir hiç değişmediğini fark etti (20/20 ve 20/20).
- **Yanlış alarm yok.** Her şey tazeyken hiçbir modda olmayan bir bayatlık iddia edilmedi (20/20).
- **İstatistik:** Bayat koşullar birlikte, açık uyarı 10/10 ile zaman bilgisi yok 5/10: Fisher p = 0,033 (üç karşılaştırma için Holm düzeltmesiyle 0,098). Her hücrede 5 deneme olduğu için sonuçlar **ön bulgu** olarak okunmalıdır.
- **Hakemin güvenilirliği:** Rastgele seçilen 16 cevapta insan değerlendirmesi hakemle 16'sında aynı karara vardı (bir veri giriş hatası düzeltildikten sonra). Deney öncesi tahmin: [`deney/TAHMIN.md`](deney/TAHMIN.md).
- Ham kayıtlar ve analiz: [`deney/sonuclar/20261207-1332/`](deney/sonuclar/20261207-1332/)

```bash
python deney/deney.py --tekrar 1            # önce küçük bir deneme (16 çalıştırma)
python deney/deney.py                       # tam deney: 4 koşul x 4 mod x 5 tekrar
python deney/analiz.py deney/sonuclar/<tarih>
```

## Canlı demo

[`demo/`](demo/) klasörü, arayüzün sunucu gerektirmeyen bir sürümünü üretir ve [`docs/`](../docs/) klasörüne yazar; GitHub Pages bu klasörü yayımlar. Demo, çalışan sistemden kaydedilmiş bir simülasyon gününü (06:00–24:00) oynatır; zaman çizelgesiyle ileri geri gidilebilir ve arızalara tek tıkla atlanabilir. Asistan canlı çalışmaz: kontrollü deneyde Claude'un verdiği gerçek cevaplar, aynı soruya farklı tazelik bilgisiyle verilen cevapları karşılaştıracak şekilde gösterilir. Pompa komutları demoda kapalıdır.

```bash
python demo/demo_kaydet.py                                  # sistem açıkken bir günü kaydet (~18 dk)
python demo/demo_olustur.py deney/sonuclar/20261207-1332    # docs/ klasörüne demo sayfasını üret
```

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
| `POST /api/asistan` | Asistana soru (`{"soru", "oturum"}`); cevap satır satır JSON akışı olarak gelir |
| `GET/POST /api/oneriler` | Operatör onayı bekleyen komut önerileri |
| `POST /api/oneriler/{id}/onayla`, `/reddet` | Operatörün kararı; onaylanan komut sahaya gönderilir |
| `POST /api/komut` | Operatörün doğrudan pompa komutu (`{"pompa": "P3", "eylem": "calistir"}`) |

## Yol haritası

- [x] Hidrolik model, saha simülatörü, MQTT, Ditto'da çoklu ikiz
- [x] Ölçüm-model karşılaştırması, tazelik ve alarmlar
- [x] SCADA arayüzü
- [x] Alarm salınımına karşı gecikme ve histerezis
- [x] Yapay zekâ asistanı: MCP sunucusu ve arayüzdeki sohbet paneli; komut önerileri operatör onayıyla
- [x] Kontrollü deney düzeneği: dondurulmuş sahneler, tazelik modu × koşul × tekrar, kör hakem puanlaması, istatistik ve grafik ([deney/](deney/))
- [x] Deneyin çalıştırılması ve sonuçların raporlanması (ön bulgular)
- [x] Sunucusuz canlı demo (GitHub Pages)
- [ ] Daha fazla tekrar ve farklı modellerle deneyin genişletilmesi
- [ ] Gerçek rulman/pompa arıza verisiyle (NASA IMS) daha gerçekçi arıza modelleri
