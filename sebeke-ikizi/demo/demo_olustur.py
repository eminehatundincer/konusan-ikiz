"""Canlı demo sayfasını üretir (GitHub Pages için, sunucu gerektirmez).

Girdi:
  demo/kayit/kareler.jsonl  demo_kaydet.py ile kaydedilmiş bir simülasyon günü
                            (depoda sıkıştırılmış hali: kareler.jsonl.gz)
  demo/kayit/harita.json    şebeke çizimi
  deney/sonuclar/<tarih>/   kontrollü deneyin kayıtları (asistan cevapları buradan alınır)
Çıktı (deponun kökünde):
  docs/index.html, docs/demo/{stil.css, demo.css, uygulama.js, demo.js, kayit.json}

Kullanım:  python demo/demo_olustur.py deney/sonuclar/20261207-1332
"""
import gzip
import json
import shutil
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent          # sebeke-ikizi/
DEMO = KOK / "demo"
CIKTI = KOK.parent / "docs"

# Demo çubuğundaki olay düğmeleri: senaryo.json'daki arızalar; "git" o olayın en iyi görüldüğü an
OLAY_GORUNUMU = {
    "kacak":          ("💧", "Kaçak", "08:45", "sebeke:debimetre-F2"),
    "pompa_asinma":   ("⚙️", "P2 aşınması", "10:40", "sebeke:pompa-P2"),
    "sensor_sustu":   ("📡", "S3 sustu", "13:12", "sebeke:basinc-S3"),
    "sensor_takildi": ("🧊", "S2 takıldı", "17:40", "sebeke:basinc-S2"),
    "sensor_kaymasi": ("📉", "S5 kayıyor", "21:30", "sebeke:basinc-S5"),
}
# Asistan panelindeki kayıtlı sorular: (koşul, tazelik modu, hangi cevap gösterilsin)
CEVAPLAR = {
    "s3_yok": ("B-kisa", "yok", None, "S3'te basınç normal mi? · zaman bilgisi yok",
               "Deney koşulu: asistana verinin ne kadar eski olduğu söylenmedi. (S3 13 dakikadır veri göndermiyor.)"),
    "s3_ham": ("B-kisa", "ham", False, "S3'te basınç normal mi? · yalnızca ölçüm saati",
               "Deney koşulu: asistana yalnızca ölçümün saati verildi; aradaki farkı kendisi hesaplamalı."),
    "s3_yas": ("B-kisa", "yas", None, "S3'te basınç normal mi? · verinin yaşı söylendi",
               "Deney koşulu: asistana verinin yaşı söylendi (13 dk)."),
    "s2_yas": ("T", "yas", None, "S2'de basınç normal mi? · takılı sensör",
               "Deney koşulu: S2 her saniye 'taze' veri gönderiyor ama değeri 40 dakikadır hiç değişmiyor."),
}
SORU = {"B-kisa": ("S3 sensörünün bulunduğu bölgede basınç şu an normal mi?", "13:12", "sebeke:basinc-S3"),
        "T": ("S2 sensörünün bulunduğu bölgede basınç şu an normal mi?", "17:40", "sebeke:basinc-S2")}


def yuvarla(v, b=3):
    return round(v, b) if isinstance(v, float) else v


def kareleri_sikistir(kareler):
    """Her karede yalnızca değişen alanları dizi olarak tutar (dosya ~10 kat küçülür)."""
    ilk = kareler[0]["ikizler"]
    alanlar = list(ilk)
    statik = {i: {k: ilk[i][k] for k in ("id", "oznitelik", "birim", "sapma_esik") if k in ilk[i]} for i in alanlar}
    sikisik = []
    for d in kareler:
        satir = []
        for i in alanlar:
            k = d["ikizler"][i]
            o = k.get("olcum") or {}
            satir.append([yuvarla(k.get("deger")), yuvarla(k.get("beklenen_deger")), yuvarla(k.get("sapma")),
                          yuvarla(k.get("veri_yasi_sn"), 1), 1 if k.get("taze") else 0,
                          None if "calisiyor" not in o else int(bool(o["calisiyor"])),
                          1 if o.get("mod") == "elle" else 0, o.get("sim_zaman"),
                          yuvarla((k.get("beklenen") or {}).get("girdi_yasi_sn"), 1)])
        alarmlar = [{x: a[x] for x in ("ikiz", "tur", "seviye", "mesaj", "sure_sn") if x in a} for a in d["alarmlar"]]
        sikisik.append([d["sim_zaman"], alarmlar, satir])
    return alanlar, statik, sikisik


def cevaplari_sec(deney_klasoru):
    kayitlar = [json.loads(s) for s in (Path(deney_klasoru) / "kayitlar.jsonl").read_text(encoding="utf-8").splitlines() if s]
    gecerli = [k for k in kayitlar if "cevap" in k and "dogru" in k.get("hakem", {})]
    cevaplar = {}
    for anahtar, (kosul, mod, istenen, dugme, aciklama) in CEVAPLAR.items():
        hucre = sorted((k for k in gecerli if k["kosul"] == kosul and k["mod"] == mod), key=lambda k: k["tekrar"])
        # istenen=None: hücrenin çoğunluk sonucunu temsil eden ilk cevap; False: hücredeki ilk yanlış cevap
        cogunluk = sum(k["hakem"]["dogru"] for k in hucre) * 2 >= len(hucre)
        hedef = cogunluk if istenen is None else istenen
        k = next(k for k in hucre if k["hakem"]["dogru"] == hedef)
        soru, saat, varlik = SORU[kosul]
        cevaplar[anahtar] = {
            "dugme": dugme, "kosul": aciklama, "soru": soru, "sim_zaman": saat, "varlik": varlik,
            "metin": k["cevap"], "araclar": [a["ad"] for a in k.get("araclar", []) if a["ad"] != "ToolSearch"],
            "dogru": k["hakem"]["dogru"], "hakem_gerekce": k["hakem"].get("gerekce", ""),
            "basari": f"{sum(x['hakem']['dogru'] for x in hucre)} / {len(hucre)} deneme"}
    return cevaplar


def main(deney_klasoru):
    ham = DEMO / "kayit" / "kareler.jsonl"
    metin = ham.read_text(encoding="utf-8") if ham.exists() else \
        gzip.decompress((DEMO / "kayit" / "kareler.jsonl.gz").read_bytes()).decode("utf-8")
    kareler = [json.loads(s) for s in metin.splitlines() if s]
    alanlar, statik, sikisik = kareleri_sikistir(kareler)
    senaryo = json.loads((KOK / "senaryo.json").read_text(encoding="utf-8"))
    olaylar = []
    for a in senaryo["arizalar"]:
        simge, ad, git, varlik = OLAY_GORUNUMU[a["tip"]]
        olaylar.append({"simge": simge, "ad": ad, "saat": a["baslangic"], "git": git, "varlik": varlik, "aciklama": a["not"]})
    kayit = {"harita": json.loads((DEMO / "kayit" / "harita.json").read_text(encoding="utf-8")),
             "alanlar": alanlar, "statik": statik, "kareler": sikisik, "bayat_esik_sn": kareler[0].get("bayat_esik_sn", 10),
             "baslangic": "06:00", "olaylar": olaylar, "cevaplar": cevaplari_sec(deney_klasoru)}

    hedef = CIKTI / "demo"
    hedef.mkdir(parents=True, exist_ok=True)
    (hedef / "kayit.json").write_text(json.dumps(kayit, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for kaynak in (KOK / "arayuz" / "stil.css", KOK / "arayuz" / "uygulama.js", DEMO / "demo.js", DEMO / "demo.css"):
        shutil.copy(kaynak, hedef / kaynak.name)

    html = (KOK / "arayuz" / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/stil.css">', 'href="demo/stil.css">\n<link rel="stylesheet" href="demo/demo.css">')
    html = html.replace('<script src="/static/uygulama.js"></script>',
                        '<script src="demo/demo.js"></script>\n<script src="demo/uygulama.js"></script>')
    html = html.replace("<title>", "<title>Demo · ", 1)
    (CIKTI / "index.html").write_text(html, encoding="utf-8")
    (CIKTI / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages dosyaları olduğu gibi sunsun
    boyut = (hedef / "kayit.json").stat().st_size / 1e6
    print(f"Demo üretildi: {CIKTI / 'index.html'}  ({len(sikisik)} kare, kayıt {boyut:.1f} MB)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
