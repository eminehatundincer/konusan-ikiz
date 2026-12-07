"""Şebeke ikizini LLM'lere açan MCP sunucusu.

Veriyi doğrudan Ditto'dan değil, arayüz sunucusunun API'sinden okur; böylece asistan
operatörün ekranda gördüğü durumu (tazelik, sapma, alarmlar) görür.

Araçlar salt-okunurdur. Tek istisna `komut_oner`: bir pompa komutunu operatörün
onayına sunar, kendisi hiçbir şeyi uygulamaz.

Tazelik bilgisinin araç çıktısındaki biçimi deneyler için TAZELIK_MODU ortam
değişkeniyle seçilir:
    yok    -> zaman bilgisi verilmez, "veri yok" alarmları da gösterilmez
    ham    -> her ölçümün zaman damgası ve ayrıca "şu an" verilir; yaşı model hesaplamalı
    yas    -> hesaplanmış veri yaşı (sn) ve taze_mi alanı (varsayılan)
    uyari  -> yas + bayat veride açık bir uyarı metni

Çalıştırma: Claude Code tarafından otomatik başlatılır (sunucu.py --mcp-config ile verir).
"""
import os
import time
from datetime import datetime
from typing import Literal, Optional

import requests
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

import ayarlar as A
import sebeke as S

MOD = os.environ.get("TAZELIK_MODU", "yas")
API = f"http://127.0.0.1:{A.SUNUCU_PORT}/api"
SALT_OKUNUR = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

mcp = MCPServer("sebeke-ikizi")


def _iso(ts):
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else None


def _durum():
    r = requests.get(f"{API}/durum", timeout=5)
    r.raise_for_status()
    return r.json()


def _tazelik(yas, ts):
    """Seçilen moda göre tazelik alanları."""
    if MOD == "yok":
        return {}
    if MOD == "ham":
        return {"olcum_zamani": _iso(ts)}
    alanlar = {"veri_yasi_sn": yas, "taze_mi": yas is not None and yas <= A.BAYAT_ESIK_SN}
    if MOD == "uyari" and not alanlar["taze_mi"]:
        alanlar["uyari"] = (f"VERİ BAYAT: bu varlıktan {yas:.0f} sn'dir veri gelmiyor (beklenen her ~1 sn). "
                            "Değer şu anki durumu yansıtmıyor olabilir.")
    return alanlar


def _ust_bilgi(d):
    if MOD == "yok":
        return {}
    bilgi = {"sim_saati": d.get("sim_zaman")}
    if MOD == "ham":
        bilgi["simdi"] = _iso(time.time())
    return bilgi


@mcp.tool(annotations=SALT_OKUNUR)
def sebeke_durumu() -> dict:
    """Şebekedeki tüm varlıkların (pompalar P1-P3, depo T1, basınç sensörleri S1-S5,
    debimetreler F1 ana hat ve F2 depo hattı) son ölçümünü, ikiz modelinin aynı an için
    beklediği değeri ve aradaki sapmayı döndürür. Pompalarda çalışma durumu da vardır.
    F2'de pozitif değer depo doluyor, negatif değer depo boşalıyor demektir."""
    d = _durum()
    varliklar = []
    for ikiz_id, k in d["ikizler"].items():
        oz = k["oznitelik"]
        if oz["tip"] == "saat":
            continue
        v = {"id": ikiz_id.split(":")[1], "ad": oz["ad"], "tip": oz["tip"]}
        if oz.get("konum"):
            v["konum"] = oz["konum"]
        if oz["tip"] == "pompa":
            v["rol"] = oz.get("rol")
            v["calisiyor"] = k["olcum"].get("calisiyor")
        v.update(olcum=k.get("deger"), birim=k.get("birim"), model_beklentisi=k.get("beklenen_deger"),
                 sapma=k.get("sapma"), sapma_esigi=k.get("sapma_esik"))
        v.update(_tazelik(k.get("veri_yasi_sn"), k["olcum"].get("ts")))
        varliklar.append(v)
    return {**_ust_bilgi(d), "varliklar": varliklar}


@mcp.tool(annotations=SALT_OKUNUR)
def aktif_alarmlar() -> dict:
    """SCADA sisteminin o anki aktif alarmlarını döndürür: seviye (kritik/uyari), tür
    (dusuk/yuksek basınç, sapma, bayat veri vb.), açıklama ve alarmın kaç saniyedir sürdüğü.
    Sapma alarmları, ölçüm ile ikiz modelinin beklentisi arasındaki fark eşiği aştığında oluşur."""
    d = _durum()
    alarmlar = d.get("alarmlar", [])
    if MOD in ("yok", "ham"):                 # tazelik bilgisi verilmeyen modlarda "veri yok" alarmları da gizlenir
        alarmlar = [a for a in alarmlar if a.get("tur") != "bayat"]
    return {**_ust_bilgi(d), "alarm_sayisi": len(alarmlar), "alarmlar": alarmlar}


@mcp.tool(annotations=SALT_OKUNUR)
def varlik_gecmisi(varlik_id: str, adet: int = 30) -> dict:
    """Bir varlığın son ölçümlerini ve aynı anlar için model beklentilerini döndürür.
    varlik_id örnekleri: 'pompa-P2', 'basinc-S4', 'debimetre-F2', 'depo-T1'.
    Liste EN ESKİDEN EN YENİYE sıralıdır; uzun geçmiş eşit aralıklarla seyreltilir (en fazla 60 nokta).
    Simülasyonda 1 gerçek saniye 1 dakikaya karşılık gelir."""
    adet = max(5, min(adet, 60))
    ikiz = varlik_id if varlik_id.startswith("sebeke:") else f"sebeke:{varlik_id}"
    r = requests.get(f"{API}/gecmis/{ikiz}", params={"n": 720}, timeout=5)
    r.raise_for_status()
    seri = r.json()
    if not seri:
        return {"varlik": varlik_id, "uyari": "Bu varlık için geçmiş bulunamadı. Kimliği kontrol edin."}
    adim = max(1, len(seri) // adet)
    secilen = seri[::-1][::adim][:adet][::-1]       # en yeniyi mutlaka içer, sonra eskiden yeniye diz
    noktalar = []
    for n in secilen:
        nokta = {"olcum": n.get("deger"), "model_beklentisi": n.get("beklenen")}
        if MOD != "yok":
            nokta["sim_saati"] = n.get("sim_zaman")
        if MOD == "ham":
            nokta["olcum_zamani"] = _iso(n.get("ts"))
        if MOD in ("yas", "uyari"):
            nokta["veri_yasi_sn"] = n.get("yas")
        noktalar.append(nokta)
    return {"varlik": varlik_id, "siralama": "en_eskiden_en_yeniye", "nokta_sayisi": len(noktalar),
            **({"simdi": _iso(time.time())} if MOD == "ham" else {}), "noktalar": noktalar}


@mcp.tool(annotations=SALT_OKUNUR)
def pompa_senaryosu(p1: Optional[bool] = None, p2: Optional[bool] = None, p3: Optional[bool] = None) -> dict:
    """'Pompaları şöyle çalıştırırsam ne olur?' sorusunu ikizin hidrolik modeliyle (EPANET) yanıtlar.
    Verilmeyen pompalar mevcut durumunda kalır. Mevcut ölçülen depo seviyesi ve simülasyon saati
    kullanılır. Hiçbir komut göndermez. Not: model arızasız şebekeyi varsayar; sahadaki kaçak
    veya pompa aşınması gibi arızalar sonuca yansımaz."""
    d = _durum()
    ik = d["ikizler"]
    mevcut = {p: bool(ik[f"sebeke:pompa-{p}"]["olcum"].get("calisiyor")) for p in S.POMPALAR}
    yeni = dict(mevcut)
    for p, v in (("P1", p1), ("P2", p2), ("P3", p3)):
        if v is not None:
            yeni[p] = v
    depo = ik["sebeke:depo-T1"].get("deger")
    sim_sn = ik["sebeke:saat"]["olcum"].get("sim_saniye", 0) % 86400
    wn = S.model_olustur()
    once, sonra = S.anlik_coz(wn, sim_sn, depo, mevcut), S.anlik_coz(wn, sim_sn, depo, yeni)
    sensor = {s: d_ for s, d_ in S.BASINC_SENSORLERI.items()}
    return {
        "pompalar_simdi": mevcut, "pompalar_senaryo": yeni, "depo_seviyesi_m": depo,
        "basinc_bar": {s: {"simdi": once["basinc_bar"][n], "senaryo": sonra["basinc_bar"][n]} for s, n in sensor.items()},
        "pompa_debisi_Ls": {p: {"simdi": once["pompa_debi_Ls"][p], "senaryo": sonra["pompa_debi_Ls"][p]} for p in S.POMPALAR},
        "depo_debisi_Ls": {"simdi": once["depo_debi_Ls"], "senaryo": sonra["depo_debi_Ls"],
                           "not": "+ depo doluyor, - depo boşalıyor"},
        "not": "Arızasız model tahmini; komut gönderilmedi.",
    }


@mcp.tool()
def komut_oner(pompa: Literal["P1", "P2", "P3"], eylem: Literal["calistir", "durdur", "otomatik"],
               gerekce: str) -> dict:
    """Bir pompa komutunu OPERATÖRÜN ONAYINA SUNAR; kendisi hiçbir şeyi uygulamaz.
    eylem: 'calistir' (pompayı çalıştır), 'durdur' (pompayı durdur), 'otomatik' (pompayı varsayılan
    kontrolüne bırak: P1 sürekli çalışır, P2 depo seviyesine göre çalışır, P3 yedektir ve durur).
    gerekce: operatörün göreceği kısa açıklama. Komut ancak operatör arayüzde onaylarsa uygulanır."""
    r = requests.post(f"{API}/oneriler", timeout=5,
                      json={"pompa": pompa, "eylem": eylem, "gerekce": gerekce, "kaynak": "asistan"})
    r.raise_for_status()
    o = r.json()
    return {"oneri_id": o["id"], "durum": "operator_onayi_bekliyor",
            "not": "Komut uygulanmadı; operatör arayüzde onaylarsa uygulanacak."}


if __name__ == "__main__":
    mcp.run()
