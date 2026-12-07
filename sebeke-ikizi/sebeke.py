"""Su şebekesinin tanımı: hidrolik model, harita yerleşimi ve sensör listesi.

Bu dosya hem "saha simülatörü" (gerçek dünya) hem de "ikiz modeli" (dijital ikizin
kendi fizik modeli) tarafından kullanılır. İkisi aynı şebekeyi bilir; fark,
sahada arızalar olması ve ikizin bunlardan habersiz olmasıdır.

Birimler: WNTR içinde SI (m, m3/s). Dışarıya L/s ve bar olarak verilir.
"""
import os
import tempfile

import wntr

# ---------------------------------------------------------------- şebeke yapısı
KAYNAK_HEAD_M = 50.0          # arıtma tesisi çıkış haznesi su seviyesi (m)
POMPA_DEBI_M3S = 0.05         # tasarım noktası: 50 L/s
POMPA_HEAD_M = 60.0           # tasarım noktasında basma yüksekliği

# düğüm: (ad, kot_m, taban_talep_m3s, x, y, görünen ad)
DUGUMLER = [
    ("J_PS", 50.0, 0.0,   34, 50, "Pompa istasyonu çıkışı"),
    ("J1",   60.0, 0.0,   52, 50, "Ana dağıtım noktası"),
    ("J2",   55.0, 0.012, 72, 68, "Mahalle A"),
    ("J3",   50.0, 0.010, 95, 70, "Mahalle A2"),
    ("J4",   45.0, 0.015, 72, 32, "Mahalle B"),
    ("J5",   40.0, 0.010, 95, 28, "Mahalle B2"),
    ("J6",   35.0, 0.013, 112, 50, "Mahalle C (sahil)"),
]

# boru: (ad, başlangıç, bitiş, uzunluk_m, çap_m)
BORULAR = [
    ("PL1", "J_PS", "J1", 2000, 0.40),
    ("PT1", "J1", "T1", 300, 0.40),
    ("P12", "J1", "J2", 800, 0.30),
    ("P23", "J2", "J3", 700, 0.25),
    ("P14", "J1", "J4", 900, 0.30),
    ("P45", "J4", "J5", 650, 0.25),
    ("P36", "J3", "J6", 600, 0.25),
    ("P56", "J5", "J6", 600, 0.25),
    ("P24", "J2", "J4", 1000, 0.20),
]

TANK = dict(ad="T1", kot=95.0, baslangic=4.0, min=0.5, max=8.0, cap=20.0, x=52, y=82)
KAYNAK = dict(ad="R1", x=4, y=50)
POMPALAR = ["P1", "P2", "P3"]          # R1 -> J_PS, paralel
POMPA_KONUM = {"P1": (14, 37), "P2": (14, 50), "P3": (14, 63)}

# P2 depo seviyesine göre çalışır; P3 yedek (operatör devreye alır)
P2_AC_SEVIYE = 3.0
P2_KAPA_SEVIYE = 7.0

# 24 saatlik talep çarpanı (saat başı): gece düşük, sabah ve akşam pik
TALEP_DESENI = [0.55, 0.5, 0.45, 0.45, 0.5, 0.65, 0.95, 1.4, 1.5, 1.3, 1.15, 1.1,
                1.1, 1.05, 1.0, 1.0, 1.05, 1.2, 1.4, 1.45, 1.35, 1.1, 0.85, 0.65]


def model_olustur(pompa_asinma=None, kacaklar=None):
    """Şebekenin WNTR modelini kurar.

    pompa_asinma: {"P2": 0.85} -> P2'nin basma yüksekliği %85'e düşer
    kacaklar:     {"J5": 0.004} -> J5'te emitör (kaçak) katsayısı
    """
    wn = wntr.network.WaterNetworkModel()
    wn.options.time.duration = 0
    wn.options.time.hydraulic_timestep = 60
    wn.options.time.pattern_timestep = 3600
    wn.add_pattern("talep", TALEP_DESENI)

    wn.add_reservoir(KAYNAK["ad"], base_head=KAYNAK_HEAD_M, coordinates=(KAYNAK["x"], KAYNAK["y"]))
    for ad, kot, talep, x, y, _ in DUGUMLER:
        wn.add_junction(ad, base_demand=talep, demand_pattern="talep" if talep else None,
                        elevation=kot, coordinates=(x, y))
    wn.add_tank(TANK["ad"], elevation=TANK["kot"], init_level=TANK["baslangic"],
                min_level=TANK["min"], max_level=TANK["max"], diameter=TANK["cap"],
                coordinates=(TANK["x"], TANK["y"]))
    for ad, a, b, uz, cap in BORULAR:
        wn.add_pipe(ad, a, b, length=uz, diameter=cap, roughness=110)

    pompa_asinma = pompa_asinma or {}
    for p in POMPALAR:
        oran = pompa_asinma.get(p, 1.0)
        egri = f"egri_{p}"
        wn.add_curve(egri, "HEAD", [(POMPA_DEBI_M3S, POMPA_HEAD_M * oran)])
        wn.add_pump(p, KAYNAK["ad"], "J_PS", pump_type="HEAD", pump_parameter=egri)

    for dugum, katsayi in (kacaklar or {}).items():
        wn.get_node(dugum).emitter_coefficient = katsayi
    return wn


def anlik_coz(wn, saat_sn, depo_seviye, pompa_durum):
    """Verilen an için tek adımlık (statik) hidrolik çözüm.

    saat_sn: günün kaçıncı saniyesi (talep deseni için)
    depo_seviye: T1'in o anki su seviyesi (m)
    pompa_durum: {"P1": True, "P2": False, ...}
    Dönen: {"basinc_bar": {dugum: bar}, "pompa_debi_Ls": {...}, "ana_hat_debi_Ls": float,
            "depo_debi_Ls": float (+ dolum, - boşalma)}
    """
    wn.options.time.start_clocktime = int(saat_sn)
    wn.options.time.pattern_start = int(saat_sn)   # talep deseni o saatten başlasın
    wn.get_node(TANK["ad"]).init_level = max(TANK["min"], min(TANK["max"], depo_seviye))
    for p in POMPALAR:
        pompa = wn.get_link(p)
        pompa.initial_status = wntr.network.LinkStatus.Open if pompa_durum.get(p) else wntr.network.LinkStatus.Closed
    sim = wntr.sim.EpanetSimulator(wn)
    # EPANET geçici dosyaları: süreç başına ayrı ad (paralel çalışan servisler çakışmasın)
    r = sim.run_sim(file_prefix=os.path.join(tempfile.gettempdir(), f"sebeke_{os.getpid()}"))
    basinc = r.node["pressure"].iloc[0]
    debi = r.link["flowrate"].iloc[0]
    return {
        "basinc_bar": {d[0]: round(float(basinc[d[0]]) * 0.0980665, 3) for d in DUGUMLER},
        "pompa_debi_Ls": {p: round(max(0.0, float(debi[p])) * 1000, 2) for p in POMPALAR},
        "ana_hat_debi_Ls": round(float(debi["PL1"]) * 1000, 2),
        "depo_debi_Ls": round(float(debi["PT1"]) * 1000, 2),
    }


# ---------------------------------------------------------------- ikizler (Ditto Thing'leri)
# Her sensör/varlık bir Ditto Thing'i. Basınç sensörleri mahalle düğümlerinde.
BASINC_SENSORLERI = {"S1": "J2", "S2": "J3", "S3": "J4", "S4": "J5", "S5": "J6"}
BASINC_MIN_BAR = 2.0
BASINC_MAX_BAR = 8.0


def ikiz_listesi():
    """Ditto'da oluşturulacak Thing'lerin tanımı (id -> öznitelikler)."""
    ikizler = {}
    for p in POMPALAR:
        x, y = POMPA_KONUM[p]
        ikizler[f"sebeke:pompa-{p}"] = {"tip": "pompa", "ad": f"Pompa {p}", "x": x, "y": y,
                                        "rol": "yedek" if p == "P3" else ("ana" if p == "P1" else "depo kontrollü"),
                                        "tasarim_debi_Ls": POMPA_DEBI_M3S * 1000}
    ikizler["sebeke:depo-T1"] = {"tip": "depo", "ad": "Depo T1", "x": TANK["x"], "y": TANK["y"],
                                 "min_seviye_m": TANK["min"], "max_seviye_m": TANK["max"]}
    for s, dugum in BASINC_SENSORLERI.items():
        d = next(x for x in DUGUMLER if x[0] == dugum)
        ikizler[f"sebeke:basinc-{s}"] = {"tip": "basinc", "ad": f"Basınç {s}", "konum": d[5],
                                         "dugum": dugum, "x": d[3], "y": d[4],
                                         "min_bar": BASINC_MIN_BAR, "max_bar": BASINC_MAX_BAR}
    ikizler["sebeke:debimetre-F1"] = {"tip": "debi", "ad": "Ana hat debimetresi F1", "x": 44, "y": 50,
                                      "boru": "PL1"}
    ikizler["sebeke:debimetre-F2"] = {"tip": "debi", "ad": "Depo hattı debimetresi F2", "x": 52, "y": 66,
                                      "boru": "PT1", "not": "+ depo doluyor, - depo boşalıyor"}
    ikizler["sebeke:saat"] = {"tip": "saat", "ad": "Simülasyon saati"}
    return ikizler


def harita():
    """Arayüzün çizeceği şebeke yerleşimi."""
    dugumler = [{"id": d[0], "x": d[3], "y": d[4], "ad": d[5], "kot": d[1]} for d in DUGUMLER]
    dugumler.append({"id": KAYNAK["ad"], "x": KAYNAK["x"], "y": KAYNAK["y"], "ad": "Kaynak (arıtma)"})
    dugumler.append({"id": TANK["ad"], "x": TANK["x"], "y": TANK["y"], "ad": "Depo T1"})
    borular = [{"id": b[0], "a": b[1], "b": b[2]} for b in BORULAR]
    return {"dugumler": dugumler, "borular": borular,
            "pompalar": [{"id": p, "x": POMPA_KONUM[p][0], "y": POMPA_KONUM[p][1],
                          "a": KAYNAK["ad"], "b": "J_PS"} for p in POMPALAR],
            "ikizler": ikiz_listesi()}
