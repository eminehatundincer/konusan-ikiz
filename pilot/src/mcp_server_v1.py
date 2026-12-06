"""Pompa ikizini LLM'lere açan MCP sunucusu.

Tasarım kararı: tüm araçlar SALT-OKUNUR. LLM ikize hiçbir şey yazamaz
(OWASP 'Excessive Agency' riskine karşı). Yazma aracı ekleme deneyi serinin
bir sonraki yazısına kalsın.
"""
import sqlite3
import time

import requests
from mcp.server.mcpserver import MCPServer
from config import DITTO_URL, AUTH, THING_ID, DB_PATH

mcp = MCPServer("pompa-ikizi")


def _thing() -> dict:
    r = requests.get(f"{DITTO_URL}/{THING_ID}", auth=AUTH, timeout=5)
    r.raise_for_status()
    return r.json()


@mcp.tool()
def get_twin_state() -> dict:
    """Pompanın güncel sensör değerlerini (sıcaklık °C, titreşim mm/s, rpm)
    ve özniteliklerini (model, konum, eşikler) döndürür."""
    t = _thing()
    return {
        "attributes": t.get("attributes", {}),
        "sensors": {k: v["properties"] for k, v in t.get("features", {}).items()},
    }


@mcp.tool()
def list_alarms() -> list[str]:
    """Güncel değerleri ikizde tanımlı eşiklerle karşılaştırır, aşılanları listeler.
    Boş liste = alarm yok."""
    t = _thing()
    esik = t["attributes"]["esikler"]
    f = t["features"]
    alarmlar = []
    s = f["sicaklik"]["properties"]["deger"]
    v = f["titresim"]["properties"]["deger"]
    if s > esik["sicaklik_max"]:
        alarmlar.append(f"Sıcaklık {s} °C > eşik {esik['sicaklik_max']} °C")
    if v > esik["titresim_max"]:
        alarmlar.append(f"Titreşim {v} mm/s > eşik {esik['titresim_max']} mm/s")
    return alarmlar


@mcp.tool()
def get_history(minutes: int = 5) -> dict:
    """Son N dakikanın özetini döndürür: her sensör için min/ort/maks ve
    dakikalık ortalamalar. (Ham veri yerine özet: bağlam penceresini korur.)"""
    minutes = max(1, min(minutes, 60))
    con = sqlite3.connect(DB_PATH)
    since = time.time() - minutes * 60
    rows = con.execute(
        "SELECT ts, sicaklik, titresim, rpm FROM olcumler WHERE ts >= ? ORDER BY ts",
        (since,),
    ).fetchall()
    con.close()
    if not rows:
        return {"uyari": "Bu aralıkta veri yok. Simülatör çalışıyor mu?"}

    def ozet(i):
        vals = [r[i] for r in rows]
        return {"min": min(vals), "ort": round(sum(vals) / len(vals), 2), "maks": max(vals)}

    dakikalik = {}
    for ts, s, v, _ in rows:
        k = int((ts - since) // 60)
        dakikalik.setdefault(k, []).append((s, v))
    trend = [
        {"dakika": k + 1,
         "sicaklik_ort": round(sum(x[0] for x in d) / len(d), 2),
         "titresim_ort": round(sum(x[1] for x in d) / len(d), 2)}
        for k, d in sorted(dakikalik.items())
    ]
    return {"olcum_sayisi": len(rows), "sicaklik": ozet(1), "titresim": ozet(2),
            "rpm": ozet(3), "dakikalik_trend": trend}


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
