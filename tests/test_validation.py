"""Doğrulama testleri: python test_validation.py"""
import math
from apojelab import isa, Motor, Rocket, Environment, simulate

# 1) ISA: standart tablo değerleri
for h, rho_ref in [(0, 1.2250), (5000, 0.7364), (11000, 0.3639)]:
    rho = isa(h)[2]
    assert abs(rho - rho_ref) / rho_ref < 1e-3, (h, rho)
print("ISA testi: OK")

# 2) Sürüklemesiz, düşey, sabit itki + sabit kütle (yakıt kütlesi ~0) -> analitik apoje
F, tb, m = 200.0, 2.0, 5.0
motor = Motor("SABIT", [0, 1e-6, tb - 1e-6, tb], [0, F, F, 0], prop_mass=1e-9, total_mass=1.0)
rocket = Rocket("test", dry_mass=m - 1.0, diameter=0.1, cd=0.0)
env = Environment(rail_length=0.01, rail_angle_deg=0, wind_ref=0)
res = simulate(rocket, motor, env, dt=0.001)
a = F / m - 9.80665
v_b, h_b = a * tb, 0.5 * a * tb ** 2
h_ap = h_b + v_b ** 2 / (2 * 9.80665)
err = abs(res.events["apogee"]["z"] - h_ap) / h_ap
print(f"Vakum apojesi: sim={res.events['apogee']['z']:.2f} m, analitik={h_ap:.2f} m, hata={err*100:.3f}%")
assert err < 0.005
print("Vakum testi: OK")

# 3) 6-DOF, rüzgârsız düşey uçuşta 3-DOF ile aynı apojeyi vermeli
from apojelab import simulate6, motor_path
from apojelab.stability import Geometry
m = Motor.from_eng(motor_path("Teknofest26_M1850_Rev1.eng"))
rk = Rocket("t", dry_mass=18, diameter=0.12, cd=0.45)
ev = Environment(launch_alt=970, rail_length=6, rail_angle_deg=0, wind_ref=0)
geo = Geometry(diameter=0.12, length=2.6, nose_length=0.5, nose_shape="ogive", fin_n=3,
               fin_root=0.18, fin_tip=0.08, fin_span=0.095, fin_sweep=0.12, fin_le=2.42)
a3 = simulate(rk, m, ev, dt=0.005, stop_at_apogee=True).events["apogee"]["z"]
a6 = simulate6(rk, m, ev, geo, 1.533, dt=0.005, stop_at_apogee=True).events["apogee"]["z"]
err = abs(a6 - a3) / a3
print(f"6-DOF/3-DOF düşey apoje: {a6:.1f} / {a3:.1f} m, fark %{err*100:.2f}")
assert err < 0.005
print("6-DOF testi: OK")

# 4) .ork içe aktarma: örnek dosyadan okunan değerler ve OpenRocket sonucu
from apojelab import load_ork, to_settings
d = load_ork(motor_path("SBT-Demo.ork"))
s = to_settings(d, m.total_mass, 2)
assert d.name == "SBT-Demo" and s["kanatcik_sayisi"] == 3 and s["roket_boyu_cm"] == 260
assert abs(s["kalkis_kutlesi_g"] - 25010) < 1 and abs(s["agirlik_merkezi_cm"] - 153.3) < 0.1
assert s["ana_parasut_acilma_irtifasi_m"] == 500 and s["ray_egimi_derece"] == 5
print(f".ork testi: {d.name}, {s['kalkis_kutlesi_g']:.0f} g, CG {s['agirlik_merkezi_cm']} cm, "
      f"OpenRocket apojesi {s['openrocket_apoje_m']:.0f} m: OK")

# 5) Motor dosyaları: .rse (RockSim) okuma ve thrustcurve.org arama mantığı (internetsiz, sahte yanıtla)
import base64, io, json
rse = ('<engine-database><engine-list><engine code="L1000" dia="54." len="649." initWt="3300." propWt="1800.">'
       '<data><eng-data t="0." f="0."/><eng-data t="0.1" f="1200."/><eng-data t="3.0" f="900."/>'
       '<eng-data t="3.2" f="0."/></data></engine></engine-list></engine-database>')
mr = Motor.from_bytes(rse.encode())
assert mr.impulse_class == "L" and abs(mr.prop_mass - 1.8) < 1e-9 and abs(mr.total_impulse - 3195) < 1
from apojelab import thrustcurve as tc
class _R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
def _sahte(req, timeout=20):
    b = json.loads(req.data)
    if req.full_url.endswith("search.json"):
        res = [{"motorId": "x", "manufacturer": "Cesaroni Technology", "manufacturerAbbrev": "CTI",
                "designation": "L1000-P", "dataFiles": 1}] if b.get("commonName") == "L1000" else []
        return _R(json.dumps({"results": res}).encode())
    return _R(json.dumps({"results": [{"data": base64.b64encode(rse.encode()).decode()}]}).encode())
mt, sec, _ = tc.get_motor("Cesaroni L1000", opener=_sahte)
assert sec["motorId"] == "x" and mt.impulse_class == "L"
print(f"Motor dosyası testi: .rse {mr.name} ({mr.impulse_class}), thrustcurve araması {mt.name}: OK")

# 6) Serbest biçimli planform: trapezle aynı noktalar aynı CNα ve CP'yi vermeli
from apojelab.stability import Geometry as _G, fin_cp as _fc
_g = _G(diameter=0.12, length=2.6, nose_length=0.5, fin_n=3, fin_root=0.18, fin_tip=0.08,
        fin_span=0.095, fin_sweep=0.12, fin_le=2.42)
_gp = _G(**{**_g.__dict__, "fin_planform": ((0, 0), (0.12, 0.095), (0.2, 0.095), (0.18, 0))})
assert all(abs(a - b) < 1e-4 for a, b in zip(_fc(_g), _fc(_gp)))
print("Planform testi: serbest biçimli = trapez: OK")

# 7) Mach–Cd tablosu: ölçekleme ve sabit Cd ile tutarlılık
from dataclasses import replace as _rep
_rk = Rocket("t", dry_mass=18, diameter=0.12, cd=0.45)
_rt = _rep(_rk, cd=[(0.0, 0.45), (2.0, 0.45)])
_a1 = simulate(_rk, m, ev, dt=0.005, stop_at_apogee=True).events["apogee"]["z"]
_a2 = simulate(_rt, m, ev, dt=0.005, stop_at_apogee=True).events["apogee"]["z"]
assert abs(_a1 - _a2) < 1e-6 and _rt.cd_scaled(2)[0][1] == 0.9
print("Mach–Cd tablosu testi: düz tablo = sabit Cd: OK")
