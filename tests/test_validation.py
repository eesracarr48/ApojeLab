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
