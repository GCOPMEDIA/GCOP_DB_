"""Soft music and effects on one 100 bpm grid, D major."""
import numpy as np, wave, os
SR=48000; BEAT=.6; BARS=[2,3,3,3,3,3,3,4,5,2]; N=sum(BARS); T=N*4*BEAT; L=int(T*SR); rng=np.random.default_rng(3)
dry=np.zeros((L+SR*4,2)); wet=np.zeros((L+SR*4,2)); low=np.zeros((L+SR*4,2))
hz=lambda m:440*2**((m-69)/12)
def add(bus,t,x,g,pan=0):
    i=int(round(t*SR)); 
    if i>=L: return
    x=x[:len(bus)-i]; bus[i:i+len(x),0]+=x*g*np.sqrt((1-pan)/2); bus[i:i+len(x),1]+=x*g*np.sqrt((1+pan)/2)
def tone(m,d,harm,att,dec):
    t=np.arange(int(d*SR))/SR; x=sum(a*np.sin(2*np.pi*hz(m)*k*t+k) for k,a in harm); return x*np.minimum(1,t/att)*np.exp(-t/dec)*np.minimum(1,(d-t)/.05)
def pad(m,d):
    t=np.arange(int(d*SR))/SR; x=sum(np.sin(2*np.pi*hz(m)*c*t+p)+.25*np.sin(4*np.pi*hz(m)*c*t+p) for c,p in((.9985,0),(1.0015,2)))
    return x*np.clip(t/.7,0,1)*np.clip((d-t)/.8,0,1)
CH=[(38,[62,66,69,73]),(35,[62,66,69,71]),(43,[62,67,71,74]),(45,[61,64,69,74])]  # Dmaj7 Bm7 G Asus
pluck=[(1,1),(2,.35),(3,.12)]
pat=[0,2,1,3,2,1,3,2]
for b in range(N):
    t0=b*4*BEAT; root,ch=CH[b%4] if b<N-1 else (38,[62,66,69,74]); full=2<=b<N-2
    for k,m in enumerate(ch): add(wet,t0,pad(m-12 if k<1 else m,4*BEAT+.8),.022,(k-1.5)*.4)
    add(low,t0,tone(root,2.3,[(1,1),(2,.3)],.02,1.6),.17)
    if full: add(low,t0+2.5*BEAT,tone(root,.8,[(1,1),(2,.3)],.02,.5),.11)
    for e in range(8 if b<N-1 else 1):
        if b<2 and e%2: continue
        m=ch[pat[e]]+12; x=tone(m,1.4,pluck,.004,.33); g=.05*(1 if e%2==0 else .7); add(dry,t0+e*BEAT/2,x,g,(-1)**e*.35); add(wet,t0+e*BEAT/2,x,g*.8,(-1)**(e+1)*.35)
    if full:
        for q in range(4):
            t=np.arange(int(.22*SR))/SR
            if q%2==0: add(low,t0+q*BEAT,np.sin(2*np.pi*(48*t+3.2*(1-np.exp(-t*32))))*np.exp(-t/.075),.2)
            n=rng.standard_normal(int(.07*SR)); n=np.diff(n,prepend=0); add(dry,t0+(q+.5)*BEAT,n*np.exp(-np.arange(len(n))/SR/.014),.007,.2)
S=np.cumsum([0]+BARS[:-1])*4*BEAT
def bell(t,m,g):
    x=tone(m,1.8,[(1,1),(2,.2),(3,.06)],.005,.45); add(dry,t,x,g*.5); add(wet,t,x,g)
def swell(t):
    n=int(.6*SR); x=np.convolve(rng.standard_normal(n),np.ones(24)/24,"same")*np.linspace(0,1,n)**2.5; x[-600:]*=np.linspace(1,0,600); add(wet,t-.6,x,.05)
for s in S[1:]: swell(s)
def tap(t): add(dry,t,tone(74,.12,[(1,1),(2,.2)],.002,.03),.07); add(wet,t,tone(86,.15,[(1,1)],.002,.04),.03)
for i,u in((2,5.4),(3,2.4),(5,1.8),(5,5.4),(6,3.6)): tap(S[i]+u)
bell(S[4]+2.4,78,.05); bell(S[4]+2.7,81,.05)           # card accepted
for k in range(4): bell(S[7]+.6+k*1.2,[74,78,81,86][k],.022)
for k in range(5): bell(S[8]+1.2+k*1.2,[74,76,78,81,86][k],.022)
n=int(2.2*SR); ir=rng.standard_normal((n,2))*np.exp(-np.arange(n)/SR/.5)[:,None]; ir[:int(.012*SR)]=0; ir=np.apply_along_axis(lambda c:np.convolve(c,np.ones(5)/5,"same"),0,ir); ir/=np.sqrt((ir**2).sum(0))
size=2**int(np.ceil(np.log2(len(wet)+n))); rev=np.fft.irfft(np.fft.rfft(wet,size,axis=0)*np.fft.rfft(ir,size,axis=0),axis=0)[:len(wet)]
mix=(dry+low+wet*.6+rev*.55)[:L]; e=np.ones(L); e[-int(1.6*SR):]=np.cos(np.linspace(0,np.pi/2,int(1.6*SR)))**1.5; mix*=e[:,None]
mix/=np.sqrt((mix**2).mean())/10**(-19/20); mix=np.tanh(mix/.8)*.8; print("seconds",T,"peak",round(float(abs(mix).max()),3),"rms dB",round(20*np.log10(np.sqrt((mix**2).mean())),1))
w=wave.open(os.path.dirname(os.path.abspath(__file__))+"/music.wav","wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix*32767).astype("<i2").tobytes()); w.close()
