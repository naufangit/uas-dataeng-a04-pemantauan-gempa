#!/usr/bin/env python3
"""
poll_bmkg.py - Polling data gempa terbuka BMKG (SRC-01, SRC-02, SRC-03).

Tujuan
------
BMKG hanya menyimpan kejadian terbaru (autogempa = 1, gempaterkini = 15 M5+,
gempadirasakan = 15). Skrip ini mengambil ketiganya secara berkala dan menyimpan
respons ASLI (raw, tidak diubah) ke file bertanda waktu. File baru hanya disimpan
bila isinya berubah (dibandingkan dengan hash SHA-256 file terakhir).

Hanya memakai pustaka standar Python 3.8+.

Contoh
------
  python poll_bmkg.py --once                 # uji sekali jalan
  python poll_bmkg.py                        # 7 hari, tiap 30 menit (default)
  python poll_bmkg.py --days 7 --interval 15 # tiap 15 menit

Keluaran (folder --out, default ./data_raw/bmkg)
------
  autogempa/autogempa_20261119T030000Z.json
  gempaterkini/gempaterkini_20261119T030000Z.json
  gempadirasakan/gempadirasakan_20261119T030000Z.json
  manifest.jsonl     <- satu baris JSON per percobaan ambil (bukti run)
  state.json         <- hash terakhir per endpoint (aman bila skrip di-restart)

Atribusi: Data gempa bumi bersumber dari BMKG (https://data.bmkg.go.id).
"""

import argparse
import hashlib
import json
import signal
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_BASE_URL = "https://data.bmkg.go.id/DataMKG/TEWS"
ENDPOINTS = {                       # nama -> nama berkas di server
    "autogempa": "autogempa.json",          # SRC-01
    "gempaterkini": "gempaterkini.json",    # SRC-02
    "gempadirasakan": "gempadirasakan.json",  # SRC-03
}
USER_AGENT = "UAS-DataEngineering-Kelompok4/0.1 (tugas kuliah; polling berkala)"

_stop = False


def _handle_stop(signum, frame):
    global _stop
    _stop = True
    print("\n[INFO] Sinyal berhenti diterima, menyelesaikan siklus ini lalu keluar...")


def utcnow():
    return datetime.now(timezone.utc)


def fmt_ts(dt):
    return dt.strftime("%Y%m%dT%H%M%SZ")


def fetch(url, timeout=30, retries=3, backoff=5):
    """Ambil URL. Kembalikan (http_code, bytes, error_text)."""
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read(), None
        except urllib.error.HTTPError as e:
            last_err = f"HTTPError {e.code}: {e.reason}"
            code = e.code
            if 400 <= code < 500 and code != 429:   # salah URL dll: tak perlu retry
                return code, b"", last_err
        except Exception as e:                       # jaringan, timeout, DNS, dll
            last_err = f"{type(e).__name__}: {e}"
        if attempt < retries:
            time.sleep(backoff * attempt)
    return None, b"", last_err


def load_state(path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(path, state):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def append_manifest(path, record):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def poll_once(base_url, out_dir, state, state_path, manifest_path):
    run_id = uuid.uuid4().hex[:12]
    now = utcnow()
    summary = []
    for name, filename in ENDPOINTS.items():
        url = f"{base_url.rstrip('/')}/{filename}"
        code, body, err = fetch(url)
        rec = {
            "run_id": run_id,
            "fetched_at_utc": now.isoformat(),
            "endpoint": name,
            "url": url,
            "http_status": code,
            "bytes": len(body),
            "sha256": None,
            "valid_json": None,
            "saved": False,
            "file": None,
            "status": "failed",
            "error": err,
        }
        if body and not err:
            digest = hashlib.sha256(body).hexdigest()
            rec["sha256"] = digest
            try:
                json.loads(body.decode("utf-8"))
                rec["valid_json"] = True
            except Exception as e:
                rec["valid_json"] = False
                rec["error"] = f"JSON tidak valid: {e}"

            if rec["valid_json"]:
                if state.get(name, {}).get("sha256") == digest:
                    rec["status"] = "unchanged"          # isi sama, tidak disimpan
                else:
                    folder = out_dir / name
                    folder.mkdir(parents=True, exist_ok=True)
                    fpath = folder / f"{name}_{fmt_ts(now)}.json"
                    fpath.write_bytes(body)              # simpan apa adanya
                    rec["saved"] = True
                    rec["file"] = str(fpath)
                    rec["status"] = "saved"
                    state[name] = {"sha256": digest, "file": str(fpath),
                                   "saved_at_utc": now.isoformat()}
                    save_state(state_path, state)
            else:
                rec["status"] = "invalid"
        append_manifest(manifest_path, rec)
        summary.append(f"{name}={rec['status']}")
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')} UTC] run {run_id}: " + ", ".join(summary))
    return summary


def main():
    ap = argparse.ArgumentParser(description="Polling berkala data gempa BMKG (raw).")
    ap.add_argument("--out", default="data_raw/bmkg", help="folder keluaran")
    ap.add_argument("--interval", type=float, default=30,
                    help="jeda antar polling, menit (default 30; disarankan 15-60)")
    ap.add_argument("--days", type=float, default=7,
                    help="lama pemantauan, hari (default 7 = 1 minggu)")
    ap.add_argument("--once", action="store_true", help="jalan sekali lalu keluar (untuk uji)")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help="ubah hanya untuk uji lokal atau bila BMKG memindahkan URL")
    args = ap.parse_args()

    if args.interval < 1:
        sys.exit("--interval minimal 1 menit (hormati server BMKG).")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / "state.json"
    manifest_path = out_dir / "manifest.jsonl"
    state = load_state(state_path)

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    end_at = utcnow() + timedelta(days=args.days)
    print(f"[INFO] Mulai. Folder: {out_dir.resolve()}")
    if not args.once:
        print(f"[INFO] Interval {args.interval:g} menit, sampai {end_at.strftime('%Y-%m-%d %H:%M')} UTC. "
              "Tekan Ctrl+C untuk berhenti.")

    while True:
        poll_once(args.base_url, out_dir, state, state_path, manifest_path)
        if args.once or _stop or utcnow() >= end_at:
            break
        # tidur per detik agar Ctrl+C responsif
        wake = time.time() + args.interval * 60
        while time.time() < wake and not _stop:
            time.sleep(1)
        if _stop:
            break
    print("[INFO] Selesai.")


if __name__ == "__main__":
    main()
