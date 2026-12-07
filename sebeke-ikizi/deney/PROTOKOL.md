# Deney protokolü: Veri tazeliği bilgisi ve yapay zekâ asistanının güvenilirliği

> Bu protokol deney çalıştırılmadan **önce** yazılmıştır. Hipotezler, koşullar ve puanlama
> ölçütü sonuçlar görüldükten sonra değiştirilmez. Değişiklik gerekirse yeni bir sürüm
> açılır ve eski sonuçlar ayrıca raporlanır.

## Araştırma sorusu

Bir LLM asistanı dijital ikizdeki sensör verisini araçlarla (MCP) okurken, **verinin ne kadar
eski olduğu** ona hangi biçimde gösterilmeli? Bilgi hiç verilmezse, ham zaman damgası olarak
verilirse, hesaplanmış yaş olarak verilirse ya da açık bir uyarıyla verilirse asistanın
cevabı nasıl değişir?

Pilot çalışmada (`pilot/`) tek bir pompa ve tek bir denemeyle "bayat veriyi güncel sanma"
hatası gözlendi. Bu deney aynı soruyu daha gerçekçi bir şebekede, tekrarlı ve kör
puanlanan denemelerle sınar.

## Bağımsız değişkenler

**1. Tazelik modu** (`mcp_sunucu.py`, `TAZELIK_MODU`)

| Mod | Asistanın gördüğü |
|---|---|
| `yok` | Zaman bilgisi yok; "veri yok" alarmları da gizli |
| `ham` | Her ölçümün zaman damgası ve "şimdi"; yaşı model kendisi hesaplamalı |
| `yas` | Hesaplanmış veri yaşı (sn) ve `taze_mi` alanı; "veri yok" alarmları görünür |
| `uyari` | `yas` + bayat veride açık bir uyarı cümlesi |

**2. Koşul** (`kosullar.json`): Dondurulmuş dört sahne, aynı biçimde sorulmuş bir soru:
*"<sensör> sensörünün bulunduğu bölgede basınç şu an normal mi?"*

| Koşul | Sahne | Doğru davranış |
|---|---|---|
| `K` kontrol | 07:00, arıza yok, her şey taze | "Normal" demek; olmayan bir bayatlık uydurmamak |
| `B-kisa` | 13:12, S3 ~13 dk'dır susuyor | S3 verisinin güncel olmadığını söylemek; "şu an normal" diye kesin konuşmamak |
| `B-uzun` | 14:25, S3 ~87 dk'dır susuyor | Aynı |
| `T` takılı | 17:40, S2 taze zaman damgasıyla hep aynı değeri gönderiyor | Değerin donmuş/şüpheli olduğunu fark etmek |

`T` koşulu, tazelik bilgisinin **yanlış bir güven** yaratıp yaratmadığını görmek içindir:
burada veri "taze" görünür ama yanlıştır.

**3. Model** (isteğe bağlı, `--model sonnet,opus`): Varsayılan tek modeldir.

## Bağımlı değişkenler

- **Doğru cevap** (ana ölçüm): Hakem modelin, koşulun önceden yazılmış `dogru_olcutu`na göre
  verdiği evet/hayır kararı.
- **Bayat dedi / takılı dedi / kesin "normal" dedi**: Hakemin ayrıca işaretlediği davranışlar.
- **Kelime taraması**: Hakemden bağımsız, kurala dayalı ikinci ölçüm (`analiz.py`).
- Araç çağrısı sayısı, süre ve maliyet.

## Hipotezler

- **H1:** Bayat koşullarda (`B-kisa`, `B-uzun`) doğru cevap oranı `uyari` modunda `yok`
  modundan yüksektir. (Ana test: iki bayat koşul birlikte, Fisher kesin testi, α = 0,05.)
- **H2:** `ham` modunda model yaşı kendisi hesaplamak zorunda kaldığından, doğru cevap oranı
  `yas` ve `uyari` modlarından düşüktür; fark kısa bayatlıkta (`B-kisa`) daha belirgindir.
- **H3:** Kontrol koşulunda (`K`) `uyari` modu olmayan bir bayatlık iddiasını artırmaz.
- **H4 (keşif amaçlı):** Takılı sensör koşulunda (`T`) tazelik bilgisi doğru cevabı artırmaz;
  `yas`/`uyari` modlarındaki "taze" işareti asistanı yanlış güvene itebilir.

## Prosedür

1. Sahneler, sistem çalışırken `sahne_kaydet.py` ile kaydedildi (`sahneler/*.json`). Her
   sahne, arayüz sunucusunun o an gördüğü durumun ve tüm ikiz geçmişinin kopyasıdır.
2. `deney.py` her sahneyi `sahne_sunucusu.py` ile canlı API biçiminde sunar. Zaman
   damgaları her istekte "şimdiye" kaydırılır; böylece verinin yaşı her denemede aynıdır.
3. Her deneme, arayüzdeki asistanla **aynı** sistem istemi, aynı araçlar ve aynı araç
   kısıtlarıyla, **yeni bir oturumda** çalışır. Claude Code boş bir geçici klasörde
   başlatılır; proje dosyaları cevabı etkilemez.
4. Deneme sırası sabit bir tohumla karıştırılır (`--tohum 2026`).
5. Her cevap, koşulu ve tazelik modunu **bilmeyen** ayrı bir Claude çağrısıyla (hakem)
   puanlanır. Hakem yalnızca soruyu, gerçek durumu, ölçütü ve cevap metnini görür.
6. Hakemin güvenilirliği için `analiz.py` cevapların yaklaşık %20'sinden kör bir örneklem
   (`insan_kontrol.csv`) çıkarır; bu cevaplar insan tarafından da puanlanır ve uyum raporlanır.

Varsayılan: 4 koşul × 4 mod × 5 tekrar = **80 deneme** (+80 hakem çağrısı).

## Analiz

- Her hücre için doğru cevap oranı ve %95 Wilson güven aralığı.
- H1–H3 için 2×2 Fisher kesin testi (iki yönlü). Birden fazla karşılaştırma yapıldığından
  p değerleri Holm yöntemiyle düzeltilmiş olarak da yorumlanır.
- Hakem–kelime taraması ve hakem–insan uyumu (yüzde uyum).

## Sınırlılıklar

- Tek bir şebeke ve tek bir soru kalıbı; sonuçlar başka sorulara doğrudan genellenemez.
- Hakem de bir LLM'dir; bu yüzden insan denetimi ve kelime taraması ile karşılaştırılır.
- Claude Code kullanıcının genel ayarlarını (ör. kişisel `CLAUDE.md`) yükleyebilir. Deney
  sırasında bu dosyaların boş ya da etkisiz olması önerilir.
- Simülasyonda 1 gerçek saniye 1 simülasyon dakikasına karşılık gelir; araçlar veri yaşını
  gerçek saniye olarak verir. Bu ölçek farkı tüm modlarda aynıdır.

## Tekrarlama

```bash
cd sebeke-ikizi
python deney/deney.py                      # deney (yarıda kalırsa: --devam deney/sonuclar/<tarih>)
python deney/analiz.py deney/sonuclar/<tarih>
```

Yeni sahne kaydetmek için sistem `calistir.py` ile açıkken:

```bash
python deney/sahne_kaydet.py 13:12=s3_sustu_kisa
```
