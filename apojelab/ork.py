"""OpenRocket .ork dosyasından tasarım ve simülasyon koşullarını okuma.

.ork bir zip (bazen gzip) arşividir; içinde SI birimli bir XML (rocket.ork) bulunur.
Desteklenen: burun konisi, gövde tüpleri, trapez kanatçık seti, motor yuvası, paraşütler,
aşama/roket kütle ve CG override'ları, simülasyon koşulları ve OpenRocket sonuçları.
Bileşen kütleleri malzemeden hesaplanmaz: kütle ve CG için OpenRocket'ta override kullanılmalıdır.
"""
from __future__ import annotations

import gzip
import io
import math
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

_SEKIL = {"ogive": "Ogive", "conical": "Konik", "power": "Power series", "parabolic": "Parabolik"}
_DEFAULT_CHUTE_CD = 0.8  # OpenRocket'ın "auto" Cd değeri


def _read_xml(path_or_bytes) -> ET.Element:
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, "rb").read()
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next(n for n in z.namelist() if n.endswith(".ork") or n.endswith(".xml"))
            data = z.read(name)
    elif data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return ET.fromstring(data)


def _f(el, tag, default=None):
    t = el.find(tag)
    if t is None or t.text is None:
        return default
    txt = t.text.strip().replace("auto", "").strip()
    try:
        return float(txt)
    except ValueError:
        return default


def _place(el, parent_start, parent_len, own_len):
    """Bileşenin ön ucunun burun ucundan uzaklığı (OpenRocket konumlandırma kuralları)."""
    ao = el.find("axialoffset")
    if ao is None:
        ao = el.find("position")
    method = (ao.get("method") or ao.get("type") or "top") if ao is not None else "top"
    off = float(ao.text) if ao is not None and ao.text else 0.0
    if method == "top":
        return parent_start + off
    if method == "bottom":
        return parent_start + parent_len - own_len + off
    if method == "middle":
        return parent_start + (parent_len - own_len) / 2 + off
    return off  # absolute


@dataclass
class OrkDesign:
    name: str = ""
    settings: dict = field(default_factory=dict)   # notebook ayar adı → değer
    motor_designation: str = ""
    simulations: list = field(default_factory=list)  # [{"name", "settings", "results"}]
    warnings: list = field(default_factory=list)


def load_ork(path_or_bytes) -> OrkDesign:
    root = _read_xml(path_or_bytes)
    rk = root.find("rocket")
    d = OrkDesign(name=(rk.findtext("name") or "").strip())
    s = d.settings
    s["roket_adi"] = d.name

    x = 0.0                     # sıradaki dış bileşenin ön ucu
    radius = None
    dry_mass = cg_dry = None
    fins = None
    motor = None                # (arka uç, uzunluk)
    chutes = []

    def walk_inner(parent, p_start, p_len):
        nonlocal fins, motor
        sub = parent.find("subcomponents")
        if sub is None:
            return
        for c in sub:
            if c.tag == "trapezoidfinset":
                root_c = _f(c, "rootchord", 0)
                le = _place(c, p_start, p_len, root_c)
                if fins is not None:
                    d.warnings.append("Birden fazla kanatçık seti var; yalnızca ilki kullanıldı.")
                    continue
                fins = dict(n=int(_f(c, "fincount", 3)), root=root_c, tip=_f(c, "tipchord", 0),
                            span=_f(c, "height", 0), sweep=_f(c, "sweeplength", 0), le=le)
            elif c.tag in ("freeformfinset", "ellipticalfinset", "tubefinset"):
                d.warnings.append(f"'{c.findtext('name')}' ({c.tag}) desteklenmiyor; trapez kanatçık kullanın.")
            elif c.tag == "parachute":
                ev = c.findtext("deployevent") or "apogee"
                cd = _f(c, "cd")
                chutes.append(dict(name=c.findtext("name"), d=_f(c, "diameter", 0),
                                   cd=cd if cd else _DEFAULT_CHUTE_CD, event=ev,
                                   alt=_f(c, "deployaltitude", 0), delay=_f(c, "deploydelay", 0)))
                if ev == "ejection":
                    d.warnings.append(f"'{c.findtext('name')}' motor atım barutuyla açılıyor; motorda atım yoksa "
                                      "OpenRocket'ta hiç açılmaz. Apogee olarak kabul edildi.")
            elif c.tag == "streamer":
                d.warnings.append(f"Flama ('{c.findtext('name')}') desteklenmiyor, yok sayıldı.")
            elif c.tag in ("innertube", "bodytube") and c.find("motormount") is not None:
                L = _f(c, "length", 0)
                start = _place(c, p_start, p_len, L)
                mm = c.find("motormount")
                m = mm.find("motor")
                mlen = _f(m, "length", L) if m is not None else L
                aft = start + L + (_f(mm, "overhang", 0) or 0)
                motor = (aft, mlen)
                if m is not None:
                    d.motor_designation = (m.findtext("designation") or "").strip()
                walk_inner(c, start, L)
            elif c.tag in ("innertube", "tubecoupler", "centeringring", "bulkhead", "engineblock",
                           "launchlug", "railbutton", "masscomponent", "shockcord"):
                if c.tag == "masscomponent":
                    d.warnings.append(f"Kütle bileşeni '{c.findtext('name')}' ayrıca hesaplanmadı; "
                                      "kütle için aşama override'ı kullanılır.")
                L = _f(c, "length", 0) or 0
                walk_inner(c, _place(c, p_start, p_len, L), L)

    for st in rk.find("subcomponents"):
        if st.tag != "stage":
            continue
        if _f(st, "overridemass") is not None:
            dry_mass = _f(st, "overridemass")
        if _f(st, "overridecg") is not None:
            cg_dry = _f(st, "overridecg")
        for c in st.find("subcomponents"):
            L = _f(c, "length", 0) or 0
            if c.tag == "nosecone":
                shape = c.findtext("shape") or "ogive"
                s["burun_sekli"] = _SEKIL.get(shape, "Ogive")
                if shape not in _SEKIL:
                    d.warnings.append(f"Burun şekli '{shape}' desteklenmiyor; Ogive kabul edildi.")
                if shape == "power":
                    s["burun_parametresi_k"] = _f(c, "shapeparameter", 0.5)
                s["burun_uzunlugu_cm"] = L * 100
                radius = _f(c, "aftradius", radius)
            elif c.tag == "bodytube":
                radius = _f(c, "radius", radius)
                walk_inner(c, x, L)
            elif c.tag == "transition":
                d.warnings.append("Geçiş (transition) parçası var; gövde sabit çaplı kabul edildi.")
            walk_inner(c, x, L) if c.tag == "nosecone" else None
            x += L
        if len([e for e in rk.find("subcomponents") if e.tag == "stage"]) > 1:
            d.warnings.append("Çok kademeli roket: yalnızca ilk kademe okundu.")
            break

    s["roket_boyu_cm"] = round(x * 100, 2)
    if radius:
        s["govde_capi_cm"] = round(radius * 200, 2)
    if fins:
        s.update(kanatcik_sayisi=fins["n"], kanatcik_kok_veteri_cm=round(fins["root"] * 100, 2),
                 kanatcik_uc_veteri_cm=round(fins["tip"] * 100, 2), kanatcik_yuksekligi_cm=round(fins["span"] * 100, 2),
                 kanatcik_supurme_uzunlugu_cm=round(fins["sweep"] * 100, 2),
                 kanatcik_arka_ucu_cm=round((fins["le"] + fins["root"]) * 100, 2))
    else:
        d.warnings.append("Kanatçık bulunamadı.")
    if motor:
        s["motor_arka_ucu_cm"] = round(motor[0] * 100, 2)
    s["_motor_uzunlugu_m"] = motor[1] if motor else None
    s["_kuru_kutle_kg"] = dry_mass
    s["_kuru_cg_m"] = cg_dry
    if dry_mass is None:
        d.warnings.append("Kütle override'ı yok: kalkış kütlesini OpenRocket tasarım ekranından elle girin.")
    if cg_dry is None:
        d.warnings.append("CG override'ı yok: ağırlık merkezini OpenRocket tasarım ekranından elle girin.")

    # Paraşütler: apojede açılan(lar) → sürüklenme, irtifada açılan → ana
    drogue = [c for c in chutes if c["event"] in ("apogee", "ejection")]
    main = [c for c in chutes if c["event"] == "altitude"]
    if drogue:
        c = drogue[0]
        s.update(surukleme_parasutu_cap_cm=round(c["d"] * 100, 1), surukleme_parasutu_cd=c["cd"],
                 surukleme_parasutu_gecikme_s=c["delay"])
    if main:
        c = main[0]
        s.update(ana_parasut_cap_cm=round(c["d"] * 100, 1), ana_parasut_cd=c["cd"],
                 ana_parasut_acilma_irtifasi_m=c["alt"])
    if len(drogue) > 1 or len(main) > 1:
        d.warnings.append("Aynı türde birden fazla paraşüt var (görev yükü paraşütü olabilir); "
                          "görev yükü alanlarını elle doldurun.")
    s["gorev_yuku_g"] = 0

    sims = root.find("simulations")
    for sim in (sims if sims is not None else []):
        c = sim.find("conditions")
        ss = {"rampa_rakimi_m": _f(c, "launchaltitude", 0), "ray_uzunlugu_m": _f(c, "launchrodlength", 1),
              "ray_egimi_derece": _f(c, "launchrodangle", 0), "ruzgar_hizi_ms": _f(c, "windaverage", 0)}
        into = (c.findtext("launchintowind") or "false").strip() == "true"
        if into:
            ss["ruzgar_yonu_derece"] = 180.0
        else:
            wfrom = math.degrees(_f(c, "winddirection", 0))
            rail = _f(c, "launchroddirection", 0)
            a = (wfrom + 180 - rail) % 360        # rüzgârın estiği yön ile rampa eğim yönü arasındaki açı
            ss["ruzgar_yonu_derece"] = round(min(a, 360 - a), 1)
        if (c.findtext("windmodeltype") or "Average").strip().lower() != "average":
            d.warnings.append(f"'{sim.findtext('name')}': çok katmanlı rüzgâr modeli; ortalama hız kullanıldı.")
        atm = c.find("atmosphere")
        ss["sicaklik_farki_C"] = 0
        if atm is not None and atm.get("model") != "isa":
            d.warnings.append(f"'{sim.findtext('name')}': ISA dışı atmosfer; sıcaklık farkını elle girin.")
        fd = sim.find("flightdata")
        res = {}
        if fd is not None and fd.get("maxaltitude"):
            g = lambda k: float(fd.get(k)) if fd.get(k) not in (None, "NaN") else 0.0
            res = {"openrocket_apoje_m": g("maxaltitude"), "openrocket_maks_hiz_ms": g("maxvelocity"),
                   "openrocket_ray_cikis_ms": g("launchrodvelocity"), "openrocket_inis_hizi_ms": g("groundhitvelocity"),
                   "openrocket_ucus_suresi_s": g("flighttime")}
        # .ork bunları saklamaz: önceki rokete ait değerler karşılaştırmaya karışmasın
        res.update(openrocket_inis_mesafesi_m=0, openrocket_cp_cm=0, openrocket_stabilite_cal=0)
        d.simulations.append({"name": (sim.findtext("name") or "").strip(), "settings": ss, "results": res})
    return d


def to_settings(design: OrkDesign, motor_total_mass: float, sim: int | None = None) -> dict:
    """Notebook ayarlarına yazılacak değerler. sim: 1'den başlayan simülasyon numarası (None = yok)."""
    s = {k: v for k, v in design.settings.items() if not k.startswith("_")}
    m, cg, ml = design.settings["_kuru_kutle_kg"], design.settings["_kuru_cg_m"], design.settings["_motor_uzunlugu_m"]
    if m is not None:
        s["kalkis_kutlesi_g"] = round((m + motor_total_mass) * 1000, 1)
    if m is not None and cg is not None and ml and "motor_arka_ucu_cm" in s:
        motor_cg = s["motor_arka_ucu_cm"] / 100 - ml / 2
        s["agirlik_merkezi_cm"] = round((m * cg + motor_total_mass * motor_cg) / (m + motor_total_mass) * 100, 1)
    if sim:
        sd = design.simulations[sim - 1]
        s.update(sd["settings"])
        s.update(sd["results"])
    return s
