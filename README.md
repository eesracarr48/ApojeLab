<p align="center">
  <img src="docs/banner.png" alt="ApojeLab — Rocket flight simulation & apogee prediction" width="100%">
</p>

# ApojeLab

**Roket uçuş simülasyonu ve apoje tahmini** — TEKNOFEST sınıfı (orta/yüksek irtifa) roketler için Python tabanlı, tarayıcıda çalışan bir analiz aracı.

*Rocket flight simulation & apogee prediction for TEKNOFEST-class rockets. "Apoje" is Turkish for apogee.*

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/eesracarr48/ApojeLab/blob/main/notebooks/ApojeLab.ipynb)

Kurulum gerekmez: rozete tıkla, **Çalışma zamanı → Tümünü çalıştır**. Kendi roketin için yalnızca ⚙️ **AYARLAR** formunu OpenRocket değerleriyle doldur.

---

## Ne yapıyor?

| Modül | İçerik |
|---|---|
| **Uçuş simülasyonu** (3-DOF) | Ray → itki → süzülme → sürüklenme paraşütü → ana paraşüt → iniş. ISA atmosferi (sıcaklık sapmalı), `.eng` itki eğrisi, yanan yakıtla değişen kütle, rüzgâr, RK4 entegrasyonu |
| **Şartname kontrolü** | Asgari irtifa, ray çıkış hızı, paraşüt iniş hızları, görev yükü iniş hızı; ✅/❌ olarak (TEKNOFEST 2026 değerleri varsayılan, formdan değiştirilebilir) |
| **Stabilite** | Barrowman yöntemiyle basınç merkezi, statik marjin, yakıt yandıkça CG kayması ve uçuş boyunca stabilite |
| **Monte Carlo** | Rüzgâr, sıcaklık, Cd, itki, kütle ve paraşüt belirsizlikleriyle yüzlerce uçuş: apoje dağılımı, **hedef irtifa beyanı önerisi** (±%15 bandı), şartnameye uygunluk yüzdeleri, hassasiyet analizi |
| **Hava taraması** | Rüzgâr × sıcaklık ızgarasında apoje ve iniş noktası |
| **İki hesap modu** | *Gerçek uçuş* (görev yükü ayrılır) ve *OpenRocket gibi* (tek kademeli tasarımda görev yükü rokette kalır), ayrı ayrı veya yan yana |

## Doğrulama

| Test | Sonuç |
|---|---|
| ISA yoğunluğu (0, 5, 11 km) | Tablo değerlerinden < %0.1 |
| Sürüklemesiz düşey uçuş, analitik apoje | Fark %0.03 |
| Bir TEKNOFEST A2 roketi vs OpenRocket *(takım verisi yayımlanmadı)* | Apoje %0.0, maks. hız +%0.7, ray çıkış hızı −%1.2, uçuş süresi +%0.1 (OpenRocket modu), CP +%1.5 |
| SBT-Demo (bu repodaki kurgusal roket) vs OpenRocket | *Eklenecek* |

Cd, OpenRocket apojesine göre kalibre edilir; maks. hız, apojeye varış süresi ve iniş süresi bu kalibrasyondan bağımsız kontrollerdir.

## Yerelde kullanım

```bash
pip install git+https://github.com/eesracarr48/ApojeLab.git
python tests/test_validation.py
```

```python
from apojelab import Motor, Rocket, Environment, simulate, motor_path
motor = Motor.from_eng(motor_path("Teknofest26_M1850_Rev1.eng"))
rocket = Rocket("SBT-Demo", dry_mass=18.0, diameter=0.12, cd=0.45,
                drogue_cda=0.8*3.1416*1.50**2/4, main_cda=0.8*3.1416*2.70**2/4, main_deploy_alt=500)
env = Environment(launch_alt=970, rail_length=6, rail_angle_deg=5, wind_ref=6, wind_exp=0)
print(simulate(rocket, motor, env, dt=0.01, dt_descent=0.05).summary())
```

## Yapı

```
apojelab/
  atmosphere.py   ISA modeli (0–20 km, sıcaklık sapması)
  motor.py        .eng okuma, itki, kütle, impuls sınıfı
  rocket.py       Roket, paraşütler, görev yükü, fırlatma ortamı
  sim3dof.py      Uçuş fazları ve RK4 entegrasyonu
  stability.py    Barrowman CP, CG kayması, statik marjin
  plots.py        Grafikler
  data/           Motor itki eğrileri
notebooks/ApojeLab.ipynb   Form tabanlı Colab arayüzü
tests/                     Doğrulama testleri
```

## Varsayımlar ve sınırlar

- **3-DOF, 2 boyutlu**: roket her an hava-göreli hıza hizalı kabul edilir (anlık weathercocking); yan rüzgâr yok, iniş dağılımı tek doğrultuda.
- Cd sabit veya Mach tablosu olarak girilir; transonik bölgede dikkatli kullanılmalı.
- Barrowman gövde kaldırmasını ihmal eder (CP'yi OpenRocket'a göre ~%1–2 geride bulur).
- Paraşütler anında açılır.

## Yol haritası

- [x] 3-DOF uçuş, şartname kontrolü
- [x] Barrowman stabilite
- [x] Monte Carlo ve hava taraması
- [ ] 6-DOF dinamik (gerçek weathercocking, yan rüzgâr, iniş elipsi)
- [ ] TVC / aktif kontrol simülasyonu
- [ ] OpenRocket `.ork` dosyasından otomatik veri okuma

## Kaynaklar

- J. Barrowman, *The Practical Calculation of the Aerodynamic Characteristics of Slender Finned Vehicles*, 1967.
- TEKNOFEST 2026 Roket Yarışması Şartnamesi (fırlatma şartları, şartname limitleri).
- `apojelab/data/Teknofest26_M1850_Rev1.eng`: TEKNOFEST Roket Yarışması için yayımlanan M1850 motor itki eğrisi. Hakları TEKNOFEST Roket Yarışması Komitesi'ne aittir; burada yalnızca örnek olarak kullanılmıştır.

## Lisans ve yazar

© 2026 Esra Acar — **Tüm hakları saklıdır.** Kodu incelemek ve Colab not defterini denemek serbesttir; kopyalamak, değiştirmek veya başka projelerde kullanmak için yazılı izin gerekir (bkz. `LICENSE`). Motor verisi TEKNOFEST'e aittir.

**Esra Acar** — Uçak Mühendisliği, Sivas Bilim ve Teknoloji Üniversitesi
