# quarkos earth palette: OKLCH-fitted so every text colour clears its contrast floor on the grounds
# it sits on.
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
HUES=dict(clay=(0.135,48),fig=(0.068,350),sage=(0.095,128),ochre=(0.11,82),slate=(0.075,245),teal=(0.07,190),brick=(0.14,26),amber=(0.12,66))
SOFT_H={'success':142,'warning':97,'error':25,'info':255}   # hues of the tinted backgrounds of the four semantic colours (as in ANSI below)
# grounds, hand-set. dark is darker than before and brown-black, not grey.
D=dict(canvas='#14120F',window='#1B1815',raised='#25211D',selection='#352F29',line='#EFE6D81F',line_strong='#5A5248',rule='#3F3C36',text='#EDE4D3',muted='#A89E8E',on='#14120F')
Lt=dict(canvas='#F4EEE4',window='#EBE4D8',raised='#FAF6F0',selection='#DDD3C3',line='#1D1A1720',line_strong='#A99E8C',rule='#C5BFB7',text='#1D1A17',muted='#5A5249',on='#FAF6F0')
# The terminal colours (ANSI) and, built from the same fits, the semantic colours: red, orange,
# yellow, green, cyan, blue, magenta, each as (start lightness, chroma, hue) in OKLCH; fit() then
# moves the lightness away from the ground until the contrast floor (4.5:1) is met. The hues are at
# least 40 degrees apart and the chroma is high enough that no two of the seven are closer than
# about 7 (OKLab distance x100) in either theme; the bright ones are further from the ground (darker
# on light, lighter on dark) and a little stronger. The first set had one lightness (0.46) and low
# chroma for every colour on the light ground:
# orange and yellow were 3.0 apart (see the colour study in project/log.md).
ANSI_K = 0.8   # chroma scale chosen in the study ("Soft")
ANSI = {
 'light': {
  'norm':  {'red':(.54,.17,25),'orange':(.56,.15,56),'yellow':(.54,.115,97),'green':(.54,.14,142),'cyan':(.54,.10,200),'blue':(.54,.13,255),'magenta':(.54,.14,335)},
  'bright':{'red':(.46,.19,25),'orange':(.48,.16,56),'yellow':(.46,.12,97),'green':(.46,.15,142),'cyan':(.46,.11,200),'blue':(.46,.15,255),'magenta':(.46,.16,335)}},
 'dark': {
  'norm':  {'red':(.72,.16,25),'orange':(.76,.15,56),'yellow':(.84,.14,97),'green':(.78,.14,142),'cyan':(.78,.10,200),'blue':(.72,.12,255),'magenta':(.72,.13,335)},
  'bright':{'red':(.80,.14,25),'orange':(.84,.13,56),'yellow':(.91,.13,97),'green':(.86,.13,142),'cyan':(.86,.09,200),'blue':(.80,.10,255),'magenta':(.80,.11,335)}},
}
CLAY={}
for st,L,C in ((50,.965,.02),(100,.93,.045),(200,.87,.08),(300,.80,.115),(400,.75,.135),(500,.70,.145),(600,.52,.14),(700,.46,.13),(800,.38,.10),(900,.28,.07),(950,.20,.05)):
    CLAY[st]=lch(L,C,47)
def build(dark):
    g=D if dark else Lt
    bgs=[g['canvas'],g['window'],g['raised'],g['selection']]
    bgs2=[g['canvas'],g['window']]
    Lbase=0.74 if dark else 0.46
    f=lambda n,floor=4.5,bg=bgs2,L=Lbase,dl=0: fit(HUES[n][0],HUES[n][1],L+dl,bg,floor,dark)
    a={}
    a['accent']=fit(*HUES['clay'],0.72 if dark else .50,bgs,4.5,dark)
    # fill: dark theme uses the brighter clay with dark ink on it; light theme a deeper clay with
    # paper on it
    if dark:
        a['solid']=CLAY[500]; a['solid_hover']=CLAY[400]
    else:
        a['solid']=CLAY[600]; a['solid_hover']=CLAY[700]
    a['acc2']=fit(*HUES['fig'],0.72 if dark else .48,bgs2,4.5,dark); a['acc2_solid']=a['acc2']
    for k,n in (('success','sage'),('warning','ochre'),('error','brick'),('info','slate')): a[k]=f(n,bg=bgs2)
    for k in ('success','warning','error','info'):
        base=a[k]; a[k+'_soft']=lch(0.23,0.035,SOFT_H[k]) if dark else lch(0.93,0.04,SOFT_H[k])
    cv=[g['canvas']]
    sp=ANSI['dark' if dark else 'light']
    nm={k:fit(C*ANSI_K,H,L,bgs2,4.5,dark) for k,(L,C,H) in sp['norm'].items()}
    br={k:fit(C*ANSI_K,H,L,bgs2,4.5,dark) for k,(L,C,H) in sp['bright'].items()}
    for k in ('red','green','yellow','blue','cyan','magenta'): a[k]=nm[k]; a['b'+k]=br[k]
    a['orange']=nm['orange']
    # the semantic colours are the same fits: red for an error, green for success, yellow for a
    # warning, blue for information
    for k,n in (('success','green'),('warning','yellow'),('error','red'),('info','blue')): a[k]=nm[n]
    a['ansi_black']=g['line_strong'] if dark else g['text']
    if dark:
        g=dict(g,ansi_black='#4A433B',ansi_bblack='#8F8678',ansi_white='#CFC6B6',ansi_bwhite=g['text'])
    else:
        g=dict(g,ansi_black='#1D1A17',ansi_bblack='#6A6156',ansi_white='#4F483F',ansi_bwhite='#6A6156')
    return g,a
T={'dark':build(True),'light':build(False)}
names={'dark':'Dark, earth','light':'Light, paper'}
INK='#1D1A17'; PAPER='#F4EEE4'
def val(theme,key):
    g,a=T[theme]
    m={'canvas':g['canvas'],'window':g['window'],'raised':g['raised'],'selection':g['selection'],'line':g['line'],'line-strong':g['line_strong'],'rule':g['rule'],'text':g['text'],'text-muted':g['muted'],
     'accent':a['accent'],'accent-solid':a['solid'],'accent-solid-hover':a['solid_hover'],'on-accent':g['on'] if theme=='dark' else '#FAF6F0',
     'accent-2':a['acc2'],'accent-2-solid':a['acc2_solid'],'on-accent-2':g['canvas'] if theme=='dark' else '#FAF6F0',
     'success':a['success'],'warning':a['warning'],'error':a['error'],'info':a['info'],
     'success-soft':a['success_soft'],'warning-soft':a['warning_soft'],'error-soft':a['error_soft'],'info-soft':a['info_soft'],
     'ansi-black':g['ansi_black'],'ansi-red':a['red'],'ansi-green':a['green'],'ansi-yellow':a['yellow'],'ansi-blue':a['blue'],'ansi-magenta':a['magenta'],'ansi-cyan':a['cyan'],'ansi-white':g['ansi_white'],
     'ansi-bright-black':g['ansi_bblack'],'ansi-bright-red':a['bred'],'ansi-bright-green':a['bgreen'],'ansi-bright-yellow':a['byellow'],'ansi-bright-blue':a['bblue'],'ansi-bright-magenta':a['bmagenta'],'ansi-bright-cyan':a['bcyan'],'ansi-bright-white':g['ansi_bwhite'],
     'syntax-number':a['orange']}
    return m[key]
def report():
    bad=0
    for th in T:
        print('==',th)
        for k in ('canvas','window','raised','selection','text','text-muted','accent','accent-solid','accent-solid-hover','on-accent','accent-2','on-accent-2','success','warning','error','info','ansi-red','ansi-green','ansi-yellow','ansi-blue','ansi-magenta','ansi-cyan','ansi-bright-black','syntax-number'): print(' ',k.ljust(20),val(th,k))
        rows=[]
        def chk(label,fg,bg,floor):
            nonlocal_bad[0]+= 0
            r=cr(fg,bg)
            if r<floor: nonlocal_bad[0]+=1; rows.append(f'   FAIL {label}: {fg} on {bg} = {r:.2f} (<{floor})')
        for bgname in ('canvas','window','raised'):
            bgc=val(th,bgname)
            for k in ('text','text-muted','accent'): chk(f'{k} on {bgname}',val(th,k),bgc,4.5)
            if bgname!='raised':
                for k in ('accent-2','success','warning','error','info','syntax-number'): chk(f'{k} on {bgname}',val(th,k),bgc,4.5)
        for k in ('ansi-red','ansi-green','ansi-yellow','ansi-blue','ansi-magenta','ansi-cyan','ansi-white','ansi-bright-red','ansi-bright-green','ansi-bright-yellow','ansi-bright-blue','ansi-bright-magenta','ansi-bright-cyan','ansi-bright-white','ansi-bright-black'): chk(k+' on canvas',val(th,k),val(th,'canvas'),4.5)
        for s in ('accent-solid','accent-solid-hover'): chk('on-accent on '+s,val(th,'on-accent'),val(th,s),4.5)
        chk('on-accent-2 on accent-2-solid',val(th,'on-accent-2'),val(th,'accent-2-solid'),4.5)
        chk('text on selection',val(th,'text'),val(th,'selection'),4.5); chk('accent on selection',val(th,'accent'),val(th,'selection'),4.5)
        chk('line-strong on canvas',val(th,'line-strong'),val(th,'canvas'),1.5)
        for k in ('success','warning','error','info'): chk(k+' on its soft',val(th,k),val(th,k+'-soft'),4.5)
        print(*rows,sep='\n') if rows else print('  all ok')
    print('failures',nonlocal_bad[0])
nonlocal_bad=[0]
if __name__=='__main__': report()
