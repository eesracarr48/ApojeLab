<p align="center">
  <img src="docs/banner.png" alt="ApojeLab — Rocket flight simulation & apogee prediction" width="100%">
</p>

# ApojeLab

**Roket uçuş simülasyonu ve apoje tahmini** — TEKNOFEST sınıfı (orta/yüksek irtifa) roketler için 3-DOF ve 6-DOF, Python tabanlı, tarayıcıda çalışan bir analiz aracı.

*Rocket flight simulation & apogee prediction for TEKNOFEST-class rockets. "Apoje" is Turkish for apogee.*

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/eesracarr48/ApojeLab/blob/main/notebooks/ApojeLab.ipynb)

Kurulum gerekmez: rozete tıkla, **Çalışma zamanı → Tümünü çalıştır**. Kendi roketin için yalnızca ⚙️ **AYARLAR** formunu OpenRocket değerleriyle doldur.

---

## Ne yapıyor?

| Modül | İçerik |
|---|---|
| **Uçuş simülasyonu: 3-DOF** | Ray → itki → süzülme → sürüklenme paraşütü → ana paraşüt → iniş. ISA atmosferi (sıcaklık sapmalı), `.eng` itki eğrisi, yanan yakıtla değişen kütle, rüzgâr, RK4 entegrasyonu |
| **Uçuş simülasyonu: 6-DOF** | Kuaterniyonla yönelim, CP'ye etki eden normal kuvvet, Barrowman aerodinamik sönümleme ve jet sönümlemesi, yakıtla değişen kütle/CG/atalet. Gerçekçi rüzgâra dönme, yan rüzgâr ve **2 boyutlu iniş elipsi** |
| **Şartname kontrolü** | Asgari irtifa, ray çıkış hızı, paraşüt iniş hızları, görev yükü iniş hızı; ✅/❌ olarak (TEKNOFEST 2026 değerleri varsayılan, formdan değiştirilebilir) |
| **Stabilite** | Barrowman yöntemiyle basınç merkezi (trapez, eliptik ve serbest biçimli kanatçık), statik marjin, yakıt yandıkça CG kayması ve uçuş boyunca stabilite |
| **Monte Carlo** | Rüzgâr, sıcaklık, Cd, itki, kütle ve paraşüt belirsizlikleriyle yüzlerce uçuş: apoje dağılımı, **hedef irtifa beyanı önerisi** (±%15 bandı), şartnameye uygunluk yüzdeleri, hassasiyet analizi |
| **Motorlar** | TEKNOFEST M1850 pakette hazır; herhangi bir `.eng` (RASP) ya da `.rse` (RockSim) dosyası yüklenebilir; ticari motorlar **thrustcurve.org'dan adıyla** (ör. *Cesaroni L1115*) ya da `.ork` dosyasındaki motor adından otomatik indirilir |
| **Hava taraması** | Rüzgâr × sıcaklık ızgarasında apoje ve iniş noktası |
| **OpenRocket `.ork` içe aktarma** | Tasarım (burun, gövde, kanatçık, motor yuvası, sürüklenme/ana/görev yükü paraşütleri, görev yükü), atış koşulları ve OpenRocket sonuçları dosyadan okunur. Kütle ve CG override yoksa **bileşenlerin malzeme ve geometrisinden hesaplanır** (50 bileşenli bir TEKNOFEST A2 roketinde kalkış kütlesi +%0.01, CG aynı). Birden fazla motor konfigürasyonunda her simülasyon kendi motoruyla okunur; motorsuz üst kademe ayrılan görev yükü olarak modellenir. Kayıtlı simülasyondan OpenRocket'ın atım barutu açılma anı, 0,3 Mach CP/stabilitesi, atalet momenti ve itki eğrisi de okunur. OpenRocket'ın **Mach'a göre Cd eğrisi** kayıtlı simülasyondan okunur ve doğrudan kullanılır (kalibrasyon gerekmez); elle değer girenler Mach–Cd tablosunu `0.1:0.38, 0.5:0.40, 0.8:0.46` biçiminde yazabilir; ikisi de yoksa Cd, OpenRocket apojesine göre **otomatik kalibre** edilebilir. Trapez, eliptik ve serbest biçimli kanatçıklar tam desteklenir (CP ve 6-DOF gerçek planformla); tüp kanatçıklarda kütle hesaplanır, aerodinamik için 3-DOF kullanılır |
| **İki hesap modu** | *Gerçek uçuş* (görev yükü ayrılır) ve *OpenRocket gibi* (tek kademeli tasarımda görev yükü rokette kalır), ayrı ayrı veya yan yana |

## Doğrulama

| Test | Sonuç |
|---|---|
| ISA yoğunluğu (0, 5, 11 km) | Tablo değerlerinden < %0.1 |
| Sürüklemesiz düşey uçuş, analitik apoje | Fark %0.03 |
| 6-DOF ↔ 3-DOF, rüzgârsız düşey uçuş | Apoje farkı %0.1 |
| 6-DOF zaman adımı (0.002 / 0.005 s) | Apoje farkı 2 m |
| Bir TEKNOFEST A2 roketi vs OpenRocket *(takım verisi yayımlanmadı)* | 3-DOF: apoje %0.0, maks. hız +%0.7, ray çıkış −%1.2, uçuş süresi +%0.1 · 6-DOF: maks. hız +%0.4, apojeye varış −%0.4 · CP +%1.5 |
| SBT-Demo (bu repodaki kurgusal roket, `apojelab/data/SBT-Demo.ork`) vs OpenRocket 24.12, şartname Şekil 4.3 koşulları | 6-DOF (Cd 0.576): apoje 3159/3159 m, maks. hız +%0.1, ray çıkış −%0.6, apojeye varış −%0.4, uçuş süresi +%0.1, yere çarpma +%0.3, **iniş mesafesi 1494/≈1400 m (+%7)** · 3-DOF (Cd 0.544): hızlar ve süreler %1 içinde, iniş mesafesi 563 m (rüzgâra dönmeyi abartır) · CP 177.6/178 cm (−%0.2), stabilite 2.02/2.06 cal |
| OpenRocket örnek tasarımları (tüp kanatçık, 6 motorlu kümeli model, iki kademeli görev yükü) + bir TEKNOFEST A2 roketi, **kalibrasyonsuz**, .ork'tan Mach–Cd eğrisi ve itki verisiyle | 6-DOF apoje farkı ≤ %0.9 (ses üstü Mach 1.15 dahil), maks. hız ≤ %0.9, ray çıkış ≤ %1.9, uçuş süresi ≤ %3 · kütle ≤ %1.4, CG ≤ 2 mm |

Cd, OpenRocket apojesine göre kalibre edilir; maks. hız, apojeye varış süresi, uçuş süresi ve iniş mesafesi bu kalibrasyondan bağımsız kontrollerdir. Paraşütle iniş sırasındaki sürüklenme 6-DOF'ta OpenRocket'la %1 içinde örtüşür; kalan iniş mesafesi farkı yükselişteki rüzgâra dönmeden gelir.

## Yerelde kullanım

```bash
pip install git+https://github.com/eesracarr48/ApojeLab.git
python tests/test_validation.py
```

```python
from apojelab import Motor, Rocket, Environment, simulate, motor_path
motor = Motor.from_eng(motor_path("Teknofest26_M1850_Rev1.eng"))
rocket = Rocket("SBT-Demo", dry_mass=18.0, diameter=0.12, cd=0.544,
                drogue_cda=0.8*3.1416*1.50**2/4, main_cda=0.8*3.1416*2.70**2/4, main_deploy_alt=500)
env = Environment(launch_alt=970, rail_length=6, rail_angle_deg=5, wind_ref=6, wind_exp=0)
print(simulate(rocket, motor, env, dt=0.01, dt_descent=0.05).summary())
```

## Yapı

```
apojelab/
  atmosphere.py   ISA modeli (0–20 km, sıcaklık sapması)
  motor.py        .eng / .rse okuma, itki, kütle, impuls sınıfı
  thrustcurve.py  thrustcurve.org'dan itki eğrisi indirme
  rocket.py       Roket, paraşütler, görev yükü, fırlatma ortamı
  sim3dof.py      3-DOF uçuş fazları ve RK4 entegrasyonu
  sim6dof.py      6-DOF yükseliş (kuaterniyon) + 3 boyutlu paraşüt inişi
  stability.py    Barrowman CP, CG kayması, statik marjin
  ork.py          OpenRocket .ork okuma
  ork_mass.py     Bileşen kütleleri ve CG (malzeme × geometri)
  calibrate.py    Cd'nin OpenRocket apojesine kalibrasyonu
  plots.py        Grafikler
  data/           Motor itki eğrileri, örnek SBT-Demo.ork
notebooks/ApojeLab.ipynb   Form tabanlı Colab arayüzü
tests/                     Doğrulama testleri
```

## Varsayımlar ve sınırlar

- **3-DOF** 2 boyutludur ve roketin rüzgâra anında döndüğünü kabul eder; bu dönüşü abartır. Gerçekçi iniş noktası ve elips için **6-DOF** kullanılmalı.
- **6-DOF**: yuvarlanma (roll) hareketi yok (kanatçık açısı 0 kabul); paraşütle iniş noktasal kütle olarak hesaplanır; rüzgâr türbülansı yok; atalet momenti verilmezse silindir yaklaşımıyla tahmin edilir.
- Cd sabit veya Mach tablosu olarak girilir; transonik bölgede dikkatli kullanılmalı.
- Barrowman gövde kaldırmasını ihmal eder (CP'yi OpenRocket'a göre ~%1–2 geride bulur).
- Paraşütler anında açılır.

## Yol haritası

- [x] 3-DOF uçuş, şartname kontrolü
- [x] Barrowman stabilite
- [x] Monte Carlo ve hava taraması
- [x] 6-DOF dinamik (gerçekçi rüzgâra dönme, yan rüzgâr, iniş elipsi)
- [ ] TVC / aktif kontrol simülasyonu
- [x] OpenRocket `.ork` dosyasından otomatik veri okuma ve Cd kalibrasyonu
- [x] Mach'a göre Cd (OpenRocket uçuş verisinden)
- [ ] Gövde kaldırma kuvveti (CP'de kalan %1–4 fark)

## Kaynaklar

- J. Barrowman, *The Practical Calculation of the Aerodynamic Characteristics of Slender Finned Vehicles*, 1967.
- TEKNOFEST 2026 Roket Yarışması Şartnamesi (fırlatma şartları, şartname limitleri).
- `apojelab/data/Teknofest26_M1850_Rev1.eng`: TEKNOFEST Roket Yarışması için yayımlanan M1850 motor itki eğrisi. Hakları TEKNOFEST Roket Yarışması Komitesi'ne aittir; burada yalnızca örnek olarak kullanılmıştır.

## Lisans ve yazar

© 2026 Esra Acar — **Tüm hakları saklıdır.** Kodu incelemek ve Colab not defterini denemek serbesttir; kopyalamak, değiştirmek veya başka projelerde kullanmak için yazılı izin gerekir (bkz. `LICENSE`). Motor verisi TEKNOFEST'e aittir.

**Esra Acar** — Uçak Mühendisliği, Sivas Bilim ve Teknoloji Üniversitesi
