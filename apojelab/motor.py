"""Roket motoru: RASP .eng dosyası okuma, itki ve kütle hesabı.

.eng formatı (OpenRocket / thrustcurve.org ile aynı):
    ; yorum satırları
    AD  çap[mm]  uzunluk[mm]  gecikmeler  yakıt_kütlesi[kg]  toplam_kütle[kg]  üretici
    t1 F1
    t2 F2
    ...
    tn 0
"""
import math
import numpy as np


class Motor:
    def __init__(self, name, t, F, prop_mass, total_mass, diameter_mm=None, length_mm=None):
        t = np.asarray(t, float)
        F = np.asarray(F, float)
        if t[0] > 0:  # eğri 0 anından başlamıyorsa (0, 0) ekle
            t = np.insert(t, 0, 0.0)
            F = np.insert(F, 0, 0.0)
        self.name = name
        self.t, self.F = t, F
        self.prop_mass = float(prop_mass)
        self.total_mass = float(total_mass)
        self.diameter_mm, self.length_mm = diameter_mm, length_mm

        # Kümülatif impuls (yamuk integrali); yakıt, harcanan impulsla orantılı yanar
        dI = 0.5 * (F[1:] + F[:-1]) * np.diff(t)
        self._I = np.concatenate([[0.0], np.cumsum(dI)])
        self.total_impulse = float(self._I[-1])
        self.burn_time = float(t[-1])

    @classmethod
    def from_eng(cls, path):
        with open(path, encoding="utf-8", errors="ignore") as f:
            lines = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith(";")]
        head = lines[0].split()
        name, dia, length = head[0], float(head[1]), float(head[2])
        prop, total = float(head[4]), float(head[5])
        pts = [tuple(map(float, ln.split()[:2])) for ln in lines[1:]]
        t, F = zip(*pts)
        return cls(name, t, F, prop, total, dia, length)

    def thrust(self, t):
        return float(np.interp(t, self.t, self.F, left=0.0, right=0.0))

    def mass(self, t):
        """Motorun anlık toplam kütlesi (gövde + kalan yakıt) [kg]."""
        I = float(np.interp(t, self.t, self._I, left=0.0, right=self.total_impulse))
        return self.total_mass - self.prop_mass * I / self.total_impulse

    @property
    def avg_thrust(self):
        return self.total_impulse / self.burn_time

    @property
    def impulse_class(self):
        """NAR/TRA sınıfı: A = 1.26-2.5 Ns, her harf bir öncekinin 2 katı."""
        n = max(0, math.ceil(math.log2(self.total_impulse / 2.5)))
        return chr(ord("A") + n)

    @property
    def isp(self):
        return self.total_impulse / (self.prop_mass * 9.80665)

    def summary(self):
        return (f"{self.name}: {self.impulse_class} sınıfı, I={self.total_impulse:.0f} Ns, "
                f"yanma={self.burn_time:.2f} s, ort. itki={self.avg_thrust:.0f} N, "
                f"maks itki={self.F.max():.0f} N, Isp={self.isp:.0f} s")
