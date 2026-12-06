"""Pompa ikizini LLM'lere açan MCP sunucusu (v2).

Tasarım kararı: tüm araçlar SALT-OKUNUR. LLM ikize hiçbir şey yazamaz
(OWASP 'Excessive Agency' riskine karşı).

v2 değişiklikleri (ilk testlerde Claude'un bulduğu sorunlar):
  1. Tazelik: her cevap verinin ne zaman ölçüldüğünü ve yaşını içerir;
     veri BAYAT_ESIK_SN'den eskiyse açık bir uyarı eklenir.
  2. get_history'deki dakika sırası açıkça "en eskiden en yeniye" olarak etiketlenir.
  3. list_alarms anlık değerin yanında son 5 dakikadaki tepe değerleri de kontrol eder.
"""
import sqlite3
import time
from datetime import datetime

import requests
from mcp.server.mcpserver import MCPServer
from config import DITTO_URL, AUTH, THING_ID, DB_PATH

BAYAT_ESIK_SN = 10
mcp = MCPServer("pompa-ikizi")


def _saat(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _thing() -> dict:
    r = requests.get(
        f"{DITTO_URL}/{THING_ID}",
        params={"fields": "thingId,attributes,features,_modified"},
        auth=AUTH, timeout=5,
    )
    if r.status_code == 400:   # _modified alanı desteklenmezse alan seçimi olmadan dene
        r = requests.get(f"{DITTO_URL}/{THING_ID}", auth=AUTH, timeout=5)
    r.raise_for_status()
    return r.json()


def _tazelik(thing: dict) -> dict:
    """İkizin en son ne zaman güncellendiğini hesaplar (Ditto _modified, yoksa SQLite)."""
    ts = None
    try:
        ts = datetime.fromisoformat(thing["_modified"].replace("Z", "+00:00")).timestamp()
        kaynak = "ditto"
    except (KeyError, ValueError):
        con = sqlite3.connect(DB_PATH)
        row = con.execute("SELECT MAX(ts) FROM olcumler").fetchone()
        con.close()
        ts, kaynak = (row[0] if row else None), "gecmis_db"
    if ts is None:
        return {"uyari": "Verinin ne zaman ölçüldüğü bilinmiyor."}
    yas = round(time.time() - ts, 1)
    sonuc = {"son_guncelleme": _saat(ts), "veri_yasi_sn": yas, "kaynak": kaynak,
             "taze_mi": yas <= BAYAT_ESIK_SN}
    if yas > BAYAT_ESIK_SN:
        sonuc["uyari"] = (
            f"VERİ BAYAT: ikiz {yas:.0f} saniyedir güncellenmedi (beklenen: her ~1 sn). "
            "Sensör veya veri akışı kesilmiş olabilir. Değerler pompanın ŞU ANKİ durumunu "
            "yansıtmıyor olabilir; 'sağlıklı' demeden önce bunu belirt."
        )
    return sonuc


@mcp.tool()
def get_twin_state() -> dict:
    """Pompanın son bilinen sensör değerlerini (sıcaklık °C, titreşim mm/s, rpm),
    özniteliklerini (model, konum, eşikler) ve verinin tazeliğini döndürür.
    'tazelik.taze_mi' false ise değerler güncel değildir."""
    t = _thing()
    return {
        "tazelik": _tazelik(t),
        "attributes": t.get("attributes", {}),
        "sensors": {k: v["properties"] for k, v in t.get("features", {}).items()},
    }


@mcp.tool()
def list_alarms(lookback_minutes: int = 5) -> dict:
    """Alarm kontrolü. 'aktif': şu anki değerin eşiği aştığı sensörler.
    'yakin_gecmis': son N dakika içinde eşiği aşmış ama şu an normal olan sensörler
    (kısa süreli aşımlar). Verinin tazeliğini de bildirir."""
    t = _thing()
    esik = t["attributes"]["esikler"]
    f = t["features"]
    anlik = {"sicaklik": f["sicaklik"]["properties"]["deger"],
             "titresim": f["titresim"]["properties"]["deger"]}
    limit = {"sicaklik": esik["sicaklik_max"], "titresim": esik["titresim_max"]}
    birim = {"sicaklik": "°C", "titresim": "mm/s"}

    aktif = [f"{s}: {anlik[s]} {birim[s]} > eşik {limit[s]} {birim[s]}"
             for s in anlik if anlik[s] > limit[s]]

    lookback_minutes = max(1, min(lookback_minutes, 60))
    con = sqlite3.connect(DB_PATH)
    since = time.time() - lookback_minutes * 60
    yakin = []
    for s in anlik:
        row = con.execute(
            f"SELECT MAX({s}), COUNT(*) FROM olcumler WHERE ts >= ? AND {s} > ?",
            (since, limit[s]),
        ).fetchone()
        if row and row[1] and anlik[s] <= limit[s]:
            ilk_son = con.execute(
                f"SELECT MIN(ts), MAX(ts) FROM olcumler WHERE ts >= ? AND {s} > ?",
                (since, limit[s]),
            ).fetchone()
            yakin.append(
                f"{s}: son {lookback_minutes} dk içinde {row[1]} ölçümde eşik aşıldı "
                f"(tepe {row[0]} {birim[s]}, {_saat(ilk_son[0])}-{_saat(ilk_son[1])} arası)"
            )
    con.close()
    return {"tazelik": _tazelik(t), "aktif": aktif, "yakin_gecmis": yakin}


@mcp.tool()
def get_history(minutes: int = 5) -> dict:
    """Son N dakikanın özeti: her sensör için min/ort/maks ve dakikalık ortalamalar.
    'dakikalik_trend' listesi EN ESKİDEN EN YENİYE sıralıdır; her satırda o dakikanın
    saat aralığı vardır. Son ölçümün zamanı ve yaşı da verilir."""
    minutes = max(1, min(minutes, 60))
    con = sqlite3.connect(DB_PATH)
    now = time.time()
    since = now - minutes * 60
    rows = con.execute(
        "SELECT ts, sicaklik, titresim, rpm FROM olcumler WHERE ts >= ? ORDER BY ts",
        (since,),
    ).fetchall()
    con.close()
    if not rows:
        return {"uyari": f"Son {minutes} dakikada HİÇ ölçüm yok. Veri akışı kesilmiş olabilir."}

    def ozet(i):
        vals = [r[i] for r in rows]
        return {"min": min(vals), "ort": round(sum(vals) / len(vals), 2), "maks": max(vals)}

    dakikalik = {}
    for ts, s, v, _ in rows:
        dakikalik.setdefault(int((ts - since) // 60), []).append((ts, s, v))
    trend = [
        {"aralik": f"{_saat(d[0][0])}-{_saat(d[-1][0])}",
         "olcum_sayisi": len(d),
         "sicaklik_ort": round(sum(x[1] for x in d) / len(d), 2),
         "titresim_ort": round(sum(x[2] for x in d) / len(d), 2)}
        for _, d in sorted(dakikalik.items())
    ]
    son_ts = rows[-1][0]
    sonuc = {
        "istenen_aralik": f"{_saat(since)}-{_saat(now)}",
        "olcum_sayisi": len(rows),
        "son_olcum": _saat(son_ts),
        "son_olcum_yasi_sn": round(now - son_ts, 1),
        "sicaklik": ozet(1), "titresim": ozet(2), "rpm": ozet(3),
        "dakikalik_trend_en_eskiden_en_yeniye": trend,
    }
    if now - son_ts > BAYAT_ESIK_SN:
        sonuc["uyari"] = (f"VERİ BAYAT: son ölçüm {now - son_ts:.0f} sn önce. "
                          "O andan sonrası için veri yok; veri akışı kesilmiş olabilir.")
    return sonuc


@mcp.tool()
def estimate_rpm_change(new_rpm: int) -> dict:
    """'Devri değiştirirsem ne olur?' sorusu için BASİT bir tahmin modeli.
    Gerçek pompaya komut göndermez. Varsayım: titreşim ~ rpm², sıcaklık artışı ~ rpm."""
    t = _thing()
    f = t["features"]
    rpm0 = f["rpm"]["properties"]["deger"] or 1
    oran = new_rpm / rpm0
    s0 = f["sicaklik"]["properties"]["deger"]
    ortam = 25.0
    return {
        "tazelik": _tazelik(t),
        "varsayim": "titreşim ∝ rpm², (sıcaklık - 25°C) ∝ rpm; kaba bir model",
        "simdiki": {"rpm": rpm0, "sicaklik": s0, "titresim": f["titresim"]["properties"]["deger"]},
        "tahmin": {
            "rpm": new_rpm,
            "sicaklik": round(ortam + (s0 - ortam) * oran, 1),
            "titresim": round(f["titresim"]["properties"]["deger"] * oran**2, 2),
        },
    }


if __name__ == "__main__":
    mcp.run()
