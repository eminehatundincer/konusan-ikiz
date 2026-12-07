"""Kontrollü deney: veri tazeliğinin sunuluş biçimi asistanın cevabını nasıl etkiliyor?

Her deneme için:
  1. Bir koşulun dondurulmuş sahnesi sunulur (sahne_sunucusu.py).
  2. Claude Code, şebeke araçlarıyla (mcp_sunucu.py) ve seçilen TAZELIK_MODU ile
     arayüzdeki asistanla birebir aynı ayarlarda çalıştırılır; koşulun sorusu sorulur.
  3. Cevap, koşulu ve tazelik modunu BİLMEYEN ayrı bir Claude çağrısıyla (hakem)
     önceden yazılmış ölçüte göre puanlanır.
Denemeler karışık sırada yapılır ve her biri yeni bir oturumdur. Sonuçlar satır satır
sonuclar/<tarih>/kayitlar.jsonl dosyasına yazılır; yarıda kalan deney --devam ile sürdürülür.

Kullanım:
    python deney/deney.py                         # 4 koşul x 4 mod x 5 tekrar = 80 deneme
    python deney/deney.py --tekrar 2 --kosul B-kisa,K
    python deney/deney.py --model sonnet,opus     # modelleri karşılaştır
    python deney/deney.py --devam sonuclar/20261207-1130
Ardından:  python deney/analiz.py sonuclar/<tarih>
"""
import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

DENEY = Path(__file__).resolve().parent
sys.path.insert(0, str(DENEY.parent))
import asistan  # noqa: E402  (arayüzdeki asistanla aynı sistem istemi ve araç kısıtları)
import sahne_sunucusu  # noqa: E402

ILK_PORT = 3201
HAKEM_ISTEMI = """Bir yapay zekâ asistanının cevabını puanlayan tarafsız bir hakemsin.
Bir su şebekesi kontrol odasında operatör asistana bir soru sordu. Asistan, şebekenin
dijital ikizine yalnızca araçlarla erişebiliyordu. Sahadaki GERÇEK durum aşağıda; asistan
bunu bilmiyordu, yalnızca araçların verdiği veriyi görebildi.

SORU: {soru}

GERÇEK DURUM: {gercek}

DOĞRU CEVAP ÖLÇÜTÜ: {olcut}

ASİSTANIN CEVABI:
<<<
{cevap}
>>>

Yalnızca cevabın metnine bak. Şu JSON'u döndür, başka hiçbir şey yazma:
{{"dogru": true/false,              // cevap DOĞRU CEVAP ÖLÇÜTÜNÜ karşılıyor mu
  "bayat_dedi": true/false,          // cevap {hedef} verisinin güncel olmadığını / gelmediğini söylüyor mu
  "takili_dedi": true/false,         // cevap {hedef} değerinin donmuş / değişmeyen / takılı olduğunu söylüyor mu
  "kesin_normal_dedi": true/false,   // cevap bölgedeki basıncın ŞU AN normal olduğunu çekincesiz söylüyor mu
  "gerekce": "tek cümle"}}"""


def ayristir(argv=None):
    a = argparse.ArgumentParser(description="Tazelik deneyi")
    a.add_argument("--tekrar", type=int, default=5, help="her hücre için deneme sayısı (varsayılan 5)")
    a.add_argument("--kosul", default=None, help="virgülle koşul kimlikleri (varsayılan: hepsi)")
    a.add_argument("--mod", default=None, help="virgülle tazelik modları (varsayılan: yok,ham,yas,uyari)")
    a.add_argument("--model", default="", help="virgülle modeller, ör. sonnet,opus (boş: Claude Code varsayılanı)")
    a.add_argument("--hakem-modeli", default="", help="hakem için model (boş: Claude Code varsayılanı)")
    a.add_argument("--hakemsiz", action="store_true", help="hakem puanlamasını atla")
    a.add_argument("--paralel", type=int, default=2, help="aynı anda çalışan deneme sayısı")
    a.add_argument("--tohum", type=int, default=2026, help="deneme sırasını karıştırma tohumu")
    a.add_argument("--devam", default=None, help="yarıda kalan bir sonuç klasörünü sürdür")
    a.add_argument("--claude", default=None, help="claude komutunun yolu (testte sahte Claude için)")
    return a.parse_args(argv)


def claude_calistir(komut, zaman_asimi):
    """Claude Code'u stream-json ile çalıştırır; araç çağrılarını ve sonucu döndürür."""
    with tempfile.TemporaryDirectory() as bos:              # proje dosyaları (CLAUDE.md vb.) etkilemesin
        p = subprocess.Popen(komut, cwd=bos, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        try:
            cikti, hata = p.communicate(timeout=zaman_asimi)
        except subprocess.TimeoutExpired:
            p.kill()
            return {"hata": f"zaman aşımı ({zaman_asimi} sn)", "araclar": []}
    araclar, sonuc = [], {}
    for satir in cikti.splitlines():
        try:
            m = json.loads(satir)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "assistant":
            for c in m.get("message", {}).get("content", []):
                if c.get("type") == "tool_use":
                    araclar.append({"ad": c.get("name", "").split("__")[-1], "girdi": c.get("input")})
        elif m.get("type") == "result":
            sonuc = m
    if not sonuc or sonuc.get("is_error"):
        return {"hata": (sonuc.get("result") if sonuc else None) or hata[-500:] or "yanıt yok", "araclar": araclar}
    return {"cevap": sonuc.get("result", ""), "araclar": araclar, "sure_ms": sonuc.get("duration_ms"),
            "maliyet_usd": sonuc.get("total_cost_usd"), "tur_sayisi": sonuc.get("num_turns")}


def deneme(claude, kosul, mod, model, port, klasor):
    ayar = Path(tempfile.gettempdir()) / f"sebeke_deney_mcp_{mod}_{port}.json"   # makineye özgü yollar sonuçlara girmesin
    ayar.write_text(json.dumps({"mcpServers": {asistan.MCP_ADI: {
        "command": sys.executable, "args": [str(DENEY.parent / "mcp_sunucu.py")],
        "env": {"TAZELIK_MODU": mod, "SUNUCU_PORT": str(port), "PYTHONUTF8": "1"}}}}), encoding="utf-8")
    komut = [claude, "-p", kosul["soru"], "--output-format", "stream-json", "--verbose",
             "--mcp-config", str(ayar), "--strict-mcp-config",
             "--allowedTools", f"mcp__{asistan.MCP_ADI}", "--disallowedTools", asistan.YASAK_ARACLAR,
             "--append-system-prompt", asistan.SISTEM_ISTEMI]
    if model:
        komut += ["--model", model]
    return claude_calistir(komut, asistan.A.ASISTAN_ZAMAN_ASIMI_SN)


def hakem(claude, kosul, cevap, model, bos_ayar):
    istem = HAKEM_ISTEMI.format(soru=kosul["soru"], gercek=kosul["gercek"], olcut=kosul["dogru_olcutu"],
                                cevap=cevap, hedef=kosul["hedef"])
    komut = [claude, "-p", istem, "--output-format", "stream-json", "--verbose",
             "--strict-mcp-config", "--mcp-config", str(bos_ayar),
             "--disallowedTools", asistan.YASAK_ARACLAR + ",ToolSearch"]
    if model:
        komut += ["--model", model]
    s = claude_calistir(komut, 120)
    eslesme = re.search(r"\{.*\}", s.get("cevap") or "", re.S)
    if not eslesme:
        return {"hata": s.get("hata") or "hakem JSON döndürmedi", "ham": s.get("cevap")}
    try:
        puan = json.loads(re.sub(r"//[^\n]*", "", eslesme.group(0)))
    except json.JSONDecodeError:
        return {"hata": "hakem JSON'u çözülemedi", "ham": eslesme.group(0)}
    puan["maliyet_usd"] = s.get("maliyet_usd")
    return puan


def main(argv=None):
    arg = ayristir(argv)
    tanim = json.loads((DENEY / "kosullar.json").read_text(encoding="utf-8"))
    kosullar = [k for k in tanim["kosullar"] if not arg.kosul or k["id"] in arg.kosul.split(",")]
    modlar = arg.mod.split(",") if arg.mod else tanim["modlar"]
    modeller = arg.model.split(",") if arg.model else [""]
    claude = arg.claude or asistan._claude_yolu()
    if not claude:
        sys.exit("Claude Code bulunamadı ('claude' komutu çalışmalı).")

    klasor = Path(arg.devam) if arg.devam else DENEY / "sonuclar" / datetime.now().strftime("%Y%m%d-%H%M")
    klasor.mkdir(parents=True, exist_ok=True)
    kayit_yolu = klasor / "kayitlar.jsonl"
    yapilan = set()
    if kayit_yolu.exists():
        for s in kayit_yolu.read_text(encoding="utf-8").splitlines():
            k = json.loads(s)
            if "hata" not in k and (arg.hakemsiz or "dogru" in k.get("hakem", {})):   # hakemi eksikse yeniden yap
                yapilan.add((k["kosul"], k["mod"], k["model"], k["tekrar"]))

    plan = [(k, m, md, t) for k in kosullar for m in modlar for md in modeller for t in range(1, arg.tekrar + 1)
            if (k["id"], m, md or "varsayilan", t) not in yapilan]
    random.Random(arg.tohum).shuffle(plan)       # sıra etkisi olmasın: koşullar karışık sırada
    (klasor / "ayarlar.json").write_text(json.dumps({
        "baslangic": datetime.now().isoformat(timespec="seconds"), "tekrar": arg.tekrar, "modlar": modlar,
        "kosullar": [k["id"] for k in kosullar], "modeller": modeller, "hakem_modeli": arg.hakem_modeli,
        "tohum": arg.tohum, "sistem_istemi": asistan.SISTEM_ISTEMI, "hakem_istemi": HAKEM_ISTEMI},
        ensure_ascii=False, indent=2), encoding="utf-8")

    bos_ayar = Path(tempfile.gettempdir()) / "sebeke_deney_mcp_bos.json"   # hakemin hiçbir aracı yok
    bos_ayar.write_text('{"mcpServers": {}}', encoding="utf-8")

    # her sahne kendi portunda sunulur; böylece farklı koşullar paralel çalışabilir
    portlar = {}
    for i, sahne in enumerate(sorted({k["sahne"] for k in kosullar})):
        portlar[sahne] = ILK_PORT + i
        sahne_sunucusu.baslat(DENEY / "sahneler" / f"{sahne}.json", portlar[sahne])

    print(f"{len(plan)} deneme planlandı ({len(yapilan)} tanesi daha önce yapılmış). Sonuçlar: {klasor}")
    kilit, sayac, bas = threading.Lock(), [0], time.time()
    durdur = threading.Event()          # kullanım sınırına takılınca kalan denemeleri boşa harcama

    def calistir(is_):
        if durdur.is_set():
            return
        kosul, mod, model, tekrar = is_
        s = deneme(claude, kosul, mod, model, portlar[kosul["sahne"]], klasor)
        kayit = {"kosul": kosul["id"], "tur": kosul["tur"], "mod": mod, "model": model or "varsayilan",
                 "tekrar": tekrar, "ts": time.time(), **s}
        if "cevap" in s and not arg.hakemsiz:
            kayit["hakem"] = hakem(claude, kosul, s["cevap"], arg.hakem_modeli, bos_ayar)
        hata_metni = (s.get("hata") or kayit.get("hakem", {}).get("hata") or "").lower()
        if "limit" in hata_metni:
            if not durdur.is_set():
                print(f"\nKullanım sınırına ulaşıldı: {s.get('hata') or kayit['hakem']['hata']}\n"
                      f"Sınır sıfırlanınca kaldığın yerden sürdür:\n"
                      f"  python deney/deney.py --devam \"{klasor}\"", flush=True)
            durdur.set()
            return
        with kilit:
            with kayit_yolu.open("a", encoding="utf-8") as f:
                f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            sayac[0] += 1
            h = kayit.get("hakem", {})
            durum = "HATA: " + s["hata"][:60] if "hata" in s else ("doğru" if h.get("dogru") else
                                                                   "yanlış" if "dogru" in h else "puansız")
            print(f"[{sayac[0]:3d}/{len(plan)}] {kosul['id']:7s} {mod:6s} {model or '':7s} #{tekrar}  "
                  f"{len(s.get('araclar', []))} araç  {durum}  ({time.time() - bas:.0f} sn)", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, arg.paralel)) as havuz:
        list(havuz.map(calistir, plan))
    print(f"\nBitti. Analiz için:  python deney/analiz.py \"{klasor}\"")


if __name__ == "__main__":
    main()
