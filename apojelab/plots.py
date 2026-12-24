"""Uçuş grafikleri ve olay işaretleri."""
import matplotlib.pyplot as plt
OLAYLAR = [("rail_exit", "Ray çıkışı", "tab:gray"), ("burnout", "Yanma sonu", "tab:orange"),
           ("apogee", "Apoje", "tab:red"), ("drogue", "Sürüklenme p. + görev yükü ayrılması", "tab:green"),
           ("main", "Ana paraşüt", "tab:purple"), ("landing", "İniş", "black")]

def _olay_noktasi(res, anahtar):
    """Olayın t, irtifa, hız değerleri (kayıtlı veriden)."""
    d, e = res.data, res.events
    if anahtar not in e: return None
    t = e[anahtar]["t"]
    i = min(int(abs(d["t"] - t).argmin()), len(d["t"]) - 1)
    return t, d["z"][i], d["v"][i], d["x"][i]

def ciz(res, rocket, motor):
    d = res.data
    fig, ax = plt.subplots(2, 2, figsize=(12, 8))
    ax[0,0].plot(d["t"], d["z"], color="tab:blue"); ax[0,0].set(xlabel="t [s]", ylabel="İrtifa [m]", title="İrtifa")
    ax[0,1].plot(d["t"], d["v"], color="tab:blue"); ax[0,1].set(xlabel="t [s]", ylabel="Hız [m/s]", title="Hız")
    m = d["t"] < 15
    ax[1,0].plot(d["t"][m], d["acc"][m]/9.80665); ax[1,0].set(xlabel="t [s]", ylabel="İvme [g]", title="İvme (ilk 15 s)")
    ax[1,1].plot(d["x"], d["z"], color="tab:blue"); ax[1,1].set(xlabel="Yatay [m] (+ = rüzgâr altı)", ylabel="İrtifa [m]", title="Yörünge")
    for anahtar, ad, renk in OLAYLAR:
        p = _olay_noktasi(res, anahtar)
        if p is None: continue
        t, z, v, x = p
        ax[0,0].plot(t, z, "o", color=renk, ms=8, label=ad)
        ax[0,1].plot(t, v, "o", color=renk, ms=8)
        ax[1,1].plot(x, z, "o", color=renk, ms=8)
    ax[0,0].legend(fontsize=8, loc="upper right")
    for a in ax.flat: a.grid(alpha=.3)
    fig.suptitle(f"{rocket.name} + {motor.name} | apoje {res.events['apogee']['z']:.0f} m")
    fig.tight_layout(); plt.show()
