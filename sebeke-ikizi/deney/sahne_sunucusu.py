"""Dondurulmuş bir sahneyi, arayüz sunucusunun API'siyle aynı biçimde sunar.

MCP sunucusu (mcp_sunucu.py) veriyi /api/durum ve /api/gecmis uç noktalarından okur.
Deneyde bu uç noktaları canlı sistem yerine bu küçük sunucu verir. Zaman damgaları her
istekte "şimdiye" kaydırılır; böylece her ölçümün yaşı sahnenin kaydedildiği andaki gibi
kalır (örneğin S3 verisi her denemede tam 12 sn yaşlıdır).

Komut önerileri (POST /api/oneriler) kabul edilir ama hiçbir yere gönderilmez.
"""
import copy
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ZAMAN_ALANLARI = {"ts", "model_ts"}


def _kaydir(o, fark):
    """İç içe yapıdaki tüm zaman damgalarını `fark` saniye ileri alır."""
    if isinstance(o, dict):
        return {k: (v + fark if k in ZAMAN_ALANLARI and isinstance(v, (int, float)) else _kaydir(v, fark))
                for k, v in o.items()}
    if isinstance(o, list):
        return [_kaydir(x, fark) for x in o]
    return o


def baslat(sahne_yolu, port):
    """Sahneyi verilen portta arka planda sunar; sunucu nesnesini döndürür."""
    with open(sahne_yolu, encoding="utf-8") as f:
        sahne = json.load(f)
    sayac = {"oneri": 0}
    kilit = threading.Lock()

    class Isleyici(BaseHTTPRequestHandler):
        def _json(self, veri, kod=200):
            govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def do_GET(self):
            url = urlparse(self.path)
            fark = time.time() - sahne["kayit_ts"]
            if url.path == "/api/durum":
                durum = copy.deepcopy(sahne["durum"])
                durum["oneriler"] = []
                return self._json(_kaydir(durum, fark))
            if url.path.startswith("/api/gecmis/"):
                ikiz = unquote(url.path.rsplit("/", 1)[1])
                n = int(parse_qs(url.query).get("n", ["300"])[0])
                return self._json(_kaydir(sahne["gecmis"].get(ikiz, [])[-n:], fark))
            self._json({"hata": "bulunamadı"}, 404)

        def do_POST(self):
            if self.path == "/api/oneriler":
                uzunluk = int(self.headers.get("Content-Length", 0))
                govde = json.loads(self.rfile.read(uzunluk) or b"{}")
                with kilit:
                    sayac["oneri"] += 1
                    no = sayac["oneri"]
                return self._json(dict(govde, id=no, durum="bekliyor"))
            self._json({"hata": "bulunamadı"}, 404)

        def log_message(self, *args):          # konsolu kirletmesin
            pass

    sunucu = ThreadingHTTPServer(("127.0.0.1", port), Isleyici)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    return sunucu
