"""6-DOF uçuş simülasyonu (Modül 4).

Dünya ekseni: X, Y yatay (X = varsayılan rüzgâr yönü), Z yukarı.
Gövde ekseni: x_b burun yönünde. Yönelim birim kuaterniyonla tutulur (gövde -> dünya).

Yükseliş (ray çıkışından apojeye) tam 6-DOF:
  - itki gövde ekseni boyunca,
  - eksenel sürükleme (Cd) ve normal kuvvet (Barrowman CNα, CP'ye etki eder),
  - aerodinamik sönümleme (Barrowman) + jet sönümlemesi,
  - yakıt yandıkça değişen kütle, CG ve atalet momenti.
İniş (apojeden sonra) paraşütlerle noktasal kütle, 3 boyutlu rüzgârla.
Sonuç, 3-DOF ile aynı biçimde (FlightResult) döner; ek olarak y, alpha, eğim verir.
"""
import math
import numpy as np
from .atmosphere import isa, G0
from .stability import nose_cp, fin_cp
from .sim3dof import FlightResult, RAIL, BOOST, COAST, DROGUE, MAIN, LANDED


# ---------- kuaterniyon yardımcıları ----------
def _qmul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1*w2 - x1*x2 - y1*y2 - z1*z2, w1*x2 + x1*w2 + y1*z2 - z1*y2,
                     w1*y2 - x1*z2 + y1*w2 + z1*x2, w1*z2 + x1*y2 - y1*x2 + z1*w2])


def _rot(q):
    """Gövde -> dünya dönüşüm matrisi."""
    w, x, y, z = q
    return np.array([[1 - 2*(y*y + z*z), 2*(x*y - w*z), 2*(x*z + w*y)],
                     [2*(x*y + w*z), 1 - 2*(x*x + z*z), 2*(y*z - w*x)],
                     [2*(x*z - w*y), 2*(y*z + w*x), 1 - 2*(x*x + y*y)]])


def _q_from_axis(u):
    """Gövde x eksenini dünya u vektörüne çeviren kuaterniyon."""
    u = u / np.linalg.norm(u)
    ex = np.array([1.0, 0, 0])
    c = float(np.dot(ex, u))
    if c > 1 - 1e-12:
        return np.array([1.0, 0, 0, 0])
    axis = np.cross(ex, u); axis /= np.linalg.norm(axis)
    ang = math.acos(max(-1.0, min(1.0, c)))
    return np.array([math.cos(ang/2), *(math.sin(ang/2) * axis)])


def _rk4(f, t, y, h):
    k1 = f(t, y); k2 = f(t + h/2, y + h/2*k1); k3 = f(t + h/2, y + h/2*k2); k4 = f(t + h, y + h*k3)
    return y + h/6*(k1 + 2*k2 + 2*k3 + k4)


def mass_properties(rocket, motor, geo, cg_full, motor_aft, inertia_t=None):
    """t -> (kütle, CG [burundan m], enine atalet [kg m²], eksenel atalet) fonksiyonu.
    Kuru roket: düzgün silindir; motor: kendi uzunluğunda düzgün çubuk.
    inertia_t verilirse (OpenRocket'tan, motor dolu) kuru kısmın ataleti buna göre ölçeklenir."""
    L, R = geo.length, geo.diameter / 2
    Lm = (motor.length_mm or 600) / 1000
    x_m = motor_aft - Lm / 2
    M0 = rocket.dry_mass + motor.total_mass
    x_dry = (M0 * cg_full - motor.total_mass * x_m) / rocket.dry_mass
    Id_own = rocket.dry_mass * (L**2 / 12 + R**2 / 4)
    if inertia_t:  # dolu roketin enine ataletine uydur
        Im0 = motor.total_mass * (Lm**2 / 12 + (x_m - cg_full)**2)
        Id_own = max(inertia_t - Im0 - rocket.dry_mass * (x_dry - cg_full)**2, 0.1 * Id_own)

    def f(t):
        mm = motor.mass(t)
        m = rocket.dry_mass + mm
        cg = (rocket.dry_mass * x_dry + mm * x_m) / m
        It = Id_own + rocket.dry_mass * (x_dry - cg)**2 + mm * (Lm**2 / 12 + (x_m - cg)**2)
        Il = 0.5 * rocket.dry_mass * R**2 + 0.5 * mm * (0.8 * R)**2
        return m, cg, It, Il
    return f


def simulate6(rocket, motor, env, geo, cg_full, motor_aft=None, inertia_t=None,
              wind_dir_deg=0.0, rail_azimuth_deg=0.0, dt=0.005, dt_descent=0.05,
              t_max=900.0, stop_at_apogee=False):
    """6-DOF benzetim.
    geo: stability.Geometry (aerodinamik), cg_full: motor dolu CG [m, burundan],
    motor_aft: motorun arka ucu [m, burundan] (None = roket boyu),
    inertia_t: motor dolu enine atalet [kg m²] (None = tahmin),
    wind_dir_deg: rüzgârın estiği yön (0 = +X), rail_azimuth_deg: rayın eğildiği yön (0 = +X)."""
    motor_aft = geo.length if motor_aft is None else motor_aft
    mp = mass_properties(rocket, motor, geo, cg_full, motor_aft, inertia_t)
    A = rocket.ref_area
    th, az = math.radians(env.rail_angle_deg), math.radians(rail_azimuth_deg)
    u_rail = np.array([math.sin(th) * math.cos(az), math.sin(th) * math.sin(az), math.cos(th)])
    wdir = np.array([math.cos(math.radians(wind_dir_deg)), math.sin(math.radians(wind_dir_deg)), 0.0])
    cn_n, x_n = nose_cp(geo)
    mdot_k = motor.prop_mass / motor.total_impulse   # kg/(N s): yakıt debisi = F * mdot_k

    def wind(z):
        return env.wind(z) * wdir

    def atm(z):
        return isa(env.launch_alt + max(z, 0.0), env.temp_offset)

    rec = {k: [] for k in ("t", "x", "y", "z", "vx", "vy", "vz", "v", "mach", "acc", "phase", "alpha", "pitch")}

    def log(t, pos, vel, acc, phase, alpha=0.0, pitch=float("nan")):
        _, _, _, a = atm(pos[2])
        vr = np.linalg.norm(vel - wind(pos[2]))
        for k, val in zip(rec, (t, pos[0], pos[1], pos[2], vel[0], vel[1], vel[2], np.linalg.norm(vel),
                                vr / a, acc, phase, alpha, pitch)):
            rec[k].append(float(val))

    events = {}
    # ---------- 1) Ray ----------
    t, s, v = 0.0, 0.0, 0.0
    while s < env.rail_length:
        m, *_ = mp(t)
        _, _, rho, a = atm(s * u_rail[2])
        T = motor.thrust(t)
        D = 0.5 * rho * v * abs(v) * rocket.cd_at(abs(v) / a) * A
        acc = (T - D - m * G0 * u_rail[2]) / m
        if v <= 0 and acc < 0:
            acc = 0.0
        log(t, s * u_rail, v * u_rail, abs(acc + G0 * u_rail[2]), RAIL, 0.0, 90 - env.rail_angle_deg)
        v += acc * dt; s += v * dt; t += dt
        if t > 30:
            raise RuntimeError("Roket raydan kalkamadı")
    events["rail_exit"] = {"t": t, "v": v}

    # ---------- 2) Yükseliş: 6-DOF ----------
    # durum: pos(3), vel(3), q(4), omega(3)  [omega gövde ekseninde]
    y = np.concatenate([s * u_rail, v * u_rail, _q_from_axis(u_rail), np.zeros(3)])

    def deriv(t, y):
        pos, vel, q, w = y[0:3], y[3:6], y[6:10] / np.linalg.norm(y[6:10]), y[10:13]
        m, cg, It, Il = mp(t)
        Rm = _rot(q)
        _, _, rho, a = atm(pos[2])
        vb = Rm.T @ (vel - wind(pos[2]))
        V = float(np.linalg.norm(vb))
        Fb = np.zeros(3); Mb = np.zeros(3)
        T = motor.thrust(t)
        Fb[0] += T
        if V > 1e-6:
            mach = V / a
            qd = 0.5 * rho * V * V
            Fb[0] -= qd * A * rocket.cd_at(mach)
            vt = np.array([0.0, vb[1], vb[2]]); vtn = float(np.linalg.norm(vt))
            alpha = math.atan2(vtn, max(vb[0], 1e-9))
            cn_f, x_f = fin_cp(geo, min(mach, 0.8))
            cna = cn_n + cn_f
            x_cp = (cn_n * x_n + cn_f * x_f) / cna
            if vtn > 1e-9:
                Fn = -qd * A * cna * min(alpha, 0.35) * vt / vtn      # yanal hıza karşı
                Fb += Fn
                Mb += np.cross(np.array([-(x_cp - cg), 0.0, 0.0]), Fn)  # CP, CG'nin arkasında
            # aerodinamik sönümleme (Barrowman)
            c_damp = 0.5 * rho * V * A * (cn_n * (x_n - cg)**2 + cn_f * (x_f - cg)**2)
        else:
            c_damp = 0.0
        c_jet = T * mdot_k * (motor_aft - cg)**2                          # jet sönümlemesi
        Mb[1] -= (c_damp + c_jet) * w[1]
        Mb[2] -= (c_damp + c_jet) * w[2]
        acc = Rm @ Fb / m + np.array([0, 0, -G0])
        I = np.array([Il, It, It])
        wdot = (Mb - np.cross(w, I * w)) / I
        wdot[0] = 0.0                                                      # yuvarlanma yok (kanatçık açısı 0)
        qdot = 0.5 * _qmul(q, np.array([0.0, *w]))
        return np.concatenate([vel, acc, qdot, wdot]), Fb, Rm, vb

    f = lambda t, y: deriv(t, y)[0]
    phase = BOOST if t < motor.burn_time else COAST
    while t < t_max:
        dy, Fb, Rm, vb = deriv(t, y)
        V = float(np.linalg.norm(vb))
        alpha = math.degrees(math.atan2(math.hypot(vb[1], vb[2]), vb[0])) if V > 1e-6 else 0.0
        ax_w = Rm[:, 0]
        pitch = math.degrees(math.asin(max(-1, min(1, ax_w[2]))))
        m = mp(t)[0]
        log(t, y[0:3], y[3:6], np.linalg.norm(Fb) / m, phase, alpha, pitch)
        y_new = _rk4(f, t, y, dt); y_new[6:10] /= np.linalg.norm(y_new[6:10])
        t_new = t + dt
        if phase == BOOST and t_new >= motor.burn_time:
            phase = COAST
            events["burnout"] = {"t": t_new, "z": y_new[2], "v": float(np.linalg.norm(y_new[3:6]))}
        if y[5] > 0 >= y_new[5] and t > motor.burn_time:
            fr = y[5] / (y[5] - y_new[5])
            yi = y + fr * (y_new - y)
            events["apogee"] = {"t": t + fr * dt, "z": float(yi[2]), "x": float(yi[0]), "y": float(yi[1])}
            t, y = t + fr * dt, yi
            break
        y, t = y_new, t_new
    events.setdefault("burnout", {"t": motor.burn_time, "z": float("nan"), "v": float("nan")})
    if stop_at_apogee:
        return FlightResult({k: np.array(v) for k, v in rec.items()}, events)

    # ---------- 3) İniş: paraşütlerle noktasal kütle (3 boyut) ----------
    sep = {"done": False}

    def m_desc(t):
        m = rocket.dry_mass + motor.mass(t)
        return m - rocket.payload_mass if (sep["done"] and rocket.payload_separates) else m

    def extra_cda(t):
        if rocket.payload_separates:
            return 0.0
        return rocket.payload_chute_cda if t >= events["apogee"]["t"] + rocket.payload_chute_delay else 0.0

    def cda(ph, mach, t):
        if ph == DROGUE:
            return rocket.drogue_cda + rocket.cd_at(mach) * A + extra_cda(t)
        if ph == MAIN:
            return rocket.main_cda + rocket.drogue_cda + extra_cda(t)
        return rocket.cd_at(mach) * A

    def make_f(ph):
        def fd(t, s):
            pos, vel = s[0:3], s[3:6]
            _, _, rho, a = atm(pos[2])
            vr = vel - wind(pos[2]); V = float(np.linalg.norm(vr))
            D = 0.5 * rho * V * cda(ph, V / a, t) * vr if V > 1e-9 else np.zeros(3)
            return np.concatenate([vel, -D / m_desc(t) + np.array([0, 0, -G0])])
        return fd

    s = y[0:6].copy()
    phase = COAST
    while t < t_max:
        if phase == COAST and t >= events["apogee"]["t"] + rocket.drogue_delay:
            sep["done"] = True; phase = DROGUE
            events["drogue"] = {"t": t, "z": float(s[2]), "v": float(np.linalg.norm(s[3:6]))}
        if phase == DROGUE and rocket.main_cda > 0 and s[2] <= rocket.main_deploy_alt and s[5] < 0:
            phase = MAIN
            events["main"] = {"t": t, "z": float(s[2]), "v": float(np.linalg.norm(s[3:6]))}
        fd = make_f(phase)
        acc = fd(t, s)[3:6]
        log(t, s[0:3], s[3:6], float(np.linalg.norm(acc + np.array([0, 0, G0]))), phase)
        h = dt if phase == COAST else dt_descent
        if phase in (DROGUE, MAIN):   # sert (stiff) sürükleme: adımı hız gevşeme süresine göre sınırla
            _, _, _rho, _a = atm(s[2])
            _V = float(np.linalg.norm(s[3:6] - wind(s[2])))
            _k = _rho * cda(phase, _V / _a, t) * max(_V, 1.0) / m_desc(t)
            h = max(min(dt, 0.005), min(h, 0.2 / _k)) if _k > 0 else h
        s_new = _rk4(fd, t, s, h)
        if s_new[2] <= 0:
            fr = s[2] / (s[2] - s_new[2]); sl = s + fr * (s_new - s)
            events["landing"] = {"t": t + fr * h, "x": float(sl[0]), "y": float(sl[1]),
                                 "dist": float(math.hypot(sl[0], sl[1])),
                                 "v": float(np.linalg.norm(sl[3:6])), "vz": abs(float(sl[5]))}
            log(t + fr * h, sl[0:3], sl[3:6], 0.0, LANDED)
            break
        s, t = s_new, t + h
    return FlightResult({k: np.array(v) for k, v in rec.items()}, events)
