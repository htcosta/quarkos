# OKLCH colour maths of the theme engine: colours from lightness, chroma and hue (lch), the contrast
# ratio of two colours (cr) and the first lightness that clears a contrast floor (fit).
import math, json
def lab2lin(L,a,b):
    l=(L+0.3963377774*a+0.2158037573*b)**3; m=(L-0.1055613458*a-0.0638541728*b)**3; s=(L-0.0894841775*a-1.2914855480*b)**3
    return [4.0767416621*l-3.3077115913*m+0.2309699292*s,-1.2684380046*l+2.6097574011*m-0.3413193965*s,-0.0041960863*l-0.7034186147*m+1.7076147010*s]
def lch_rgb(L,C,H):
    h=math.radians(H); return lab2lin(L,C*math.cos(h),C*math.sin(h))
def in_gamut(r): return all(-0.0005<=v<=1.0005 for v in r)
def enc(v):
    v=max(0,min(1,v)); return 12.92*v if v<=0.0031308 else 1.055*v**(1/2.4)-0.055
def lch(L,C,H):
    r=lch_rgb(L,C,H)
    while not in_gamut(r) and C>0.001: C*=0.97; r=lch_rgb(L,C,H)
    return '#'+''.join('%02X'%round(enc(v)*255) for v in r)
def lin(c):
    c/=255; return c/12.92 if c<=0.04045 else ((c+0.055)/1.055)**2.4
def lum(h):
    h=h.lstrip('#')[:6]; r,g,b=[int(h[i:i+2],16) for i in (0,2,4)]; return .2126*lin(r)+.7152*lin(g)+.0722*lin(b)
def cr(a,b):
    x,y=sorted((lum(a),lum(b)),reverse=True); return (x+.05)/(y+.05)
def fit(C,H,L0,bgs,floor,dark):
    """first L from L0 moving away from the grounds (lighter on dark, darker on light) whose hex clears floor on every bg"""
    L=L0
    for _ in range(80):
        h=lch(L,C,H)
        if all(cr(h,b)>=floor for b in bgs): return h
        L+= .006 if dark else -.006
    raise SystemExit('cannot fit %s %s'%(C,H))
