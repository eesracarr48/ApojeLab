"""Cd'yi hedef apojeye (ör. OpenRocket) göre kalibre etme."""
from dataclasses import replace


def calibrate_cd(rocket, run, target_apogee, lo=0.05, hi=4.0, tol=None, max_iter=40):
    """İkiye bölme ile apojeyi hedefe getiren Cd'yi bulur.

    rocket: Rocket (cd dışındaki her şey sabit kalır)
    run: rocket -> FlightResult; apojede durması hız kazandırır (stop_at_apogee=True)
    Dönüş: (cd, bulunan_apoje); Cd bir Mach tablosuysa cd yerine ölçek katsayısı döner
    """
    table = not isinstance(rocket.cd, (int, float))
    if table:          # Mach tablosu: şeklini koru, ölçek katsayısını bul
        lo, hi = 0.3, 3.0
    apo = lambda k: run(replace(rocket, cd=rocket.cd_scaled(k) if table else k)).events["apogee"]["z"]
    tol = tol or max(0.3, 2e-4 * target_apogee)   # küçük roketlerde de hassas
    if not apo(hi) <= target_apogee <= apo(lo):
        raise ValueError(f"Hedef apoje {target_apogee:.0f} m, Cd {lo}–{hi} aralığında tutturulamıyor "
                         "(kütle, motor ya da atış koşulları OpenRocket'takiyle aynı mı?).")
    for _ in range(max_iter):
        mid = (lo + hi) / 2
        z = apo(mid)
        if abs(z - target_apogee) < tol:
            break
        lo, hi = (mid, hi) if z > target_apogee else (lo, mid)
    return round(mid, 4), z
