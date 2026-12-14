"""Pine v5 L3 Banker Fund `fundtrend` hesaplamasi. Yatirim tavsiyesi degildir."""
import io
import numpy as np
import pandas as pd
import requests
import yfinance as yf

URL = 'https://www.nasdaqtrader.com/dynamic/symdir/'

def us_symbols(with_names=False):
    names = {}
    out = []
    for file in ('nasdaqlisted.txt', 'otherlisted.txt'):
        response = requests.get(URL + file, timeout=25, headers={'User-Agent': 'Mozilla/5.0'})
        response.raise_for_status()
        d = pd.read_csv(io.StringIO(response.text), sep='|', dtype=str, on_bad_lines='skip')
        if file == 'nasdaqlisted.txt':
            d = d[(d['Test Issue'] == 'N') & (d['ETF'] == 'N')]
            col, exchange = 'Symbol', 'NASDAQ'
        else:
            d = d[(d['Exchange'] == 'N') & (d['Test Issue'] == 'N') & (d['ETF'] == 'N')]
            col, exchange = 'ACT Symbol', 'NYSE'
        for s in d[col].dropna().astype(str):
            if s and not any(c in s for c in '$^/ ') and not s.startswith('File Creation'):
                out.append((s.replace('.', '-'), exchange))
                names[s.replace('.', '-')] = str(d.loc[d[col] == s, 'Security Name'].iloc[0])
    return (list(dict.fromkeys(out)), names) if with_names else list(dict.fromkeys(out))

def xsa(source, length, weight=1):
    """Pine xsa: first seed when src[len] exists; recursive thereafter."""
    a = np.asarray(source, dtype=float)
    r = np.full(len(a), np.nan)
    for i in range(length, len(a)):
        if not np.isfinite(a[i]):
            continue
        if np.isfinite(r[i-1]):
            r[i] = (a[i] * weight + r[i-1] * (length-weight)) / length
        elif np.isfinite(a[i-length:i+1]).all():
            r[i] = a[i-length+1:i+1].mean()
    return r

def calc_fundtrend(df):
    if df is None or len(df) < 70:
        return np.nan
    h = pd.to_numeric(df['High'], errors='coerce')
    l = pd.to_numeric(df['Low'], errors='coerce')
    c = pd.to_numeric(df['Close'], errors='coerce')
    lo = l.rolling(27).min()
    hi = h.rolling(27).max()
    v = ((c-lo) / (hi-lo).replace(0, np.nan) * 100).to_numpy()
    a = xsa(v, 5, 1)
    b = xsa(a, 3, 1)
    return float(((3*a - 2*b - 50)*1.032 + 50)[-1])

def download_batch(tickers, period="9mo", interval="1d"):
    data = yf.download(tickers=tickers, period=period, interval=interval, ignore_tz=False, auto_adjust=False,
                       progress=False, threads=False, group_by='ticker', timeout=25)
    result = {}
    for ticker in tickers:
        try:
            frame = data[ticker] if isinstance(data.columns, pd.MultiIndex) else data
            frame = frame[['Open', 'High', 'Low', 'Close', 'Volume']].dropna(subset=['Open','High','Low','Close'])
            result[ticker] = frame if len(frame) >= 1 else None
        except (KeyError, TypeError, ValueError):
            result[ticker] = None
    return result

import time
HEADERS = {"User-Agent":"Mozilla/5.0"}
def german_symbols(max_pages=12, with_names=False):
    names = {}
    """Best-effort public TradingView Germany screener symbol discovery.
    XETR -> Yahoo .DE; FWB/FRA -> Yahoo .F. Unsupported venues excluded and counted.
    """
    url = 'https://scanner.tradingview.com/germany/scan'
    results, errors = [], []
    for start in range(0, max_pages * 1000, 1000):
        payload = {
            'filter': [{'left': 'type', 'operation': 'equal', 'right': 'stock'}],
            'options': {'lang': 'en'},
            'symbols': {'query': {'types': []}, 'tickers': []},
            'columns': ['name', 'exchange', 'description'],
            'sort': {'sortBy': 'name', 'sortOrder': 'asc'},
            'range': [start, start + 999],
        }
        try:
            resp = requests.post(url, json=payload, headers=HEADERS, timeout=35)
            resp.raise_for_status()
            data = resp.json()
            rows = data.get('data', [])
            for item in rows:
                values = item.get('d', [])
                if len(values) < 2:
                    continue
                sym, exchange = str(values[0] or '').strip(), str(values[1] or '').upper()
                if not sym or any(c in sym for c in ' /:'):
                    continue
                if exchange in ('XETR', 'XETRA'):
                    results.append((sym + '.DE', 'XETRA'))
                    names[sym + '.DE'] = str(values[2] or '') if len(values)>2 else ''
                else:
                    venues = {'FWB':('.F','FRANKFURT'),'FRA':('.F','FRANKFURT'),'FWB2':('.F','FRANKFURT'),'BER':('.BE','BERLIN'),'DUS':('.DU','DÜSSELDORF'),'HAM':('.HM','HAMBURG'),'HAN':('.HA','HANNOVER'),'MUN':('.MU','MÜNCHEN'),'STU':('.SG','STUTTGART')}
                    if exchange in venues:
                        suffix, venue = venues[exchange]
                        results.append((sym + suffix, venue))
                        names[sym + suffix] = str(values[2] or '') if len(values)>2 else ''
                    else:
                        errors.append('Desteklenmeyen borsa: '+exchange)
            if len(rows) < 1000:
                break
            time.sleep(0.2)
        except Exception as exc:
            errors.append(f'Almanya sembol kaynağı: {exc}')
            break
    if not results and not errors:
        errors.append('Almanya kaynağı boş liste döndürdü.')
    return (list(dict.fromkeys(results)), errors, names) if with_names else (list(dict.fromkeys(results)), errors)


def turkish_symbols():
    results, names, errors = [], {}, []
    for start in range(0, 10000, 1000):
        payload={'filter':[{'left':'type','operation':'equal','right':'stock'},{'left':'exchange','operation':'equal','right':'BIST'}], 'options':{'lang':'tr'},'symbols':{'query':{'types':[]},'tickers':[]},'columns':['name','exchange','description'],'sort':{'sortBy':'name','sortOrder':'asc'},'range':[start,start+999]}
        try:
            r=requests.post('https://scanner.tradingview.com/turkey/scan',json=payload,headers=HEADERS,timeout=35); r.raise_for_status()
            rows=r.json().get('data',[])
            for item in rows:
                name,ex,desc=item['d']
                if ex=='BIST' and isinstance(name,str) and name.isalnum():
                    ticker=name+'.IS'; results.append((ticker,'BIST')); names[ticker]=desc or ''
            if len(rows)<1000: break
        except Exception as exc:
            errors.append('BIST liste hatası: '+str(exc)); break
    if not results: errors.append('BIST otomatik listesi boş; ek kontrol alanına .IS kodları girilebilir.')
    return list(dict.fromkeys(results)),errors,names


OHLC = {'Open':'first','High':'max','Low':'min','Close':'last'}
def candles_for(df, timeframe, exchange):
    df = df.sort_index().copy()
    idx = pd.DatetimeIndex(df.index)
    zone = 'UTC' if exchange=='BINANCE' else 'America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Istanbul' if exchange=='BIST' else 'Europe/Berlin'
    if idx.tz is not None:
        idx = idx.tz_convert(zone).tz_localize(None)
    df.index = idx
    if exchange=='BINANCE':
        if timeframe=='1W': return df.resample('W-MON',label='left',closed='left').agg(OHLC).dropna()
        if timeframe=='4H': return df.resample('4h').agg(OHLC).dropna()
        return df
    if timeframe == '1W':
        return df.resample('W-FRI').agg(OHLC).dropna()
    if timeframe == '4H':
        # Regular-session anchored buckets, reset each trading day.
        anchor = 570 if exchange in ('NASDAQ','NYSE') else (600 if exchange=='BIST' else 540 if exchange == 'XETRA' else 480)
        minute = idx.hour*60 + idx.minute
        buckets = idx.normalize() + pd.to_timedelta(anchor + ((minute-anchor)//240)*240, unit='min')
        return df.groupby(buckets).agg(OHLC).dropna()
    return df

def supertrend(df, length=10, factor=3):
    h,l,c = (df[k].to_numpy(dtype=float) for k in ('High','Low','Close'))
    n=len(c)
    if n < length+2: raise ValueError('ATR için yetersiz mum')
    tr=np.maximum(h-l, np.maximum(abs(h-np.r_[c[0],c[:-1]]),abs(l-np.r_[c[0],c[:-1]])))
    atr=np.full(n,np.nan); atr[length-1]=tr[:length].mean()
    for i in range(length,n): atr[i]=(atr[i-1]*(length-1)+tr[i])/length
    upper=(h+l)/2+factor*atr; lower=(h+l)/2-factor*atr
    direction=np.ones(n,dtype=int)
    for i in range(length,n):
        if not (lower[i]>lower[i-1] or c[i-1]<lower[i-1]): lower[i]=lower[i-1]
        if not (upper[i]<upper[i-1] or c[i-1]>upper[i-1]): upper[i]=upper[i-1]
        direction[i]=(-1 if c[i]>upper[i] else 1) if direction[i-1]==1 else (1 if c[i]<lower[i] else -1)
    return bool(direction[-2]==1 and direction[-1]==-1), float(lower[-1] if direction[-1]==-1 else upper[-1])


def liquidity(frame, exchange):
    if frame is None or 'Volume' not in frame or len(frame)<21:
        return {'Day Trade':'Veri yok','Ort. günlük hacim':None,'RVOL (tam gün bazlı)':None}
    zone='UTC' if exchange=='BINANCE' else 'America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Istanbul' if exchange=='BIST' else 'Europe/Berlin'
    now=pd.Timestamp.now(tz=zone)
    idx=pd.DatetimeIndex(frame.index)
    dates=idx.tz_convert(zone).date if idx.tz is not None else idx.date
    closed=frame.loc[dates < now.date()]
    hist=closed.tail(20)
    if len(hist)<20 or hist.Volume.isna().any():
        return {'Day Trade':'Veri yok','Ort. günlük hacim':None,'RVOL (tam gün bazlı)':None}
    amount=float((hist.Close*hist.Volume).mean())
    base=float(hist.Volume.mean())
    high, suitable, medium = (500e6,100e6,20e6) if exchange=='BIST' else (50e6,10e6,2e6)
    status='Çok yüksek' if amount>=high else 'Uygun' if amount>=suitable else 'Orta' if amount>=medium else 'Düşük'
    return {'Day Trade':status,'Ort. günlük hacim':round(amount,2),'RVOL (tam gün bazlı)':round(float(frame.Volume.iloc[-1])/base,2) if base>0 and dates[-1]==now.date() and pd.notna(frame.Volume.iloc[-1]) else None}


def market_cap_rank(symbols, market):
    # Rank the discovered universe using screener market capitalization.
    venue_map={'BIST':'BIST','NASDAQ':'NASDAQ','NYSE':'NYSE','XETR':'XETRA','XETRA':'XETRA','FWB':'FRANKFURT','FRA':'FRANKFURT','FWB2':'FRANKFURT','BER':'BERLIN','DUS':'DÜSSELDORF','HAM':'HAMBURG','HAN':'HANNOVER','MUN':'MÜNCHEN','STU':'STUTTGART'}
    suffix={'XETRA':'.DE','FRANKFURT':'.F','BERLIN':'.BE','DÜSSELDORF':'.DU','HAMBURG':'.HM','HANNOVER':'.HA','MÜNCHEN':'.MU','STUTTGART':'.SG'}
    universe=set(symbols); ranked=[]; seen=set(); issuers=set()
    for start in range(0,20000,1000):
        filters=[{'left':'type','operation':'equal','right':'stock'}]
        if market!='Almanya': filters.append({'left':'exchange','operation':'equal','right':market})
        payload={'filter':filters,'options':{'lang':'en'},'symbols':{'query':{'types':[]},'tickers':[]},'columns':['name','exchange','market_cap_basic','description'],'sort':{'sortBy':'market_cap_basic','sortOrder':'desc'},'range':[start,start+999]}
        r=requests.post('https://scanner.tradingview.com/'+('germany' if market=='Almanya' else 'turkey' if market=='BIST' else 'america')+'/scan',json=payload,headers=HEADERS,timeout=35); r.raise_for_status()
        rows=r.json().get('data',[])
        for item in rows:
            name,ex,cap,description=item['d']; venue=venue_map.get(ex); ticker=str(name)+'.IS' if market=='BIST' else str(name).replace('.','-') if market!='Almanya' else str(name)+suffix.get(venue,'')
            pair=(ticker,venue); issuer=str(description or ticker).strip().casefold()
            if pair not in universe or pair in seen or issuer in issuers or not isinstance(cap,(int,float)) or not np.isfinite(cap) or cap<=0: continue
            ranked.append(pair); seen.add(pair); issuers.add(issuer)
            if len(ranked)==300: return ranked
        if len(rows)<1000: break
    return ranked


def nostradamus(df, factor=5.0):
    """Pine close-based Supertrend(11), SMA15 cross filter, ATR14 targets."""
    h,l,c = (df[k].to_numpy(dtype=float) for k in ('High','Low','Close'))
    n=len(c)
    if n<30 or not np.isfinite(np.array([h,l,c])).all():
        raise ValueError('NOSTRADAMUS: yetersiz veya geçersiz mum')
    prev=np.r_[c[0],c[:-1]]
    tr=np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)))
    def rma(length):
        a=np.full(n,np.nan); a[length-1]=tr[:length].mean()
        for i in range(length,n): a[i]=(a[i-1]*(length-1)+tr[i])/length
        return a
    atr=rma(11); risk=rma(14)
    upper=c+factor*atr; lower=c-factor*atr
    line=np.full(n,np.nan); direction=np.ones(n,dtype=int)
    for i in range(10,n):
        pl=lower[i-1] if np.isfinite(lower[i-1]) else 0.
        pu=upper[i-1] if np.isfinite(upper[i-1]) else 0.
        lower[i]=lower[i] if lower[i]>pl or c[i-1]<pl else pl
        upper[i]=upper[i] if upper[i]<pu or c[i-1]>pu else pu
        if np.isfinite(atr[i-1]):
            direction[i]=(-1 if c[i]>upper[i] else 1) if line[i-1]==pu else (1 if c[i]<lower[i] else -1)
        line[i]=lower[i] if direction[i]==-1 else upper[i]
    sma=c[-15:].mean()
    bull=c[-1]>line[-1] and c[-2]<=line[-2] and c[-1]>=sma
    bear=c[-1]<line[-1] and c[-2]>=line[-2] and c[-1]<=sma
    out={'Sinyal yönü':'AL' if bull else 'SAT' if bear else '', 'Giriş':None,'Stop Loss':None,'TP1':None,'TP2':None,'TP3':None}
    if bull or bear:
        entry=c[-1]; stop=l[-1]-risk[-1] if bull else h[-1]+risk[-1]
        out.update({'Giriş':entry,'Stop Loss':stop,**{f'TP{k}':entry+(entry-stop)*k for k in (1,2,3)}})
    return bool(bull or bear),float(line[-1]),out

# Python adaptation of jdehorty's Lorentzian Classification, MLExtensions/2
# and KernelFunctions/2. Original authorship: © jdehorty.
# Mozilla Public License 2.0: https://mozilla.org/MPL/2.0/
def lorentzian(df):
    o,h,l,c=(df[k].to_numpy(dtype=float) for k in ('Open','High','Low','Close'))
    n=len(c)
    if n<100 or not np.isfinite([o,h,l,c]).all():
        raise ValueError('Lorentzian: en az 100 geçerli mum gerekli')
    def ema(a,k):
        return pd.Series(a).ewm(span=k,adjust=False,ignore_na=True).mean().to_numpy()
    def rma(a,k):
        out=np.full(n,np.nan); seed=[]; v=np.nan
        for i,x in enumerate(a):
            if np.isfinite(x):
                if len(seed)<k:
                    seed.append(x)
                    if len(seed)==k: v=np.mean(seed)
                else: v=(v*(k-1)+x)/k
            out[i]=v
        return out
    def div(a,b):
        with np.errstate(divide='ignore',invalid='ignore'):
            return np.where(b!=0,a/b,np.nan)
    def norm(a):
        s=pd.Series(a); return ((s-s.cummin())/(s.cummax()-s.cummin()).clip(lower=1e-9)).to_numpy()
    delta=np.r_[np.nan,np.diff(c)]
    def rsi(k):
        up=rma(np.maximum(delta,0),k); dn=rma(np.maximum(-delta,0),k)
        return div(up,up+dn)
    hlc=(h+l+c)/3; e=ema(hlc,10); wt=ema(div(hlc-e,.015*ema(abs(hlc-e),10)),11)
    wt=norm(wt-pd.Series(wt).rolling(4).mean().to_numpy())
    cs=pd.Series(c); avg=cs.rolling(20).mean(); md=cs.rolling(20).apply(lambda a: np.mean(abs(a-a.mean())),raw=True)
    cci=norm(div((cs-avg).to_numpy(),.015*md.to_numpy()))
    prev=np.r_[0.,c[:-1]]; tr0=np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)))
    up=h-np.r_[0.,h[:-1]]; dn=np.r_[0.,l[:-1]]-l
    def accum(a):
        out=np.empty(n); v=0.
        for i,x in enumerate(a): v=.95*v+x; out[i]=v
        return out
    p=accum(np.where(up>dn,np.maximum(up,0),0)); m=accum(np.where(dn>up,np.maximum(dn,0),0)); t=accum(tr0)
    p=div(p,t); m=div(m,t); adx=rma(div(abs(p-m),p+m),20)
    features=np.column_stack([rsi(14),wt,cci,adx,rsi(9)])
    tr=tr0.copy(); tr[0]=h[0]-l[0]; vol=tr>rma(tr,10)
    src=(o+h+l+c)/4; curve=np.full(n,np.nan); v1=0.; v2=0.
    for i in range(n):
        v1=.2*(src[i]-src[i-1])+.8*(v1 if np.isfinite(v1) else 0.) if i else np.nan
        v2=.1*(h[i]-l[i])+.8*v2
        if v2 and np.isfinite(v1):
            w=abs(v1/v2); a=(-w*w+np.sqrt(w**4+16*w*w))/8
            curve[i]=a*src[i]+(1-a)*(curve[i-1] if i and np.isfinite(curve[i-1]) else 0.)
    slope=np.r_[np.nan,abs(np.diff(curve))]; baseline=ema(slope,200); regime=div(slope-baseline,baseline)>=-.1
    lag=np.arange(27); weights=(1+lag**2/(2*8**2*8))**-8.; kernel=np.r_[np.full(26,np.nan),np.convolve(c,weights/weights.sum(),mode='valid')]
    labels=np.zeros(n,dtype=int); labels[4:]=np.sign(c[:-4]-c[4:]).astype(int)
    # Pine retains neighbor arrays between bars and tests i%4 != 0.
    distances=[]; predictions=[]; signal=0; score=0; hit=False; direction=''
    for j in range(max(0,n-1-2000),n):
        old=signal; last=-1.; end=min(j+1,2000)
        if np.isfinite(features[j]).all():
            ds=np.log1p(abs(features[:end]-features[j])).sum(axis=1)
            for i in range(end):
                d=ds[i]
                if i%4 and d>=last:
                    last=d; distances.append(d); predictions.append(labels[i])
                    if len(predictions)>8:
                        last=distances[6]; distances.pop(0); predictions.pop(0)
        score=sum(predictions)
        if vol[j] and regime[j] and score: signal=1 if score>0 else -1
        if j==n-1:
            if signal!=old and signal==1 and kernel[j]>kernel[j-1]: direction='AL'
            if signal!=old and signal==-1 and kernel[j]<kernel[j-1]: direction='SAT'
            hit=bool(direction)
    return hit,float(score),{'Sinyal yönü':direction,'Giriş':float(c[-1]) if hit else None,'ML geçmiş mum':n}


def master_fusion(daily, primary, tf, exchange, volume, threshold=65, require_volume=False):
    """Experimental directional consensus; higher timeframes are context, not independent votes."""
    weekly=candles_for(daily,'1W',exchange)
    day=candles_for(daily,'1D',exchange)
    if len(weekly)<70 or len(day)<100 or len(primary)<100:
        raise ValueError('MASTER: haftalık 70, günlük ve seçili periyot 100 mum gerekli')
    def trend(f):
        _,line=supertrend(f)
        return 1 if f.Close.iloc[-1]>line else -1
    w,d,p=trend(weekly),trend(day),trend(primary)
    bf=calc_fundtrend(day); prev=calc_fundtrend(day.iloc[:-1])
    if not np.isfinite([bf,prev]).all(): raise ValueError('MASTER: Banker Fund hesaplanamadı')
    nh,nline,nd=nostradamus(primary)
    lh,ml,ld=lorentzian(primary)
    recent_n=[nd['Sinyal yönü']]; recent_l=[ld['Sinyal yönü']]
    for lag in (1,2):
        if len(primary)-lag>=100:
            recent_n.append(nostradamus(primary.iloc[:-lag])[2]['Sinyal yönü'])
            recent_l.append(lorentzian(primary.iloc[:-lag])[2]['Sinyal yönü'])
    c=float(primary.Close.iloc[-1]); h=primary.High.to_numpy(float); l=primary.Low.to_numpy(float); close=primary.Close.to_numpy(float)
    tr=np.maximum(h-l,np.maximum(abs(h-np.r_[close[0],close[:-1]]),abs(l-np.r_[close[0],close[:-1]])))
    atr=tr[:14].mean()
    for x in tr[14:]: atr=(13*atr+x)/14
    if not np.isfinite(atr) or atr<=0 or c<=0: raise ValueError('MASTER: ATR geçersiz')
    # Volume is a quality gate, not evidence of direction.
    v=volume.get('Day Trade'); rv=volume.get('RVOL (tam gün bazlı)')
    vp=7 if v=='Çok yüksek' else 5 if v=='Uygun' else 2 if v=='Orta' else 0
    vp+=3 if rv is not None and np.isfinite(rv) and rv>=1.5 else 0
    def score(s):
        label='AL' if s==1 else 'SAT'
        banker=(bf<20 and bf>prev) if s==1 else (bf>80 and bf<prev)
        # Avoid counting the same timeframe twice.
        votes={ '1W':(w,10),'1D':(d,10),'4H':(p,5)}
        if tf=='1D': votes={'1W':(w,10),'1D':(d,15)}
        if tf=='1W': votes={'1W':(w,25)}
        return (20 if banker else 0)+sum(weight for direction,weight in votes.values() if direction==s)+(25 if label in recent_n else 15 if (c-nline)*s>0 else 0)+max(0,s*ml)*2.5+vp
    a,b=score(1),score(-1); s=1 if a>b else -1; best=max(a,b); label='AL' if s==1 else 'SAT'
    trigger=label in recent_n or label in recent_l
    aligned=w==s and (tf=='1W' or d==s) and p==s
    extended=abs(c-float(primary.Close.tail(15).mean()))>3*atr
    volatile=atr/c>.12
    hit=bool(best>=threshold and abs(a-b)>=10 and trigger and not extended and not volatile and (not require_volume or v in ('Uygun','Çok yüksek')))
    stop=float(l[-1]-atr if s==1 else h[-1]+atr)
    if stop<=0: hit=False
    reasons=[]
    if not trigger: reasons.append('Yeni tetikleyici yok')
    if not aligned: reasons.append('Trend uyumsuz')
    if extended: reasons.append('Fiyat uzamış')
    if volatile: reasons.append('ATR yüksek')
    if v not in ('Uygun','Çok yüksek'): reasons.append('Likidite yetersiz/bilinmiyor' + (' (engel)' if require_volume else ' (uyarı)'))
    if best<threshold or abs(a-b)<10: reasons.append('Puan yetersiz')
    if stop<=0: reasons.append('Stop geçersiz')
    out={'Sinyal yönü':('GÜÇLÜ ' if best>=85 else '')+label if hit else 'BEKLE','Aday yönü':label if a!=b else 'NÖTR','AL puanı':round(a,1),'SAT puanı':round(b,1),'Banker Fund':round(bf,2),'ML puanı':ml,'Haftalık trend':'AL' if w==1 else 'SAT','Günlük trend':'AL' if d==1 else 'SAT','NOSTRADAMUS':', '.join(f'{x} ({i} mum önce)' for i,x in enumerate(recent_n) if x) or 'Yeni sinyal yok','Lorentzian':', '.join(f'{x} ({i} mum önce)' for i,x in enumerate(recent_l) if x) or 'Yeni sinyal yok','MASTER açıklama':'; '.join(reasons) or 'Koşullar sağlandı','Giriş':c if hit else None,'Stop Loss':stop if hit else None,'ML geçmiş mum':len(primary)}
    out.update({f'TP{k}':c+(c-stop)*k if hit else None for k in (1,2,3)})
    return hit,best,out


def binance_api(path, params=None):
    # Public spot market data, no credentials required.
    r=requests.get('https://data-api.binance.vision/api/v3/'+path,params=params,timeout=25)
    r.raise_for_status()
    return r.json()

def binance_symbols():
    rows=binance_api('exchangeInfo')['symbols']; pairs=[]; names={}
    for r in rows:
        base=r['baseAsset']
        if r['status']!='TRADING' or r['quoteAsset']!='USDT' or not r.get('isSpotTradingAllowed',False): continue
        if base.endswith(('UP','DOWN','BULL','BEAR')) and base[:-2 if base.endswith('UP') else -4] in {x['baseAsset'] for x in rows}: continue
        pairs.append((r['symbol'],'BINANCE')); names[r['symbol']]=base+' / USDT'
    return pairs,names

def binance_rank(pool):
    amounts={r['symbol']:float(r['quoteVolume']) for r in binance_api('ticker/24hr')}
    return sorted((p for p in pool if p[0] in amounts),key=lambda p:amounts[p[0]],reverse=True)[:300]

def binance_candles(symbol, interval, count):
    rows=[]; end=None
    while len(rows)<count:
        params={'symbol':symbol,'interval':interval,'limit':min(1000,count-len(rows))}
        if end is not None: params['endTime']=end
        part=binance_api('klines',params)
        if not part: break
        rows=part+rows; end=part[0][0]-1
        if len(part)<params['limit']: break
    if not rows: raise ValueError('Binance: mum verisi yok')
    f=pd.DataFrame([[r[0],*r[1:6]] for r in rows],columns=['Time','Open','High','Low','Close','Volume'])
    f.index=pd.to_datetime(f.pop('Time'),unit='ms',utc=True)
    return f.astype(float).sort_index()
