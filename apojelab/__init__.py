"""ApojeLab: roket uçuş simülasyonu ve apoje tahmini."""
from pathlib import Path
from .atmosphere import isa
from .motor import Motor
from .rocket import Rocket, Environment
from .sim3dof import simulate, PHASE_NAMES
from .sim6dof import simulate6
from .stability import Geometry, cp, cg_curve, static_margin
from .plots import OLAYLAR, ciz, _olay_noktasi
from .ork import load_ork, to_settings, mass_check, motor_from_sim
from .calibrate import calibrate_cd
from . import thrustcurve

__version__ = "0.8.0"


def motor_path(name):
    """Paketle gelen motor dosyasının yolu (ör. 'Teknofest26_M1850_Rev1.eng')."""
    return str(Path(__file__).parent / "data" / name)
