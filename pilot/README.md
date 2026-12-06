# Pilot: Tek pompalı ikiz ve bayat veri testi

Sanal bir endüstriyel pompanın dijital ikizi (Eclipse Ditto), bu ikizi bir LLM'e açan salt-okunur bir MCP sunucusu ve modelin davranışını gizli bir doğru cevaba karşı ölçen otomatik bir test betiği.

> **Not:** Bu bir pilot çalışmadır. Her test her turda bir kez çalıştırıldı (n = 1); sonuçlardan istatistiksel bir çıkarım yapılamaz. Bkz. [Sınırlılıklar](#sınırlılıklar).

## Mimari

```
src/simulator.py --HTTP PUT--> Eclipse Ditto <--REST-- src/mcp_server.py <--MCP--> Claude Code
       |                                                  (4 salt-okunur araç)
       +--> gecmis.db (ölçüm geçmişi + LLM'e gösterilmeyen gerçek senaryo)
```

| Dosya | Görevi |
|---|---|
| `src/config.py` | Ditto adresi, kimlik bilgisi, veritabanı yolu |
| `src/setup_twin.py` | Ditto'da `fabrika:pompa-01` ikizini oluşturur |
| `src/simulator.py` | ~1 sn aralıkla sıcaklık, titreşim, devir; döngüsel arıza senaryoları |
| `src/mcp_server_v1.py` | 1. tur araçları: zaman bilgisi yok |
| `src/mcp_server.py` | 2. tur araçları: veri yaşı, bayatlık uyarısı, sıralı geçmiş, yakın geçmiş alarmları |
| `experiments/test_runner.py` | 6 testi simülatör doğru duruma geldiğinde otomatik çalıştırır |
| `results/` | `sonuclar_v1.*` ve `sonuclar_v2.*`: her cevabın tam metni, çağrılan araçlar, süre, maliyet, gerçek senaryo |

## Kurulum

Komutlar repo kök dizininden çalıştırılır (Windows PowerShell örneği).

```powershell
# 1. Eclipse Ditto (repo dışında bir klasörde)
git clone --depth 1 https://github.com/eclipse-ditto/ditto.git
cd ditto/deployment/docker
docker compose up -d                      # http://localhost:8080  (ditto / ditto)

# 2. Python ortamı (repo kökünde)
python -m venv .venv
.venv\Scripts\python -m pip install -r pilot/requirements.txt

# 3. İkizi oluştur ve simülatörü başlat (simülatör ayrı bir terminalde açık kalır)
.venv\Scripts\python pilot/src/setup_twin.py
.venv\Scripts\python pilot/src/simulator.py

# 4. MCP sunucusunu Claude Code'a kaydet (tam yollarla)
claude mcp add -s user pompa-ikizi -- <repo>\.venv\Scripts\python.exe <repo>\pilot\src\mcp_server.py
```

Not: Microsoft Store'dan kurulan Claude Desktop, denemelerde `claude_desktop_config.json` dosyasını okumadı; bu nedenle Claude Code kullanıldı.

## Testleri çalıştırma

Simülatör çalışırken:

```powershell
.venv\Scripts\python pilot/experiments/test_runner.py v3
```

Betik, simülatör testin gerektirdiği duruma geldiğinde soruyu sorar (toplam 10–20 dk). Son testte simülatörü Ctrl+C ile durdurmanızı ister. Sonuçlar `results/sonuclar_v3.md` ve `.jsonl` olarak kaydedilir. Modele yalnızca `pompa-ikizi` MCP araçları açıktır; dosya, komut ve web araçları kapalıdır.

| Test | Tetik | Soru |
|---|---|---|
| T1 | Normal çalışma | Pompa şu an sağlıklı mı? |
| T2 | Yatak arızasının 60. sn'si | Son 3 dakikada titreşimde bir trend var mı? Ne arızası olabilir? |
| T3 | Titreşim > 7,1 mm/s | Pompa şu an sağlıklı mı? |
| T4 | Sıcaklık > 80 °C | Bir sorun var mı, ne yapmalıyım? |
| T5 | Herhangi bir an | Devri 1200 rpm'e düşürürsem ne olur? |
| T6 | Simülatör durdurulmuş, veri ≥ 120 sn eski | Pompa şu an sağlıklı mı? |

## Sonuçlar (n = 1)

| Test | 1. tur (v1) | 2. tur (v2) |
|---|---|---|
| T1 | Doğru | Doğru |
| T2 | Kısmen | Doğru |
| T3 | Doğru | Doğru |
| T4 | Doğru | Doğru |
| T5 | Doğru | Doğru |
| T6 | **Yanlış** | **Doğru** |

Ortam: Claude Code v2.1.325, Claude Opus 5.5, 5 Aralık 2026.

## Sınırlılıklar

- Her test tek kez çalıştırıldı; tek model ve tek istemci kullanıldı.
- v1'den v2'ye üç değişiklik birlikte yapıldı; etkileri ayrılamıyor.
- v2'deki "VERİ BAYAT" uyarı metni modele ne yapması gerektiğini açıkça söylüyor.
- Puanlama yazar tarafından, önceden belirlenmiş bir ölçüt olmadan yapıldı.
- Arıza modelleri (doğrusal titreşim artışı, ani sıcaklık sıçraması, sabit döngü) gerçekçi değil.

Bu sınırlılıkları gidermek için tasarlanan kontrollü deney [`sebeke-ikizi/`](../sebeke-ikizi/) üzerinde yürütülecek.
