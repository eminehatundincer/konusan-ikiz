// SCADA arayüzü: şemayı çizer, WebSocket'ten gelen durumla günceller.
const NS = "http://www.w3.org/2000/svg";
const OLCEK = 10;                       // sebeke.py koordinatları -> SVG birimi
const P = (x, y) => [x * OLCEK + 40, y * OLCEK];

// basınç rozetlerinin düğüme göre yeri (dx, dy) ve mahalle adının yeri (dx, dy, hizalama)
const ROZET_YERI = { S1: [0, 64], S2: [0, 64], S3: [0, -64], S4: [0, -64], S5: [0, 64] };
const AD_YERI = { J2: [-24, 6, "end"], J3: [24, 6, "start"], J4: [-24, 6, "end"], J5: [24, 6, "start"], J6: [0, 126, "middle"] };

let harita = null;
let durum = null;
let secili = null;
const yerelGecmis = {};                 // ikiz -> [{deger, beklenen, taze}]

const fmt = (v, b = 2) => v == null ? "–" : Number(v).toLocaleString("tr-TR", { maximumFractionDigits: b, minimumFractionDigits: b });

function el(ad, oz = {}, ebeveyn) {
  const e = document.createElementNS(NS, ad);
  for (const [k, v] of Object.entries(oz)) e.setAttribute(k, v);
  if (ebeveyn) ebeveyn.appendChild(e);
  return e;
}
function yazi(ebeveyn, x, y, metin, sinif, oz = {}) {
  const hiza = /etiket-(ad|kod)/.test(sinif) && !oz["text-anchor"] ? { "text-anchor": "middle" } : {};
  const t = el("text", { x, y, class: sinif, ...hiza, ...oz }, ebeveyn);
  t.textContent = metin;
  return t;
}

// ------------------------------------------------------------------ şemayı çiz
function semayiCiz() {
  const svg = document.getElementById("harita");
  const dugum = Object.fromEntries(harita.dugumler.map(d => [d.id, P(d.x, d.y)]));
  const boruKatman = el("g", {}, svg);
  const ustKatman = el("g", {}, svg);

  for (const b of harita.borular) {
    const [x1, y1] = dugum[b.a], [x2, y2] = dugum[b.b];
    el("line", { x1, y1, x2, y2, class: "boru" }, boruKatman);
  }
  for (const p of harita.pompalar) {
    const [px, py] = P(p.x, p.y), [ax, ay] = dugum[p.a], [bx, by] = dugum[p.b];
    el("polyline", { points: `${ax},${ay} ${px - 30},${py} ${px + 130},${py} ${bx},${by}`, class: "boru", fill: "none" }, boruKatman);
  }

  // kaynak
  const [rx, ry] = dugum.R1;
  const kaynak = el("g", { class: "kaynak" }, ustKatman);
  el("rect", { x: rx - 32, y: ry - 34, width: 64, height: 68, class: "govde" }, kaynak);
  yazi(kaynak, rx, ry + 62, "Kaynak", "etiket-ad");

  // bağlantı düğümleri
  for (const id of ["J_PS", "J1"]) {
    const [x, y] = dugum[id];
    el("circle", { cx: x, cy: y, r: 9, class: "dugum" }, ustKatman);
  }

  // ikizler
  for (const [id, oz] of Object.entries(harita.ikizler)) {
    if (oz.tip === "saat") continue;
    const g = el("g", { class: `varlik ${oz.tip}`, "data-id": id }, ustKatman);
    g.addEventListener("click", () => sec(id));
    const [x, y] = P(oz.x, oz.y);

    if (oz.tip === "pompa") {
      el("circle", { cx: x, cy: y, r: 26, class: "govde" }, g);
      el("path", { d: `M${x - 9},${y - 13} L${x + 14},${y} L${x - 9},${y + 13} Z`, class: "ok" }, g);
      yazi(g, x, y - 36, id.split("-")[1], "etiket-kod");
      yazi(g, x + 34, y - 14, "–", "deger-yazi", { "data-alan": "deger" });
      yazi(g, x + 34, y + 26, "", "beklenen-yazi", { "data-alan": "beklenen" });
    } else if (oz.tip === "depo") {
      el("rect", { x: x - 45, y: y - 40, width: 90, height: 120, class: "govde" }, g);
      el("rect", { x: x - 43, y: y + 78, width: 86, height: 0, class: "su", "data-alan": "su" }, g);
      yazi(g, x + 62, y + 6, "T1 Depo", "etiket-kod", { "text-anchor": "start" });
      yazi(g, x + 62, y + 32, "–", "deger-yazi", { "data-alan": "deger" });
      yazi(g, x + 62, y + 54, "", "bayat-etiket", { "data-alan": "bayat" });
    } else if (oz.tip === "debi") {
      g.classList.add("rozet");
      el("rect", { x: x - 66, y: y - 38, width: 132, height: 80, rx: 4, class: "govde" }, g);
      yazi(g, x, y - 16, `${id.split("-")[1]}  debi`, "etiket-kod");
      yazi(g, x, y + 8, "–", "deger-yazi", { "data-alan": "deger", "text-anchor": "middle" });
      yazi(g, x, y + 30, "", "beklenen-yazi", { "data-alan": "beklenen", "text-anchor": "middle" });
    } else if (oz.tip === "basinc") {
      const kod = id.split("-")[1];
      const [dx, dy] = ROZET_YERI[kod];
      el("circle", { cx: x, cy: y, r: 15, class: "dugum" }, ustKatman);
      const [ax, ay, hiza] = AD_YERI[oz.dugum];
      yazi(ustKatman, x + ax, y + ay, oz.konum, "etiket-ad", { "text-anchor": hiza });
      const bx = x + dx, by = y + dy;
      g.classList.add("rozet");
      el("line", { x1: x, y1: y, x2: bx, y2: by, stroke: "#5c6166", "stroke-width": 2 }, g);
      el("rect", { x: bx - 78, y: by - 32, width: 156, height: 64, rx: 4, class: "govde" }, g);
      yazi(g, bx - 68, by - 6, kod, "etiket-kod", { "text-anchor": "start" });
      yazi(g, bx + 70, by - 6, "–", "deger-yazi", { "data-alan": "deger", "text-anchor": "end" });
      yazi(g, bx + 70, by + 20, "", "beklenen-yazi", { "data-alan": "beklenen", "text-anchor": "end" });
    }
  }
}

// ------------------------------------------------------------------ güncelle
function ikizAlarmi(id) {
  const a = durum.alarmlar.filter(x => x.ikiz === id);
  if (a.some(x => x.tur === "bayat")) return "bayat";
  if (a.some(x => x.seviye === "kritik")) return "kritik";
  if (a.length) return "uyari";
  return null;
}

function guncelle() {
  document.getElementById("sim-saat").textContent = durum.sim_zaman || "--:--";
  const bag = document.getElementById("baglanti");
  bag.textContent = durum.baglanti === "bagli" ? "bağlı" : "BAĞLANTI YOK";
  bag.classList.toggle("kotu", durum.baglanti !== "bagli");
  const sayi = document.getElementById("alarm-sayisi");
  sayi.textContent = durum.alarmlar.length;
  sayi.classList.toggle("alarm-var", durum.alarmlar.length > 0);

  for (const [id, k] of Object.entries(durum.ikizler)) {
    const g = document.querySelector(`[data-id="${id}"]`);
    if (!g) continue;
    const alarm = ikizAlarmi(id);
    g.classList.remove("uyari", "kritik", "bayat");
    if (alarm) g.classList.add(alarm);
    g.classList.toggle("calisiyor", !!k.olcum.calisiyor);
    g.classList.toggle("secili", id === secili);

    const tip = k.oznitelik.tip;
    const degerEl = g.querySelector('[data-alan="deger"]');
    const bekEl = g.querySelector('[data-alan="beklenen"]');
    const isaret = id.endsWith("F2") && k.deger > 0 ? "+" : "";
    if (degerEl) degerEl.textContent = k.deger == null ? "–" : `${isaret}${fmt(k.deger, tip === "debi" || tip === "pompa" ? 1 : 2)} ${k.birim}`;
    if (bekEl) {
      if (!k.taze && k.veri_yasi_sn != null) {
        bekEl.textContent = `VERİ YOK ${Math.round(k.veri_yasi_sn)} sn`;
        bekEl.setAttribute("class", "bayat-etiket");
      } else {
        bekEl.textContent = k.beklenen_deger == null ? "" : `model ${fmt(k.beklenen_deger, tip === "basinc" ? 2 : 1)}`;
        bekEl.setAttribute("class", "beklenen-yazi");
      }
    }
    if (tip === "depo") {
      const su = g.querySelector('[data-alan="su"]');
      const h = Math.max(0, Math.min(1, (k.deger || 0) / k.oznitelik.max_seviye_m)) * 116;
      su.setAttribute("height", h);
      su.setAttribute("y", Number(g.querySelector("rect").getAttribute("y")) + 118 - h);
      g.querySelector('[data-alan="bayat"]').textContent = k.taze ? "" : `VERİ YOK ${Math.round(k.veri_yasi_sn || 0)} sn`;
    }

    // yerel geçmiş (trend için)
    (yerelGecmis[id] ||= []).push({ deger: k.deger, beklenen: k.beklenen_deger, taze: k.taze, ts: k.olcum.ts });
    if (yerelGecmis[id].length > 600) yerelGecmis[id].shift();
  }
  alarmlariCiz();
  onerileriCiz();
  if (secili) detayCiz();
}

function alarmlariCiz() {
  const ul = document.getElementById("alarmlar");
  ul.innerHTML = "";
  if (!durum.alarmlar.length) { ul.innerHTML = '<li class="bos">Aktif alarm yok</li>'; return; }
  for (const a of durum.alarmlar) {
    const li = document.createElement("li");
    li.className = a.tur === "bayat" ? "bayat" : a.seviye;
    const dk = Math.floor(a.sure_sn / 60), sn = a.sure_sn % 60;
    li.innerHTML = `<span>${a.mesaj}</span><span class="sure">${dk ? dk + " dk " : ""}${sn} sn</span>`;
    if (a.ikiz !== "sistem") li.addEventListener("click", () => sec(a.ikiz));
    ul.appendChild(li);
  }
}

// ------------------------------------------------------------------ ayrıntı paneli
async function sec(id) {
  secili = id;
  try {
    const r = await fetch(`/api/gecmis/${encodeURIComponent(id)}?n=600`);
    const g = await r.json();
    yerelGecmis[id] = g.map(x => ({ deger: x.deger, beklenen: x.beklenen, taze: x.yas != null && x.yas <= (durum?.bayat_esik_sn ?? 10), ts: x.ts }));
  } catch (e) { /* yerel geçmişle devam */ }
  if (durum) guncelle();
}

function detayCiz() {
  const k = durum.ikizler[secili];
  if (!k) return;
  const oz = k.oznitelik;
  document.getElementById("detay-ad").textContent = `${oz.ad}${oz.konum ? " · " + oz.konum : ""}`;
  const satirlar = [];
  if (oz.tip === "pompa") satirlar.push(["Durum", k.olcum.calisiyor ? "Çalışıyor" : "Durdu"], ["Rol", oz.rol],
    ["Kontrol", k.olcum.mod === "elle" ? "Elle (operatör komutu)" : "Otomatik"]);
  satirlar.push(["Ölçüm", k.deger == null ? "–" : `${fmt(k.deger)} ${k.birim}`, "sayi"]);
  if (k.beklenen_deger != null) satirlar.push(["Model beklentisi", `${fmt(k.beklenen_deger)} ${k.birim}`, "sayi"]);
  if (k.sapma != null) satirlar.push(["Sapma (ölçüm − model)", `${k.sapma > 0 ? "+" : ""}${fmt(k.sapma)} ${k.birim}  (eşik ±${fmt(k.sapma_esik, 2)})`,
    k.sapma_esik && Math.abs(k.sapma) > k.sapma_esik ? "sayi kotu" : "sayi"]);
  if (oz.not) satirlar.push(["Not", oz.not]);
  satirlar.push(["Veri yaşı", k.veri_yasi_sn == null ? "–" : `${fmt(k.veri_yasi_sn, 1)} sn`, k.taze ? "sayi" : "sayi bayat-yazi"]);
  satirlar.push(["Son ölçüm (sim. saati)", k.olcum.sim_zaman || "–", "sayi"]);
  if (k.beklenen.girdi_yasi_sn != null) satirlar.push(["Model girdisinin yaşı", `${fmt(k.beklenen.girdi_yasi_sn, 1)} sn`, "sayi"]);
  if (oz.tip === "basinc") satirlar.push(["Alarm sınırları", `${fmt(oz.min_bar, 1)} – ${fmt(oz.max_bar, 1)} bar`]);
  document.getElementById("detay-tablo").innerHTML =
    satirlar.map(([a, b, c]) => `<tr><td>${a}</td><td class="${c || ""}">${b}</td></tr>`).join("");
  komutDugmeleri(oz.tip === "pompa" ? secili.split("-")[1] : null);
  trendCiz(yerelGecmis[secili] || [], k.birim);
}

function trendCiz(seri, birim) {
  const svg = document.getElementById("trend");
  svg.innerHTML = "";
  const veri = seri.slice(-300);
  const degerler = veri.flatMap(v => [v.deger, v.beklenen]).filter(v => v != null);
  if (degerler.length < 2) return;
  let min = Math.min(...degerler), max = Math.max(...degerler);
  const pay = (max - min) * 0.1 || 0.5; min -= pay; max += pay;
  const W = 640, H = 200, sol = 44, alt = 18, ust = 8;
  const X = i => sol + (i / Math.max(1, veri.length - 1)) * (W - sol - 6);
  const Y = v => ust + (1 - (v - min) / (max - min)) * (H - ust - alt);

  for (let i = 0; i <= 4; i++) {
    const v = min + (max - min) * i / 4;
    el("line", { x1: sol, x2: W, y1: Y(v), y2: Y(v), class: "izgara" }, svg);
    yazi(svg, sol - 4, Y(v) + 4, fmt(v, 1), "eksen", { "text-anchor": "end" });
  }
  // veri gelmeyen aralıkları mor gölgeyle göster
  veri.forEach((v, i) => {
    if (!v.taze) el("rect", { x: X(i) - 1, y: ust, width: (W - sol) / veri.length + 1, height: H - ust - alt, class: "bosluk" }, svg);
  });
  const cizgi = alan => veri.map((v, i) => v[alan] == null ? null : `${X(i)},${Y(v[alan])}`).filter(Boolean).join(" ");
  el("polyline", { points: cizgi("beklenen"), class: "beklenen" }, svg);
  el("polyline", { points: cizgi("deger"), class: "olcum" }, svg);
  yazi(svg, W - 4, H - 4, `son ${veri.length} sn · ${birim}`, "eksen", { "text-anchor": "end" });
}

// ------------------------------------------------------------------ operatör komutları
let komutPompasi;
function komutDugmeleri(pompa) {
  if (pompa === komutPompasi) return;            // yalnızca seçim değişince yeniden çiz
  komutPompasi = pompa;
  let kap = document.getElementById("komut-kap");
  if (!kap) {
    kap = document.createElement("div");
    kap.id = "komut-kap";
    document.getElementById("detay-tablo").after(kap);
  }
  kap.innerHTML = pompa ? `<div class="meta">Operatör komutu (${pompa}):</div>
    <div class="komut-dugmeleri">
      <button data-eylem="calistir">Çalıştır</button><button data-eylem="durdur">Durdur</button>
      <button data-eylem="otomatik">Otomatiğe al</button></div>` : "";
  kap.querySelectorAll("button").forEach(b => b.addEventListener("click", async () => {
    const r = await fetch("/api/komut", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pompa, eylem: b.dataset.eylem }) });
    if (!r.ok) alert("Komut gönderilemedi: " + (await r.text()));
  }));
}

// ------------------------------------------------------------------ asistanın önerileri (operatör onayı)
let oneriImzasi = "";
function onerileriCiz() {
  const liste = (durum.oneriler || []).slice(-5).reverse();
  const imza = liste.map(o => o.id + o.durum).join("|");
  if (imza === oneriImzasi) return;
  oneriImzasi = imza;
  const kap = document.getElementById("oneriler");
  kap.innerHTML = "";
  for (const o of liste) {
    const d = document.createElement("div");
    if (o.durum === "bekliyor") {
      d.className = "oneri";
      d.innerHTML = `<div class="ust">Asistan önerisi: ${o.pompa} → ${o.eylem_adi}</div>
        <div class="gerekce"></div>
        <div class="dugmeler"><button class="onayla">Onayla ve uygula</button><button class="reddet">Reddet</button></div>`;
      d.querySelector(".gerekce").textContent = o.gerekce;
      d.querySelector(".onayla").onclick = () => karar(o.id, "onayla");
      d.querySelector(".reddet").onclick = () => karar(o.id, "reddet");
    } else {
      d.className = "oneri karar";
      d.textContent = `${o.pompa} → ${o.eylem_adi}: ${o.durum === "onaylandi" ? "onaylandı ve uygulandı" : "reddedildi"} (${o.sim_zaman || ""})`;
    }
    kap.appendChild(d);
  }
}
async function karar(id, k) {
  const r = await fetch(`/api/oneriler/${id}/${k}`, { method: "POST" });
  if (!r.ok) alert("İşlem başarısız: " + (await r.text()));
}

// ------------------------------------------------------------------ yapay zekâ asistanı
let asistanOturumu = null;
const kacis = t => t.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function satirIci(t) {
  return kacis(t).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
}
function markdown(metin) {               // asistan cevapları için küçük bir markdown çevirici
  const satirlar = metin.split("\n"), cikti = [];
  for (let i = 0; i < satirlar.length; i++) {
    const s = satirlar[i];
    if (/^\s*\|/.test(s)) {
      const tablo = [];
      while (i < satirlar.length && /^\s*\|/.test(satirlar[i])) tablo.push(satirlar[i++]);
      i--;
      const hucre = r => r.trim().replace(/^\||\|$/g, "").split("|").map(x => x.trim());
      const govde = tablo.filter(r => !/^\s*\|?\s*:?-{2,}/.test(r));
      cikti.push("<table>" + govde.map((r, j) => "<tr>" + hucre(r).map(h =>
        j === 0 ? `<th>${satirIci(h)}</th>` : `<td>${satirIci(h)}</td>`).join("") + "</tr>").join("") + "</table>");
    } else if (/^\s*[-*] /.test(s)) {
      const l = [];
      while (i < satirlar.length && /^\s*[-*] /.test(satirlar[i])) l.push(satirlar[i++].replace(/^\s*[-*] /, ""));
      i--;
      cikti.push("<ul>" + l.map(x => `<li>${satirIci(x)}</li>`).join("") + "</ul>");
    } else if (/^\s*\d+[.)] /.test(s)) {
      const l = [];
      while (i < satirlar.length && /^\s*\d+[.)] /.test(satirlar[i])) l.push(satirlar[i++].replace(/^\s*\d+[.)] /, ""));
      i--;
      cikti.push("<ol>" + l.map(x => `<li>${satirIci(x)}</li>`).join("") + "</ol>");
    } else if (/^#{1,6} /.test(s)) {
      cikti.push(`<h4>${satirIci(s.replace(/^#+ /, ""))}</h4>`);
    } else if (s.trim()) {
      cikti.push(`<p>${satirIci(s)}</p>`);
    }
  }
  return cikti.join("");
}

function mesajEkle(sinif, html) {
  const sohbet = document.getElementById("sohbet");
  sohbet.querySelector(".karsilama")?.remove();
  const d = document.createElement("div");
  d.className = "mesaj " + sinif;
  d.innerHTML = html;
  sohbet.appendChild(d);
  sohbet.scrollTop = sohbet.scrollHeight;
  return d;
}

async function sor(soru) {
  const giris = document.getElementById("soru"), dugme = document.getElementById("sor");
  giris.disabled = dugme.disabled = true;
  mesajEkle("kullanici", kacis(soru));
  const kutu = mesajEkle("asistan", '<div class="araclar"></div><div class="govde bekliyor">Düşünüyor</div>');
  const araclar = kutu.querySelector(".araclar"), govde = kutu.querySelector(".govde");
  try {
    const r = await fetch("/api/asistan", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ soru, oturum: asistanOturumu, sim_zaman: durum?.sim_zaman }) });
    const okuyucu = r.body.getReader(), cozucu = new TextDecoder();
    let tampon = "";
    for (;;) {
      const { value, done } = await okuyucu.read();
      if (done) break;
      tampon += cozucu.decode(value, { stream: true });
      let n;
      while ((n = tampon.indexOf("\n")) >= 0) {
        const satir = tampon.slice(0, n); tampon = tampon.slice(n + 1);
        if (!satir.trim()) continue;
        const o = JSON.parse(satir);
        if (o.tur === "oturum") asistanOturumu = o.id;
        if (o.tur === "arac") {
          const a = document.createElement("span");
          a.className = "arac"; a.textContent = "⚙ " + o.ad;
          a.title = JSON.stringify(o.girdi || {});
          araclar.appendChild(a);
          govde.textContent = "Araçlar kullanılıyor";
        }
        if (o.tur === "sonuc") {
          asistanOturumu = o.oturum || asistanOturumu;
          govde.classList.remove("bekliyor");
          govde.innerHTML = markdown(o.metin || "");
          const sn = o.sure_ms ? Math.round(o.sure_ms / 1000) : null;
          govde.insertAdjacentHTML("afterend", `<div class="meta">${sn != null ? sn + " sn" : ""}${
            o.maliyet_usd != null ? " · " + o.maliyet_usd.toFixed(3).replace(".", ",") + " $" : ""}</div>`);
        }
        if (o.tur === "hata") {
          kutu.className = "mesaj hata";
          govde.classList.remove("bekliyor");
          govde.textContent = o.metin;
        }
      }
    }
  } catch (e) {
    kutu.className = "mesaj hata"; govde.classList.remove("bekliyor");
    govde.textContent = "Sunucuya ulaşılamadı: " + e;
  } finally {
    giris.disabled = dugme.disabled = false;
    giris.focus();
    const sohbet = document.getElementById("sohbet");
    sohbet.scrollTop = sohbet.scrollHeight;
  }
}

document.getElementById("asistan-form").addEventListener("submit", e => {
  e.preventDefault();
  const giris = document.getElementById("soru");
  const soru = giris.value.trim();
  if (soru) { giris.value = ""; sor(soru); }
});
document.querySelectorAll(".hizli button").forEach(b => b.addEventListener("click", () => sor(b.textContent)));
document.getElementById("yeni-konusma").addEventListener("click", () => {
  asistanOturumu = null;
  document.getElementById("sohbet").innerHTML = '<div class="karsilama"><p>Yeni konuşma başladı.</p></div>';
});

// ------------------------------------------------------------------ bağlantı
function baglan() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = e => { durum = JSON.parse(e.data); if (durum.ikizler) guncelle(); };
  ws.onclose = () => {
    const bag = document.getElementById("baglanti");
    bag.textContent = "SUNUCU YOK"; bag.classList.add("kotu");
    setTimeout(baglan, 2000);
  };
}

(async () => {
  harita = await (await fetch("/api/harita")).json();
  semayiCiz();
  baglan();
})();
