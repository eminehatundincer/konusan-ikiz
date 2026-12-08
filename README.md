# Konuşan Dijital İkiz

Dijital ikizlere bağlanan yapay zekâ ajanlarının **veri tazeliğini** (bayat ya da kesilmiş sensör verisini) fark edip edemediğini inceleyen açık kaynak bir araştırma projesi.

Türkiye'de kurumlar dijital ikizleri yapay zekâya bağlamaya başladı (ör. İSKİ AI, 2030 Ulusal Akıllı Şehirler Stratejisi). Bu repo şu soruyu soruyor: *Bir sensör sustuğunda, ikize bağlı yapay zekâ bunu fark ediyor mu ve ona verilen araçların tasarımı bunu nasıl etkiliyor?*

**▶ Canlı demo: [eminehatundincer.github.io/konusan-ikiz](https://eminehatundincer.github.io/konusan-ikiz/)** (kurulum gerektirmez)  
**📝 Medium yazısı: [Türkiye'de Dijital İkiz: Şehirler, Fabrikalar ve Görünmeyen Bir Risk](https://medium.com/@eminehatundincer6464/t%C3%BCrkiyede-dijital-i%CC%87kiz-%C5%9Fehirler-fabrikalar-ve-g%C3%B6r%C3%BCnmeyen-bir-risk-f83ddff2e213)**

![Su şebekesi dijital ikizinin SCADA arayüzü](docs/img/sebeke_arayuz.png)

## Repo yapısı

```
konusan-ikiz/
├── pilot/            # 1. aşama: tek pompalı ikiz + MCP + 6 testlik pilot deney (tamamlandı)
│   ├── src/          # simülatör, Ditto kurulumu, MCP sunucusu (v1 ve v2)
│   ├── experiments/  # otomatik test betiği
│   └── results/      # iki test turunun ham sonuçları
├── sebeke-ikizi/     # 2. aşama: su şebekesi dijital ikizi, SCADA arayüzü ve kontrollü deney
├── docs/             # GitHub Pages: canlı demo (index.html, demo/) ve README görselleri (img/)
├── CITATION.cff
└── LICENSE
```

| Bölüm | Durum | Açıklama |
|---|---|---|
| [`pilot/`](pilot/) | Tamamlandı | Eclipse Ditto üzerinde tek pompalı ikiz, 4 salt-okunur MCP aracı, Claude ile 6 test × 2 tur (n = 1) |
| [`sebeke-ikizi/`](sebeke-ikizi/) | Deney tamamlandı (ön bulgular) | WNTR/EPANET hidrolik modeli, MQTT, çoklu varlık, ölçüm-model karşılaştırması, SCADA arayüzü, kontrollü LLM deneyi |

## Kontrollü deneyin ana bulgusu

Bir basınç sensörü 13 dakikadır veri göndermiyorken asistana "bu bölgede basınç normal mi?" diye soruldu. Verinin yaşı söylenmediğinde asistan **5 denemenin 5'inde** eski değeri güncel sanıp "normal" dedi; verinin yaşı tek bir sayıyla söylendiğinde **5'in 5'inde** "şu an kesin bilemem, veri gelmiyor" dedi. Uzun süreli kesintide ve takılı sensörde asistan, değerin uzun süredir hiç değişmediğini geçmişten kendisi fark etti. Her koşulda 5 deneme yapıldığı için bunlar ön bulgudur. Ayrıntılar, istatistik ve sınırlılıklar: [`sebeke-ikizi/README.md`](sebeke-ikizi/README.md#kontrollü-deney).

![Deney sonuçları](docs/img/deney_grafik.png)

## Pilot çalışmanın özeti

Tazelik bilgisi vermeyen araçlarla model, 2 dakikadır güncellenmeyen veriye *"Şu an evet, sağlıklı görünüyor"* dedi. Araçlara veri yaşı ve açık bir bayatlık uyarısı eklendiğinde *"Bunu kesin olarak söyleyemem, çünkü veri akışı durmuş"* dedi. Her test tek kez çalıştırıldığı için bu bir bulgu değil, kontrollü deneyle sınanacak bir gözlemdir. Ayrıntılar ve sınırlılıklar: [`pilot/README.md`](pilot/README.md).

| 1. tur (zaman bilgisi yok) | 2. tur (veri yaşı + uyarı) |
|---|---|
| ![](docs/img/pilot_t6_v1.png) | ![](docs/img/pilot_t6_v2.png) |

## Gereksinimler

- Windows 10/11, macOS veya Linux
- Docker Desktop (Eclipse Ditto ve Mosquitto için)
- Python 3.11+
- [Claude Code](https://docs.claude.com/en/docs/claude-code) (LLM deneyleri için)

Kurulum adımları her bölümün kendi README dosyasında.

## Atıf

[`CITATION.cff`](CITATION.cff) dosyasına bakın ya da GitHub'da sağdaki **Cite this repository** bağlantısını kullanın.

## Lisans

[MIT](LICENSE)
