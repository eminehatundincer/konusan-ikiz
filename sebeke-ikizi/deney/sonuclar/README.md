# Deney sonuçları

| Klasör | Ne? |
|---|---|
| [`20261207-1332/`](20261207-1332/) | **Asıl deney** (80 deneme). Raporlanan sonuçlar bu klasörden gelir: [`ozet.md`](20261207-1332/ozet.md), [`grafik.png`](20261207-1332/grafik.png). |
| [`20261207-1328/`](20261207-1328/) | Asıl deneyden önce yapılan 16 denemelik prova. Kurulumun çalıştığını doğrulamak içindir, analize katılmaz. |

Dosyalar:

- `kayitlar.jsonl`: Her denemenin ham kaydı (koşul, tazelik modu, asistanın çağırdığı araçlar, cevap, hakem kararı, süre, maliyet). Kullanım sınırına takılıp yeniden yapılan denemelerin hatalı satırları da dürüstlük için silinmeden durur; analiz yalnızca geçerli kayıtları kullanır.
- `ayarlar.json`: Deneyin parametreleri, sistem istemi ve hakem istemi.
- `ozet.md`, `ozet.csv`: `analiz.py` çıktısı.
- `insan_kontrol.xlsx` / `.csv`: Kör insan denetimi örneklemi ve puanlar; `insan_kontrol_anahtar.json` hangi satırın hangi koşula ait olduğunu gösterir.
