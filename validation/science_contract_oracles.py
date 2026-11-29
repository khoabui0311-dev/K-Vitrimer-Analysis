"""Independent synthetic mathematical acceptance oracles for CL-17 and CL-18.

No app imports or production analysis. All observations are artificial decimal
strings, evaluated exactly as rational numbers. Run:
    python validation/science_contract_oracles.py
    python validation/science_contract_oracles.py --json
The output is a candidate acceptance fixture, not a standards or instrument
calibration claim. Owner-approved choices and unapproved proposals are separated
in docs/v2/design/SCIENCE_ORACLES.md.
"""
from __future__ import annotations

import argparse
import json
from math import gcd
from fractions import Fraction as F


def finite(value):
    if isinstance(value, bool):
        raise ValueError("boolean observation")
    try:
        return F(str(value))
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("nonfinite or invalid observation") from exc


def decimal_text(value):
    """Encode the finite decimal fixtures in parser-friendly decimal notation."""
    f = F(value)
    denominator = f.denominator
    power = 0
    while denominator != 1 and power < 40:
        denominator //= gcd(denominator, 10)
        power += 1
    if denominator != 1:
        raise ValueError("fixture not a finite decimal")
    scaled = abs(f.numerator) * 10**power // f.denominator
    digits = str(scaled).zfill(power+1)
    return ("-" if f<0 else "") + (digits[:-power]+"."+digits[-power:] if power else digits)


def rows(window, size, minimum):
    lo, hi = window
    if (type(lo) is not int or type(hi) is not int
            or not 0 <= lo <= hi < size or hi - lo + 1 < minimum):
        raise ValueError("invalid row range")
    return lo, hi


def linear_fit(x, y):
    mx, my = sum(x)/len(x), sum(y)/len(y)
    s = sum((a-mx)*(b-my) for a,b in zip(x,y))/sum((a-mx)**2 for a in x)
    return s, my-s*mx


def unique_interior(values, *, relative_tolerance, minimize):
    tol = finite(relative_tolerance)
    if not 0 <= tol < 1:
        raise ValueError("invalid tie tolerance")
    best = (min if minimize else max)(values)
    ties = [i for i,v in enumerate(values) if abs(v-best) <= tol*max(abs(v),abs(best))]
    if len(ties) != 1 or ties[0] in (0,len(values)-1):
        raise ValueError("nonunique or edge extremum")
    return ties[0], best


def tangent_onset(t, mass, gas, baseline, dtg_window, *, relative_tolerance, unit, mass_unit, instrument_entered_mass_mg=None):
    """Operational candidate: tangent at observed unique negative DTG minimum.

    A conservative onset must lie between the end of its pre-loss baseline and
    the selected DTG point. The whole span, including the intervening gap, must
    have one gas and strictly increasing temperature. Exact rational arithmetic
    uses local slopes, mathematically equivalent to the unequal-grid stencil.
    """
    if unit not in ("C","K"):
        raise ValueError("explicit temperature unit required")
    if mass_unit not in ("mg","percent"):
        raise ValueError("explicit mass unit required")
    if mass_unit=="percent" and (instrument_entered_mass_mg is None or finite(instrument_entered_mass_mg)<=0):
        raise ValueError("percentage requires explicit positive instrument-entered mass reference")
    if instrument_entered_mass_mg is not None and finite(instrument_entered_mass_mg)<=0:
        raise ValueError("invalid mass reference")
    x = [finite(v)-(F("273.15") if unit=="K" else 0) for v in t]
    y = [finite(v) for v in mass]
    if len(x)!=len(y) or len(x)!=len(gas) or any(v<0 for v in y):
        raise ValueError("inconsistent or negative mass")
    a,b = rows(baseline,len(x),4)
    c,d = rows(dtg_window,len(x),5)
    if b>=c:
        raise ValueError("overlapping baseline and DTG window")
    if any(x[j+1]<=x[j] for j in range(a,d)) or len(set(gas[a:d+1]))!=1 or not gas[a]:
        raise ValueError("not one strictly increasing heating pass and gas")
    gradient=[]
    for j in range(c+1,d):
        h1,h2=x[j]-x[j-1],x[j+1]-x[j]
        gradient.append((h2*(y[j]-y[j-1])/h1+h1*(y[j+1]-y[j])/h2)/(h1+h2))
    k,slope=unique_interior(gradient,relative_tolerance=relative_tolerance,minimize=True)
    peak=c+1+k
    mb,bb=linear_fit(x[a:b+1],y[a:b+1])
    if not slope<min(F(0),mb):
        raise ValueError("tangent is not a mass-loss slope steeper than baseline")
    bt=y[peak]-slope*x[peak]
    onset=(bt-bb)/(mb-slope)
    if not x[b]<onset<x[peak]:
        raise ValueError("onset outside baseline-end to peak interval")
    return {"onset_c":onset,"peak_temperature_c":x[peak],"dtg_at_peak":slope,
            "peak_row":peak,"baseline_slope":mb,"baseline_intercept":bb,
            "tangent_intercept":bt}


def ftir_band(x, signal, anchors, band, *, signal_type, axis_unit, relative_tolerance):
    """Operational two-point linear baseline / signed trapezoid band proposal.

    Absorbance peak and transmittance dip remain different definitions. Do not
    convert signal units. Ascending and descending original row order are
    accepted; integration uses positive absolute wavenumber widths.
    """
    direction={"absorbance":1,"transmittance_fraction":-1,"transmittance_percent":-1}
    if axis_unit!="cm^-1":
        raise ValueError("explicit wavenumber unit required")
    if signal_type not in direction:
        raise ValueError("explicit signal type required")
    x,y=[finite(v) for v in x],[finite(v) for v in signal]
    if len(x)!=len(y) or any(v<=0 for v in x):
        raise ValueError("invalid wavenumber/value")
    if signal_type=="transmittance_fraction" and any(not 0<=v<=1 for v in y):
        raise ValueError("fractional transmittance outside 0..1")
    if signal_type=="transmittance_percent" and any(not 0<=v<=100 for v in y):
        raise ValueError("percent transmittance outside 0..100")
    if not (all(b>a for a,b in zip(x,x[1:])) or all(b<a for a,b in zip(x,x[1:]))):
        raise ValueError("wavenumber axis not strictly monotonic")
    a,b=rows(anchors,len(x),2)
    c,d=rows(band,len(x),3)
    if not a<=c<d<=b:
        raise ValueError("anchors must bracket entire band")
    slope=(y[b]-y[a])/(x[b]-x[a])
    corrected=[direction[signal_type]*(y[i]-(y[a]+slope*(x[i]-x[a]))) for i in range(c,d+1)]
    k,height=unique_interior(corrected,relative_tolerance=relative_tolerance,minimize=False)
    if height<=0:
        raise ValueError("no positive baseline-corrected feature")
    area=sum((u+v)*abs(x[j+1]-x[j])/2 for j,(u,v) in enumerate(zip(corrected,corrected[1:]),c))
    return {"peak_wavenumber_cm_inv":x[c+k],"peak_row":c+k,"height":height,
            "signed_area":area,"has_negative_residual":any(v<0 for v in corrected),
            "baseline_slope":slope}


def jsonable(value):
    if isinstance(value,F):
        return str(value)
    if isinstance(value,dict):
        return {k:jsonable(v) for k,v in value.items()}
    return value


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    # Synthetic CL-11 v2 canonical main values, unrelated to private research.
    t=list(range(100,541,20))
    mass=["10","9.99","9.98","9.97","9.96","9.95","9.94","9.93","9.92","9.91",
          "9.90","9.89","9.88","9.60","8.55","7.45","6.50","6.30","6.20","6.15",
          "6.14","6.135","6.130"]
    gas=["N2"]*len(t)
    base={"t":t,"mass":mass,"gas":gas,"baseline":[0,11],"dtg_window":[12,21],
          "relative_tolerance":"0.000000001","unit":"C","mass_unit":"mg"}
    x=[1000,1005,1010,1018,1030,1040,1050]
    bumps=list(map(F,["0","0","0.2","0.5","0.2","0","0"]))
    absorb=[decimal_text(F("0.1")+F("0.0002")*(v-1000)+h) for v,h in zip(x,bumps)]
    band={"x":x,"signal":absorb,"anchors":[0,6],"band":[1,5],
          "signal_type":"absorbance","axis_unit":"cm^-1","relative_tolerance":"0.000000001"}
    result={}
    def case(name,fn,params,expected=None):
        if expected is None:
            try:
                fn(**params)
            except ValueError as e:
                result[name]={"input":params,"valid":False,"refusal":str(e)}
            else:
                raise AssertionError("expected refusal: "+name)
        else:
            got=fn(**params)
            for key,val in expected.items():
                assert got[key]==val,(name,key,got[key],val)
            result[name]={"input":params,"valid":True,"exact":got}
    expected={"onset_c":F(75700,213),"peak_temperature_c":F(380),"dtg_at_peak":F(-43,800),"peak_row":14}
    case("tga-maxdtg-main",tangent_onset,base,expected)
    case("tga-kelvin-rescaled",tangent_onset,{**base,"t":[decimal_text(F(v)+F("273.15")) for v in t],
         "mass":[decimal_text(F(v)*10) for v in mass],"unit":"K","mass_unit":"percent","instrument_entered_mass_mg":"10"},{**expected,"dtg_at_peak":F(-43,80)})
    irregular=t.copy(); irregular[13]=355; irregular[15]=410
    # Peak moves to row 15: h_left=30, h_right=10, slopes -1.1/30 and -.95/10.
    case("tga-irregular-grid",tangent_onset,{**base,"t":irregular},
         {"onset_c":F(364450,959),"peak_temperature_c":F(410),"dtg_at_peak":F(-193,2400),"peak_row":15})
    case("tga-tied-negative-gradient",tangent_onset,{**base,"mass":[decimal_text(F(10)-F(i,100)) for i in range(len(t))]})
    case("tga-switch-between-windows",tangent_onset,{**base,"gas":["N2"]*12+["air"]*(len(t)-12)})
    # Gap rows 10 and 11 excluded from both selected windows, but must still
    # be one continuous physical heating pass and atmosphere.
    switching=gas.copy(); switching[10]="air"
    case("tga-gap-gas-switch",tangent_onset,{**base,"baseline":[0,9],"gas":switching})
    reset=t.copy(); reset[10]=t[9]-1
    case("tga-gap-temperature-reset",tangent_onset,{**base,"baseline":[0,9],"t":reset})
    case("tga-percent-missing-basis",tangent_onset,{**base,"mass_unit":"percent"})
    case("tga-unknown-temperature-unit",tangent_onset,{**base,"unit":"unknown"})
    case("tga-negative-window",tangent_onset,{**base,"baseline":[-1,11]})
    case("tga-short-dtg-window",tangent_onset,{**base,"dtg_window":[12,15]})
    case("tga-overlapping-window",tangent_onset,{**base,"baseline":[0,13]})
    case("tga-nonfinite-mass",tangent_onset,{**base,"mass":mass[:14]+["NaN"]+mass[15:]})
    case("tga-no-loss",tangent_onset,{**base,"mass":[decimal_text(F(10)+F(i,100)) for i in range(len(t))]})
    # Hand piecewise arithmetic: trapezoids give .5+2.8+4.2+1=8.5.
    ir_expected={"peak_wavenumber_cm_inv":F(1018),"peak_row":3,"height":F(1,2),
                 "signed_area":F(17,2),"has_negative_residual":False}
    case("ftir-absorbance-irregular-axis",ftir_band,band,ir_expected)
    case("ftir-descending-equivalence",ftir_band,{**band,"x":[1060]+x[::-1],
         "signal":[decimal_text(F("0.1")+F("0.0002")*60)]+absorb[::-1],"anchors":[0,7],"band":[2,6]},
         {**ir_expected,"peak_row":4})
    dip_fraction=[decimal_text(F("0.9")-h/2) for h in bumps]
    case("ftir-transmittance-dip-fraction",ftir_band,{**band,"signal":dip_fraction,
         "signal_type":"transmittance_fraction"},{**ir_expected,"height":F(1,4),"signed_area":F(17,4)})
    case("ftir-transmittance-dip-percent",ftir_band,{**band,"signal":[decimal_text(F(u)*100) for u in dip_fraction],
         "signal_type":"transmittance_percent"},{**ir_expected,"height":F(25),"signed_area":F(425)})
    altered=absorb.copy(); altered[1]=decimal_text(F(absorb[1])-F("0.01"))
    case("ftir-negative-residual-is-not-clipped",ftir_band,{**band,"signal":altered},
         {**ir_expected,"signed_area":F(339,40),"has_negative_residual":True})
    equal=absorb.copy();equal[4]=decimal_text(F(equal[4])+F(".3"))
    case("ftir-ambiguous-peak",ftir_band,{**band,"signal":equal})
    almost=equal.copy();almost[4]=decimal_text(F(almost[4])-F("0.0000000001"))
    case("ftir-near-tie",ftir_band,{**band,"signal":almost})
    case("ftir-unknown-tie-tolerance",ftir_band,{**band,"relative_tolerance":"NaN"})
    case("ftir-peak-at-edge",ftir_band,{**band,"band":[3,5]})
    case("ftir-unbracketed-band",ftir_band,{**band,"anchors":[2,6]})
    case("ftir-duplicate-axis",ftir_band,{**band,"x":[1000,1005,1010,1010,1030,1040,1050]})
    case("ftir-unknown-axis",ftir_band,{**band,"axis_unit":"unknown"})
    case("ftir-unknown-signal",ftir_band,{**band,"signal_type":"unknown"})
    case("ftir-nonfinite",ftir_band,{**band,"signal":absorb[:3]+["inf"]+absorb[4:]})
    case("ftir-fraction-unit-error",ftir_band,{**band,"signal":["90"]*7,"signal_type":"transmittance_fraction"})
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    results=main()
    if args.json:
        print(json.dumps({k:{"input":v["input"],**{a:jsonable(b) for a,b in v.items() if a!="input"}}
                          for k,v in results.items()},indent=2,allow_nan=False))
    else:
        print(f"PASS {len(results)} independent exact-arithmetic synthetic cases "
              f"({sum(v['valid'] for v in results.values())} valid, {sum(not v['valid'] for v in results.values())} refusals)")
