"""Ortak ayarlar: tüm betikler buradan okur."""
from pathlib import Path

DITTO_URL = "http://localhost:8080/api/2/things"
AUTH = ("ditto", "ditto")          # Ditto docker kurulumunun varsayılan kullanıcısı
THING_ID = "fabrika:pompa-01"

# Simülatörün yazdığı, MCP sunucusunun okuduğu geçmiş veri
DB_PATH = Path(__file__).resolve().parent.parent / "gecmis.db"   # pilot/gecmis.db
