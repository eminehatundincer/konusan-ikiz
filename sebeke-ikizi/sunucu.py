"""Arka uç: SCADA arayüzünün sunucusu.

Ditto'dan tüm ikizlerin ölçülen ve beklenen değerlerini okur, veri tazeliğini ve
alarmları hesaplar, geçmişi kaydeder ve tarayıcıya WebSocket ile canlı gönderir.

Çalıştırma:  python sunucu.py     ->  http://localhost:3000
"""
import asyncio
import json
from contextlib import asynccontextmanager
import sqlite3
import time
from collections import deque

import requests
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import ayarlar as A
import sebeke as S

ARAYUZ = A.KLASOR / "arayuz"


def tr(x, b=2):
    """Sayıyı Türkçe ondalık virgülle yazar."""
    return f"{x:.{b}f}".replace(".", ",")
IKIZLER = S.ikiz_listesi()
ANA_DEGER = {"pompa": ("debi_Ls", "L/s"), "depo": ("seviye_m", "m"),
             "basinc": ("basinc_bar", "bar"), "debi": ("debi_Ls", "L/s")}


oturum = requests.Session()
oturum.auth = A.DITTO_AUTH
son_durum = {"baglanti": "bekleniyor", "ikizler": {}, "alarmlar": [], "sim_zaman": None}
gecmis = {i: deque(maxlen=720) for i in IKIZLER}
alarm_ilk = {}                       # alarm anahtarı -> ilk görüldüğü zaman
istemciler: set[WebSocket] = set()

A.GECMIS_DB.parent.mkdir(exist_ok=True)
db = sqlite3.connect(A.GECMIS_DB, check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS olcum (ts REAL, ikiz TEXT, sim_zaman TEXT, deger REAL, "
           "beklenen REAL, veri_yasi_sn REAL, ham TEXT)")


def ditto_oku():
    ids = ",".join(IKIZLER)
    r = oturum.get(f"{A.DITTO_URL}/things", params={"ids": ids}, timeout=3)
    r.raise_for_status()
    return {t["thingId"]: t for t in r.json()}


def durumu_hesapla(things):
    simdi = time.time()
    ikizler, alarmlar, aktif = {}, [], set()

    def alarm(ikiz, seviye, mesaj, anahtar):
        aktif.add(anahtar)
        ilk = alarm_ilk.setdefault(anahtar, simdi)
        tur = anahtar.rsplit(":", 1)[1]           # bayat / dusuk / yuksek / sapma / model
        alarmlar.append({"ikiz": ikiz, "seviye": seviye, "tur": tur, "mesaj": mesaj,
                         "sure_sn": round(simdi - ilk)})

    for ikiz_id, oz in IKIZLER.items():
        t = things.get(ikiz_id, {})
        f = t.get("features", {})
        olcum = f.get("olcum", {}).get("properties", {})
        beklenen = f.get("beklenen", {}).get("properties", {})
        yas = round(simdi - olcum["ts"], 1) if "ts" in olcum else None
        taze = yas is not None and yas <= A.BAYAT_ESIK_SN
        kayit = {"id": ikiz_id, "oznitelik": oz, "olcum": olcum, "beklenen": beklenen,
                 "veri_yasi_sn": yas, "taze": taze}

        tip = oz["tip"]
        if tip in ANA_DEGER and olcum:
            alan, birim = ANA_DEGER[tip]
            deger, bek = olcum.get(alan), beklenen.get(alan)
            kayit.update(deger=deger, birim=birim, beklenen_deger=bek)
            if deger is not None and bek is not None:
                kayit["sapma"] = round(deger - bek, 3)
                kayit["sapma_esik"] = A.SAPMA_ESIK.get(tip)

            ad = oz["ad"]
            if not taze:
                alarm(ikiz_id, "kritik", f"{ad}: {yas:.0f} sn'dir veri yok", f"{ikiz_id}:bayat")
            else:
                if tip == "basinc" and deger is not None:
                    if deger < oz["min_bar"]:
                        alarm(ikiz_id, "kritik", f"{ad}: düşük basınç {tr(deger)} bar", f"{ikiz_id}:dusuk")
                    elif deger > oz["max_bar"]:
                        alarm(ikiz_id, "kritik", f"{ad}: yüksek basınç {tr(deger)} bar", f"{ikiz_id}:yuksek")
                if tip == "depo" and deger is not None and deger < A.DEPO_DUSUK_M:
                    alarm(ikiz_id, "uyari", f"{ad}: düşük seviye {tr(deger)} m", f"{ikiz_id}:dusuk")
                calismiyor = tip == "pompa" and not olcum.get("calisiyor")
                esik = A.SAPMA_ESIK.get(tip)
                if not calismiyor and esik and abs(kayit.get("sapma", 0)) > esik:
                    alarm(ikiz_id, "uyari",
                          f"{ad}: ölçüm modelden {'+' if kayit['sapma'] > 0 else ''}{tr(kayit['sapma'])} {birim} sapıyor "
                          f"(ölçüm {tr(deger)}, model {tr(bek)})", f"{ikiz_id}:sapma")
            if olcum:
                gecmis[ikiz_id].append({"ts": olcum.get("ts"), "sim_zaman": olcum.get("sim_zaman"),
                                        "deger": deger, "beklenen": bek, "yas": yas})
                db.execute("INSERT INTO olcum VALUES (?,?,?,?,?,?,?)",
                           (simdi, ikiz_id, olcum.get("sim_zaman"), deger, bek, yas, json.dumps(olcum)))
        ikizler[ikiz_id] = kayit

    # ikiz modelinin kendisi güncelleniyor mu?
    model_ts = max((k["beklenen"].get("model_ts", 0) for k in ikizler.values()), default=0)
    if model_ts and simdi - model_ts > A.BAYAT_ESIK_SN:
        alarm("sistem", "kritik", f"İkiz modeli {simdi - model_ts:.0f} sn'dir güncellenmiyor", "sistem:model")

    for anahtar in list(alarm_ilk):          # geçen alarmların başlangıç zamanını unut
        if anahtar not in aktif:
            alarm_ilk.pop(anahtar)
    db.commit()
    alarmlar.sort(key=lambda a: (a["seviye"] != "kritik", -a["sure_sn"]))
    saat = things.get("sebeke:saat", {}).get("features", {}).get("olcum", {}).get("properties", {})
    return {"baglanti": "bagli", "ts": simdi, "sim_zaman": saat.get("sim_zaman"),
            "ikizler": ikizler, "alarmlar": alarmlar, "bayat_esik_sn": A.BAYAT_ESIK_SN}


async def dongu():
    global son_durum
    while True:
        try:
            things = await asyncio.to_thread(ditto_oku)
            son_durum = durumu_hesapla(things)
        except Exception as e:                      # Ditto kapalıysa arayüz bunu göstersin
            son_durum = dict(son_durum, baglanti="ditto_yok", hata=str(e)[:200], ts=time.time())
        mesaj = json.dumps(son_durum, ensure_ascii=False)
        for ws in list(istemciler):
            try:
                await ws.send_text(mesaj)
            except Exception:
                istemciler.discard(ws)
        await asyncio.sleep(A.ADIM_SN)


@asynccontextmanager
async def yasam_dongusu(app):
    gorev = asyncio.create_task(dongu())
    yield
    gorev.cancel()


app = FastAPI(title="Su Şebekesi Dijital İkizi", lifespan=yasam_dongusu)
app.mount("/static", StaticFiles(directory=ARAYUZ), name="static")


@app.get("/")
def anasayfa():
    return FileResponse(ARAYUZ / "index.html")


@app.get("/api/harita")
def harita():
    return S.harita()


@app.get("/api/durum")
def durum():
    return JSONResponse(son_durum)


@app.get("/api/gecmis/{ikiz_id}")
def ikiz_gecmisi(ikiz_id: str, n: int = 300):
    return list(gecmis.get(ikiz_id, []))[-n:]


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    istemciler.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        istemciler.discard(websocket)


if __name__ == "__main__":
    print(f"Arayüz: http://localhost:{A.SUNUCU_PORT}")
    uvicorn.run(app, host="127.0.0.1", port=A.SUNUCU_PORT, log_level="warning")
