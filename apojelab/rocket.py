"""Roket ve fırlatma ortamı tanımları."""
from dataclasses import dataclass, field
import math
import numpy as np


@dataclass
class Rocket:
    name: str
    dry_mass: float            # motor HARİÇ kuru kütle [kg]
    diameter: float            # gövde çapı [m] (referans alanı için)
    cd: object = 0.45          # sabit Cd veya [(Mach, Cd), ...] tablosu
    drogue_cda: float = 0.0    # sürüklenme paraşütü Cd*A [m^2] (0 = yok)
    main_cda: float = 0.0      # ana paraşüt Cd*A [m^2] (0 = yok)
    main_deploy_alt: float = 300.0  # ana paraşüt açılma irtifası, rampaya göre [m]
    drogue_delay: float = 0.0  # sürüklenme paraşütü apojeden kaç s sonra açılır
    payload_mass: float = 0.0  # görev yükü kütlesi [kg]
    payload_chute_cda: float = 0.0   # görev yükü paraşütü Cd*A [m^2]
    payload_chute_delay: float = 0.0 # görev paraşütü apojeden kaç s sonra açılır
    payload_separates: bool = True   # True: gerçek senaryo (görev yükü ayrılır)
                                     # False: OpenRocket gibi (görev yükü + paraşütü rokette kalır)

    @property
    def ref_area(self):
        return math.pi * self.diameter ** 2 / 4

    def cd_scaled(self, k):
        """Cd'nin k katı (sabit ya da Mach tablosu)."""
        if isinstance(self.cd, (int, float)):
            return float(self.cd) * k
        return [(m, c * k) for m, c in self.cd]

    def cd_at(self, mach):
        if isinstance(self.cd, (int, float)):
            return float(self.cd)
        m, c = zip(*self.cd)
        return float(np.interp(mach, m, c))


@dataclass
class Environment:
    launch_alt: float = 0.0      # rampa deniz seviyesi irtifası [m]
    rail_length: float = 5.0     # rampa ray uzunluğu [m]
    rail_angle_deg: float = 5.0  # düşeyden eğim [derece], +x yönüne (rüzgâr altı)
    wind_ref: float = 0.0        # 10 m'deki rüzgâr hızı [m/s], +x yönüne esen
    wind_exp: float = 1 / 7      # rüzgâr profili üs yasası (0 = her irtifada sabit, OpenRocket gibi)
    temp_offset: float = 0.0     # ISA'ya göre sıcaklık farkı [°C], ör. sıcak yaz günü +15

    def wind(self, z):
        """Yerden yüksekliğe göre yatay rüzgâr [m/s] (üs yasası profili)."""
        return self.wind_ref * (max(z, 2.0) / 10.0) ** self.wind_exp
