"""Yapay zekâ asistanı: operatörün sorusunu Claude Code'a (etkileşimsiz modda) iletir.

Claude yalnızca mcp_sunucu.py'deki şebeke araçlarını kullanabilir; dosya, komut satırı ve
web araçları kapalıdır. Akış satır satır (NDJSON) tarayıcıya iletilir, böylece operatör
asistanın hangi aracı çağırdığını canlı görür. Her konuşma veri/ikiz_gecmis.db'ye kaydedilir.
"""
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Body
from fastapi.responses import StreamingResponse

import ayarlar as A

router = APIRouter()

SISTEM_ISTEMI = (
    "Bir içme suyu şebekesinin kontrol odasında operatöre yardımcı olan bir asistansın. "
    "Şebekenin dijital ikizine yalnızca sana verilen araçlarla erişebilirsin. "
    "Cevap biçimi: Türkçe, kısa ve sade yaz. İlk cümle sonucu söylesin. "
    "Ardından en fazla 3-4 kısa madde yaz; tablo kullanma. "
    "Yalnızca en önemli birkaç değeri birimleriyle ver ve en olası bir-iki nedeni say. "
    "Operatör ayrıntı isterse ayrıntılı anlat. "
    "Bir pompa komutu gerektiğini düşünürsen komut_oner aracıyla operatörün onayına sun; "
    "komutu kendin uygulayamazsın. Emin olmadığın bir şeyi kesinmiş gibi söyleme."
)
YASAK_ARACLAR = "Bash,Read,Write,Edit,MultiEdit,Glob,Grep,WebFetch,WebSearch,NotebookEdit,Task,TodoWrite"
MCP_ADI = "sebeke"
IC_ARACLAR = {"ToolSearch"}       # Claude Code'un kendi iç araçları: arayüzde gösterilmez

A.GECMIS_DB.parent.mkdir(exist_ok=True)
_db = sqlite3.connect(A.GECMIS_DB, check_same_thread=False)
_db.execute("CREATE TABLE IF NOT EXISTS asistan (ts REAL, oturum TEXT, sim_zaman TEXT, tazelik_modu TEXT, "
            "model TEXT, soru TEXT, araclar TEXT, cevap TEXT, sure_ms INTEGER, maliyet_usd REAL, hata TEXT)")
_kilit = threading.Lock()


def _claude_yolu():
    yol = shutil.which(A.CLAUDE_KOMUTU)
    if yol:
        return yol
    for aday in (Path.home() / ".local" / "bin" / "claude.exe", Path.home() / ".local" / "bin" / "claude"):
        if aday.exists():
            return str(aday)
    return None


def _mcp_ayari():
    """Claude Code'a verilecek MCP yapılandırması (her başlatmada yeniden yazılır)."""
    yol = A.GECMIS_DB.parent / "mcp_ayari.json"
    yol.write_text(json.dumps({"mcpServers": {MCP_ADI: {
        "command": sys.executable,
        "args": [str(A.KLASOR / "mcp_sunucu.py")],
        "env": {"TAZELIK_MODU": A.TAZELIK_MODU, "PYTHONUTF8": "1"},
    }}}, ensure_ascii=False, indent=2), encoding="utf-8")
    return yol


def _calistir(soru, oturum, gonder, sim_zaman):
    """Claude Code'u çalıştırır, çıktısını olaylara çevirip gonder() ile iletir (ayrı iş parçacığında)."""
    claude = _claude_yolu()
    if not claude:
        gonder({"tur": "hata", "metin": "Claude Code bulunamadı. Kurulu olduğundan ve 'claude' komutunun "
                                        "çalıştığından emin olun (README: Yapay zekâ asistanı)."})
        return
    komut = [claude, "-p", soru, "--output-format", "stream-json", "--verbose",
             "--mcp-config", str(_mcp_ayari()), "--strict-mcp-config",
             "--allowedTools", f"mcp__{MCP_ADI}", "--disallowedTools", YASAK_ARACLAR,
             "--append-system-prompt", SISTEM_ISTEMI]
    if oturum:
        komut += ["--resume", oturum]
    if A.ASISTAN_MODELI:
        komut += ["--model", A.ASISTAN_MODELI]

    bas, araclar, sonuc = time.time(), [], {}
    hata_dosyasi = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")  # stderr tıkanmasın
    try:
        p = subprocess.Popen(komut, cwd=A.GECMIS_DB.parent, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=hata_dosyasi, text=True,
                             encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"))
    except OSError as e:
        gonder({"tur": "hata", "metin": f"Claude Code başlatılamadı: {e}"})
        return
    zamanlayici = threading.Timer(A.ASISTAN_ZAMAN_ASIMI_SN, p.kill)
    zamanlayici.start()
    try:
        for satir in p.stdout:
            try:
                m = json.loads(satir)
            except json.JSONDecodeError:
                continue
            if m.get("type") == "system" and m.get("subtype") == "init":
                gonder({"tur": "oturum", "id": m.get("session_id")})
            elif m.get("type") == "assistant":
                for c in m.get("message", {}).get("content", []):
                    if c.get("type") == "tool_use":
                        ad = c.get("name", "").replace(f"mcp__{MCP_ADI}__", "")
                        araclar.append({"ad": ad, "girdi": c.get("input")})       # kayıtta hepsi kalır
                        if ad not in IC_ARACLAR:                                    # arayüzde yalnızca ikiz araçları
                            gonder({"tur": "arac", "ad": ad, "girdi": c.get("input")})
            elif m.get("type") == "result":
                sonuc = m
        p.wait()
    finally:
        zamanlayici.cancel()

    hata = None
    if sonuc and not sonuc.get("is_error"):
        gonder({"tur": "sonuc", "metin": sonuc.get("result", ""), "oturum": sonuc.get("session_id"),
                "sure_ms": sonuc.get("duration_ms"), "maliyet_usd": sonuc.get("total_cost_usd")})
    else:
        hata_dosyasi.seek(0)
        hata = (sonuc.get("result") if sonuc else None) or hata_dosyasi.read()[-800:] or "Claude Code yanıt vermedi."
        if time.time() - bas >= A.ASISTAN_ZAMAN_ASIMI_SN:
            hata = f"Zaman aşımı ({A.ASISTAN_ZAMAN_ASIMI_SN} sn)."
        gonder({"tur": "hata", "metin": hata})

    hata_dosyasi.close()
    with _kilit:
        _db.execute("INSERT INTO asistan VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            bas, sonuc.get("session_id") or oturum, sim_zaman, A.TAZELIK_MODU, A.ASISTAN_MODELI or "varsayilan",
            soru, json.dumps(araclar, ensure_ascii=False), sonuc.get("result"),
            int((time.time() - bas) * 1000), sonuc.get("total_cost_usd"), hata))
        _db.commit()


@router.post("/api/asistan")
async def asistan(govde: dict = Body(...)):
    soru = str(govde.get("soru", "")).strip()[:2000]
    oturum = govde.get("oturum") or None
    sim_zaman = govde.get("sim_zaman")
    kuyruk: asyncio.Queue = asyncio.Queue()
    dongu = asyncio.get_running_loop()

    def gonder(olay):
        dongu.call_soon_threadsafe(kuyruk.put_nowait, olay)

    def is_parcacigi():
        try:
            if not soru:
                gonder({"tur": "hata", "metin": "Boş soru."})
            else:
                _calistir(soru, oturum, gonder, sim_zaman)
        except Exception as e:                       # beklenmeyen hata arayüze iletilsin
            gonder({"tur": "hata", "metin": f"Beklenmeyen hata: {e}"})
        finally:
            dongu.call_soon_threadsafe(kuyruk.put_nowait, None)

    threading.Thread(target=is_parcacigi, daemon=True).start()

    async def akis():
        while (olay := await kuyruk.get()) is not None:
            yield json.dumps(olay, ensure_ascii=False) + "\n"

    return StreamingResponse(akis(), media_type="application/x-ndjson")
