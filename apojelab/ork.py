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

from .ork_mass import component_masses, _num, fin_points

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


def _flight_data(sim, branch=None):
    """Kaydedilmiş uçuş verisi: sütunlar (dict ad → liste) ve olaylar [(zaman, tür, kaynak id)].
    branch: çok kademelide okunacak dalın (kademenin) adı; None = ilk dal."""
    brs = list(sim.iter("databranch"))
    br = next((b for b in brs if b.get("name") == branch), brs[0] if brs else None)
    if br is None or not br.get("types"):
        return {}, []
    types = br.get("types").split(",")
    cols = {k: [] for k in types}
    for dp in br.findall("datapoint"):
        vals = (dp.text or "").split(",")
        if len(vals) != len(types):
            continue
        for k, v in zip(types, vals):
            try:
                cols[k].append(float(v))
            except ValueError:
                cols[k].append(float("nan"))
    # çok kademelide her kademenin kendi dalı var: olayları hepsinden topla (ilk apoje ana gövdeninki)
    events = [(float(e.get("time")), e.get("type"), e.get("source")) for e in sim.iter("event")]
    return cols, events


def _cd_table(cols, t_end, step=0.02):
    """OpenRocket'ın uçuştaki toplam Cd'sinden Mach–Cd tablosu (yükseliş, paraşütler açılmadan önce).
    Mach aralıkları ortanca değerle özetlenir; tablo dışında uçtaki değer kullanılır."""
    t, M, cd = (cols.get(k, []) for k in ("Time", "Mach number", "Drag coefficient"))
    if not (t and M and cd):
        return None
    bins = {}
    for ti, mi, ci in zip(t, M, cd):
        if ti <= 0.05 or ti >= t_end or math.isnan(mi) or math.isnan(ci) or ci <= 0:
            continue
        bins.setdefault(round(mi / step), []).append(ci)
    if len(bins) < 3:
        return None
    tab = []
    for b in sorted(bins):
        v = sorted(bins[b]); tab.append((round(b * step, 3), round(v[len(v) // 2], 4)))
    return tab


def _flight_start(cols, ref_diameter=None):
    """İlk noktadan kütle/CG/atalet; 0,3 Mach'a en yakın yükseliş anından CP ve stabilite (şartname 4.4.5)."""
    out = {}
    for key, col in (("mass", "Mass"), ("cg", "CG location"), ("motor_mass", "Motor mass"),
                     ("inertia", "Longitudinal moment of inertia")):
        v = cols.get(col, [])
        if v and not math.isnan(v[0]):
            out[key] = v[0]
    t, mach, cp, sm = (cols.get(k, []) for k in ("Time", "Mach number", "CP location", "Stability margin calibers"))
    vz = cols.get("Vertical velocity", [])
    if mach and cp:
        cand = [i for i in range(len(t)) if not math.isnan(cp[i]) and (not vz or vz[i] > 0)]
        if cand:
            hit = [j for j in cand if mach[j] >= 0.3]          # 0,3 Mach'ı ilk geçtiği an (itki fazı)
            i = hit[0] if hit else max(cand, key=lambda j: mach[j])
            out["cp"], out["cp_mach"] = cp[i], mach[i]
            if sm and not math.isnan(sm[i]):
                out["stability"] = sm[i]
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
    payload_stage_names: list = field(default_factory=list)
    motors: dict = field(default_factory=dict)       # configid → (üretici, ad, uzunluk m)
    aero_supported: bool = True
    chute_ids: dict = field(default_factory=dict)   # rol → (id, açılma olayı)
    warnings: list = field(default_factory=list)

    def use_simulation(self, sim):
        """Simülasyonun motor konfigürasyonunu etkin yap (her simülasyon farklı motor kullanabilir)."""
        if not sim:
            return
        cfg = self.simulations[sim - 1].get("config")
        if cfg in self.motors:
            self.motor_manufacturer, self.motor_designation, ml = self.motors[cfg]
            if ml:
                self.settings["_motor_uzunlugu_m"] = ml


def load_ork(path_or_bytes) -> OrkDesign:
    root = _read_xml(path_or_bytes)
    rk = root.find("rocket")
    d = OrkDesign(name=(rk.findtext("name") or "").strip())
    s = d.settings
    s["roket_adi"] = d.name

    stages = [e for e in rk.find("subcomponents") if e.tag == "stage"]
    # Kademeler burundan kuyruğa sıralıdır; bileşenler kesintisiz bir gövde olarak okunur
    comps, stage_of, st_state = [], [], {"x": 0.0, "r": None}
    stage_ranges = []
    for k, st_el in enumerate(stages):
        n0 = len(comps)
        component_masses(st_el, out=comps, x0=st_state["x"], r_start=st_state["r"], state=st_state)
        stage_ranges.append((n0, len(comps)))
    motor_stages = [k for k, st_el in enumerate(stages) if st_el.find(".//motormount") is not None]
    payload_stages = [k for k in range(len(stages)) if k not in motor_stages and (not motor_stages or k < motor_stages[0])]
    if len(motor_stages) > 1:
        d.warnings.append("Birden fazla motorlu kademe var (çok kademeli itki): yalnızca en alt kademenin motoru kullanıldı, "
                          "kademe ayrılması modellenmiyor.")
    d.payload_stage_names = [stages[k].findtext("name") for k in payload_stages]
    if payload_stages:
        d.warnings.append(f"İki kademeli tasarım: '{', '.join(d.payload_stage_names)}' kademesi ayrılan görev yükü olarak "
                          "modellendi (hesap modu: Gerçek uçuş). OpenRocket karşılaştırması motorlu gövdenin uçuşuyla yapılır.")
    # --- Dış geometri ---
    length = radius = 0.0
    for c in [c for st_el in stages for c in st_el.find("subcomponents")]:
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
    chutes, chute_stage, payload_mass = [], [], 0.0
    stage_idx = [k for k, (a, b) in enumerate(stage_ranges) for _ in range(a, b)]
    for ci, (name, m, cg, el, top, L) in enumerate(comps):
        if el.tag in ("trapezoidfinset", "freeformfinset", "ellipticalfinset"):
            if fins is None:
                fins = (el, top)
            else:
                d.warnings.append("Birden fazla kanatçık seti var; yalnızca ilki kullanıldı.")
        elif el.tag == "tubefinset":
            d.aero_supported = False
            tur = "tüp"
            d.warnings.append(f"'{name}' {tur} kanatçık: kütlesi hesaba katıldı ama aerodinamiği (CP, 6-DOF) "
                              "henüz desteklenmiyor. Model 3-DOF yapıldı; CP ve stabilite OpenRocket verisinden gösterilir.")
        elif el.tag == "parachute":
            chutes.append(el); chute_stage.append(stage_idx[ci])
        elif el.tag == "streamer":
            d.warnings.append(f"Flama ('{name}') aerodinamikte yok sayıldı.")
        elif (el.tag == "masscomponent" and (el.findtext("masscomponenttype") or "").strip() == "payload"
              and not payload_stages):
            payload_mass += m
        mm = el.find("motormount")
        if mm is not None and (motor is None):
            mots = mm.findall("motor")
            for mot in mots:
                d.motors[mot.get("configid")] = ((mot.findtext("manufacturer") or "").strip(),
                                                 (mot.findtext("designation") or "").strip(), _num(mot, "length", L))
            mot = mots[0] if mots else None
            default_cfg = next((mc.get("configid") for mc in rk.findall("motorconfiguration") if mc.get("default") == "true"), None)
            if default_cfg and default_cfg in d.motors:
                mot = next(m_ for m_ in mots if m_.get("configid") == default_cfg)
            mlen = _num(mot, "length", L) if mot is not None else L
            motor = (top + L + _num(mm, "overhang"), mlen)
            if mot is not None:
                d.motor_designation = (mot.findtext("designation") or "").strip()
                d.motor_manufacturer = (mot.findtext("manufacturer") or "").strip()

    s["_planform"] = None
    if fins and d.aero_supported:
        el, top = fins
        if el.tag == "trapezoidfinset":
            s.update(kanatcik_sayisi=int(_num(el, "fincount", 3)), kanatcik_kok_veteri_cm=round(_num(el, "rootchord") * 100, 2),
                     kanatcik_uc_veteri_cm=round(_num(el, "tipchord") * 100, 2),
                     kanatcik_yuksekligi_cm=round(_num(el, "height") * 100, 2),
                     kanatcik_supurme_uzunlugu_cm=round(_num(el, "sweeplength") * 100, 2),
                     kanatcik_arka_ucu_cm=round((top + _num(el, "rootchord")) * 100, 2))
        else:   # eliptik / serbest biçimli: planform noktaları + formda gösterilecek eşdeğer ölçüler
            pts = fin_points(el)
            root_c = max(x for x, y in pts if abs(y) < 1e-9)
            span = max(y for _, y in pts)
            tip = [x for x, y in pts if abs(y - span) < 1e-9]
            s["_planform"] = tuple(pts)
            s.update(kanatcik_sayisi=int(_num(el, "fincount", 3)), kanatcik_kok_veteri_cm=round(root_c * 100, 2),
                     kanatcik_uc_veteri_cm=round((max(tip) - min(tip)) * 100, 2),
                     kanatcik_yuksekligi_cm=round(span * 100, 2),
                     kanatcik_supurme_uzunlugu_cm=round(min(tip) * 100, 2),
                     kanatcik_arka_ucu_cm=round((top + root_c) * 100, 2))
            tur = "eliptik" if el.tag == "ellipticalfinset" else "serbest biçimli"
            d.warnings.append(f"Kanatçıklar {tur}: CP ve 6-DOF gerçek planformla ({len(pts)} nokta) hesaplanır; "
                              "formdaki kanatçık ölçüleri yalnızca bilgi içindir.")
    elif not fins and d.aero_supported:
        d.warnings.append("Kanatçık bulunamadı.")
    if motor:
        s["motor_arka_ucu_cm"] = round(motor[0] * 100, 2)
    else:
        d.warnings.append("Motor yuvası bulunamadı.")

    # --- Kütle ve CG (motorsuz) ---
    M = MX = 0.0
    any_override = False
    for k, st_el in enumerate(stages):
        a, b = stage_ranges[k]
        m_k = sum(c[1] for c in comps[a:b]); mx_k = sum(c[1] * c[2] for c in comps[a:b])
        top_k = comps[a][4] if b > a else 0.0
        om, oc = _num(st_el, "overridemass", default=None), _num(st_el, "overridecg", default=None)
        if om is not None:
            any_override = True
            sub = (st_el.findtext("overridesubcomponentsmass") or "false").strip() == "true"
            cg_k = mx_k / m_k if m_k else top_k
            m_k = om if sub else m_k + om
            mx_k = m_k * cg_k
        if oc is not None:
            any_override = True
            mx_k = m_k * (top_k + oc)
        if k in payload_stages:
            payload_mass += m_k
        M += m_k; MX += mx_k
    d.components = [(c[0], c[1], c[2]) for c in comps]
    s["_kuru_kutle_kg"] = M
    s["_kuru_cg_m"] = MX / M if M else None
    d.mass_source = ("kademe override'ı" if any_override else "bileşenlerden hesap")
    s["_motor_uzunlugu_m"] = motor[1] if motor else None

    # --- Paraşütler ---
    def chute_vals(el):
        cd = _num(el, "cd", default=None)
        return dict(d=_num(el, "diameter"), cd=cd if cd else _DEFAULT_CHUTE_CD, event=(el.findtext("deployevent") or "apogee").strip(),
                    alt=_num(el, "deployaltitude"), delay=_num(el, "deploydelay"), name=el.findtext("name"),
                    id=(el.findtext("id") or "").strip())
    vals = [chute_vals(e) for e in chutes]
    in_pl = lambda i: chute_stage[i] in payload_stages
    payload_chutes = [v for i, (e, v) in enumerate(zip(chutes, vals)) if in_pl(i) or _is_payload_chute(e)]
    rest = [v for i, (e, v) in enumerate(zip(chutes, vals)) if not (in_pl(i) or _is_payload_chute(e))]
    drogue = [v for v in rest if v["event"] in ("apogee", "ejection")]
    main = [v for v in rest if v["event"] == "altitude"]
    if payload_mass and not payload_chutes and len(drogue) > 1:      # adla bulunamadıysa: gecikmeli olan
        drogue.sort(key=lambda v: v["delay"])
        payload_chutes = [drogue.pop()]
    for rol, lst in (("surukleme", drogue), ("gorev", payload_chutes)):
        if lst:
            d.chute_ids[rol] = (lst[0]["id"], lst[0]["event"], lst[0]["name"])
    if drogue:
        v = drogue[0]
        s.update(surukleme_parasutu_cap_cm=round(v["d"] * 100, 1), surukleme_parasutu_cd=v["cd"],
                 surukleme_parasutu_gecikme_s=v["delay"])
    else:
        s["surukleme_parasutu_cap_cm"] = 0
    if main:
        v = main[0]
        s.update(ana_parasut_cap_cm=round(v["d"] * 100, 1), ana_parasut_cd=v["cd"], ana_parasut_acilma_irtifasi_m=v["alt"])
    else:
        s["ana_parasut_cap_cm"] = 0          # tek paraşütlü roket: formdaki ana paraşüt kullanılmasın
    s["gorev_yuku_g"] = round(payload_mass * 1000, 1)
    if payload_chutes:
        v = payload_chutes[0]
        s.update(gorev_parasutu_cap_cm=round(v["d"] * 100, 1), gorev_parasutu_cd=v["cd"], gorev_parasutu_gecikme_s=v["delay"])
    else:
        s["gorev_parasutu_cap_cm"] = 0
    if any(v["event"] == "ejection" for v in drogue + payload_chutes) and not root.find("simulations"):
        d.warnings.append("Paraşüt atım barutuyla açılıyor; kayıtlı simülasyon olmadan açılma anı bilinmiyor, apoje kabul edildi.")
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
        motor_branch = stages[motor_stages[-1]].findtext("name") if motor_stages else None
        cols, events = _flight_data(sim, motor_branch)
        if len(stages) > 1 and res and cols.get("Time"):
            # OpenRocket'ın özet satırı ilk dalın (burun/görev yükü kısmının) inişini verir;
            # ApojeLab roket gövdesini izlediği için motorlu kademenin dalıyla karşılaştır
            res["openrocket_ucus_suresi_s"] = cols["Time"][-1]
            if cols.get("Total velocity"):
                res["openrocket_inis_hizi_ms"] = cols["Total velocity"][-1]
        start = _flight_start(cols)
        if res and "cp" in start:
            res["openrocket_cp_cm"] = round(start["cp"] * 100, 1)
            res["openrocket_stabilite_cal"] = round(start.get("stability", 0), 2)
        t_apo = next((t for t, typ, _ in events if typ == "apogee"), None)
        t_dep0 = min([t for t, typ, _ in events if typ == "recoverydevicedeployment"] + [t_apo or 1e9])
        cd_tab = _cd_table(cols, t_dep0) if t_apo else None
        deploy = {}
        for rol, (cid, ev, cname) in d.chute_ids.items():
            t_dep = next((t for t, typ, src in events if typ == "recoverydevicedeployment" and src == cid), None)
            if ev in ("ejection", "lowerstageseparation", "upperstageseparation"):
                if t_dep is not None and t_apo is not None:
                    deploy[rol] = round(max(t_dep - t_apo, 0.0), 2)
                elif events:
                    d.warnings.append(f"'{sim.findtext('name')}': '{cname}' atım barutuyla açılacaktı ama OpenRocket'ta "
                                      "hiç açılmadı (motorda atım gecikmesi yok). Apojede açılır kabul edildi.")
        d.simulations.append({"name": (sim.findtext("name") or "").strip(), "settings": ss, "results": res,
                              "config": (c.findtext("configid") or "").strip(), "cd_table": cd_tab,
                              "start": start, "deploy_delay": deploy, "status": sim.get("status", ""),
                              "thrust": (cols.get("Time", []), cols.get("Thrust", []), cols.get("Motor mass", []))})
    return d


def to_settings(design: OrkDesign, motor_total_mass: float, sim: int | None = None) -> dict:
    """Notebook ayarlarına yazılacak değerler. sim: 1'den başlayan simülasyon numarası (None = yok)."""
    design.use_simulation(sim)
    s = {k: v for k, v in design.settings.items() if not k.startswith("_")}
    s["_kanatcik_planform"] = design.settings.get("_planform")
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
        s["_cd_tablo"] = sd.get("cd_table")
        if sd["start"].get("inertia"):
            s["atalet_momenti_kgm2"] = round(sd["start"]["inertia"], 3)
        if "surukleme" in sd["deploy_delay"]:
            s["surukleme_parasutu_gecikme_s"] = sd["deploy_delay"]["surukleme"]
        if "gorev" in sd["deploy_delay"]:
            s["gorev_parasutu_gecikme_s"] = sd["deploy_delay"]["gorev"]
    if not design.aero_supported:
        s["model"] = "3-DOF (hızlı)"
    if design.payload_stage_names:
        s["hesap_modu"] = "1 - Gerçek uçuş"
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


def motor_from_sim(design: OrkDesign, sim: int):
    """Kayıtlı OpenRocket simülasyonundaki itki ve motor kütlesi verisinden motor (internet gerekmez)."""
    from .motor import Motor
    t, F, mm = design.simulations[sim - 1]["thrust"]
    if not t or not F or max(F) <= 0:
        raise LookupError("Bu simülasyonda itki verisi yok (OpenRocket'ta çalıştırılıp kaydedilmemiş olabilir).")
    last = max(i for i, f in enumerate(F) if f > 0)
    tt, ff = list(t[:last + 2]), list(F[:last + 2])
    ff[-1] = 0.0
    m0 = mm[0] if mm else float("nan")
    m_end = mm[min(last + 1, len(mm) - 1)] if mm else float("nan")
    if math.isnan(m0) or math.isnan(m_end) or m0 <= m_end:
        raise LookupError("Simülasyonda motor kütlesi verisi yok.")
    name = (design.motor_manufacturer + " " + design.motor_designation).strip() + " (OpenRocket verisi)"
    return Motor(name, tt, ff, m0 - m_end, m0)
