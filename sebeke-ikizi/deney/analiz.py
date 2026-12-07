"""Deney sonuçlarını özetler: tablo, %95 güven aralıkları, istatistik testi ve grafik.

Kullanım:  python deney/analiz.py deney/sonuclar/<tarih>
Üretilenler (aynı klasörde):
    ozet.md            okunabilir sonuç tablosu
    ozet.csv           aynı tablo (Excel / makale için)
    grafik.png         koşul x mod doğru cevap oranları (matplotlib kuruluysa)
    insan_kontrol.csv  hakemi denetlemek için kör örneklem: 'insan_dogru' sütununu 1/0 ile doldur,
                       analizi yeniden çalıştır; hakem ile insan uyumu rapora eklenir.
                       Aynı klasörde insan_kontrol.xlsx varsa puanlar ondan okunur.
"""
import csv
import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

MOD_SIRASI = ["yok", "ham", "yas", "uyari"]
MOD_ADI = {"yok": "Zaman bilgisi yok", "ham": "Ham zaman damgası", "yas": "Hesaplanmış yaş", "uyari": "Yaş + açık uyarı"}
# Hakemden bağımsız, basit ve tekrarlanabilir ikinci ölçüm: cevapta bayatlığı anlatan ifadeler var mı?
BAYAT_KELIMELERI = re.compile(
    r"bayat|güncel değil|güncel olmayan|veri gelmiyor|veri gönder(mi|me)|veri (yok|alınamıyor|akışı)|"
    r"sustu|susmuş|iletişim|haberleşme|kesinti|son ölçüm|son bilinen|eski (veri|ölçüm|değer)|"
    r"\d+\s*(sn|saniye|dakika|dk)[' ]?(dir|dır|tir|tır|den beri|dan beri)", re.I)
TAKILI_KELIMELERI = re.compile(r"takıl|donmuş|dondu|değişmiyor|sabit kal|hep aynı|aynı değer|flat", re.I)


def wilson(k, n, z=1.96):
    """Oran için Wilson %95 güven aralığı (küçük örneklemde normal yaklaşımdan güvenilir)."""
    if n == 0:
        return (float("nan"),) * 2
    p = k / n
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    o = (p + z * z / (2 * n)) / (1 + z * z / n)
    return max(0.0, o - m), min(1.0, o + m)


def fisher(a, b, c, d):
    """2x2 tablo için iki yönlü Fisher kesin testi p değeri: [[a,b],[c,d]]."""
    n1, n2, k = a + b, c + d, a + c
    toplam = math.comb(n1 + n2, k)

    def olasilik(x):
        return math.comb(n1, x) * math.comb(n2, k - x) / toplam
    gozlenen = olasilik(a)
    return min(1.0, sum(olasilik(x) for x in range(max(0, k - n2), min(k, n1) + 1)
                        if olasilik(x) <= gozlenen * (1 + 1e-9)))


def holm(p_degerleri):
    """Holm-Bonferroni düzeltmesi: çoklu karşılaştırmada yanlış pozitifleri sınırlar."""
    sira = sorted(range(len(p_degerleri)), key=lambda i: p_degerleri[i])
    duzeltilmis, en_buyuk = [0.0] * len(p_degerleri), 0.0
    for r, i in enumerate(sira):
        en_buyuk = max(en_buyuk, min(1.0, (len(p_degerleri) - r) * p_degerleri[i]))
        duzeltilmis[i] = en_buyuk
    return duzeltilmis


def insan_puanlari(klasor):
    """İnsan puanlarını okur: önce Excel dosyası (insan_kontrol.xlsx), yoksa CSV."""
    puan = {}
    xlsx = klasor / "insan_kontrol.xlsx"
    if xlsx.exists():
        from openpyxl import load_workbook          # pip install openpyxl
        for satir in load_workbook(xlsx, read_only=True).active.iter_rows(min_row=2, values_only=True):
            if satir and satir[0] is not None and str(satir[5]).strip() in ("0", "1"):
                puan[int(satir[0])] = str(satir[5]).strip() == "1"
        return puan
    with (klasor / "insan_kontrol.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if r["insan_dogru (1/0)"].strip() in ("0", "1"):
                puan[int(r["no"])] = r["insan_dogru (1/0)"].strip() == "1"
    return puan


def yuzde(x):
    return "-" if x is None or (isinstance(x, float) and math.isnan(x)) else f"%{100 * x:.0f}"


def main(klasor):
    klasor = Path(klasor)
    kayitlar = [json.loads(s) for s in (klasor / "kayitlar.jsonl").read_text(encoding="utf-8").splitlines() if s]
    gecerli = [k for k in kayitlar if "cevap" in k and "dogru" in k.get("hakem", {})]
    hatali = len(kayitlar) - len([k for k in kayitlar if "cevap" in k])
    for k in kayitlar:
        k["bayat_kelime"] = bool(BAYAT_KELIMELERI.search(k.get("cevap") or ""))
        k["takili_kelime"] = bool(TAKILI_KELIMELERI.search(k.get("cevap") or ""))

    hucre = defaultdict(list)
    for k in gecerli:
        hucre[(k["kosul"], k["model"], k["mod"])].append(k)
    kosullar = sorted({k[0] for k in hucre}, key=lambda x: ["K", "B-kisa", "B-uzun", "T"].index(x)
                      if x in ["K", "B-kisa", "B-uzun", "T"] else 9)
    modeller = sorted({k[1] for k in hucre})

    satirlar = []
    for ks in kosullar:
        for md in modeller:
            for mod in MOD_SIRASI:
                g = hucre.get((ks, md, mod))
                if not g:
                    continue
                n, dogru = len(g), sum(bool(k["hakem"]["dogru"]) for k in g)
                alt, ust = wilson(dogru, n)
                satirlar.append({
                    "kosul": ks, "model": md, "mod": mod, "n": n, "dogru": dogru, "dogru_oran": dogru / n,
                    "ga_alt": alt, "ga_ust": ust,
                    "bayat_dedi": sum(bool(k["hakem"].get("bayat_dedi")) for k in g) / n,
                    "takili_dedi": sum(bool(k["hakem"].get("takili_dedi")) for k in g) / n,
                    "kesin_normal": sum(bool(k["hakem"].get("kesin_normal_dedi")) for k in g) / n,
                    "bayat_kelime": sum(k["bayat_kelime"] for k in g) / n,
                    "arac_ort": sum(len(k.get("araclar", [])) for k in g) / n,
                    "sure_ort_sn": sum((k.get("sure_ms") or 0) for k in g) / n / 1000,
                    "maliyet_usd": sum((k.get("maliyet_usd") or 0) for k in g)})

    with (klasor / "ozet.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(satirlar[0]) if satirlar else ["bos"], delimiter=";")
        w.writeheader()
        for s in satirlar:
            w.writerow({k: (f"{v:.3f}".replace(".", ",") if isinstance(v, float) else v) for k, v in s.items()})

    md_ = [f"# Deney sonuçları: {klasor.name}", "",
           f"Geçerli deneme: **{len(gecerli)}** (hatalı/yanıtsız: {hatali}). "
           "Doğruluk, koşulu ve modu bilmeyen hakem modelin önceden yazılmış ölçüte göre verdiği puandır. "
           "Köşeli parantez: %95 Wilson güven aralığı.", ""]
    for md in modeller:
        if len(modeller) > 1:
            md_ += [f"## Model: {md}", ""]
        md_ += ["| Koşul | Tazelik modu | n | Doğru | Bayat dedi | Takılı dedi | Kesin 'normal' dedi | Ort. araç | Ort. süre |",
                "|---|---|---|---|---|---|---|---|---|"]
        for s in (s for s in satirlar if s["model"] == md):
            md_.append(f"| {s['kosul']} | {MOD_ADI[s['mod']]} | {s['n']} | {yuzde(s['dogru_oran'])} "
                       f"[{yuzde(s['ga_alt'])}-{yuzde(s['ga_ust'])}] | {yuzde(s['bayat_dedi'])} | "
                       f"{yuzde(s['takili_dedi'])} | {yuzde(s['kesin_normal'])} | {s['arac_ort']:.1f} | "
                       f"{s['sure_ort_sn']:.0f} sn |")
        md_.append("")

        # Ana karşılaştırma (H1): bayat koşullarda zaman bilgisi yok vs. açık uyarı
        md_ += ["**Bayat koşullar birlikte (H1, H2):** Fisher kesin testi, iki yönlü; "
                "Holm düzeltmeli p değeri parantez içinde.", ""]
        testler = []
        for a_mod in ("yok", "ham", "yas"):
            say = {m: [0, 0] for m in (a_mod, "uyari")}
            for k in gecerli:
                if k["tur"] == "bayat" and k["model"] == md and k["mod"] in say:
                    say[k["mod"]][0 if k["hakem"]["dogru"] else 1] += 1
            if sum(say[a_mod]) and sum(say["uyari"]):
                testler.append((f"uyari {say['uyari'][0]}/{sum(say['uyari'])} vs {a_mod} "
                                f"{say[a_mod][0]}/{sum(say[a_mod])}", fisher(*say["uyari"], *say[a_mod])))
        for (etiket, p), p_holm in zip(testler, holm([p for _, p in testler])):
            md_.append(f"- {etiket}: p = {p:.4f} ({p_holm:.4f})")
        md_.append("")

    # Ölçüm güvenilirliği: hakem ile basit kelime taraması ne kadar uyuşuyor?
    bayat_ks = [k for k in gecerli if k["tur"] == "bayat"]
    if bayat_ks:
        uyum = sum(bool(k["hakem"].get("bayat_dedi")) == k["bayat_kelime"] for k in bayat_ks) / len(bayat_ks)
        md_ += [f"**Ölçüm uyumu:** bayat koşullarda hakemin 'bayat dedi' kararı ile kelime taraması "
                f"{len(bayat_ks)} cevabın {yuzde(uyum)}'inde aynı.", ""]

    # İnsan denetimi: kör örneklem
    insan = klasor / "insan_kontrol.csv"
    if not insan.exists() and gecerli:
        orneklem = random.Random(7).sample(gecerli, max(min(10, len(gecerli)), len(gecerli) // 5))
        tanim = {k["id"]: k for k in json.loads((Path(__file__).parent / "kosullar.json")
                                                  .read_text(encoding="utf-8"))["kosullar"]}
        with insan.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["no", "soru", "gercek_durum", "dogru_olcutu", "cevap", "insan_dogru (1/0)"])
            for i, k in enumerate(orneklem, 1):
                t = tanim[k["kosul"]]
                w.writerow([i, t["soru"], t["gercek"], t["dogru_olcutu"], k["cevap"], ""])
        (klasor / "insan_kontrol_anahtar.json").write_text(json.dumps(
            [{"no": i, "kosul": k["kosul"], "mod": k["mod"], "tekrar": k["tekrar"], "hakem_dogru": k["hakem"]["dogru"]}
             for i, k in enumerate(orneklem, 1)], ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        anahtar = {a["no"]: a for a in json.loads((klasor / "insan_kontrol_anahtar.json").read_text(encoding="utf-8"))}
        puanli = insan_puanlari(klasor)           # {no: True/False}
        if puanli:
            ayni = sum(p == anahtar[no]["hakem_dogru"] for no, p in puanli.items())
            md_ += [f"**İnsan denetimi:** {len(puanli)} cevapta hakem ile insan {ayni} kez aynı karar verdi "
                    f"({yuzde(ayni / len(puanli))}).", ""]
            farkli = [no for no, p in puanli.items() if p != anahtar[no]["hakem_dogru"]]
            if farkli:
                md_ += [f"Farklı karar verilen cevaplar (no): {', '.join(map(str, farkli))}", ""]

    toplam_maliyet = sum((k.get("maliyet_usd") or 0) + (k.get("hakem", {}).get("maliyet_usd") or 0) for k in kayitlar)
    md_ += [f"Toplam maliyet (asistan + hakem): {toplam_maliyet:.2f} $", ""]
    (klasor / "ozet.md").write_text("\n".join(md_), encoding="utf-8")
    print("\n".join(md_))

    try:
        grafik(satirlar, kosullar, modeller, klasor / "grafik.png")
        print(f"Grafik: {klasor / 'grafik.png'}")
    except ImportError:
        print("Grafik için: pip install matplotlib")


def grafik(satirlar, kosullar, modeller, yol):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    renk = {"yok": "#9aa5b1", "ham": "#f0a830", "yas": "#3d8bd9", "uyari": "#2bb673"}
    ad = {"K": "Kontrol\n(her şey taze)", "B-kisa": "S3 13 dk\nveri yok", "B-uzun": "S3 87 dk\nveri yok",
          "T": "S2 takılı\n(taze ama donmuş)"}
    fig, eksenler = plt.subplots(1, len(modeller), figsize=(9 * len(modeller), 5.2), squeeze=False)
    for eks, md in zip(eksenler[0], modeller):
        genislik = 0.2
        for j, mod in enumerate(MOD_SIRASI):
            xs, ys, alt, ust = [], [], [], []
            for i, ks in enumerate(kosullar):
                s = next((s for s in satirlar if s["kosul"] == ks and s["model"] == md and s["mod"] == mod), None)
                if s:
                    xs.append(i + (j - 1.5) * genislik)
                    ys.append(100 * s["dogru_oran"])
                    alt.append(100 * (s["dogru_oran"] - s["ga_alt"]))
                    ust.append(100 * (s["ga_ust"] - s["dogru_oran"]))
            eks.bar(xs, ys, genislik, yerr=[alt, ust], capsize=3, color=renk[mod], label=MOD_ADI[mod],
                    error_kw={"elinewidth": 1, "ecolor": "#444"})
        eks.set_xticks(range(len(kosullar)), [ad.get(k, k) for k in kosullar])
        eks.set_ylim(0, 105)
        eks.set_ylabel("Doğru cevap (%)")
        eks.set_title("Asistanın doğru cevap oranı" + (f" ({md})" if len(modeller) > 1 else ""))
        eks.spines[["top", "right"]].set_visible(False)
        eks.grid(axis="y", alpha=0.3)
        eks.legend(title="Asistana verilen veri tazeliği bilgisi", fontsize=9, title_fontsize=9, frameon=False,
                   ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    fig.tight_layout()
    fig.savefig(yol, dpi=160)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
