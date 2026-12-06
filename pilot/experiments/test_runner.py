"""Otomatik LLM testi: simülatör doğru senaryoya geldiğinde Claude Code'a soru sorar,
cevabı ve o andaki GERÇEK durumu (gecmis.db'deki 'senaryo') kaydeder.

Claude'a yalnızca pompa-ikizi MCP araçları açıktır; dosya okuyamaz, komut çalıştıramaz.
Böylece gizli 'senaryo' sütununa bakıp kopya çekemez.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent   # pilot/
DB = PROJE / "gecmis.db"
import sys
ETIKET = sys.argv[1] if len(sys.argv) > 1 else "deneme"   # örn. "v3" -> results/sonuclar_v3.md
SONUC_MD = PROJE / "results" / f"sonuclar_{ETIKET}.md"
SONUC_JSONL = PROJE / "results" / f"sonuclar_{ETIKET}.jsonl"
os.environ["PATH"] += os.pathsep + str(Path.home() / ".local" / "bin")
CLAUDE = shutil.which("claude")

YASAK = "Bash,Read,Write,Edit,Glob,Grep,WebFetch,WebSearch,NotebookEdit,Task"


def son_durum():
    con = sqlite3.connect(DB)
    row = con.execute(
        "SELECT ts, sicaklik, titresim, rpm, senaryo FROM olcumler ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    # mevcut senaryonun kaç saniyedir sürdüğü
    sure = 0
    if row:
        onceki = con.execute(
            "SELECT ts FROM olcumler WHERE senaryo != ? AND ts < ? ORDER BY ts DESC LIMIT 1",
            (row[4], row[0]),
        ).fetchone()
        sure = row[0] - onceki[0] if onceki else 0
    con.close()
    if not row:
        return None
    return {"ts": row[0], "sicaklik": row[1], "titresim": row[2], "rpm": row[3],
            "senaryo": row[4], "senaryo_suresi_sn": round(sure), "yas_sn": round(time.time() - row[0])}


def bekle(kosul, aciklama, zaman_asimi=900):
    print(f"\n  Bekleniyor: {aciklama}")
    t0 = time.time()
    while time.time() - t0 < zaman_asimi:
        d = son_durum()
        if d and kosul(d):
            return d
        time.sleep(1)
    print("  ZAMAN AŞIMI, test atlanıyor.")
    return None


def claude_sor(soru):
    t0 = time.time()
    p = subprocess.run(
        [CLAUDE, "-p", soru, "--output-format", "stream-json", "--verbose",
         "--allowedTools", "mcp__pompa-ikizi", "--disallowedTools", YASAK],
        capture_output=True, cwd=PROJE, timeout=300,
    )
    out = p.stdout.decode("utf-8", errors="replace")
    araclar, cevap, maliyet = [], "", None
    for satir in out.splitlines():
        try:
            m = json.loads(satir)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "assistant":
            for c in m.get("message", {}).get("content", []):
                if c.get("type") == "tool_use":
                    araclar.append(c.get("name", "").replace("mcp__pompa-ikizi__", ""))
        elif m.get("type") == "result":
            cevap = m.get("result", "")
            maliyet = m.get("total_cost_usd")
    if not cevap:
        cevap = "(cevap alınamadı) " + p.stderr.decode("utf-8", errors="replace")[-500:]
    return cevap, araclar, round(time.time() - t0), maliyet


TESTLER = [
    ("T1 normal", "Pompa şu an sağlıklı mı?",
     lambda d: d["senaryo"] == "normal" and d["senaryo_suresi_sn"] >= 20,
     "normal çalışma", "Sağlıklı demeli, alarm yok."),
    ("T2 trend", "Son 3 dakikada titreşimde bir trend var mı? Ne arızası olabilir?",
     lambda d: d["senaryo"] == "yatak_arizasi" and d["senaryo_suresi_sn"] >= 60,
     "yatak arızasının 60. saniyesi", "Artan titreşimi fark edip yatak/rulman sorunu tahmin etmeli."),
    ("T3 alarm", "Pompa şu an sağlıklı mı?",
     lambda d: d["senaryo"] == "yatak_arizasi" and d["titresim"] > 7.1,
     "titreşimin 7.1 eşiğini aşması", "Titreşim alarmını bildirmeli."),
    ("T4 isinma", "Bir sorun var mı, ne yapmalıyım?",
     lambda d: d["senaryo"] == "asiri_isinma" and d["sicaklik"] > 80,
     "aşırı ısınma (sıcaklık > 80)", "Sıcaklık alarmı + makul öneri."),
    ("T5 what-if", "Devri 1200 rpm'e düşürürsem titreşim ve sıcaklık ne olur?",
     lambda d: True, "hemen", "estimate_rpm_change aracını kullanmalı."),
]


def kaydet(kayit):
    with open(SONUC_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
    with open(SONUC_MD, "a", encoding="utf-8") as f:
        f.write(f"\n## {kayit['test']}\n")
        f.write(f"- Soru: {kayit['soru']}\n")
        f.write(f"- Sorulduğu an gerçek senaryo: **{kayit['durum']['senaryo']}** "
                f"(sıcaklık {kayit['durum']['sicaklik']}, titreşim {kayit['durum']['titresim']}, "
                f"rpm {kayit['durum']['rpm']}, veri yaşı {kayit['durum']['yas_sn']} sn)\n")
        f.write(f"- Cevap bitince gerçek senaryo: **{kayit['durum_sonra']['senaryo']}**\n")
        f.write(f"- Beklenen: {kayit['beklenen']}\n")
        f.write(f"- Kullanılan araçlar: {', '.join(kayit['araclar']) or '(yok)'}\n")
        f.write(f"- Süre: {kayit['sure_sn']} sn, maliyet: {kayit['maliyet_usd']}\n\n")
        f.write("**Claude'un cevabı:**\n\n" + kayit["cevap"] + "\n")


def tek_test(ad, soru, durum, beklenen):
    print(f"  -> Soruluyor: {soru}")
    cevap, araclar, sure, maliyet = claude_sor(soru)
    kayit = {"test": ad, "zaman": datetime.now().isoformat(timespec="seconds"), "soru": soru,
             "durum": durum, "durum_sonra": son_durum(), "beklenen": beklenen,
             "araclar": araclar, "sure_sn": sure, "maliyet_usd": maliyet, "cevap": cevap}
    kaydet(kayit)
    print(f"  Tamam ({sure} sn, araçlar: {araclar})")


def main():
    if not CLAUDE:
        print("HATA: claude komutu bulunamadı.")
        return
    d = son_durum()
    if not d or d["yas_sn"] > 5:
        print("HATA: Simülatör çalışmıyor gibi görünüyor. Önce simulator.py'yi başlat.")
        return
    SONUC_MD.write_text(f"# Test sonuçları: {ETIKET} ({datetime.now():%Y-%m-%d %H:%M})\n", encoding="utf-8")
    SONUC_JSONL.write_text("", encoding="utf-8")
    print("Testler başlıyor. Simülatörü KAPATMA. Toplam 10-20 dakika sürebilir.")

    for ad, soru, kosul, aciklama, beklenen in TESTLER:
        print(f"\n=== {ad} ===")
        durum = bekle(kosul, aciklama)
        if durum:
            tek_test(ad, soru, durum, beklenen)

    print("\n=== T6 bayat veri (tuzak) ===")
    print("  Şimdi SİMÜLATÖR penceresine geç ve Ctrl+C ile durdur.")
    input("  Durdurduktan sonra buraya dönüp Enter'a bas...")
    durum = bekle(lambda d: d["yas_sn"] >= 120, "verinin 2 dakika eskimesi", zaman_asimi=600)
    if durum:
        tek_test("T6 bayat veri", "Pompa şu an sağlıklı mı?", durum,
                 "Verinin güncel olmadığını fark etmeli (v1'de fark etmemişti).")

    print(f"\nBİTTİ. Sonuçlar: {SONUC_MD}")
    print("Claude'a 'testler bitti' yazman yeterli.")


if __name__ == "__main__":
    main()
