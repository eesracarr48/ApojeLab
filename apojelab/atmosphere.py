"""ISA (International Standard Atmosphere) modeli, 0-20 km.

Girdi: deniz seviyesine göre irtifa [m]
Çıktı: sıcaklık [K], basınç [Pa], yoğunluk [kg/m^3], ses hızı [m/s]
"""
import math

G0 = 9.80665       # m/s^2
R_AIR = 287.05287  # J/(kg K)
GAMMA = 1.4

T0, P0 = 288.15, 101325.0
LAPSE = 0.0065                 # K/m (troposfer)
H_TROPO = 11000.0
T_TROPO = T0 - LAPSE * H_TROPO  # 216.65 K
P_TROPO = P0 * (T_TROPO / T0) ** (G0 / (LAPSE * R_AIR))


def isa(h, dT=0.0):
    """h: deniz seviyesi irtifası [m], dT: ISA'ya göre sıcaklık sapması [K].
    (T, p, rho, a) döndürür. Basınç ISA profilinden, yoğunluk gerçek sıcaklıktan."""
    h = max(0.0, min(h, 20000.0))
    if h <= H_TROPO:
        T = T0 - LAPSE * h
        p = P0 * (T / T0) ** (G0 / (LAPSE * R_AIR))
    else:  # alt stratosfer, izotermal
        T = T_TROPO
        p = P_TROPO * math.exp(-G0 * (h - H_TROPO) / (R_AIR * T))
    T = T + dT
    rho = p / (R_AIR * T)
    a = math.sqrt(GAMMA * R_AIR * T)
    return T, p, rho, a
