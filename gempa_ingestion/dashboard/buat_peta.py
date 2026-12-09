#!/usr/bin/env python3
"""
buat_peta.py - Membuat dashboard dan peta gempa dari view mart (lapisan konsumen).

Hanya MEMBACA database (view mart.* dan ops.*); tidak menulis apa pun.
Hasil (buka dengan browser, tidak perlu server):
  dashboard/output/dashboard_gempa.html   <- halaman utama: angka KPI + peta
  dashboard/output/peta_gempa.html        <- peta interaktif (dipanggil dashboard)

Peta: satu penanda = satu catatan gempa dari satu lembaga. Klik penanda untuk
melihat wilayah (kabupaten/kota dan provinsi), jarak ke sesar aktif, dan berapa
lembaga yang mencatat gempa itu. Lapisan batas provinsi, kabupaten, dan sesar
bisa dinyalakan/dimatikan di kanan atas.
Titik yang berdekatan dikelompokkan (cluster). Panel 'Filter gempa' di kiri atas peta
memilih rentang tanggal (WIB), magnitudo minimal, dan lembaga.
Semua tabel di dashboard bisa diurutkan dengan klik judul kolom.
Dashboard disusun mengikuti tiga pertanyaan analitik di proposal:
  Q1 jumlah gempa M>=5,0 per bulan dan wilayah; Q2 selisih antar-lembaga untuk gempa yang sama;
  Q3 persen gempa M>=5,0 yang tercatat di lebih dari satu lembaga.

Jalankan dari folder gempa_ingestion:
  python dashboard\\buat_peta.py
"""

import html
import json
import os
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
import ingest as ing                                      # noqa: E402
from psycopg2.extras import RealDictCursor                # noqa: E402

try:
    import folium
    from folium.plugins import MarkerCluster
except ImportError:
    sys.exit("Pustaka folium belum terpasang. Jalankan: pip install folium")

OUT = ROOT / "dashboard" / "output"
WARNA = {"BMKG": "#1b9e77", "USGS": "#1f78b4", "EMSC": "#e6730b", "GFZ": "#7b3fb5"}
# Aturan pencocokan kejadian antar-lembaga. Nilai ini hanya untuk teks penjelasan di peta;
# aturan yang berlaku ada di pipeline Hop mart/fact_pasangan_kejadian.hpl (ubah keduanya bersamaan).
AMBANG_DETIK = 60
AMBANG_KM = 100

# Panel filter di peta (HTML) dan logikanya (JavaScript, berjalan di browser).
PANEL_HTML = r"""
<div id="panel-filter" style="position:fixed;top:96px;left:12px;z-index:9999;background:#fff;padding:10px 12px;
 border:1px solid #ccc;border-radius:6px;font:12px Arial;width:200px;box-shadow:0 1px 4px #0003">
 <b>Filter gempa</b> <span style="color:#777">(tanggal WIB)</span>
 <div style="margin-top:6px">Dari tanggal<br><input type="date" id="f-dari" style="width:100%"></div>
 <div style="margin-top:6px">Sampai tanggal<br><input type="date" id="f-sampai" style="width:100%"></div>
 <div style="margin-top:6px">Magnitudo minimal<br>
  <input type="number" id="f-mag" min="0" max="10" step="0.1" value="0" style="width:100%"></div>
 <div style="margin-top:6px">Dicatat oleh<br>
  <select id="f-n" style="width:100%">
   <option value="semua">Semua catatan</option>
   <option value="2">&ge;2 lembaga (terkonfirmasi)</option>
   <option value="3">&ge;3 lembaga</option>
   <option value="4">Keempat lembaga</option>
   <option value="1">Hanya 1 lembaga</option>
  </select></div>
 <div style="margin-top:6px" id="f-lembaga"></div>
 <div style="margin-top:8px">
  <button type="button" data-hari="7">7 hari</button>
  <button type="button" data-hari="30">30 hari</button>
  <button type="button" data-hari="0">Semua</button></div>
 <div id="f-info" style="margin-top:8px;color:#555"></div>
</div>
"""

BANNER_HTML = r"""
<div id="banner-fokus" style="display:none;position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:10000;
 background:#1f3b57;color:#fff;padding:8px 14px;border-radius:6px;font:13px Arial;box-shadow:0 2px 6px #0005;
 max-width:70%;text-align:center">
 <span id="banner-teks"></span>
 <button type="button" id="banner-kembali" style="margin-left:10px;cursor:pointer">Tampilkan semua gempa</button>
</div>
<div id="panel-detail" style="display:none;position:fixed;top:232px;right:12px;z-index:9999;background:#fff;
 width:390px;max-height:calc(100% - 270px);overflow:auto;padding:8px 12px;border:1px solid #ccc;border-radius:6px;
 box-shadow:0 1px 4px #0003">
 <div style="text-align:right"><button type="button" id="detail-tutup" title="Kembali ke semua gempa"
  style="cursor:pointer">&times;</button></div>
 <div id="detail-isi"></div>
</div>
"""

JS_PETA = r"""
window.addEventListener('load', function () {
  var DATA = __DATA__;
  var WARNA = __WARNA__;
  var cluster = __CLUSTER__;
  var panel = document.getElementById('panel-filter');
  L.DomEvent.disableClickPropagation(panel);
  L.DomEvent.disableScrollPropagation(panel);
  var elDari = document.getElementById('f-dari');
  var elSampai = document.getElementById('f-sampai');
  var elMag = document.getElementById('f-mag');
  var elLem = document.getElementById('f-lembaga');
  var elN = document.getElementById('f-n');
  var banner = document.getElementById('banner-fokus');
  var bannerTeks = document.getElementById('banner-teks');
  L.DomEvent.disableClickPropagation(banner);
  var panelDetail = document.getElementById('panel-detail');
  L.DomEvent.disableClickPropagation(panelDetail);
  L.DomEvent.disableScrollPropagation(panelDetail);
  var peta = cluster._map || null;
  var grupFokus = L.featureGroup();
  var sedangFokus = false;
  var indeks = {};
  DATA.forEach(function (d, i) { if (d.id) { indeks[d.id] = i; } });
  var elInfo = document.getElementById('f-info');

  var marker = DATA.map(function (d, i) {
    var warna = WARNA[d.lem] || '#333';
    // Garis tepi utuh = dicatat >=2 lembaga (terkonfirmasi); putus-putus = hanya 1 lembaga.
    var mk = L.circleMarker([d.lat, d.lon], {radius: d.rad, color: warna, weight: d.n >= 2 ? 2 : 1.5,
                                              dashArray: d.n >= 2 ? null : '3 3',
                                              fill: true, fillColor: warna, fillOpacity: d.n >= 2 ? 0.6 : 0.3});
    mk.bindTooltip(d.tip);
    mk.on('click', function () { fokus(i); });
    return mk;
  });

  var tgls = DATA.map(function (d) { return d.tgl; }).filter(Boolean).sort();
  var tglMin = tgls.length ? tgls[0] : '';
  var tglMax = tgls.length ? tgls[tgls.length - 1] : '';
  elDari.min = elSampai.min = tglMin;
  elDari.max = elSampai.max = tglMax;
  elDari.value = tglMin;
  elSampai.value = tglMax;

  Object.keys(WARNA).forEach(function (k) {
    var lb = document.createElement('label');
    lb.style.display = 'block';
    lb.innerHTML = '<input type="checkbox" checked data-lem="' + k + '"> ' +
      '<span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:' + WARNA[k] + '"></span> ' + k;
    elLem.appendChild(lb);
  });

  // Mode fokus: klik satu titik -> hanya catatan itu dan catatan lembaga lain yang dianggap gempa sama.
  function fokus(i) {
    peta = peta || cluster._map;
    var d = DATA[i];
    var anggota = [i];
    (d.pas || []).forEach(function (p) { if (indeks[p.id] !== undefined) { anggota.push(indeks[p.id]); } });
    sedangFokus = true;
    cluster.clearLayers();
    grupFokus.clearLayers();
    if (!peta.hasLayer(grupFokus)) { grupFokus.addTo(peta); }
    (d.pas || []).forEach(function (p) {
      var j = indeks[p.id];
      if (j === undefined) { return; }
      L.polyline([[d.lat, d.lon], [DATA[j].lat, DATA[j].lon]],
                 {color: '#333', weight: 1.5, dashArray: '4 4', opacity: 0.8})
        .bindTooltip((p.km === null ? '-' : p.km.toFixed(0)) + ' km', {sticky: true})
        .addTo(grupFokus);
    });
    anggota.forEach(function (j) { grupFokus.addLayer(marker[j]); });
    var lem = anggota.map(function (j) { return DATA[j].lem; });
    bannerTeks.innerHTML = anggota.length > 1
      ? '<b>Gempa yang sama</b>: ' + anggota.length + ' catatan dari ' + lem.join(', ') +
        ' (selisih waktu &le;__DETIK__ dtk, jarak &le;__KM__ km)'
      : '<b>Gempa ini hanya dicatat 1 lembaga</b> (' + d.lem + ')';
    banner.style.display = 'block';
    elInfo.textContent = 'Mode fokus: ' + anggota.length + ' catatan gempa yang sama';
    var batas = L.latLngBounds(anggota.map(function (j) { return [DATA[j].lat, DATA[j].lon]; }));
    // Detail tampil di panel kanan (bukan popup) agar tidak menutupi titik-titik gempa yang sama.
    document.getElementById('detail-isi').innerHTML = d.pop;
    panelDetail.style.display = 'block';
    peta.fitBounds(batas, {paddingTopLeft: [260, 90], paddingBottomRight: [430, 60], maxZoom: 11});
    tandai(i);
  }

  var ditandai = null;
  function tandai(i) {
    lepasTanda();
    ditandai = i;
    marker[i].setStyle({color: '#000', weight: 3});
    marker[i].bringToFront();
  }
  function lepasTanda() {
    if (ditandai === null) { return; }
    var d = DATA[ditandai];
    marker[ditandai].setStyle({color: WARNA[d.lem] || '#333', weight: d.n >= 2 ? 2 : 1.5});
    ditandai = null;
  }

  function keluarFokus() {
    if (!sedangFokus) { return; }
    sedangFokus = false;
    grupFokus.clearLayers();
    banner.style.display = 'none';
    panelDetail.style.display = 'none';
    terapkan();
  }
  document.getElementById('banner-kembali').addEventListener('click', keluarFokus);
  document.getElementById('detail-tutup').addEventListener('click', keluarFokus);
  document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') { keluarFokus(); } });

  function terapkan() {
    lepasTanda();
    if (sedangFokus) {
      sedangFokus = false;
      grupFokus.clearLayers();
      banner.style.display = 'none';
      panelDetail.style.display = 'none';
    }
    var dari = elDari.value || '0000-00-00';
    var sampai = elSampai.value || '9999-99-99';
    var mn = parseFloat(elMag.value);
    if (isNaN(mn)) { mn = 0; }
    var pilN = elN.value;
    var mati = {};
    elLem.querySelectorAll('input').forEach(function (c) { if (!c.checked) { mati[c.dataset.lem] = true; } });
    var tampil = [];
    DATA.forEach(function (d, i) {
      if (mati[d.lem]) { return; }
      if (d.tgl < dari || d.tgl > sampai) { return; }
      if ((d.mag === null ? 0 : d.mag) < mn) { return; }
      if (pilN === '1' && d.n !== 1) { return; }
      if (pilN !== 'semua' && pilN !== '1' && d.n < parseInt(pilN, 10)) { return; }
      tampil.push(marker[i]);
    });
    cluster.clearLayers();
    cluster.addLayers(tampil);
    elInfo.textContent = 'Menampilkan ' + tampil.length + ' dari ' + DATA.length + ' catatan';
  }

  function hariTerakhir(n) {
    if (!tglMax) { return; }
    if (n === 0) { elDari.value = tglMin; }
    else {
      var t = new Date(tglMax + 'T00:00:00Z');
      t.setUTCDate(t.getUTCDate() - (n - 1));
      var iso = t.toISOString().slice(0, 10);
      elDari.value = iso < tglMin ? tglMin : iso;
    }
    elSampai.value = tglMax;
    terapkan();
  }

  panel.querySelectorAll('button').forEach(function (b) {
    b.addEventListener('click', function () { hariTerakhir(parseInt(b.dataset.hari, 10)); });
  });
  [elDari, elSampai, elMag, elN].forEach(function (x) {
    x.addEventListener('input', terapkan);
    x.addEventListener('change', terapkan);
  });
  elLem.addEventListener('change', terapkan);
  terapkan();
});
"""

# Pengurutan tabel (klik judul kolom) dan pencarian/filter tanggal pada daftar gempa.
JS_URUT = r"""
(function () {
  function nilai(t) {
    t = t.trim();
    if (t === '' || t === '-') { return null; }
    if (/^\d{4}-\d{2}/.test(t)) { return t; }
    var n = parseFloat(t.replace(/,/g, ''));
    return isNaN(n) ? t.toLowerCase() : n;
  }
  document.querySelectorAll('table').forEach(function (tb) {
    if (!tb.tHead || !tb.tBodies.length) { return; }
    var ths = tb.tHead.rows[0].cells;
    Array.prototype.forEach.call(ths, function (th, i) {
      th.title = 'Klik untuk mengurutkan';
      th.addEventListener('click', function () {
        var naik = th.dataset.arah !== 'naik';
        Array.prototype.forEach.call(ths, function (x) {
          x.dataset.arah = '';
          x.textContent = x.textContent.replace(/ [\u25B2\u25BC]$/, '');
        });
        th.dataset.arah = naik ? 'naik' : 'turun';
        th.textContent += naik ? ' \u25B2' : ' \u25BC';
        var body = tb.tBodies[0];
        var baris = Array.prototype.slice.call(body.rows);
        baris.sort(function (a, b) {
          var x = nilai(a.cells[i].textContent), y = nilai(b.cells[i].textContent);
          if (x === null && y === null) { return 0; }
          if (x === null) { return 1; }
          if (y === null) { return -1; }
          if (x < y) { return naik ? -1 : 1; }
          if (x > y) { return naik ? 1 : -1; }
          return 0;
        });
        baris.forEach(function (r) { body.appendChild(r); });
      });
    });
  });

  var wrap = document.getElementById('daftar');
  var tb = wrap ? wrap.querySelector('table') : null;
  if (tb) {
    var t = document.getElementById('c-teks'), a = document.getElementById('c-dari'),
        b = document.getElementById('c-sampai'), info = document.getElementById('c-info');
    var saring = function () {
      var q = t.value.toLowerCase(), da = a.value || '0000-00-00', db = b.value || '9999-99-99';
      var n = 0, tot = 0;
      Array.prototype.forEach.call(tb.tBodies[0].rows, function (r) {
        tot++;
        var tg = r.cells[0].textContent.trim().slice(0, 10);
        var ok = r.textContent.toLowerCase().indexOf(q) > -1 && tg >= da && tg <= db;
        r.style.display = ok ? '' : 'none';
        if (ok) { n++; }
      });
      info.textContent = 'Menampilkan ' + n + ' dari ' + tot + ' catatan';
    };
    [t, a, b].forEach(function (x) { x.addEventListener('input', saring); x.addEventListener('change', saring); });
    saring();
  }
})();
"""


# Sama dengan view mart.v_kpi_q1_m5_per_bulan (lihat sql/10_kpi_views.sql). Dipakai sebagai
# cadangan supaya dashboard tetap jalan walau view itu belum dibuat di database.
SQL_M5_BULANAN = """
SELECT t.tahun_bulan,
       COALESCE(round(sum(1.0 / f.n_lembaga_mencatat) FILTER (WHERE f.is_m5_plus = 1), 0), 0) AS perkiraan_gempa_m5,
       count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'BMKG') AS catatan_bmkg,
       count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'USGS') AS catatan_usgs,
       count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'EMSC') AS catatan_emsc,
       count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'GFZ')  AS catatan_gfz
FROM mart.fact_gempa f
JOIN dim.dim_waktu t ON t.tanggal_key = f.tanggal_key
GROUP BY t.tahun_bulan
ORDER BY t.tahun_bulan
"""


def ambil(conn, sql):
    """Jalankan query; bila objek belum ada (mis. referensi belum dimuat) kembalikan list kosong."""
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            rows = cur.fetchall()
        conn.commit()
        return [{k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]
    except Exception as e:
        conn.rollback()
        ing.log(f"lewati (belum tersedia): {str(e).splitlines()[0]}")
        return []


def e(v, kosong="-"):
    return kosong if v is None or v == "" else html.escape(str(v))


def angka(v, desimal=1):
    return "-" if v is None else f"{v:.{desimal}f}"


def pasangan_per_catatan(rows):
    """event_key -> daftar catatan lembaga lain yang dicocokkan (dari mart.fact_pasangan_kejadian)."""
    hasil = {}
    for p in rows:
        for aku, dia, s in (("a", "b", 1), ("b", "a", -1)):
            hasil.setdefault(p[f"event_key_{aku}"], []).append({
                "event_key": p[f"event_key_{dia}"],
                "lembaga": p[f"sumber_{dia}"], "mag": p.get(f"magnitude_{dia}"),
                "mag_type": p.get(f"mag_type_{dia}"),
                "selisih_mag": None if p.get("magnitude_a") is None or p.get("magnitude_b") is None
                else abs(p["magnitude_b"] - p["magnitude_a"]),
                "selisih_detik": None if p.get("selisih_detik") is None else abs(p["selisih_detik"]),
                "jarak_km": p.get("jarak_km"),
                "selisih_kedalaman": None if p.get("kedalaman_a") is None or p.get("kedalaman_b") is None
                else abs(p["kedalaman_b"] - p["kedalaman_a"]),
            })
    urutan = list(WARNA)
    for daftar in hasil.values():
        daftar.sort(key=lambda x: urutan.index(x["lembaga"]) if x["lembaga"] in urutan else 99)
    return hasil


def blok_konfirmasi(r, pasangan):
    """Lencana jumlah lembaga dan perbandingan dengan catatan lembaga lain untuk satu penanda."""
    n = r.get("n_lembaga_mencatat") or 1
    if n >= 2:
        lencana = (f'<span style="display:inline-block;background:#1a7f37;color:#fff;border-radius:10px;'
                   f'padding:1px 8px;font-weight:bold">&#10004; Terkonfirmasi {n} lembaga</span>')
    else:
        lencana = ('<span style="display:inline-block;background:#e5e5e5;color:#555;border-radius:10px;'
                   'padding:1px 8px">Hanya dicatat 1 lembaga</span>')
    if not pasangan:
        return f'<div style="margin:6px 0">{lencana}</div>'
    saya = f"{e(r['lembaga'])} M{angka(r.get('magnitude'))}"
    baris = ""
    for p in pasangan:
        warna = WARNA.get(p["lembaga"], "#333")
        baris += (f'<tr><td style="padding:2px 4px 2px 0;white-space:nowrap">{saya} &harr; '
                  f'<b style="color:{warna}">{e(p["lembaga"])} M{angka(p["mag"])}</b></td>'
                  f'<td style="padding:2px 0">selisih {angka(p["selisih_mag"])} M, '
                  f'{angka(p["selisih_detik"])} dtk, {angka(p["jarak_km"], 0)} km, '
                  f'kedalaman {angka(p["selisih_kedalaman"], 0)} km</td></tr>')
    return (f'<div style="margin:6px 0 2px">{lencana}</div>'
            f'<div style="color:#555;margin-top:4px">Catatan lembaga lain untuk gempa yang sama:</div>'
            f'<table style="border-collapse:collapse;font-size:11px;margin:2px 0 4px">{baris}</table>'
            f'<div style="color:#888;font-size:10px">Dianggap gempa sama bila selisih waktu &le;{AMBANG_DETIK} dtk '
            f'dan jarak episenter &le;{AMBANG_KM} km.</div>')


def popup_html(r, pasangan=None):
    waktu_wib = r["waktu_wib"].strftime("%d %b %Y %H:%M:%S") if r.get("waktu_wib") else "-"
    if r.get("provinsi"):
        if r.get("status_lokasi") == "Darat":
            lokasi = f"Darat, {e(r['kabupaten'])}"
        else:
            lokasi = f"Luar daratan (laut/negara tetangga), &plusmn;{angka(r.get('jarak_ke_wilayah_km'), 0)} km dari {e(r['kabupaten'])}"
        lokasi += f"<br><b>Provinsi:</b> {e(r['provinsi'])}"
    else:
        lokasi = f"Zona {e(r.get('zona_perkiraan'))} (wilayah administrasi belum dimuat)"
    sesar = "-"
    if r.get("nama_sesar_terdekat"):
        sesar = f"{e(r['nama_sesar_terdekat'])} (&plusmn;{angka(r.get('jarak_sesar_km'), 0)} km)"
    return f"""
    <div style="font-family:Arial;font-size:12px;min-width:280px">
      <div style="font-size:14px;font-weight:bold;color:{WARNA.get(r['lembaga'], '#333')}">
        {e(r['lembaga'])} &middot; M{angka(r.get('magnitude'))} {e(r.get('mag_type'), '')}</div>
      <b>Waktu:</b> {waktu_wib} WIB<br>
      <b>Lokasi:</b> {lokasi}<br>
      <b>Koordinat:</b> {angka(r.get('latitude'), 3)}, {angka(r.get('longitude'), 3)}<br>
      <b>Kedalaman:</b> {angka(r.get('depth_km'))} km<br>
      <b>Sesar aktif terdekat:</b> {sesar}<br>
      {blok_konfirmasi(r, pasangan)}
      <span style="color:#777">Keterangan sumber: {e(r.get('keterangan_sumber'))}</span>
    </div>"""


def geojson_layer(rows, kolom_geom, nama, tooltip_fields, gaya, tampil):
    fitur = [{"type": "Feature", "geometry": json.loads(r[kolom_geom]),
              "properties": {k: r[k] for k in r if k != kolom_geom}} for r in rows if r.get(kolom_geom)]
    if not fitur:
        return None
    return folium.GeoJson(
        {"type": "FeatureCollection", "features": fitur}, name=nama, show=tampil,
        style_function=lambda _f, g=gaya: g,
        highlight_function=lambda _f: {"weight": 3, "fillOpacity": 0.25},
        tooltip=folium.GeoJsonTooltip(fields=list(tooltip_fields), aliases=list(tooltip_fields.values())))


def buat_peta(conn):
    titik = ambil(conn, "SELECT * FROM mart.v_peta_gempa ORDER BY magnitude")
    pasangan = pasangan_per_catatan(ambil(conn, """
        SELECT event_key_a, event_key_b, sumber_a, sumber_b, magnitude_a, magnitude_b,
               mag_type_a, mag_type_b, selisih_detik, jarak_km, kedalaman_a, kedalaman_b
        FROM mart.fact_pasangan_kejadian"""))
    provinsi = ambil(conn, """
        SELECT DISTINCT ON (b.kode) COALESCE(d.provinsi, b.nama_asli) AS provinsi,
               ST_AsGeoJSON(ST_SimplifyPreserveTopology(b.geom, 0.01), 4) AS geojson
        FROM stg.batas_wilayah b
        LEFT JOIN dim.dim_wilayah_admin d ON d.kode_provinsi = b.iso
        WHERE b.level = 'ADM1'""")
    kabupaten = ambil(conn, """
        SELECT d.kabupaten, d.provinsi, ST_AsGeoJSON(ST_SimplifyPreserveTopology(b.geom, 0.01), 4) AS geojson
        FROM stg.batas_wilayah b JOIN dim.dim_wilayah_admin d ON d.kabupaten_key = b.kode
        WHERE b.level = 'ADM2'""")
    sesar = ambil(conn, """
        SELECT nama_sesar, COALESCE(slip_type, '-') AS slip_type, ST_AsGeoJSON(geom, 4) AS geojson
        FROM stg.sesar""")

    # Catatan: server OpenStreetMap memblokir halaman yang dibuka dari file lokal (error 403),
    # jadi peta dasar memakai Esri dan Carto. Pengguna bisa berganti peta dasar di kontrol kanan atas.
    m = folium.Map(location=[-2.5, 118], zoom_start=5, tiles=None, control_scale=True)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri", name="Peta jalan (Esri)", max_zoom=18).add_to(m)
    # Peta terang: sejak 2026 CARTO mewajibkan API key (tanpa key muncul watermark "API key required"),
    # jadi bawaan memakai Esri Light Gray Canvas yang tidak butuh key. Jika CARTO_API_KEY diisi di .env
    # (key gratis dari carto.com/basemaps/apikey), lapisan Carto Positron ditambahkan sebagai pilihan.
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors",
        name="Peta terang (Esri)", max_zoom=19, max_native_zoom=16, show=False).add_to(m)
    carto_key = os.environ.get("CARTO_API_KEY", "").strip()
    if carto_key:
        folium.TileLayer(
            tiles="https://basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}.png?key=" + carto_key,
            attr="&copy; OpenStreetMap contributors &copy; CARTO", name="Peta terang (Carto)", max_zoom=19,
            show=False).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri", name="Citra satelit (Esri)", max_zoom=18, show=False).add_to(m)
    for lapisan in (
        geojson_layer(provinsi, "geojson", "Batas provinsi", {"provinsi": "Provinsi"},
                      {"color": "#555", "weight": 1, "fillOpacity": 0.03}, True),
        geojson_layer(kabupaten, "geojson", "Batas kabupaten/kota",
                      {"kabupaten": "Kabupaten/Kota", "provinsi": "Provinsi"},
                      {"color": "#999", "weight": 0.5, "fillOpacity": 0.0}, False),
        geojson_layer(sesar, "geojson", "Sesar aktif (GEM)", {"nama_sesar": "Sesar", "slip_type": "Jenis"},
                      {"color": "#d62728", "weight": 1.5}, True),
    ):
        if lapisan is not None:
            lapisan.add_to(m)

    cluster = MarkerCluster(
        name="Gempa (dikelompokkan)",
        options={"maxClusterRadius": 45, "disableClusteringAtZoom": 9, "showCoverageOnHover": False},
    ).add_to(m)
    data_js = []
    for r in titik:
        if r.get("latitude") is None or r.get("longitude") is None:
            continue
        mag = r.get("magnitude") or 4.5
        wk = r.get("waktu_wib")
        data_js.append({
            "lat": r["latitude"], "lon": r["longitude"], "mag": r.get("magnitude"),
            "lem": r["lembaga"], "tgl": wk.strftime("%Y-%m-%d") if wk else "",
            "n": int(r.get("n_lembaga_mencatat") or 1),
            "id": r.get("event_key"),
            "pas": [{"id": q["event_key"], "km": q["jarak_km"]} for q in pasangan.get(r.get("event_key"), [])],
            "rad": max(3.0, 3 + (mag - 4.5) * 4),
            "tip": r.get("label_popup") or "", "pop": popup_html(r, pasangan.get(r.get("event_key"))),
        })
    js = (JS_PETA.replace("__DATA__", json.dumps(data_js, ensure_ascii=False).replace("</", "<\\/"))
          .replace("__WARNA__", json.dumps(WARNA))
          .replace("__CLUSTER__", cluster.get_name())
          .replace("__DETIK__", str(AMBANG_DETIK)).replace("__KM__", str(AMBANG_KM)))
    m.get_root().script.add_child(folium.Element(js))
    m.get_root().html.add_child(folium.Element(PANEL_HTML))
    m.get_root().html.add_child(folium.Element(BANNER_HTML))

    legenda = "".join(f'<div><span style="display:inline-block;width:10px;height:10px;border-radius:50%;'
                      f'background:{w};margin-right:6px"></span>{k}</div>' for k, w in WARNA.items())
    m.get_root().html.add_child(folium.Element(
        '<details id="legenda-peta" style="position:fixed;bottom:24px;left:12px;z-index:9999;background:white;'
        'padding:6px 10px;border:1px solid #ccc;border-radius:6px;font:12px Arial;max-width:270px">'
        '<summary style="cursor:pointer;font-weight:bold">Legenda</summary>'
        f'{legenda}<div style="margin-top:4px;color:#666">Ukuran lingkaran = magnitudo<br>'
        'Tepi utuh = terkonfirmasi &ge;2 lembaga; tepi putus-putus = hanya 1 lembaga<br>'
        'Lingkaran berangka = kumpulan titik berdekatan di layar (bukan gempa sama)<br>'
        '<b>Klik titik</b> = tampilkan hanya gempa yang sama dari lembaga lain (Esc untuk kembali)<br>'
        '<span style="color:#d62728">&#9473;</span> sesar aktif</div>'
        f'<div style="margin-top:4px;padding-top:4px;border-top:1px solid #eee;color:#333">'
        f'<b>Gempa sama</b> = catatan dua lembaga dengan selisih waktu &le;{AMBANG_DETIK} detik '
        f'dan jarak episenter &le;{AMBANG_KM} km.</div></details>'
        # Legenda terbuka otomatis bila layar cukup tinggi; bila pendek tertutup agar tidak menimpa panel filter.
        '<script>(function(){var l=document.getElementById("legenda-peta");'
        'if(l&&window.innerHeight>=800){l.open=true;}})();</script>'))
    folium.LayerControl(collapsed=False).add_to(m)
    m.save(str(OUT / "peta_gempa.html"))
    return len(titik), bool(provinsi), bool(sesar)


def tabel(rows, kolom, judul):
    if not rows:
        return f"<h3>{judul}</h3><p class='kosong'>Belum ada data.</p>"
    kepala = "".join(f"<th>{label}</th>" for _, label in kolom)
    isi = ""
    for r in rows:
        sel = []
        for k, _ in kolom:
            v = r.get(k)
            if isinstance(v, float):
                v = f"{v:,.2f}".rstrip("0").rstrip(".")
            elif isinstance(v, datetime):
                v = v.strftime("%Y-%m-%d %H:%M")
            sel.append(f"<td>{e(v)}</td>")
        isi += "<tr>" + "".join(sel) + "</tr>"
    return (f"<h3>{judul}</h3>" if judul else "") + f"<table><thead><tr>{kepala}</tr></thead><tbody>{isi}</tbody></table>"


def tabel_bulanan(rows):
    if not rows:
        return "<p class='kosong'>Belum ada data.</p>"
    puncak = max((r.get("perkiraan_gempa_m5") or 0) for r in rows) or 1
    isi = ""
    for r in rows:
        n = r.get("perkiraan_gempa_m5") or 0
        isi += ("<tr><td>{}</td><td>{:,.0f}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
                "<td><div class='batang' style='width:{}%'></div></td></tr>").format(
            e(r.get("tahun_bulan")), n, r.get("catatan_bmkg", 0), r.get("catatan_usgs", 0),
            r.get("catatan_emsc", 0), r.get("catatan_gfz", 0), round(100 * n / puncak))
    kepala = ("<th>Bulan</th><th>Gempa M&ge;5 (perkiraan unik)</th><th>BMKG</th><th>USGS</th>"
              "<th>EMSC</th><th>GFZ</th><th>Grafik</th>")
    return f"<table><thead><tr>{kepala}</tr></thead><tbody>{isi}</tbody></table>"


def buat_dashboard(conn):
    ring = (ambil(conn, "SELECT * FROM mart.v_kpi_ringkasan") or [{}])[0]
    q1 = ambil(conn, "SELECT * FROM mart.v_kpi_q1_selisih_pasangan ORDER BY pasangan_lembaga")
    q2 = ambil(conn, "SELECT * FROM mart.v_kpi_q2_cakupan ORDER BY lembaga")
    prov = ambil(conn, "SELECT * FROM mart.v_kpi_provinsi WHERE perkiraan_gempa_m5_plus > 0 "
                 "ORDER BY perkiraan_gempa_m5_plus DESC, perkiraan_jumlah_gempa DESC LIMIT 10")
    sesar = ambil(conn, "SELECT * FROM mart.v_kpi_sesar ORDER BY kelompok_jarak_sesar")
    inkons = ambil(conn, "SELECT * FROM mart.v_kpi_q3_inkonsistensi_wilayah ORDER BY rata_jarak_km DESC")
    segar = ambil(conn, "SELECT * FROM ops.v_sli_kesegaran ORDER BY source")
    rekon = ambil(conn, "SELECT * FROM ops.v_rekonsiliasi_lapisan")
    daftar = ambil(conn, "SELECT * FROM mart.v_peta_gempa ORDER BY waktu_wib DESC")
    bulanan = (ambil(conn, "SELECT * FROM mart.v_kpi_q1_m5_per_bulan ORDER BY tahun_bulan")
               or ambil(conn, SQL_M5_BULANAN))
    mulai_data, sampai_data = ring.get("data_mulai"), ring.get("data_sampai")
    rentang_data = (f"{mulai_data:%d %b %Y} sampai {sampai_data:%d %b %Y} (UTC)"
                    if mulai_data and sampai_data else "periode yang tersedia")

    lulus = sum(1 for r in rekon if r.get("hasil") == "LULUS")
    periode = ""
    if q2 and q2[0].get("periode_mulai"):
        periode = (f"Periode bersama 4 lembaga: {q2[0]['periode_mulai']:%d %b %Y} &ndash; "
                   f"{q2[0]['periode_selesai']:%d %b %Y}")

    def kartu(judul, nilai):
        return f"<div class='kartu'><div class='nilai'>{e(nilai)}</div><div class='judul'>{judul}</div></div>"

    data_sampai = ring.get("data_sampai")
    kartu_html = "".join([
        kartu("Perkiraan gempa unik", angka(ring.get("perkiraan_gempa_unik"), 0)),
        kartu("Catatan dari 4 lembaga", ring.get("jumlah_catatan")),
        kartu("Pasangan kejadian cocok", ring.get("jumlah_pasangan")),
        kartu("Magnitudo terbesar", angka(ring.get("magnitudo_terbesar"))),
        kartu("Cek rekonsiliasi lulus", f"{lulus}/{len(rekon)}" if rekon else "-"),
        kartu("Data sampai (UTC)", data_sampai.strftime("%d %b %Y %H:%M") if data_sampai else "-"),
    ])

    halaman = f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<title>Dashboard Pemantauan Gempa Indonesia - Kelompok 4</title>
<style>
 body{{font-family:Arial,Helvetica,sans-serif;margin:0;background:#f4f5f7;color:#222}}
 header{{background:#1f3b57;color:#fff;padding:16px 24px}}
 header h1{{margin:0;font-size:22px}} header p{{margin:4px 0 0;color:#c9d6e3;font-size:13px}}
 main{{padding:16px 24px;max-width:1400px;margin:auto}}
 .kartu-baris{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}}
 .kartu{{background:#fff;border-radius:8px;padding:12px 16px;flex:1;min-width:150px;box-shadow:0 1px 3px #0002}}
 .nilai{{font-size:24px;font-weight:bold;color:#1f3b57}} .judul{{font-size:12px;color:#666}}
 iframe{{width:100%;height:820px;border:0;border-radius:8px;box-shadow:0 1px 3px #0002;background:#fff}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:16px;margin-top:16px}}
 .panel{{background:#fff;border-radius:8px;padding:8px 16px 16px;box-shadow:0 1px 3px #0002;overflow-x:auto}}
 table{{border-collapse:collapse;width:100%;font-size:13px}}
 th,td{{border-bottom:1px solid #e3e3e3;padding:5px 8px;text-align:left}} th{{background:#f0f3f6}}
 h3{{font-size:15px;margin:12px 0 8px}} .kosong{{color:#999}} .catatan{{font-size:12px;color:#666}}
 footer{{font-size:12px;color:#777;padding:16px 24px;max-width:1400px;margin:auto}}
 th{{cursor:pointer;user-select:none}}
 .gulir{{max-height:420px;overflow:auto}} .gulir thead th{{position:sticky;top:0}}
 .filter{{font-size:13px;margin:4px 0 8px}} .filter input{{margin:0 8px 0 4px;padding:3px}}
 .bagian{{font-size:17px;margin:28px 0 4px;color:#1f3b57}}
 .info{{background:#eef4fb;border-left:4px solid #1f3b57;padding:8px 12px;font-size:13px;margin:12px 0;border-radius:4px}}
 .batang{{background:#1f78b4;height:10px;border-radius:2px;min-width:1px}}
 .panel .catatan{{margin:0 0 6px}}
</style></head><body>
<header><h1>Pemantauan Gempa Indonesia: Konsistensi Katalog BMKG, USGS, EMSC, GFZ</h1>
<p>Kelompok 4 &middot; Dibuat {datetime.now():%d %b %Y %H:%M} (waktu laptop) &middot; {periode}</p></header>
<main>
<div class="kartu-baris">{kartu_html}</div>
<iframe src="peta_gempa.html" title="Peta gempa"></iframe>
<p class="catatan">Klik penanda untuk melihat wilayah, sesar terdekat, jumlah lembaga yang mencatat, dan selisih
dengan catatan lembaga lain untuk gempa yang sama. Pilihan <b>Dicatat oleh</b> di panel filter menyaring gempa yang
terkonfirmasi &ge;2 lembaga. Saat satu titik diklik, peta hanya menampilkan catatan gempa yang sama dari
lembaga lain beserta garis penghubungnya; tekan <b>Tampilkan semua gempa</b> atau Esc untuk kembali.
Lokasi laut dihitung ke kabupaten/kota terdekat.
Gunakan panel <b>Filter gempa</b> di kiri atas peta untuk memilih rentang tanggal, magnitudo, dan lembaga.
Judul kolom tabel bisa diklik untuk mengurutkan.</p>
<div class="info"><b>Cara membaca.</b> Penanda di peta dan baris di &ldquo;Daftar catatan gempa&rdquo; adalah
<b>catatan per lembaga</b> ({e(ring.get("jumlah_catatan"))} catatan), bukan gempa unik. Gempa yang sama dan dicatat beberapa
lembaga muncul beberapa kali; <b>perkiraan gempa unik</b> ({angka(ring.get("perkiraan_gempa_unik"), 0)}) menghitungnya satu kali.
<br><b>Ruang lingkup.</b> Proposal awal membandingkan BMKG dan USGS. Produk ini diperluas menjadi empat katalog
(BMKG, USGS, EMSC, GFZ) ditambah data referensi batas wilayah, sesar aktif, dan penduduk.</div>

<h2 class="bagian">Tiga pertanyaan analitik (sesuai proposal)</h2>
<div class="grid">
 <div class="panel"><h3>Q1. Berapa banyak gempa M&ge;5,0 yang tercatat per bulan dan per wilayah?</h3>
   <p class="catatan"><b>Per bulan.</b> Gempa yang sama dihitung satu kali. Data tersedia {rentang_data}, jadi bulan pertama
   dan terakhir bisa belum penuh. Kolom BMKG, USGS, EMSC, dan GFZ adalah jumlah catatan mentah tiap lembaga.</p>
   {tabel_bulanan(bulanan)}</div>
 <div class="panel"><h3>Q1 (lanjutan). Per wilayah: provinsi dengan gempa M&ge;5,0 terbanyak (maksimal 10)</h3>
   <p class="catatan"><b>Per wilayah.</b> Wilayah administrasi ditentukan dari koordinat gempa (perkiraan).
   Gempa di laut dihitung ke provinsi terdekat.</p>
   {tabel(prov, [("provinsi", "Provinsi"), ("perkiraan_gempa_m5_plus", "Gempa M&ge;5 (perkiraan)"),
     ("perkiraan_jumlah_gempa", "Semua gempa (perkiraan)"), ("perkiraan_gempa_di_darat", "Di darat"),
     ("magnitudo_terbesar", "M maks"), ("penduduk_ribu", "Penduduk (ribu)")], "")}</div>
 <div class="panel"><h3>Q2. Berapa selisih rata-rata magnitudo antar-lembaga untuk gempa yang sama?</h3>
   <p class="catatan">Satu pasangan = gempa yang sama dicatat dua lembaga (cocok bila selisih waktu &le;60 detik dan
   jarak &le;100 km). Makin kecil angkanya, makin konsisten kedua lembaga. Selisih waktu, lokasi, dan kedalaman
   ditampilkan sebagai pelengkap.</p>
   {tabel(q1, [("pasangan_lembaga", "Pasangan lembaga"), ("jumlah_pasangan", "Jumlah pasangan"),
     ("rata_selisih_magnitudo", "Selisih magnitudo (rata-rata)"), ("rata_selisih_detik", "Selisih waktu (dtk)"),
     ("rata_jarak_km", "Selisih lokasi (km)"), ("rata_selisih_kedalaman_km", "Selisih kedalaman (km)")], "")}</div>
 <div class="panel"><h3>Q3. Berapa persen gempa M&ge;5,0 yang tercatat di lebih dari satu lembaga?</h3>
   <p class="catatan">Dihitung hanya pada periode bersama keempat lembaga supaya adil. {periode}.
   Persen tinggi berarti katalog lembaga itu lengkap dan gempanya terkonfirmasi lembaga lain.</p>
   {tabel(q2, [("lembaga", "Lembaga"), ("jumlah_gempa_m5", "Gempa M&ge;5"),
     ("dicatat_2_lembaga_atau_lebih", "Dicatat &ge;2 lembaga"), ("persen_2_atau_lebih", "% dicatat &ge;2 lembaga"),
     ("dicatat_4_lembaga", "Dicatat 4 lembaga"), ("persen_4_lembaga", "% dicatat 4 lembaga")], "")}</div>
</div>

<h2 class="bagian">Analisis tambahan (pengembangan di luar tiga pertanyaan awal)</h2>
<div class="grid">
 <div class="panel"><h3>Zona yang paling tidak konsisten antar-lembaga</h3>
   <p class="catatan">Zona = kotak koordinat. Hanya zona dengan pasangan gempa yang cocok.</p>
   {tabel(inkons, [("zona_perkiraan", "Zona"), ("jumlah_pasangan", "Pasangan"),
     ("rata_jarak_km", "Selisih lokasi (km)"), ("rata_selisih_magnitudo", "Selisih M")], "")}</div>
 <div class="panel"><h3>Gempa menurut jarak ke sesar aktif terdekat</h3>
   <p class="catatan">Sesar aktif dari GEM Global Active Faults; jarak dihitung dari titik gempa.</p>
   {tabel(sesar, [("kelompok_jarak_sesar", "Jarak ke sesar aktif"),
     ("perkiraan_jumlah_gempa", "Perkiraan gempa"), ("rata_magnitudo", "Rata-rata M")], "")}</div>
</div>

<h2 class="bagian">Kualitas data dan kesehatan pipeline</h2>
<div class="grid">
 <div class="panel">{tabel(segar, [("source", "Sumber"), ("sukses_terakhir", "Sukses terakhir (UTC)"),
     ("jam_sejak_sukses", "Jam lalu"), ("slo_24_jam", "SLO 24 jam")],
     "Kesehatan pipeline (SLI kesegaran)")}</div>
 <div class="panel">{tabel(rekon, [("cek", "Cek"), ("kiri", "Kiri"), ("kanan", "Kanan"), ("hasil", "Hasil")],
     "Rekonsiliasi antar-lapisan (jumlah baris cocok di setiap tahap)")}</div>
</div>

<h2 class="bagian">Data rinci</h2>
<div class="grid">
 <div class="panel" id="daftar" style="grid-column:1/-1">
   <h3>Daftar catatan gempa (klik judul kolom untuk mengurutkan)</h3>
   <div class="filter">Cari: <input id="c-teks" placeholder="lembaga / provinsi / kabupaten">
     Dari tanggal: <input type="date" id="c-dari"> Sampai: <input type="date" id="c-sampai">
     <span id="c-info"></span></div>
   <div class="gulir">{tabel(daftar, [("waktu_wib", "Waktu (WIB)"), ("lembaga", "Lembaga"), ("magnitude", "M"),
     ("kabupaten", "Kabupaten/Kota"), ("provinsi", "Provinsi"), ("status_lokasi", "Lokasi"),
     ("depth_km", "Kedalaman (km)"), ("n_lembaga_mencatat", "Tercatat di (lembaga)")], "")}</div>
 </div>
</div></main>
<footer>Sumber data: BMKG (data.bmkg.go.id); USGS Earthquake Catalog; EMSC (CC BY 4.0); GFZ GEOFON;
batas wilayah geoBoundaries (CC BY 4.0); sesar aktif GEM Global Active Faults (CC BY-SA 4.0);
penduduk BPS. Wilayah administrasi memakai batas 34 provinsi geoBoundaries dan bersifat perkiraan
(batas disederhanakan).</footer>
<script>{JS_URUT}</script>
</body></html>"""
    (OUT / "dashboard_gempa.html").write_text(halaman, encoding="utf-8")


def main():
    ing.load_dotenv()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        conn = ing.connect()
    except Exception as ex:
        sys.exit(f"Tidak bisa terhubung ke database: {ex}")
    try:
        n, ada_prov, ada_sesar = buat_peta(conn)
        buat_dashboard(conn)
    finally:
        conn.close()
    if n == 0:
        sys.exit("Peta kosong: mart.v_peta_gempa tidak berisi data. Jalankan workflow dulu.")
    ing.log(f"peta: {n} titik, batas provinsi={'ada' if ada_prov else 'belum'}, sesar={'ada' if ada_sesar else 'belum'}")
    ing.log(f"buka: {OUT / 'dashboard_gempa.html'}")


if __name__ == "__main__":
    main()
