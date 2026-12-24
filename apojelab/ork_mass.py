"""OpenRocket bileşen kütlelerinin malzeme ve geometriden hesabı (override yoksa).

OpenRocket'ın kütle modelini sadeleştirerek izler: hacim × yoğunluk (bulk), alan × yüzey
yoğunluğu (paraşüt kumaşı), uzunluk × çizgisel yoğunluk (ip, şok kordonu), kütle bileşeni
için girilen kütle. Bileşen override'ları (kütle ve CG) her seviyede uygulanır.
"""
from __future__ import annotations

import math

_SKIP = {"motormount", "subcomponents"}


def _num(el, tag, default=0.0, auto=None):
    t = el.find(tag)
    if t is None or t.text is None:
        return default
    txt = t.text.strip()
    if txt.startswith("auto"):
        rest = txt[4:].strip()
        return float(rest) if rest else (auto if auto is not None else default)
    try:
        return float(txt)
    except ValueError:
        return default


def _density(el, tag="material"):
    m = el.find(tag)
    return float(m.get("density")) if m is not None and m.get("density") else 0.0


def _offset(el):
    ao = el.find("axialoffset")
    if ao is None:
        ao = el.find("position")
    if ao is None:
        return "top", 0.0
    return (ao.get("method") or ao.get("type") or "top"), float(ao.text or 0)


def _top(el, p_start, p_len, own_len):
    method, off = _offset(el)
    if method == "top":
        return p_start + off
    if method == "bottom":
        return p_start + p_len - own_len + off
    if method == "middle":
        return p_start + (p_len - own_len) / 2 + off
    return off


def fin_points(el):
    """Kanatçık planform noktaları ((x, y), ...) — kök ön kenarından, kök y=0."""
    if el.tag == "ellipticalfinset":
        from .stability import elliptic_planform
        return list(elliptic_planform(_num(el, "rootchord"), _num(el, "height")))
    fp = el.find("finpoints")
    pts = [(float(p.get("x")), float(p.get("y"))) for p in (fp.findall("point") if fp is not None else [])]
    return pts


def _nose_shell(el):
    """Burun konisi kabuğu + omuz: (kütle, ön uçtan CG)."""
    L = _num(el, "length"); R = _num(el, "aftradius", auto=0.0); t = _num(el, "thickness")
    rho = _density(el); shape = (el.findtext("shape") or "ogive").strip(); k = _num(el, "shapeparameter", 1.0)

    def r(x):
        u = x / L
        if shape == "conical":
            return R * u
        if shape == "power":
            return R * u ** k
        if shape == "parabolic":
            return R * (2 * u - k * u * u) / (2 - k)
        if shape == "ellipsoid":
            return R * math.sqrt(max(0.0, 1 - (1 - u) ** 2))
        if shape == "haack":
            th = math.acos(1 - 2 * u)
            return R * math.sqrt(max(0.0, th - math.sin(2 * th) / 2 + k * math.sin(th) ** 3) / math.pi)
        # ogive (k=1 teğet ogive)
        rho_o = (R * R + L * L) / (2 * R) if k >= 1 else (R * R + (L / max(k, 1e-6)) ** 2) / (2 * R)
        return math.sqrt(max(0.0, rho_o ** 2 - (L - x) ** 2)) + R - rho_o

    n = 400; m = mx = 0.0
    for i in range(n):
        x0, x1 = L * i / n, L * (i + 1) / n
        r0, r1 = r(x0), r(x1)
        ds = math.hypot(x1 - x0, r1 - r0)
        rm = (r0 + r1) / 2
        # kabuk: yüzey alanı × kalınlık (dolu ise tam kesit)
        dv = math.pi * rm * rm * (x1 - x0) if t >= rm else 2 * math.pi * (rm - t / 2) * ds * t
        m += dv * rho; mx += dv * rho * (x0 + x1) / 2
    sl = _num(el, "aftshoulderlength"); sr = _num(el, "aftshoulderradius"); st = _num(el, "aftshoulderthickness")
    if sl > 0 and sr > 0:
        v = math.pi * (sr ** 2 - max(sr - st, 0) ** 2) * sl
        if (el.findtext("aftshouldercapped") or "").strip() == "true":
            v += math.pi * max(sr - st, 0) ** 2 * st
        m += v * rho; mx += v * rho * (L + sl / 2)
    return m, (mx / m if m else 0.0)


def _own(el, inner_r):
    """Bileşenin kendi kütlesi, uzunluğu ve kendi önünden CG'si."""
    tag = el.tag
    L = _num(el, "length")
    if tag == "nosecone":
        m, cg = _nose_shell(el)
        return m, L, cg
    if tag in ("bodytube", "innertube", "tubecoupler", "engineblock"):
        ro = _num(el, "radius" if tag == "bodytube" else "outerradius", auto=inner_r)
        if tag == "bodytube":
            ro = _num(el, "radius", auto=inner_r)
        t = _num(el, "thickness")
        ri = max(ro - t, 0.0)
        return math.pi * (ro ** 2 - ri ** 2) * L * _density(el), L, L / 2
    if tag in ("bulkhead", "centeringring"):
        ro = _num(el, "outerradius", auto=inner_r)
        ri = _num(el, "innerradius", auto=0.0) if tag == "centeringring" else 0.0
        n = _num(el, "instancecount", 1)
        return n * math.pi * (ro ** 2 - ri ** 2) * L * _density(el), L, L / 2
    if tag == "trapezoidfinset":
        n = _num(el, "fincount", 3); cr = _num(el, "rootchord"); ct = _num(el, "tipchord")
        s = _num(el, "height"); sw = _num(el, "sweeplength"); t = _num(el, "thickness")
        area = (cr + ct) / 2 * s
        # trapez alan merkezi (kök ön ucundan)
        xc = (cr * cr + cr * ct + ct * ct + sw * (cr + 2 * ct)) / (3 * (cr + ct)) if cr + ct else 0
        tab = _num(el, "tabheight") * _num(el, "tablength")
        m = n * (area + tab) * t * _density(el)
        return m, cr, xc
    if tag in ("freeformfinset", "ellipticalfinset"):
        pts = fin_points(el)
        n = _num(el, "fincount", 3); t = _num(el, "thickness")
        A = mx = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):   # çokgen alanı ve alan merkezi (x)
            cr = x1 * y2 - x2 * y1
            A += cr / 2; mx += (x1 + x2) * cr / 6
        A = abs(A); xc = abs(mx) / A if A else 0.0
        tab = _num(el, "tabheight") * _num(el, "tablength")
        root = max(x for x, y in pts if abs(y) < 1e-9) if pts else 0.0
        return n * (A + tab) * t * _density(el), root, xc
    if tag == "tubefinset":
        n = _num(el, "fincount", 6); t = _num(el, "thickness")
        # "auto" yarıçap: komşu tüpler birbirine değer (OpenRocket kuralı)
        sn = math.sin(math.pi / n) if n > 1 else 1.0
        ro = _num(el, "radius", auto=inner_r * sn / (1 - sn) if n > 2 else inner_r)
        return n * math.pi * (ro ** 2 - max(ro - t, 0) ** 2) * L * _density(el), L, L / 2
    if tag == "parachute":
        d = _num(el, "diameter"); pl = _num(el, "packedlength")
        m = math.pi * d * d / 4 * _density(el) + _num(el, "linecount") * _num(el, "linelength") * _density(el, "linematerial")
        return m, pl, pl / 2
    if tag == "streamer":
        pl = _num(el, "packedlength")
        return _num(el, "striplength") * _num(el, "stripwidth") * _density(el), pl, pl / 2
    if tag == "shockcord":
        pl = _num(el, "packedlength")
        return _num(el, "cordlength") * _density(el), pl, pl / 2
    if tag == "masscomponent":
        pl = _num(el, "packedlength", _num(el, "length"))
        return _num(el, "mass"), pl, pl / 2
    if tag == "railbutton":
        od, idd = _num(el, "outerdiameter"), _num(el, "innerdiameter")
        h, bh, fh = _num(el, "height"), _num(el, "baseheight"), _num(el, "flangeheight")
        v = math.pi / 4 * (od * od * (bh + fh) + idd * idd * max(h - bh - fh, 0))
        return _num(el, "instancecount", 1) * v * _density(el), 0.0, 0.0
    if tag == "launchlug":
        ro = _num(el, "radius"); t = _num(el, "thickness")
        return math.pi * (ro ** 2 - max(ro - t, 0) ** 2) * L * _density(el), L, L / 2
    if tag == "transition":
        r1 = _num(el, "foreradius", auto=inner_r); r2 = _num(el, "aftradius", auto=inner_r); t = _num(el, "thickness")
        rm = (r1 + r2) / 2
        return 2 * math.pi * rm * t * math.hypot(L, r2 - r1) * _density(el), L, L / 2
    return 0.0, L, L / 2


def component_masses(stage, out=None, x0=0.0, r_start=None, state=None):
    """Aşamadaki tüm bileşenler: [ad, kütle kg, CG m (burun ucundan), xml öğesi, ön uç m, uzunluk m]."""
    out = [] if out is None else out

    def walk(el, p_start, p_len, inner_r, x_seq=None):
        m, L, cgl = _own(el, inner_r)
        top = x_seq if x_seq is not None else _top(el, p_start, p_len, L)
        om = el.find("overridemass")
        sub_override = (el.findtext("overridesubcomponentsmass") or "false").strip() == "true"
        if om is not None and om.text:
            m = float(om.text)
        oc = el.find("overridecg")
        cg = top + (float(oc.text) if oc is not None and oc.text else cgl)
        entry_index = len(out)
        out.append([el.findtext("name") or el.tag, m, cg, el, top, L])
        # alt bileşenlerin parent iç yarıçapı
        if el.tag == "bodytube":
            r_in = _num(el, "radius", auto=inner_r) - _num(el, "thickness")
        elif el.tag in ("innertube", "tubecoupler"):
            r_in = _num(el, "outerradius", auto=inner_r) - _num(el, "thickness")
        elif el.tag == "nosecone":
            r_in = _num(el, "aftradius", auto=inner_r) - _num(el, "thickness")
        else:
            r_in = inner_r
        sub = el.find("subcomponents")
        children = []
        if sub is not None:
            for c in sub:
                if c.tag in _SKIP:
                    continue
                children.append(walk(c, top, L, r_in))
        if sub_override and om is not None:
            # bu bileşen ve altındakiler toplamı override değerine eşit
            for i in range(entry_index + 1, len(out)):
                out[i][1] = 0.0
        return top

    x = x0
    sub = stage.find("subcomponents")
    r_prev = r_start
    for c in sub:
        L = _num(c, "length")
        r_auto = r_prev if r_prev is not None else 0.0
        walk(c, 0.0, 0.0, r_auto, x_seq=x)
        if c.tag == "nosecone":
            r_prev = _num(c, "aftradius", auto=r_auto)
        elif c.tag == "bodytube":
            r_prev = _num(c, "radius", auto=r_auto)
        x += L
    if state is not None:          # çok kademeli: sonraki kademe buradan devam eder
        state.update(x=x, r=r_prev)
    return out
