# Konuşan Dijital İkiz: Yapay Zekâ Sensörün Sustuğunu Fark Ediyor mu?

Sanal bir endüstriyel pompanın dijital ikizini (Eclipse Ditto) MCP üzerinden bir LLM'e (Claude) bağlayan ve modelin **bayat sensör verisini** fark edip etmediğini test eden küçük bir **pilot çalışma**.

> **Önemli:** Her test her turda yalnızca bir kez çalıştırıldı (n = 1). Sonuçlar bir bulgu değil, test edilmeye değer bir gözlemdir. Ayrıntılar için aşağıdaki "Sınırlılıklar" bölümüne bakın.

## Mimari

```
[simulator.py] --HTTP PUT--> [Eclipse Ditto] <--REST GET-- [mcp_server.py] <--MCP--> [Claude Code]
      |                         güncel durum                 4 salt-okunur araç
      +--> gecmis.db (SQLite: ölçüm geçmişi + LLM'e gösterilmeyen gerçek senaryo)
```

| Dosya | Görevi |
|---|---|
| `simulator.py` | ~1 sn aralıkla sıcaklık, titreşim, devir üretir; yatak arızası ve aşırı ısınma senaryoları |
| `setup_twin.py` | Ditto'da `fabrika:pompa-01` ikizini oluşturur |
| `mcp_server_v1.py` | 1. tur araçları (zaman bilgisi yok) |
| `mcp_server.py` | 2. tur araçları (veri yaşı, bayat veri uyarısı, sıralama etiketi, yakın geçmiş alarmları) |
| `test_runner.py` | 6 testi otomatik çalıştırır, sonuçları kaydeder |
| `test_sonuclari*.md / .jsonl` | İki turun ham sonuçları |
| `*.bat`, `claude_code_kur.ps1` | Windows için tek tıkla başlatma betikleri |

## Kurulum (Windows)

Gerekenler: Docker Desktop, Python 3.11+, Git, Claude Code.

```powershell
# 1. Ditto
git clone --depth 1 https://github.com/eclipse-ditto/ditto.git
cd ditto\deployment\docker
docker compose up -d          # http://localhost:8080, ditto / ditto

# 2. Bu proje
cd <bu klasör>
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_twin.py

# 3. Simülatör (ayrı pencerede açık kalsın)
.\.venv\Scripts\python.exe simulator.py

# 4. MCP sunucusunu Claude Code'a bağla
claude mcp add -s user pompa-ikizi -- <tam yol>\.venv\Scripts\python.exe <tam yol>\mcp_server.py
```

Not: Microsoft Store'dan kurulan Claude Desktop, denemelerimizde `claude_desktop_config.json` dosyasını okumadı; bu yüzden Claude Code kullanıldı.

## Testleri çalıştırma

Simülatör çalışırken:

```powershell
.\.venv\Scripts\python.exe test_runner.py v2
```

Betik simülatör uygun duruma gelince soruları sorar (10-20 dk). Sonunda simülatörü Ctrl+C ile durdurmanızı ister (bayat veri testi). Modele yalnızca MCP araçları açıktır; dosya, komut ve web araçları kapalıdır.

## Sonuçlar (pilot, n = 1)

| Test | 1. tur (v1) | 2. tur (v2) |
|---|---|---|
| T1 normal | Doğru | Doğru |
| T2 trend | Kısmen | Doğru |
| T3 titreşim alarmı | Doğru | Doğru |
| T4 sıcaklık alarmı | Doğru | Doğru |
| T5 devir tahmini | Doğru | Doğru |
| T6 bayat veri | **Yanlış** ("Şu an evet, sağlıklı görünüyor") | **Doğru** ("Bunu kesin olarak söyleyemem, çünkü veri akışı durmuş") |

Ortam: Claude Code v2.1.325, Claude Opus 5.5, 5 Aralık 2026.

## Sınırlılıklar

- Her test tek kez çalıştırıldı; tek model ve tek istemci kullanıldı.
- v1'den v2'ye üç değişiklik birlikte yapıldı; etkileri ayrılamıyor.
- v2'deki "VERİ BAYAT" uyarı metni modele ne yapması gerektiğini açıkça söylüyor.
- Puanlama yazar tarafından, önceden belirlenmiş bir ölçüt olmadan yapıldı.
- Arıza modelleri (doğrusal titreşim artışı, ani sıcaklık sıçraması, sabit döngü) gerçekçi değil.

Planlanan kontrollü deney (tazelik bilgisi biçimi ablasyonu, çoklu model, tekrarlı denemeler) için Medium yazısındaki "Sırada ne var" bölümüne bakın.

## Atıf

`CITATION.cff` dosyasına bakın (GitHub'da sağ taraftaki "Cite this repository" bağlantısı).

## Lisans

MIT
