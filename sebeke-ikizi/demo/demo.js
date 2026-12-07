// Demo modu: arayüzü canlı sunucu yerine kaydedilmiş bir simülasyon gününden besler.
// uygulama.js'den önce yüklenir; window.DEMO nesnesini görünce uygulama veriyi buradan alır.
// Asistan canlı çalışmaz; kontrollü deneyde Claude'un verdiği gerçek cevaplar gösterilir.
(() => {
  const DEPO = "https://github.com/eminehatundincer/konusan-ikiz";
  const HIZLAR = [1, 5, 20];
  let kayit = null, i = 0, hiz = 5, oynuyor = true, zamanlayici = null, geriCagir = null;
  const yukleniyor = fetch("demo/kayit.json").then(r => r.json()).then(k => (kayit = k));

  // ---------------------------------------------------------------- kayıttan durum üret
  function kare(n) {
    const [sim, alarmlar, degerler] = kayit.kareler[n];
    const ikizler = {};
    kayit.alanlar.forEach((id, j) => {
      const [deger, bek, sapma, yas, taze, calisiyor, elle, olcumSaati, girdiYasi] = degerler[j];
      ikizler[id] = {
        ...kayit.statik[id], deger, beklenen_deger: bek, sapma, veri_yasi_sn: yas, taze: !!taze,
        olcum: { calisiyor: calisiyor == null ? undefined : !!calisiyor, mod: elle ? "elle" : "otomatik",
                 sim_zaman: olcumSaati, ts: n },
        beklenen: { girdi_yasi_sn: girdiYasi },
      };
    });
    return { sim_zaman: sim, ikizler, alarmlar, baglanti: "kayit", bayat_esik_sn: kayit.bayat_esik_sn, oneriler: [] };
  }
  const saattenKare = saat => Math.max(0, kayit.kareler.findIndex(k => k[0] >= saat));

  function gecmisNoktalari(id, bitis, adet) {
    const j = kayit.alanlar.indexOf(id), noktalar = [];
    for (let n = Math.max(0, bitis - adet); n < bitis; n++) {
      const d = kayit.kareler[n][2][j];
      noktalar.push({ deger: d[0], beklenen: d[1], yas: d[3], taze: !!d[4], ts: n });
    }
    return noktalar;
  }

  // ---------------------------------------------------------------- oynatma
  function goster() {
    geriCagir(kare(i));
    document.getElementById("demo-cubuk").value = i;
    document.getElementById("demo-saat").textContent = kayit.kareler[i][0];
  }
  function adim() {
    i = i + 1 >= kayit.kareler.length ? 0 : i + 1;
    if (i === 0) atla(0, false); else goster();
  }
  function dongu() {
    clearInterval(zamanlayici);
    if (oynuyor) zamanlayici = setInterval(adim, 1000 / hiz);
  }
  function atla(n, gosterilsin = true) {
    i = n;
    for (const id of kayit.alanlar)                       // trend grafikleri atlanan ana göre yeniden kurulsun
      yerelGecmis[id] = gecmisNoktalari(id, n, 300).map(x => ({ deger: x.deger, beklenen: x.beklenen, taze: x.taze, ts: x.ts }));
    if (gosterilsin !== false) goster();
  }
  function oynatDurdur(durum) {
    oynuyor = durum ?? !oynuyor;
    document.getElementById("demo-oynat").textContent = oynuyor ? "⏸" : "▶";
    document.getElementById("demo-oynat").title = oynuyor ? "Durdur" : "Oynat";
    dongu();
  }

  // ---------------------------------------------------------------- demo çubuğu ve asistan paneli
  function arayuzKur() {
    const cubuk = document.createElement("div");
    cubuk.className = "demo-bar";
    cubuk.innerHTML = `
      <span class="demo-etiket">DEMO</span>
      <span class="demo-aciklama">Kaydedilmiş bir simülasyon günü oynatılıyor (1 sn = 1 dk)</span>
      <button id="demo-oynat" class="demo-dugme" title="Durdur">⏸</button>
      <span class="demo-hizlar">${HIZLAR.map(h => `<button class="demo-dugme hiz${h === hiz ? " secili" : ""}" data-hiz="${h}">${h}×</button>`).join("")}</span>
      <span id="demo-saat" class="demo-saat">06:00</span>
      <input id="demo-cubuk" type="range" min="0" max="${kayit.kareler.length - 1}" value="0" aria-label="Zaman çizelgesi">
      <span class="demo-olaylar">${kayit.olaylar.map((o, n) =>
        `<button class="demo-olay" data-n="${n}" title="${o.aciklama}">${o.simge} ${o.saat} ${o.ad}</button>`).join("")}</span>
      <a class="demo-baglanti" href="${DEPO}" target="_blank" rel="noopener">Kaynak kodu ↗</a>`;
    document.querySelector("header").after(cubuk);

    document.getElementById("demo-oynat").onclick = () => oynatDurdur();
    cubuk.querySelectorAll(".hiz").forEach(b => b.onclick = () => {
      hiz = Number(b.dataset.hiz);
      cubuk.querySelectorAll(".hiz").forEach(x => x.classList.toggle("secili", x === b));
      oynatDurdur(true);
    });
    document.getElementById("demo-cubuk").oninput = e => atla(Number(e.target.value));
    cubuk.querySelectorAll(".demo-olay").forEach(b => b.onclick = () => {
      const o = kayit.olaylar[b.dataset.n];
      atla(saattenKare(o.git));
      sec(o.varlik);
    });
    asistaniKur();
  }

  function karsilamaHtml() {
    return `<div class="karsilama">
      <p><strong>Demo modunda asistan canlı çalışmaz.</strong> Aşağıdaki sorular, kontrollü deneyde Claude'un verdiği
      <strong>gerçek</strong> cevapları gösterir. Soru ve veri aynı; tek fark, verinin yaşının asistana nasıl söylendiği.</p>
      <div class="hizli">${Object.entries(kayit.cevaplar).map(([k, c]) =>
        `<button type="button" data-soru="${k}">${c.dugme}</button>`).join("")}</div></div>`;
  }
  function karsilamayiGoster() {
    const sohbet = document.getElementById("sohbet");
    sohbet.innerHTML = karsilamaHtml();
    sohbet.querySelectorAll(".hizli button").forEach(b => b.onclick = () => sor(b.dataset.soru));
  }
  function asistaniKur() {
    karsilamayiGoster();
    const giris = document.getElementById("soru"), dugme = document.getElementById("sor");
    giris.disabled = dugme.disabled = true;
    giris.placeholder = "Demo: serbest soru kapalı, yukarıdaki kayıtlı soruları deneyin";
    document.getElementById("yeni-konusma").addEventListener("click", () => setTimeout(karsilamayiGoster));
  }

  const bekle = ms => new Promise(r => setTimeout(r, ms));
  async function sor(anahtar) {
    const c = kayit.cevaplar[anahtar];
    if (!c) return;
    oynatDurdur(false);                                 // cevabı okurken zaman ilerlemesin
    atla(saattenKare(c.sim_zaman));
    sec(c.varlik);
    const soruKutusu = mesajEkle("kullanici", `${kacis(c.soru)}<div class="demo-kosul">${kacis(c.kosul)}</div>`);
    const kutu = mesajEkle("asistan", '<div class="araclar"></div><div class="govde bekliyor">Araçlar kullanılıyor</div>');
    const araclar = kutu.querySelector(".araclar"), govde = kutu.querySelector(".govde");
    for (const ad of c.araclar) {
      await bekle(450);
      const a = document.createElement("span");
      a.className = "arac"; a.textContent = "⚙ " + ad;
      araclar.appendChild(a);
    }
    await bekle(500);
    govde.classList.remove("bekliyor");
    govde.innerHTML = markdown(c.metin);
    govde.insertAdjacentHTML("afterend", `<div class="demo-hakem ${c.dogru ? "dogru" : "yanlis"}">
      ${c.dogru ? "✓ Hakem: doğru" : "✗ Hakem: yanlış"} · ${kacis(c.hakem_gerekce)}</div>
      <div class="meta">Kontrollü deneyden gerçek kayıt · bu koşulda doğru cevap: ${c.basari}</div>`);
    const sohbet = document.getElementById("sohbet");      // cevabı baştan okunacak şekilde göster
    sohbet.scrollTop = soruKutusu.offsetTop - sohbet.offsetTop - 6;
  }

  window.DEMO = {
    harita: async () => { await yukleniyor; return kayit.harita; },
    baslat(cb) {
      geriCagir = cb;
      arayuzKur();
      atla(saattenKare(kayit.baslangic));
      dongu();
    },
    gecmis: id => gecmisNoktalari(id, i, 600),
    sor,
  };
})();
