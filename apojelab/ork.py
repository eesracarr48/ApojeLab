"""OpenRocket .ork dosyasından tasarım ve simülasyon koşullarını okuma.

.ork bir zip (bazen gzip) arşividir; içinde SI birimli bir XML (rocket.ork) bulunur.
Okunanlar: burun konisi, gövde tüpleri, trapez kanatçık seti, motor yuvası, paraşütler
(sürüklenme, ana, görev yükü), görev yükü kütlesi, kütle ve CG (override varsa override,
yoksa bileşenlerin malzeme ve geometrisinden), simülasyon koşulları ve OpenRocket sonuçları.
"""
from __future__ import annotations

import gzip
import io
import math
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .ork_mass import component_masses, _num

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
    v = _num(el, tag, default=None)
    return default if v is None else v


def _is_payload_chute(el):
    n = (el.findtext("name") or "").lower()
    return any(k in n for k in ("görev", "gorev", "payload", "faydalı"))


def _flight_start(sim):
    """Kaydedilmiş uçuş verisinin ilk noktasından kütle, CG, atalet (OpenRocket'ın kendi değerleri)."""
    br = sim.find(".//databranch")
    if br is None or not br.get("types"):
        return {}
    types = br.get("types").split(",")
    dp = br.find("datapoint")
    if dp is None or not dp.text:
        return {}
    vals = dp.text.split(",")
    out = {}
    for key, col in (("mass", "Mass"), ("cg", "CG location"), ("motor_mass", "Motor mass"),
                     ("inertia", "Longitudinal moment of inertia")):
        if col in types:
            try:
                v = float(vals[types.index(col)])
                if not math.isnan(v):
                    out[key] = v
            except (ValueError, IndexError):
                pass
    return out


@dataclass
class OrkDesign:
    name: str = ""
    settings: dict = field(default_factory=dict)   # notebook ayar adı → değer
    motor_designation: str = ""
    motor_manufacturer: str = ""
    simulations: list = field(default_factory=list)  # [{"name", "settings", "results", "start"}]
    components: list = field(default_factory=list)   # [(ad, kütle kg, CG m)]
    mass_source: str = ""
    warnings: list = field(default_factory=list)


def load_ork(path_or_bytes) -> OrkDesign:
    root = _read_xml(path_or_bytes)
    rk = root.find("rocket")
    d = OrkDesign(name=(rk.findtext("name") or "").strip())
    s = d.settings
    s["roket_adi"] = d.name

    stages = [e for e in rk.find("subcomponents") if e.tag == "stage"]
    if len(stages) > 1:
        d.warnings.append("Çok kademeli roket: yalnızca ilk kademe okundu.")
    st = stages[0]
    comps = component_masses(st)

    # --- Dış geometri ---
    length = radius = 0.0
    for c in st.find("subcomponents"):
        length += _num(c, "length")
        if c.tag == "nosecone":
            shape = (c.findtext("shape") or "ogive").strip()
            s["burun_sekli"] = _SEKIL.get(shape, "Ogive")
            if shape not in _SEKIL:
                d.warnings.append(f"Burun şekli '{shape}' desteklenmiyor; Ogive kabul edildi.")
            if shape == "power":
                s["burun_parametresi_k"] = _num(c, "shapeparameter", 0.5)
            s["burun_uzunlugu_cm"] = round(_num(c, "length") * 100, 2)
            radius = max(radius, _num(c, "aftradius", auto=radius))
        elif c.tag == "bodytube":
            radius = max(radius, _num(c, "radius", auto=radius))
        elif c.tag == "transition":
            d.warnings.append("Geçiş (transition) parçası var; gövde sabit çaplı kabul edildi.")
    s["roket_boyu_cm"] = round(length * 100, 2)
    s["govde_capi_cm"] = round(radius * 200, 2)

    # --- İç bileşenler ---
    fins = motor = None
    chutes, payload_mass = [], 0.0
    for name, m, cg, el, top, L in comps:
        if el.tag == "trapezoidfinset":
            if fins is None:
                fins = (el, top)
            else:
                d.warnings.append("Birden fazla kanatçık seti var; yalnızca ilki kullanıldı.")
        elif el.tag in ("freeformfinset", "ellipticalfinset", "tubefinset"):
            d.warnings.append(f"'{name}' ({el.tag}) aerodinamikte desteklenmiyor (kütlesi hesaba katıldı).")
        elif el.tag == "parachute":
            chutes.append(el)
        elif el.tag == "streamer":
            d.warnings.append(f"Flama ('{name}') aerodinamikte yok sayıldı.")
        elif el.tag == "masscomponent" and (el.findtext("masscomponenttype") or "").strip() == "payload":
            payload_mass += m
        mm = el.find("motormount")
        if mm is not None and motor is None:
            mot = mm.find("motor")
            mlen = _num(mot, "length", L) if mot is not None else L
            motor = (top + L + _num(mm, "overhang"), mlen)
            if mot is not None:
                d.motor_designation = (mot.findtext("designation") or "").strip()
                d.motor_manufacturer = (mot.findtext("manufacturer") or "").strip()

    if fins:
        el, top = fins
        s.update(kanatcik_sayisi=int(_num(el, "fincount", 3)), kanatcik_kok_veteri_cm=round(_num(el, "rootchord") * 100, 2),
                 kanatcik_uc_veteri_cm=round(_num(el, "tipchord") * 100, 2),
                 kanatcik_yuksekligi_cm=round(_num(el, "height") * 100, 2),
                 kanatcik_supurme_uzunlugu_cm=round(_num(el, "sweeplength") * 100, 2),
                 kanatcik_arka_ucu_cm=round((top + _num(el, "rootchord")) * 100, 2))
    else:
        d.warnings.append("Kanatçık bulunamadı.")
    if motor:
        s["motor_arka_ucu_cm"] = round(motor[0] * 100, 2)
    else:
        d.warnings.append("Motor yuvası bulunamadı.")

    # --- Kütle ve CG (motorsuz) ---
    m_override = _num(st, "overridemass", default=None)
    cg_override = _num(st, "overridecg", default=None)
    m_comp = sum(c[1] for c in comps)
    cg_comp = sum(c[1] * c[2] for c in comps) / m_comp if m_comp else None
    d.components = [(c[0], c[1], c[2]) for c in comps]
    s["_kuru_kutle_kg"] = m_override if m_override is not None else m_comp
    s["_kuru_cg_m"] = cg_override if cg_override is not None else cg_comp
    d.mass_source = ("aşama override'ı" if m_override is not None else "bileşenlerden hesap")
    s["_motor_uzunlugu_m"] = motor[1] if motor else None

    # --- Paraşütler ---
    def chute_vals(el):
        cd = _num(el, "cd", default=None)
        return dict(d=_num(el, "diameter"), cd=cd if cd else _DEFAULT_CHUTE_CD, event=(el.findtext("deployevent") or "apogee").strip(),
                    alt=_num(el, "deployaltitude"), delay=_num(el, "deploydelay"), name=el.findtext("name"))
    vals = [chute_vals(e) for e in chutes]
    for v in vals:
        if v["event"] == "ejection":
            d.warnings.append(f"'{v['name']}' motor atım barutuyla açılıyor; motorda atım yoksa OpenRocket'ta hiç "
                              "açılmaz. Apojede açılır kabul edildi.")
    payload_chutes = [v for e, v in zip(chutes, vals) if _is_payload_chute(e)]
    rest = [v for e, v in zip(chutes, vals) if not _is_payload_chute(e)]
    drogue = [v for v in rest if v["event"] in ("apogee", "ejection")]
    main = [v for v in rest if v["event"] == "altitude"]
    if payload_mass and not payload_chutes and len(drogue) > 1:      # adla bulunamadıysa: gecikmeli olan
        drogue.sort(key=lambda v: v["delay"])
        payload_chutes = [drogue.pop()]
    if drogue:
        v = drogue[0]
        s.update(surukleme_parasutu_cap_cm=round(v["d"] * 100, 1), surukleme_parasutu_cd=v["cd"],
                 surukleme_parasutu_gecikme_s=v["delay"])
    if main:
        v = main[0]
        s.update(ana_parasut_cap_cm=round(v["d"] * 100, 1), ana_parasut_cd=v["cd"], ana_parasut_acilma_irtifasi_m=v["alt"])
    s["gorev_yuku_g"] = round(payload_mass * 1000, 1)
    if payload_chutes:
        v = payload_chutes[0]
        s.update(gorev_parasutu_cap_cm=round(v["d"] * 100, 1), gorev_parasutu_cd=v["cd"], gorev_parasutu_gecikme_s=v["delay"])
    else:
        s["gorev_parasutu_cap_cm"] = 0
    if len(drogue) > 1 or len(main) > 1:
        d.warnings.append("Aynı türde birden fazla paraşüt var; ilki kullanıldı.")

    # --- Simülasyonlar ---
    sims = root.find("simulations")
    for sim in (sims if sims is not None else []):
        c = sim.find("conditions")
        ss = {"rampa_rakimi_m": _f(c, "launchaltitude", 0), "ray_uzunlugu_m": _f(c, "launchrodlength", 1),
              "ray_egimi_derece": _f(c, "launchrodangle", 0), "ruzgar_hizi_ms": _f(c, "windaverage", 0),
              "sicaklik_farki_C": 0}
        if (c.findtext("launchintowind") or "false").strip() == "true":
            ss["ruzgar_yonu_derece"] = 180.0
        else:
            a = (math.degrees(_f(c, "winddirection", 0)) + 180 - _f(c, "launchroddirection", 0)) % 360
            ss["ruzgar_yonu_derece"] = round(min(a, 360 - a), 1)
        if (c.findtext("windmodeltype") or "Average").strip().lower() != "average":
            d.warnings.append(f"'{sim.findtext('name')}': çok katmanlı rüzgâr modeli; ortalama hız kullanıldı.")
        atm = c.find("atmosphere")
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
        d.simulations.append({"name": (sim.findtext("name") or "").strip(), "settings": ss, "results": res,
                              "start": _flight_start(sim), "status": sim.get("status", "")})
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
        if sd["start"].get("inertia"):
            s["atalet_momenti_kgm2"] = round(sd["start"]["inertia"], 3)
    return s


def mass_check(design: OrkDesign, motor_total_mass: float, sim: int | None) -> str:
    """Hesaplanan kalkış kütlesi/CG ile OpenRocket'ın kaydettiği değerlerin karşılaştırması (varsa)."""
    if not sim:
        return ""
    st = design.simulations[sim - 1]["start"]
    if "mass" not in st:
        return ""
    s = to_settings(design, motor_total_mass)
    out = f"Kalkış kütlesi: {s['kalkis_kutlesi_g']/1000:.3f} kg ↔ OpenRocket {st['mass']:.3f} kg " \
          f"({(s['kalkis_kutlesi_g']/1000 - st['mass'])/st['mass']*100:+.2f}%)"
    if "cg" in st and "agirlik_merkezi_cm" in s:
        out += f"  |  CG: {s['agirlik_merkezi_cm']:.1f} cm ↔ OpenRocket {st['cg']*100:.1f} cm"
    return out
