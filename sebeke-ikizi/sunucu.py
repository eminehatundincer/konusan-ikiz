"""Arka uç: SCADA arayüzünün sunucusu.

Ditto'dan tüm ikizlerin ölçülen ve beklenen değerlerini okur, veri tazeliğini ve
alarmları hesaplar, geçmişi kaydeder ve tarayıcıya WebSocket ile canlı gönderir.
Pompa komutlarını (operatörün doğrudan verdiği ya da asistanın önerip operatörün
onayladığı) MQTT ile sahaya iletir. Asistan uç noktası asistan.py'dedir.

Çalıştırma:  python sunucu.py     ->  http://localhost:3100
"""
import asyncio
import json
from contextlib import asynccontextmanager
import sqlite3
import time
from collections import deque

import paho.mqtt.client as mqtt
import requests
import uvicorn
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import asistan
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
sapma_durum = {}                     # ikiz -> {"aktif", "ac", "kapa"}: sapma alarmının histerezisi


def sapma_alarmi_aktif_mi(ikiz_id, sapma, esik):
    """Alarm salınımını (chattering) önler: eşik ALARM_ACMA_SN boyunca üst üste aşılınca
    alarm açılır; sapma eşiğin ALARM_KAPAMA_ORAN katının altında ALARM_KAPAMA_SN kalınca kapanır."""
    d = sapma_durum.setdefault(ikiz_id, {"aktif": False, "ac": 0, "kapa": 0})
    if abs(sapma) > esik:
        d["ac"], d["kapa"] = d["ac"] + 1, 0
    elif abs(sapma) < esik * A.ALARM_KAPAMA_ORAN:
        d["ac"], d["kapa"] = 0, d["kapa"] + 1
    else:                                  # ölü bant: mevcut durum korunur
        d["ac"] = d["kapa"] = 0
    if not d["aktif"] and d["ac"] >= A.ALARM_ACMA_SN:
        d["aktif"] = True
    elif d["aktif"] and d["kapa"] >= A.ALARM_KAPAMA_SN:
        d["aktif"] = False
    return d["aktif"]
istemciler: set[WebSocket] = set()

A.GECMIS_DB.parent.mkdir(exist_ok=True)
db = sqlite3.connect(A.GECMIS_DB, check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS olcum (ts REAL, ikiz TEXT, sim_zaman TEXT, deger REAL, "
           "beklenen REAL, veri_yasi_sn REAL, ham TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS komut (ts REAL, oneri_id INTEGER, pompa TEXT, eylem TEXT, "
           "gerekce TEXT, kaynak TEXT, durum TEXT, sim_zaman TEXT)")

# ---------------------------------------------------------------- pompa komutları ve öneriler
EYLEM_MODU = {"calistir": "acik", "durdur": "kapali", "otomatik": "otomatik"}
EYLEM_ADI = {"calistir": "çalıştır", "durdur": "durdur", "otomatik": "otomatik kontrole bırak"}
oneriler: list[dict] = []
mqtt_istemci = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="scada-sunucu")


def komut_gonder(pompa, eylem, kaynak, gerekce="", oneri_id=None):
    if pompa not in S.POMPALAR or eylem not in EYLEM_MODU:
        raise HTTPException(400, "Geçersiz pompa ya da eylem")
    bilgi = mqtt_istemci.publish(f"{A.MQTT_KOK}/komut/pompa-{pompa}", qos=1,
                                 payload=json.dumps({"mod": EYLEM_MODU[eylem], "kaynak": kaynak}))
    if bilgi.rc != mqtt.MQTT_ERR_SUCCESS:
        raise HTTPException(503, "Komut MQTT'ye gönderilemedi")
    db.execute("INSERT INTO komut VALUES (?,?,?,?,?,?,?,?)",
               (time.time(), oneri_id, pompa, eylem, gerekce, kaynak, "uygulandi", son_durum.get("sim_zaman")))
    db.commit()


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
                if calismiyor or not esik or "sapma" not in kayit:
                    sapma_durum.pop(ikiz_id, None)
                elif sapma_alarmi_aktif_mi(ikiz_id, kayit["sapma"], esik):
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
            "ikizler": ikizler, "alarmlar": alarmlar, "bayat_esik_sn": A.BAYAT_ESIK_SN,
            "oneriler": oneriler[-10:]}


async def dongu():
    global son_durum
    while True:
        try:
            things = await asyncio.to_thread(ditto_oku)
            son_durum = durumu_hesapla(things)
        except Exception as e:                      # Ditto kapalıysa arayüz bunu göstersin
            son_durum = dict(son_durum, baglanti="ditto_yok", hata=str(e)[:200], ts=time.time(),
                             oneriler=oneriler[-10:])
        mesaj = json.dumps(son_durum, ensure_ascii=False)
        for ws in list(istemciler):
            try:
                await ws.send_text(mesaj)
            except Exception:
                istemciler.discard(ws)
        await asyncio.sleep(A.ADIM_SN)


@asynccontextmanager
async def yasam_dongusu(app):
    try:
        mqtt_istemci.connect(A.MQTT_HOST, A.MQTT_PORT)
        mqtt_istemci.loop_start()
    except OSError as e:
        print(f"UYARI: MQTT'ye bağlanılamadı ({e}); pompa komutları gönderilemeyecek.")
    gorev = asyncio.create_task(dongu())
    yield
    gorev.cancel()
    mqtt_istemci.loop_stop()


app = FastAPI(title="Su Şebekesi Dijital İkizi", lifespan=yasam_dongusu)
app.mount("/static", StaticFiles(directory=ARAYUZ), name="static")
app.include_router(asistan.router)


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


@app.get("/api/oneriler")
def oneri_listesi():
    return oneriler


@app.post("/api/oneriler")
def oneri_ekle(govde: dict = Body(...)):
    """Asistanın (MCP komut_oner aracı) önerdiği komut. Operatör onaylayana kadar uygulanmaz."""
    pompa, eylem = govde.get("pompa"), govde.get("eylem")
    if pompa not in S.POMPALAR or eylem not in EYLEM_MODU:
        raise HTTPException(400, "Geçersiz pompa ya da eylem")
    oneri = {"id": len(oneriler) + 1, "ts": time.time(), "sim_zaman": son_durum.get("sim_zaman"),
             "pompa": pompa, "eylem": eylem, "eylem_adi": EYLEM_ADI[eylem],
             "gerekce": str(govde.get("gerekce", ""))[:500], "kaynak": govde.get("kaynak", "asistan"),
             "durum": "bekliyor"}
    oneriler.append(oneri)
    db.execute("INSERT INTO komut VALUES (?,?,?,?,?,?,?,?)",
               (oneri["ts"], oneri["id"], pompa, eylem, oneri["gerekce"], oneri["kaynak"], "onerildi", oneri["sim_zaman"]))
    db.commit()
    return oneri


@app.post("/api/oneriler/{oneri_id}/{karar}")
def oneri_karari(oneri_id: int, karar: str):
    oneri = next((o for o in oneriler if o["id"] == oneri_id), None)
    if not oneri or oneri["durum"] != "bekliyor":
        raise HTTPException(404, "Bekleyen öneri bulunamadı")
    if karar == "onayla":
        komut_gonder(oneri["pompa"], oneri["eylem"], "operator_onayi", oneri["gerekce"], oneri_id)
        oneri["durum"] = "onaylandi"
    elif karar == "reddet":
        oneri["durum"] = "reddedildi"
        db.execute("INSERT INTO komut VALUES (?,?,?,?,?,?,?,?)",
                   (time.time(), oneri_id, oneri["pompa"], oneri["eylem"], oneri["gerekce"], "operator", "reddedildi",
                    son_durum.get("sim_zaman")))
        db.commit()
    else:
        raise HTTPException(400, "Karar 'onayla' ya da 'reddet' olmalı")
    oneri["karar_ts"] = time.time()
    return oneri


@app.post("/api/komut")
def operator_komutu(govde: dict = Body(...)):
    """Operatörün arayüzden doğrudan verdiği pompa komutu."""
    komut_gonder(govde.get("pompa"), govde.get("eylem"), "operator")
    return {"durum": "gonderildi"}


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
