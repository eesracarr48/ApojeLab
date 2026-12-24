"""Modül 2: Barrowman yöntemiyle basınç merkezi (CP) ve statik marjin.

Tüm konumlar burun ucundan arkaya doğru [m].
Kaynak: J. Barrowman, "The Practical Calculation of the Aerodynamic
Characteristics of Slender Finned Vehicles" (1967).
Varsayımlar: küçük hücum açısı, gövde kaldırması ihmal (klasik Barrowman),
kanatçıklara Prandtl-Glauert sıkıştırılabilirlik düzeltmesi (M < 0.8).
"""
from dataclasses import dataclass
import math


@dataclass
class Geometry:
    diameter: float          # gövde çapı [m]
    length: float            # toplam roket boyu [m]
    nose_length: float       # burun konisi uzunluğu [m]
    nose_shape: str = "power"  # "cone", "ogive", "parabolic", "power"
    nose_k: float = 0.75     # power series parametresi (yalnızca "power")
    fin_n: int = 4
    fin_root: float = 0.14   # kök veteri [m]
    fin_tip: float = 0.08    # uç veteri [m]
    fin_span: float = 0.085  # kanatçık yüksekliği [m]
    fin_sweep: float = 0.103  # hücum kenarı süpürme uzunluğu [m]
    fin_le: float = 2.21     # kök veteri ön kenarının burun ucundan uzaklığı [m]


def nose_cp(g):
    """Burun konisinin CNα'sı ve CP konumu."""
    L = g.nose_length
    if g.nose_shape == "cone":
        x = 2 / 3 * L
    elif g.nose_shape == "ogive":
        x = 0.466 * L
    elif g.nose_shape == "parabolic":
        x = 0.5 * L
    else:  # power series r = R (x/L)^k  ->  Xcp = L - V/A_taban = L * 2k/(2k+1)
        x = L * 2 * g.nose_k / (2 * g.nose_k + 1)
    return 2.0, x


def fin_cp(g, mach=0.0):
    """Kanatçık setinin CNα'sı (gövde etkileşimi dahil) ve CP konumu."""
    d, R = g.diameter, g.diameter / 2
    Cr, Ct, s, Xs, N = g.fin_root, g.fin_tip, g.fin_span, g.fin_sweep, g.fin_n
    Lf = math.sqrt(s ** 2 + (Xs + Ct / 2 - Cr / 2) ** 2)          # orta veter çizgisi uzunluğu
    cna = 4 * N * (s / d) ** 2 / (1 + math.sqrt(1 + (2 * Lf / (Cr + Ct)) ** 2))
    cna *= 1 + R / (s + R)                                          # gövde-kanatçık etkileşimi
    cna /= math.sqrt(max(1 - mach ** 2, 0.2))                       # Prandtl-Glauert
    x = g.fin_le + Xs / 3 * (Cr + 2 * Ct) / (Cr + Ct) + (Cr + Ct - Cr * Ct / (Cr + Ct)) / 6
    return cna, x


def cp(g, mach=0.3):
    """Toplam CP [m] ve parça dökümü."""
    cn_n, x_n = nose_cp(g)
    cn_f, x_f = fin_cp(g, mach)
    x = (cn_n * x_n + cn_f * x_f) / (cn_n + cn_f)
    return x, {"burun": (cn_n, x_n), "kanatçık": (cn_f, x_f)}


def cg_curve(motor, total_mass, cg_full, motor_cg):
    """t -> CG fonksiyonu döndürür. Yakıt motorun ortasında, yandıkça azalır varsayımı."""
    moment_full = total_mass * cg_full

    def f(t):
        burned = motor.prop_mass - (motor.mass(t) - (motor.total_mass - motor.prop_mass))
        return (moment_full - burned * motor_cg) / (total_mass - burned)
    return f


def static_margin(g, cg, mach=0.3):
    """Kalibre cinsinden statik marjin."""
    return (cp(g, mach)[0] - cg) / g.diameter
