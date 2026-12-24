"""3-DOF (düzlemsel noktasal kütle) uçuş simülasyonu.

Varsayımlar (6-DOF'a geçince kalkacak):
  - Roket her an hava-göreli hız vektörüne hizalı (anlık weathercocking).
  - İtki ve sürükleme hava-göreli hız ekseni boyunca.
  - Düz yer, sabit g, 2B (x yatay / z düşey).

Fazlar: RAIL -> BOOST -> COAST -> DROGUE -> MAIN -> LANDED
Entegratör: sabit adımlı RK4 (okunabilirlik için).
"""
import math
import numpy as np
from .atmosphere import isa, G0

RAIL, BOOST, COAST, DROGUE, MAIN, LANDED = range(6)
PHASE_NAMES = ["Ray", "İtki", "Süzülme", "Sürüklenme p.", "Ana paraşüt", "İniş"]


class FlightResult:
    def __init__(self, data, events):
        self.data = data      # sözlük: t, x, z, vx, vz, v, mach, acc, phase
        self.events = events  # sözlük: olay adı -> değerler

    def summary(self):
        e, d = self.events, self.data
        lines = [
            f"Ray çıkış hızı      : {e['rail_exit']['v']:.1f} m/s (t={e['rail_exit']['t']:.2f} s)",
            f"Yanma sonu          : z={e['burnout']['z']:.0f} m, v={e['burnout']['v']:.0f} m/s",
            f"Maks hız / Mach     : {d['v'].max():.0f} m/s / {d['mach'].max():.2f}",
            f"Maks ivme           : {d['acc'].max() / G0:.1f} g",
            f"Apoje               : {e['apogee']['z']:.0f} m (t={e['apogee']['t']:.1f} s)",
        ]
        if "drogue" in e:
            D = e["drogue"]
            lines.append(f"Sürüklenme p. açılış: t={D['t']:.1f} s, z={D['z']:.0f} m, v={D['v']:.1f} m/s")
        if "main" in e:
            M = e["main"]
            lines.append(f"Ana paraşüt açılışı : t={M['t']:.1f} s, z={M['z']:.0f} m, v={M['v']:.1f} m/s")
        if "landing" in e:
            L = e["landing"]
            lines.append(f"İniş                : t={L['t']:.1f} s, sürüklenme={L['x']:.0f} m, "
                         f"dikey iniş hızı={L['vz']:.1f} m/s (toplam {L['v']:.1f})")
        return "\n".join(lines)


def _rk4(f, t, y, dt):
    k1 = f(t, y)
    k2 = f(t + dt / 2, y + dt / 2 * k1)
    k3 = f(t + dt / 2, y + dt / 2 * k2)
    k4 = f(t + dt, y + dt * k3)
    return y + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)


def simulate(rocket, motor, env, dt=0.002, t_max=900.0, stop_at_apogee=False, dt_descent=None):
    """dt_descent: paraşütle inişte kullanılacak daha büyük adım (hız için; None = dt)."""
    dt_descent = dt_descent or dt
    th = math.radians(env.rail_angle_deg)
    ux, uz = math.sin(th), math.cos(th)  # ray yön birim vektörü

    sep = {"done": False}  # görev yükü ayrıldı mı

    def mass(t):
        m = rocket.dry_mass + motor.mass(t)
        return m - rocket.payload_mass if (sep["done"] and rocket.payload_separates) else m

    def extra_cda(t):
        """OpenRocket modunda görev paraşütü rokete bağlı açılır."""
        if rocket.payload_separates or "apogee" not in events:
            return 0.0
        return rocket.payload_chute_cda if t >= events["apogee"]["t"] + rocket.payload_chute_delay else 0.0

    def drag_cda(phase, mach, t=0.0):
        if phase == DROGUE:
            return rocket.drogue_cda + rocket.cd_at(mach) * rocket.ref_area + extra_cda(t)
        if phase == MAIN:
            return rocket.main_cda + rocket.drogue_cda + extra_cda(t)
        return rocket.cd_at(mach) * rocket.ref_area

    # --- Ray fazı: tek boyutlu, s = ray boyunca konum ---
    def f_rail(t, y):
        s, v = y
        z = s * uz
        _, _, rho, a = isa(env.launch_alt + z, env.temp_offset)
        m = mass(t)
        D = 0.5 * rho * v * abs(v) * rocket.cd_at(abs(v) / a) * rocket.ref_area
        acc = (motor.thrust(t) - D - m * G0 * uz) / m
        if v <= 0 and acc < 0:  # itki ağırlığı yenene kadar rampada bekler
            acc = 0.0
        return np.array([v, acc])

    # --- Serbest uçuş: y = [x, z, vx, vz] ---
    def make_f(phase):
        def f(t, y):
            x, z, vx, vz = y
            _, _, rho, a = isa(env.launch_alt + max(z, 0.0), env.temp_offset)
            vrx, vrz = vx - env.wind(z), vz
            vr = math.hypot(vrx, vrz)
            ex, ez = (vrx / vr, vrz / vr) if vr > 1e-6 else (ux, uz)
            m = mass(t)
            T = motor.thrust(t) if phase in (BOOST, COAST) else 0.0
            D = 0.5 * rho * vr ** 2 * drag_cda(phase, vr / a, t)
            ax = (T - D) * ex / m
            az = (T - D) * ez / m - G0
            return np.array([vx, vz, ax, az])
        return f

    rec = {k: [] for k in ("t", "x", "z", "vx", "vz", "v", "mach", "acc", "phase")}

    def log(t, x, z, vx, vz, acc, phase):
        _, _, _, a = isa(env.launch_alt + max(z, 0.0), env.temp_offset)
        vr = math.hypot(vx - env.wind(z), vz)
        for k, val in zip(rec, (t, x, z, vx, vz, math.hypot(vx, vz), vr / a, acc, phase)):
            rec[k].append(val)

    events = {}
    t = 0.0
    y = np.array([0.0, 0.0])

    # Ray
    while y[0] < env.rail_length:
        dy = f_rail(t, y)
        log(t, y[0] * ux, y[0] * uz, y[1] * ux, y[1] * uz, abs(dy[1] + G0 * uz), RAIL)
        y = _rk4(f_rail, t, y, dt)
        t += dt
        if t > 30:
            raise RuntimeError("Roket raydan kalkamadı: itki/ağırlık oranı < 1")
    s, v = y
    events["rail_exit"] = {"t": t, "v": v}
    y = np.array([s * ux, s * uz, v * ux, v * uz])

    phase = BOOST if t < motor.burn_time else COAST
    while t < t_max:
        f = make_f(phase)
        h = dt if phase in (BOOST, COAST) else dt_descent
        if phase in (DROGUE, MAIN):   # sert (stiff) sürükleme: adımı hız gevşeme süresine göre sınırla
            _, _, _rho, _a = isa(env.launch_alt + max(y[1], 0.0), env.temp_offset)
            _vr = math.hypot(y[2] - env.wind(y[1]), y[3])
            _k = _rho * drag_cda(phase, _vr / _a, t) * max(_vr, 1.0) / mass(t)
            h = max(dt, min(h, 0.2 / _k)) if _k > 0 else h
        dy = f(t, y)
        # İvmeölçer benzeri: yerçekimi hariç ivme büyüklüğü
        log(t, *y, math.hypot(dy[2], dy[3] + G0), phase)
        y_new = _rk4(f, t, y, h)
        t_new = t + h

        if phase == BOOST and t_new >= motor.burn_time:
            phase = COAST
            events["burnout"] = {"t": t_new, "z": y_new[1], "v": math.hypot(y_new[2], y_new[3])}
        if phase in (BOOST, COAST) and y[3] > 0 >= y_new[3] and t > motor.burn_time:
            frac = y[3] / (y[3] - y_new[3])
            events["apogee"] = {"t": t + frac * h, "z": y[1] + frac * (y_new[1] - y[1]),
                                "x": y[0] + frac * (y_new[0] - y[0])}
            if stop_at_apogee:
                break
        # Sürüklenme paraşütü: apoje + gecikme (görev yükü de bu anda ayrılır)
        if phase == COAST and "apogee" in events and t_new >= events["apogee"]["t"] + rocket.drogue_delay:
            sep["done"] = True
            phase = DROGUE  # drogue yoksa (drogue_cda=0) yalnızca gövde sürüklemesiyle düşer
            events["drogue"] = {"t": t_new, "z": y_new[1], "v": math.hypot(y_new[2], y_new[3])}
        if phase == DROGUE and rocket.main_cda > 0 and y_new[1] <= rocket.main_deploy_alt \
                and y_new[3] < 0:
            phase = MAIN
            events["main"] = {"t": t_new, "z": y_new[1], "v": math.hypot(y_new[2], y_new[3])}
        if y_new[1] <= 0 and t_new > events["rail_exit"]["t"] + 1:
            frac = y[1] / (y[1] - y_new[1])
            yl = y + frac * (y_new - y)
            events["landing"] = {"t": t + frac * h, "x": yl[0], "v": math.hypot(yl[2], yl[3]),
                                 "vz": abs(yl[3])}
            log(t + frac * h, *yl, 0.0, LANDED)
            break
        y, t = y_new, t_new

    events.setdefault("burnout", {"t": motor.burn_time, "z": float("nan"), "v": float("nan")})
    data = {k: np.array(v) for k, v in rec.items()}
    return FlightResult(data, events)
