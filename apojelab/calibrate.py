"""Cd'yi hedef apojeye (ör. OpenRocket) göre kalibre etme."""
from dataclasses import replace


def calibrate_cd(rocket, run, target_apogee, lo=0.15, hi=1.2, tol=0.5, max_iter=30):
    """İkiye bölme ile apojeyi hedefe getiren Cd'yi bulur.

    rocket: Rocket (cd dışındaki her şey sabit kalır)
    run: rocket -> FlightResult; apojede durması hız kazandırır (stop_at_apogee=True)
    Dönüş: (cd, bulunan_apoje)
    """
    apo = lambda cd: run(replace(rocket, cd=cd)).events["apogee"]["z"]
    if not apo(hi) <= target_apogee <= apo(lo):
        raise ValueError(f"Hedef apoje {target_apogee:.0f} m, Cd {lo}–{hi} aralığında tutturulamıyor.")
    for _ in range(max_iter):
        mid = (lo + hi) / 2
        z = apo(mid)
        if abs(z - target_apogee) < tol:
            break
        lo, hi = (mid, hi) if z > target_apogee else (lo, mid)
    return round(mid, 4), z
