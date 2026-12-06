"""Ditto'da pompa ikizini oluşturur (bir kez çalıştırmak yeterli)."""
import requests
from config import DITTO_URL, AUTH, THING_ID

thing = {
    "attributes": {
        "model": "P-200",
        "konum": "Hat-3",
        "nominal_rpm": 1450,
        "esikler": {"sicaklik_max": 80.0, "titresim_max": 7.1},
    },
    "features": {
        "sicaklik": {"properties": {"deger": 45.0, "birim": "C"}},
        "titresim": {"properties": {"deger": 2.3, "birim": "mm/s"}},
        "rpm": {"properties": {"deger": 1450}},
    },
}

r = requests.put(f"{DITTO_URL}/{THING_ID}", json=thing, auth=AUTH, timeout=10)
print(r.status_code, "(201 = oluşturuldu, 204 = güncellendi)")
if r.status_code >= 400:
    print(r.text)
