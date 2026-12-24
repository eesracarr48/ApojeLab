"""thrustcurve.org'dan motor itki eğrisi indirme (internet gerekir; Colab'da çalışır).

API: https://www.thrustcurve.org/info/api.html  (search.json → motorId, download.json → Base64 dosya)
"""
from __future__ import annotations

import base64
import json
import re
import urllib.request

from .motor import Motor

API = "https://www.thrustcurve.org/api/v1/"


def _post(endpoint, body, opener=None):
    req = urllib.request.Request(API + endpoint, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "ApojeLab"})
    with (opener or urllib.request.urlopen)(req, timeout=20) as r:
        return json.loads(r.read().decode())


def _queries(name):
    """Ad yazımından denenecek arama kriterleri (en özelden en genele)."""
    name = name.strip()
    out = [{"designation": name}]
    base = re.sub(r"-(\d+[A-Z]?|P|PL?|S|M|L)$", "", name, flags=re.I)      # gecikme son eki
    if base != name:
        out.append({"designation": base})
    m = re.search(r"((?:1/[248])?A|[A-O])\d+", name.upper())
    if m:
        out.append({"commonName": m.group(0)})
    return out


def search(name, manufacturer="", opener=None, max_results=20):
    """Ada (ör. 'L1115', 'Cesaroni L1115', 'J350W') uyan motorlar, en iyi eşleşme önce."""
    words = name.split()
    if len(words) > 1 and not manufacturer:          # "Cesaroni L1115" → üretici + ad
        manufacturer, name = " ".join(words[:-1]), words[-1]
    found = []
    for q in _queries(name):
        q = dict(q, maxResults=max_results, hasDataFiles=True)
        res = _post("search.json", q, opener).get("results", [])
        if res:
            found = res
            break
    if manufacturer:
        key = manufacturer.lower().split()[0][:4]
        sel = [r for r in found if key in (r.get("manufacturer", "") + " " + r.get("manufacturerAbbrev", "")).lower()]
        found = sel or found
    exact = [r for r in found if r.get("designation", "").upper() == name.upper()]
    rest = [r for r in found if r not in exact]
    return exact + sorted(rest, key=lambda r: -(r.get("dataFiles") or 0))


def download(motor_id, opener=None) -> Motor:
    """Motorun itki eğrisi dosyası (önce RASP, yoksa RockSim)."""
    for fmt in ("RASP", "RockSim"):
        res = _post("download.json", {"motorId": motor_id, "format": fmt, "data": "file"}, opener).get("results", [])
        if res and res[0].get("data"):
            return Motor.from_bytes(base64.b64decode(res[0]["data"]))
    raise LookupError(f"thrustcurve.org'da {motor_id} için itki eğrisi dosyası yok")


def get_motor(name, manufacturer="", opener=None):
    """Adıyla motor bul ve indir. Dönüş: (Motor, seçilen sonuç, diğer adaylar)."""
    hits = search(name, manufacturer, opener)
    if not hits:
        raise LookupError(f"thrustcurve.org'da '{(manufacturer + ' ' + name).strip()}' bulunamadı. "
                          "Adı motorun üzerindeki gibi yazın (ör. 'Cesaroni L1115') ya da .eng/.rse dosyasını yükleyin.")
    best = hits[0]
    motor = download(best["motorId"], opener)
    motor.name = f"{best.get('manufacturerAbbrev', '')} {best.get('designation', motor.name)}".strip()
    return motor, best, hits[1:]
