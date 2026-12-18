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
    zone = 'America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Istanbul' if exchange=='BIST' else 'Europe/Berlin'
    if idx.tz is not None:
        idx = idx.tz_convert(zone).tz_localize(None)
    df.index = idx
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



def supertrend_series(df, length=10, factor=3):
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
    return direction, np.where(direction==-1,lower,upper), atr

ST_CATEGORIES = ['Yeni AL','Taze AL','Çok yakın','Hazırlanıyor','Pullback']

def supertrend_pro(df, daily, exchange, categories, distance=0.5):
    direction, line, atr = supertrend_series(df)
    c = df.Close.to_numpy(float)
    if not np.isfinite([c[-1],line[-1],atr[-1]]).all() or atr[-1]<=0 or c[-1]<=0:
        raise ValueError('Supertrend: geçersiz fiyat veya ATR')
    gap = abs(c[-1]-line[-1])/atr[-1]
    flips = np.flatnonzero((direction[:-1]==1)&(direction[1:]==-1))+1
    age = int(len(c)-1-flips[-1]) if len(flips) and direction[-1]==-1 else None
    category = ''
    if direction[-1]==-1:
        if age==0: category='Yeni AL'
        elif age is not None and age<=2: category='Taze AL'
        elif gap<=distance and c[-1]<=c[-2] and c[-1]>=line[-1]: category='Pullback'
    elif direction[-2]==1 and np.isfinite(line[-2]) and c[-1]>c[-2] and 0<=line[-1]-c[-1]<line[-2]-c[-2]:
        if gap<=distance/2: category='Çok yakın'
        elif gap<=distance: category='Hazırlanıyor'
    weekly='Veri yok'
    if daily is not None:
        try:
            wd,_,_=supertrend_series(candles_for(daily,'1W',exchange))
            weekly='AL' if wd[-1]==-1 else 'SAT'
        except (ValueError, IndexError, KeyError): pass
    return category in categories, float(line[-1]), {'ST kategori':category or 'Uygun değil','ST uzaklık %':round(abs(c[-1]-line[-1])/c[-1]*100,3),'ST uzaklık ATR':round(gap,3),'ST AL mum yaşı':age,'ST trend':'AL' if direction[-1]==-1 else 'SAT','Haftalık trend':weekly}


def liquidity(frame, exchange):
    if frame is None or 'Volume' not in frame or len(frame)<21:
        return {'Day Trade':'Veri yok','Ort. günlük hacim':None,'RVOL (tam gün bazlı)':None}
    zone='America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Istanbul' if exchange=='BIST' else 'Europe/Berlin'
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
    return hit,float(score),{'Sinyal yönü':direction,'Giriş':float(c[-1]) if hit else None,'ML geçmiş mum':n,'ML güncel yön': 'AL' if signal==1 else 'SAT' if signal==-1 else 'Nötr'}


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


def bollinger_zone(df, length=20):
    """Pine SMA(close,20), biased stdev (ddof=0), inclusive lower-band zone."""
    close = pd.to_numeric(df['Close'], errors='coerce')
    if len(close) < length or not np.isfinite(close.iloc[-length:]).all():
        raise ValueError('Bollinger: yetersiz veya geçersiz mum')
    window = close.iloc[-length:]
    price = float(window.iloc[-1])
    basis = float(window.mean())
    dev = float(window.std(ddof=0))
    lower2, lower3 = basis - 2*dev, basis - 3*dev
    hit = dev > 0 and lower3 <= price <= lower2
    z = (price-basis)/dev if dev > 0 else 0.0
    return hit, z, {'BB Alt 2':lower2, 'BB Alt 3':lower3, 'BB SMA 20':basis}



DUAL_NAMES = ['Banker Fund','Supertrend PRO','NOSTRADAMUS','Lorentzian','Bollinger']

def dual_signal(candles, exchange, selected, window=3, distance=0.5, categories=ST_CATEGORIES, scan_mode='Onaylı AL'):
    from itertools import combinations
    events={}; failures=[]; trends={}
    for name in selected:
        try:
            if name in ('Banker Fund','Bollinger'):
                if name=='Banker Fund':
                    value=calc_fundtrend(candles); hit=np.isfinite(value) and value<5; desc=f'{value:.2f}'
                else:
                    hit,value,_=bollinger_zone(candles); desc=f'{value:.2f} STD'
                if hit: events[name]=('DESTEK',0,desc)
                continue
            if name=='Supertrend PRO':
                hit,_,d=supertrend_pro(candles,None,exchange,categories,distance)
                trends[name]=d['ST trend']; cat=d['ST kategori']
                if scan_mode=='Erken fırsat' and hit and cat in ('Çok yakın','Hazırlanıyor'):
                    events[name]=('ERKEN',0,f"{cat}, {d['ST uzaklık ATR']} ATR")
                elif scan_mode=='Onaylı AL' and d['ST trend']=='AL':
                    age=d['ST AL mum yaşı']
                    if age is not None and age<window and ('Yeni AL' if age==0 else 'Taze AL') in categories:
                        events[name]=('AL',age,'Yeni AL' if age==0 else 'Taze AL')
                    elif hit and cat=='Pullback': events[name]=('AL',0,'Pullback (yeşil trend)')
                continue
            fn=nostradamus if name=='NOSTRADAMUS' else lorentzian
            hit,val,d=fn(candles)
            trend=('AL' if candles.Close.iloc[-1]>val else 'SAT') if name=='NOSTRADAMUS' else d['ML güncel yön']
            trends[name]=trend
            if trend!='AL': continue
            for age in range(window):
                h,v,detail=(hit,val,d) if age==0 else fn(candles.iloc[:-age])
                if h:
                    if detail['Sinyal yönü']=='AL': events[name]=('AL',age,f'AL ({v:.2f})')
                    break
        except (ValueError,IndexError,KeyError) as exc:
            failures.append(name+': '+str(exc))
    pairs=[]; matched=set()
    for a,b in combinations(selected,2):
        if a not in events or b not in events: continue
        x,y=events[a][0],events[b][0]
        ok=(scan_mode=='Onaylı AL' and 'AL' in (x,y) and 'ERKEN' not in (x,y)) or (scan_mode=='Erken fırsat' and 'ERKEN' in (x,y)) or (scan_mode=='Dip avcısı' and x==y=='DESTEK')
        if ok: pairs.append(a+' + '+b); matched.update((a,b))
    if not pairs and failures: raise ValueError('; '.join(failures))
    details={'DUAL mod':scan_mode,'DUAL eşleşme':len(matched),'DUAL kombinasyon':'; '.join(pairs),'Sinyal yönü':scan_mode if pairs else '', 'DUAL güncel trend':'; '.join(k+': '+v for k,v in trends.items()),'DUAL veri uyarısı':'; '.join(failures)}
    for name in DUAL_NAMES:
        details['DUAL '+name]=f'{events[name][2]} ({events[name][1]} mum önce)' if name in matched else '—'
    return bool(pairs),len(matched),details

# --- BACKTEST & FUNDAMENTAL PRO (bağımsız, mevcut tarama fonksiyonları korunur) ---
from datetime import datetime, timezone


def pro_num(x):
    try:
        v=float(x)
        return v if np.isfinite(v) else np.nan
    except (ValueError, TypeError, OverflowError):
        return np.nan


def pro_ratio(a,b):
    return a/b if np.isfinite(a) and np.isfinite(b) and b>0 else np.nan


def pro_zone(exchange):
    return 'America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Istanbul' if exchange=='BIST' else 'Europe/Berlin'


def pro_closed(raw, tf, exchange, now=None):
    # Deliberately conservative: omit today's session and current calendar week.
    now=pd.Timestamp.now(tz=pro_zone(exchange)) if now is None else pd.Timestamp(now)
    if now.tzinfo is None: now=now.tz_localize(pro_zone(exchange))
    else: now=now.tz_convert(pro_zone(exchange))
    idx=pd.DatetimeIndex(raw.index)
    local=idx.tz_convert(pro_zone(exchange)).tz_localize(None) if idx.tz is not None else idx
    clean=raw.copy(); clean.index=local
    clean=clean.sort_index(); clean=clean[~clean.index.duplicated(keep='last')]
    clean=clean.loc[clean.index.normalize()<now.tz_localize(None).normalize()]
    result=candles_for(clean,tf,exchange)
    if tf=='1W':
        monday=now.tz_localize(None).normalize()-pd.Timedelta(days=now.weekday())
        result=result.loc[result.index<monday]
    return result


def pro_atr(df, length=14):
    h,l,c=(df[k].to_numpy(float) for k in ('High','Low','Close'))
    tr=np.maximum(h-l,np.maximum(abs(h-np.r_[c[0],c[:-1]]),abs(l-np.r_[c[0],c[:-1]])))
    a=np.full(len(c),np.nan)
    if len(c)>=length:
        a[length-1]=tr[:length].mean()
        for i in range(length,len(c)): a[i]=(a[i-1]*(length-1)+tr[i])/length
    return a


def pro_past_daily(daily, stamp, tf):
    # 4H: use previous sessions only; 1D/1W: close known at signal time.
    end=pd.Timestamp(stamp).normalize()
    return daily.loc[daily.index.normalize()<end] if tf=='4H' else daily.loc[daily.index.normalize()<=end]


def pro_past_volume(daily, stamp, tf, exchange):
    past=pro_past_daily(daily,stamp,tf)
    hist=past.loc[past.index.normalize()<pd.Timestamp(stamp).normalize()].tail(20)
    if len(hist)<20 or 'Volume' not in hist or hist.Volume.isna().any(): return {'Day Trade':'Veri yok','RVOL (tam gün bazlı)':None}
    amount=float((hist.Close*hist.Volume).mean()); base=float(hist.Volume.mean())
    high,ok,mid=(500e6,100e6,20e6) if exchange=='BIST' else (50e6,10e6,2e6)
    rv=None
    if tf=='1D' and len(past) and past.index[-1].normalize()==pd.Timestamp(stamp).normalize() and base>0:
        rv=pro_num(past.Volume.iloc[-1])/base
    return {'Day Trade':'Çok yüksek' if amount>=high else 'Uygun' if amount>=ok else 'Orta' if amount>=mid else 'Düşük','RVOL (tam gün bazlı)':rv}


def pro_signal(prefix, daily, kind, tf, exchange, settings):
    # Each call receives only bars observable when the historical signal was generated.
    if kind=='Banker Fund':
        v=calc_fundtrend(prefix)
        if not np.isfinite(v): raise ValueError('Banker Fund ısınma verisi eksik')
        return 1 if v<5 else 0
    if kind=='Bollinger': return 1 if bollinger_zone(prefix)[0] else 0
    if kind=='Supertrend':
        return 1 if supertrend_pro(prefix,None,exchange,settings['st_categories'],settings['st_distance'])[0] else 0
    if kind=='DUAL':
        hit,_,d=dual_signal(prefix,exchange,settings['dual_selected'],settings['dual_window'],settings['st_distance'],settings['st_categories'],settings['dual_scan_mode'])
        if d.get('DUAL veri uyarısı'): raise ValueError(d['DUAL veri uyarısı'])
        return 1 if hit else 0
    if kind=='MASTER':
        past=pro_past_daily(daily,prefix.index[-1],tf)
        volume=pro_past_volume(daily,prefix.index[-1],tf,exchange)
        hit,_,d=master_fusion(past,prefix,tf,exchange,volume,settings['threshold'],settings['require_volume'])
    else:
        hit,_,d=(nostradamus if kind=='NOSTRADAMUS' else lorentzian)(prefix)
    if not hit:return 0
    direction=d.get('Sinyal yönü','')
    return 1 if direction.endswith('AL') else -1 if direction.endswith('SAT') else 0


def pro_trade(candles, i, side, atr, stop_atr, target_atr, hold, cost_bps):
    # Signal close i, entry next open; both barriers in same candle => stop first.
    j=i+1; entry=float(candles.Open.iloc[j]); risk=atr*stop_atr
    stop=entry-side*risk; target=entry+side*atr*target_atr
    if entry<=0 or risk<=0 or min(stop,target)<=0: return None
    end=j+hold-1; exit_price=None; reason=''; exit_i=end; touches=[False]*3
    # Independent hypothetical TP1/2/3 in R, same stop, until holding-limit.
    # Report touches up to the actual strategy exit (no post-exit hindsight).
    for k in range(j,end+1):
        o,h,l,c=(float(candles[x].iloc[k]) for x in ('Open','High','Low','Close'))
        stop_hit=(l<=stop if side==1 else h>=stop)
        target_hit=(h>=target if side==1 else l<=target)
        if stop_hit:
            exit_price=min(o,stop) if side==1 else max(o,stop); reason='Stop'; exit_i=k; break
        for m in range(3):
            level=entry+side*risk*(m+1)
            if level>0 and (h>=level if side==1 else l<=level):
                # No credit beyond actual take-profit on the exit candle.
                if not target_hit or (m+1)*risk<=target_atr*atr+1e-10: touches[m]=True
        if target_hit:
            exit_price=target; reason='Hedef'; exit_i=k; break
        if k==end: exit_price=c; reason='Süre'; exit_i=k
    fee=cost_bps/10000*(1+exit_price/entry)
    net=side*(exit_price-entry)/entry-fee
    return {'Sinyal zamanı':str(candles.index[i]),'Giriş zamanı':str(candles.index[j]),'Çıkış zamanı':str(candles.index[exit_i]),'Yön':'AL (long)' if side==1 else 'SAT (varsayımsal short)','Giriş':entry,'Çıkış':exit_price,'Stop':stop,'Hedef':target,'Net getiri %':net*100,'Çıkış nedeni':reason,'TP1 (1R)':touches[0],'TP2 (2R)':touches[1],'TP3 (3R)':touches[2],'_exit':exit_i}


def pro_backtest(candles,daily,kind,tf,exchange,settings,years=2,max_bars=120,hold=10,stop_atr=1.,target_atr=2.,cost_bps=10.,side_filter=0,progress=None):
    if len(candles)<hold+22: raise ValueError('Backtest için yetersiz kapalı mum')
    if not np.isfinite(candles[['Open','High','Low','Close']].to_numpy(float)).all(): raise ValueError('OHLC geçersiz')
    # Full lookback history for indicators, evaluation only in requested trailing window.
    first=int(candles.index.searchsorted(candles.index[-1]-pd.DateOffset(years=years)))
    warm=70 if kind=='Banker Fund' else 100 if kind in ('Lorentzian','MASTER','DUAL') else 30
    stop=len(candles)-hold
    start=max(warm-1,first,stop-max_bars)
    if start>=stop: raise ValueError('Değerlendirilebilir tamamlanmış dönem yok')
    atr=pro_atr(candles); trades=[]; errors=[]; tested=0; occupied=-1
    for i in range(start,stop):
        if progress: progress((i-start+1)/(stop-start))
        if i<=occupied: continue
        try:
            side=pro_signal(candles.iloc[:i+1],daily,kind,tf,exchange,settings)
            tested+=1
            if not side or (side_filter and side!=side_filter):continue
            t=pro_trade(candles,i,side,atr[i],stop_atr,target_atr,hold,cost_bps)
            if t is None: errors.append('Geçersiz giriş/stop/hedef');continue
            occupied=t.pop('_exit');trades.append(t)
        except Exception as exc: errors.append(str(exc)[:160])
    returns=np.array([t['Net getiri %']/100 for t in trades]); n=len(returns)
    eq=np.r_[1.,np.cumprod(1+returns)] if n else np.array([1.])
    if n and (eq<=0).any():
        # Unlevered equity exhausted: no meaningful compound-equity statistic thereafter.
        compound=dd=np.nan
    else:
        compound=(eq[-1]-1)*100 if n else np.nan
        dd=float((1-eq/np.maximum.accumulate(eq)).max()*100) if n else np.nan
    gain=returns[returns>0].sum(); loss=-returns[returns<0].sum()
    return {'İşlem':n,'Başarı %':float((returns>0).mean()*100) if n else np.nan,'Ort. net %':float(returns.mean()*100) if n else np.nan,'Profit factor':gain/loss if loss>0 else np.nan,'Toplam bileşik %':compound,'Maks. gerçekleşen DD %':dd,'TP1 %':float(np.mean([t['TP1 (1R)'] for t in trades])*100) if n and target_atr>=stop_atr else np.nan,'TP2 %':float(np.mean([t['TP2 (2R)'] for t in trades])*100) if n and target_atr>=2*stop_atr else np.nan,'TP3 %':float(np.mean([t['TP3 (3R)'] for t in trades])*100) if n and target_atr>=3*stop_atr else np.nan,'Stop %':float(np.mean([t['Çıkış nedeni']=='Stop' for t in trades])*100) if n else np.nan,'Hedef %':float(np.mean([t['Çıkış nedeni']=='Hedef' for t in trades])*100) if n else np.nan,'Test başlangıcı':str(candles.index[start]),'Test bitişi':str(candles.index[stop-1]),'Aday mum':stop-start,'Hatasız koşul kontrolü':tested,'Hata sayısı':len(errors),'Uyarı':'; '.join(dict.fromkeys(errors))[:500],'PF notu':'Zararlı işlem yok; PF tanımsız' if n and loss==0 else ''},pd.DataFrame(trades)


# Yahoo Finance annual structured statements, not filing narrative / management guidance.
PRO_FIELDS={
 'Gelir':('income','TotalRevenue','OperatingRevenue'), 'Net kâr':('income','NetIncomeCommonStockholders','NetIncome'),
 'EBITDA':('income','EBITDA'), 'Faaliyet kârı':('income','OperatingIncome'), 'EPS':('income','DilutedEPS'),
 'Özkaynak':('balance','StockholdersEquity','CommonStockEquity'), 'Toplam borç':('balance','TotalDebt'),
 'Nakit':('balance','CashCashEquivalentsAndShortTermInvestments','CashAndCashEquivalents'), 'Toplam varlık':('balance','TotalAssets'),
 'İşletme nakit akışı':('cash','OperatingCashFlow'), 'Serbest nakit akışı':('cash','FreeCashFlow'),
 'Yatırım harcaması':('cash','CapitalExpenditure'), 'Temettü':('cash','CashDividendsPaid'),
 'FFO':('income','FundsFromOperations','FFO')}


def pro_financial_history(tables,now=None):
    now=pd.Timestamp.today().normalize() if now is None else pd.Timestamp(now).tz_localize(None).normalize()
    clean={}; dates=set()
    for key,df in tables.items():
        mapping={}
        if isinstance(df,pd.DataFrame):
            for col in df.columns:
                try:
                    date=pd.Timestamp(col).tz_localize(None).normalize()
                    if date<=now and date.year>=1900: mapping[date]=col; dates.add(date)
                except (TypeError,ValueError):pass
        clean[key]=(df,mapping)
    result=[]
    for date in sorted(dates,reverse=True):
        row={'Mali dönem':date.strftime('%Y-%m-%d')}
        for field,(table,*aliases) in PRO_FIELDS.items():
            df,mapping=clean.get(table,(None,{})); val=np.nan
            if date in mapping:
                for alias in aliases:
                    if alias in df.index:
                        val=pro_num(df.loc[alias,mapping[date]])
                        if np.isfinite(val):break
            row[field]=val
        if not np.isfinite(row['Serbest nakit akışı']) and np.isfinite(row['İşletme nakit akışı']) and np.isfinite(row['Yatırım harcaması']):
            row['Serbest nakit akışı']=row['İşletme nakit akışı']-abs(row['Yatırım harcaması'])
        row['Net borç']=row['Toplam borç']-row['Nakit']
        row['Net marj %']=100*pro_ratio(row['Net kâr'],row['Gelir'])
        row['ROE (dönem sonu) %']=100*pro_ratio(row['Net kâr'],row['Özkaynak'])
        result.append(row)
    return pd.DataFrame(result,columns=['Mali dönem',*PRO_FIELDS,'Net borç','Net marj %','ROE (dönem sonu) %'])


def pro_fetch_financial(symbol):
    t=yf.Ticker(symbol); issues=[]; tables={}
    try: info=t.get_info() or {}
    except Exception as exc: info={};issues.append('Şirket bilgisi: '+str(exc)[:150])
    for key,attr in [('income','income_stmt'),('balance','balance_sheet'),('cash','cashflow')]:
        try:
            df=getattr(t,attr);tables[key]=df
            if df is None or df.empty:issues.append(attr+': veri yok')
        except Exception as exc: issues.append(attr+': '+str(exc)[:150])
    return info,pro_financial_history(tables),issues


def pro_sector(info):
    sector=str(info.get('sector') or '').lower(); industry=str(info.get('industry') or '').lower()
    if 'reit' in industry:return 'REIT'
    if 'financial' in sector or any(x in industry for x in ('bank','insurance','credit services','capital markets')):return 'Finans'
    if not sector:return 'Bilinmiyor'
    if 'real estate' in sector:return 'Gayrimenkul'
    return 'Faaliyet şirketi'


def pro_projection(info,history):
    warnings=[]; rows=[]; assumptions={}; model=pro_sector(info)
    if history.empty:return pd.DataFrame(),{},['Yıllık mali tablo yok.']
    actual=history[history['Gelir'].notna()|history['Net kâr'].notna()]
    if actual.empty:return pd.DataFrame(),{},['Gelir ve kâr verisi yok.']
    last=actual.iloc[0]; year=int(last['Mali dönem'][:4]); currency=info.get('financialCurrency'); quote_currency=info.get('currency')
    if year<2023 or year>2026:return pd.DataFrame(),{},['2027–2029 projeksiyonu için son mali dönem uygun değil (2023–2026 gerekli).']
    rev=pro_num(last['Gelir']); profit=pro_num(last['Net kâr']); equity=pro_num(last['Özkaynak']); ffo=pro_num(last['FFO']); eps=pro_num(last['EPS']); ebitda=pro_num(last['EBITDA']); fcf=pro_num(last['Serbest nakit akışı'])
    shares=pro_num(info.get('sharesOutstanding')); price=pro_num(info.get('currentPrice'))
    if not np.isfinite(price):price=pro_num(info.get('regularMarketPrice'))
    same_currency=bool(currency and quote_currency and currency==quote_currency)
    if not same_currency:warnings.append('Raporlama ve işlem para birimi farklı/bilinmiyor; hisse başına değerleme kapalı (kur/ADR dönüşümü yapılmıyor).')
    if info.get('quoteType') not in (None,'EQUITY'):same_currency=False;warnings.append('Hisse dışı enstrüman: değerleme kapalı.')
    if any(x in str(info.get('longName') or '').lower() for x in (' adr','depositary receipt','depositary shares')):
        same_currency=False;warnings.append('ADR/pay dönüşüm oranı doğrulanmadı; değerleme kapalı.')
    if not np.isfinite(shares) or shares<=0:warnings.append('Güncel pay adedi eksik; değerleme kapalı.')
    prior=actual.iloc[1] if len(actual)>1 else None
    growth=np.nan
    if prior is not None and rev>0 and pro_num(prior['Gelir'])>0:
        gap=year-int(prior['Mali dönem'][:4]);growth=(rev/float(prior['Gelir']))**(1/gap)-1 if gap>0 else np.nan
    if not np.isfinite(growth):warnings.append('Tarihsel gelir büyümesi eksik; büyüme gerektiren projeksiyonlar boş.')
    base_growth=float(np.clip(growth,-.25,.25)) if np.isfinite(growth) else np.nan
    if np.isfinite(growth) and base_growth!=growth:warnings.append('Aşırı büyüme baz varsayımında ±%25 ile sınırlandı; nominal (enflasyon düzeltilmedi).')
    margin=pro_ratio(profit,rev); em=pro_ratio(ebitda,rev); fm=pro_ratio(fcf,rev)
    payout=pro_ratio(abs(pro_num(last['Temettü'])),profit)
    if np.isfinite(payout):payout=float(np.clip(payout,0,1))
    if model=='Finans' and not np.isfinite(payout):warnings.append('Temettü dağıtım oranı yok; defter değeri projeksiyonu yapılmadı.')
    if model=='REIT':
        warnings.append('REIT: raporlanmış FFO yoksa P/FFO değerleme yapılmaz; GAAP net kâr ikame edilmez.' if not np.isfinite(ffo) else 'REIT: P/FFO; AFFO ve NAV doğrulanmadı.')
    if model in ('Bilinmiyor','Gayrimenkul'):warnings.append('Sektöre uygun değerleme için yeterli sınıflandırma/NAV yok; fiyat senaryosu boş.')
    # Capital-intensive operating industries: EV/EBITDA less net debt.
    sector=str(info.get('sector') or '').lower(); industry=str(info.get('industry') or '').lower()
    ev_model=model=='Faaliyet şirketi' and (sector in ('industrials','utilities','energy','basic materials') or any(k in industry for k in ('telecom','railroad','airline','steel','automotive')))
    net_debt=pro_num(last['Net borç']); ev_multiple=pro_num(info.get('enterpriseToEbitda'))
    if ev_model and not np.isfinite(net_debt):warnings.append('Net borç eksik; EV/EBITDA fiyat senaryosu boş.')
    # Current market multiples are anchors, not peer-derived fair value or probabilities.
    pe=pro_num(info.get('trailingPE')); pb=pro_num(info.get('priceToBook'))
    pffo=pro_ratio(price*shares,ffo) if same_currency else np.nan
    anchor=pb if model=='Finans' else pffo if model=='REIT' else (ev_multiple if ev_model else pe) if model=='Faaliyet şirketi' else np.nan
    method={'Finans':'P/B','REIT':'P/FFO','Faaliyet şirketi':'EV/EBITDA' if ev_model else 'F/K','Bilinmiyor':'Yok','Gayrimenkul':'Yok'}[model]
    if not np.isfinite(anchor) or anchor<=0:warnings.append('Pozitif güncel '+method+' çarpanı yok; fiyat senaryosu boş.')
    assumptions={'Son gerçekleşen dönem':last['Mali dönem'],'Sektör modeli':model,'Değerleme':method,'Tarihsel gelir büyümesi %':growth*100,'Baz büyüme %':base_growth*100,'Baz net marj %':margin*100,'Güncel çarpan':anchor,'Rapor para birimi':currency,'İşlem para birimi':quote_currency,'Pay adedi (sabit varsayım)':shares,'Temettü dağıtım oranı %':payout*100 if model=='Finans' else np.nan,'Sabit net borç (EV/EBITDA)':net_debt if ev_model else np.nan}
    for name,g_delta,m_delta,multiple_factor in [('Kötümser',-.05,-.03,.8),('Baz',0.,0.,1.),('İyimser',.05,.03,1.2)]:
        g=float(np.clip(base_growth+g_delta,-.35,.35)) if np.isfinite(base_growth) else np.nan
        adjusted_margin=float(np.clip(margin+m_delta,-1,1)) if np.isfinite(margin) else np.nan
        multiple=anchor*multiple_factor if np.isfinite(anchor) and anchor>0 else np.nan
        book=equity
        for y in range(year+1,2030):
            r=rev*(1+g)**(y-year) if rev>0 and np.isfinite(g) else np.nan
            p=r*adjusted_margin if np.isfinite(r) else np.nan
            projected_ffo=ffo*(1+g)**(y-year) if np.isfinite(ffo) and np.isfinite(g) else np.nan
            if model=='Finans':book=book+p*(1-payout) if np.isfinite([book,p,payout]).all() else np.nan
            value_base=book if model=='Finans' else projected_ffo if model=='REIT' else p if model=='Faaliyet şirketi' else np.nan
            value=pro_ratio(value_base,shares)*multiple if same_currency and value_base>0 and np.isfinite(multiple) else np.nan
            if ev_model:
                implied_ev=r*em*multiple
                implied_equity=implied_ev-net_debt
                value=pro_ratio(implied_equity,shares) if same_currency and np.isfinite(implied_ev) and implied_ev>0 and implied_equity>0 else np.nan
            if y>=2027:
                rows.append({'Senaryo':name,'Mali yıl':y,'Gelir':r,'Net kâr':p,'Net marj %':adjusted_margin*100,'EPS (pay sabit)':pro_ratio(p,shares) if same_currency else np.nan,'EBITDA':r*em if model=='Faaliyet şirketi' else np.nan,'Serbest nakit akışı':r*fm if model=='Faaliyet şirketi' else np.nan,'Özkaynak':book if model=='Finans' else np.nan,'FFO':projected_ffo if model=='REIT' else np.nan,'Büyüme %':g*100,'Çarpan':multiple,'Senaryo fiyatı':value,'Fiyata fark %':(value/price-1)*100 if np.isfinite(value) and price>0 else np.nan})
    return pd.DataFrame(rows),assumptions,warnings


def pro_fund_score(info,history):
    if history.empty:return np.nan,[],0
    r=history.iloc[0]; model=pro_sector(info); rules=[]
    if pd.Timestamp(r['Mali dönem']) < pd.Timestamp.today().normalize()-pd.DateOffset(months=24):return np.nan,[],0
    def rule(label,metric,fn):
        if np.isfinite(metric):rules.append((label,100. if fn(metric) else 0.))
    rule('Pozitif net kâr',pro_num(r['Net kâr']),lambda x:x>0)
    rule('Pozitif özkaynak',pro_num(r['Özkaynak']),lambda x:x>0)
    rule('ROE ≥ %10',pro_num(r['ROE (dönem sonu) %']),lambda x:x>=10)
    if len(history)>1:
        g=pro_ratio(pro_num(r['Gelir']),pro_num(history.iloc[1]['Gelir']))
        rule('Gelir artışı',g,lambda x:x>1)
    if model=='Faaliyet şirketi':
        rule('Pozitif FCF',pro_num(r['Serbest nakit akışı']),lambda x:x>0)
        rule('Net borç / EBITDA ≤ 3',pro_ratio(pro_num(r['Net borç']),pro_num(r['EBITDA'])),lambda x:x<=3)
    elif model=='REIT':rule('Pozitif FFO',pro_num(r['FFO']),lambda x:x>0)
    if model in ('Bilinmiyor','Gayrimenkul'):return np.nan,rules,len(rules)
    required=5 if model=='Faaliyet şirketi' else 4
    return (float(np.mean([v for _,v in rules])) if len(rules)>=required else np.nan),rules,len(rules)


def pro_master_score(bt,fund,volume,short=False):
    # Heuristic quality score, not signal, not return forecast. No missing-value reweighting.
    if short:return np.nan
    if not bt or bt['İşlem']<20 or bt['Hata sayısı'] or not np.isfinite(fund):return np.nan
    win=pro_num(bt['Başarı %']); avg=pro_num(bt['Ort. net %']); pf=pro_num(bt['Profit factor']); dd=pro_num(bt['Maks. gerçekleşen DD %'])
    if not np.isfinite([win,avg,pf,dd]).all():return np.nan
    v={'Çok yüksek':100,'Uygun':75,'Orta':45,'Düşük':15}.get(volume)
    if v is None:return np.nan
    technical=.4*win+.3*np.clip(pf/2*100,0,100)+.2*np.clip(50+avg*10,0,100)+.1*np.clip(100-dd*2,0,100)
    return float(.45*technical+.45*fund+.10*v)


def pro_note(name,info,hist,projection,assumptions,warnings):
    if hist.empty:return f'{name}: yıllık mali veri alınamadı. Finansal değerlendirme yapılamıyor.'
    r=hist.iloc[0]; currency=info.get('financialCurrency') or 'para birimi bilinmiyor'
    def fmt(x):return f'{float(x):,.2f}' if np.isfinite(pro_num(x)) else 'veri yok'
    parts=[f"{name} — Sektör: {info.get('sector') or 'bilinmiyor'} / {info.get('industry') or 'bilinmiyor'}. {r['Mali dönem']} mali döneminde gelir {fmt(r['Gelir'])}, net kâr {fmt(r['Net kâr'])}, özkaynak {fmt(r['Özkaynak'])} ({currency}). Net marj %{fmt(r['Net marj %'])}."]
    if len(hist)>1:
        g=pro_ratio(pro_num(r['Gelir']),pro_num(hist.iloc[1]['Gelir']))
        if np.isfinite(g):parts.append(f"Önceki mevcut yıllık döneme kıyasla gelir değişimi %{(g-1)*100:.2f}.")
    if pro_sector(info)=='Faaliyet şirketi':parts.append(f"Serbest nakit akışı: {fmt(r['Serbest nakit akışı'])}; net borç: {fmt(r['Net borç'])}. Negatif nakit akışı ya da yüksek borç ayrıca incelenmelidir.")
    elif pro_sector(info)=='Finans':parts.append(f"Dönem sonu özkaynak kârlılığı %{fmt(r['ROE (dönem sonu) %'])}. Sermaye yeterliliği, riskli krediler ve sigorta karşılıkları bu veriyle doğrulanmadı.")
    elif pro_sector(info)=='REIT':parts.append('FFO, doluluk, borç vadesi ve NAV ayrı incelenmelidir.')
    if not projection.empty:
        p=projection[(projection['Senaryo']=='Baz') & (projection['Mali yıl']==2029)].iloc[0]
        parts.append(f"2029 baz senaryosu: gelir {fmt(p['Gelir'])}, net kâr {fmt(p['Net kâr'])}; {assumptions.get('Değerleme')} senaryo fiyatı {fmt(p['Senaryo fiyatı'])} ({info.get('currency') or 'bilinmiyor'}). Bu bir tahmin modeli, yönetim beklentisi veya fiyat hedefi değildir.")
    if warnings:parts.append('Veri ve model sınırlamaları: '+'; '.join(warnings))
    parts.append('Kaynak: Yahoo Finance yıllık yapılandırılmış mali tablolar. Faaliyet raporu metni, dipnotlar ve bağımsız denetçi görüşü otomatik okunmamıştır.')
    return '\n\n'.join(parts)


# Streamlit arayuzu
from pathlib import Path
import pandas as pd
import yfinance as yf
from urllib.parse import quote
import streamlit as st
st.set_page_config(page_title='Banker Fund & Supertrend & NOSTRADAMUS & Lorentzian',page_icon='📈',layout='wide')
st.title('📈 Hisse Tarayıcı — DUAL PRO V2 + INVESTMENT PRO / 20 Tarama')
st.caption('NASDAQ · NYSE · Almanya · BIST | Güncel mum dahil | SUPER TREND PRO V1')
st.warning('Ücretsiz veriler gecikebilir veya eksik olabilir. Almanya otomatik sembol kaynağı resmî API değildir; tüm hisseler garanti edilmez. 4H mumları saatlik veriden oluşturulur ve TradingView ile farklı olabilir.')
@st.cache_data(ttl=3600,show_spinner=False)
def get_us(): return us_symbols(with_names=True)
@st.cache_data(ttl=3600,show_spinner=False)
def get_de(): return german_symbols(with_names=True)
@st.cache_data(ttl=3600,show_spinner=False)
def get_tr(): return turkish_symbols()
with st.sidebar:
    markets=st.multiselect('Borsalar',['NASDAQ','NYSE','Almanya','BIST'],default=['NASDAQ','NYSE','Almanya'])
    top300=st.checkbox('En büyük 300 şirketi tara (piyasa değeri)',value=False)
    high_only=st.checkbox('Sadece yüksek hacimli sinyalleri göster',value=False)
    batch=st.selectbox('İstek grubu',[5,10,20,30],index=1)
    extra=st.text_input('Ek kontrol hisseleri (virgülle)',placeholder='WDC, SAP.DE, THYAO.IS')
    st.caption('Ek hisseler de taranır. Alman listesi otomatik alınır; CSV yedek olarak kullanılır.')
@st.cache_data(ttl=86400,show_spinner=False)
def lookup_name(symbol):
    try:
        info=yf.Ticker(symbol).get_info()
        return info.get('longName') or info.get('shortName') or 'İsim bulunamadı'
    except Exception:
        return 'İsim bulunamadı'

def display_rows(df):
    df=df.copy()
    for col in ['Day Trade','Ort. günlük hacim','Para birimi','RVOL (tam gün bazlı)']:
        if col not in df: df[col]=None
    if 'Şirket adı' not in df: df['Şirket adı']=''
    df['Şirket adı']=df['Şirket adı'].fillna('').replace('', 'İsim bulunamadı')
    df['Yahoo Finance']=df.Hisse.map(lambda s: 'https://finance.yahoo.com/quote/'+quote(s,safe=''))
    venues={'BIST':'BIST','XETRA':'XETR','FRANKFURT':'FWB','BERLIN':'BER','DÜSSELDORF':'DUS','HAMBURG':'HAM','HANNOVER':'HAN','MÜNCHEN':'MUN','STUTTGART':'STU'}
    df['TradingView']=[ 'https://www.tradingview.com/chart/?symbol='+quote(venues.get(e,e)+':'+(s.rsplit('.',1)[0] if e in venues else s.replace('-','.')),safe='') for s,e in zip(df.Hisse,df.Borsa)]
    extra_cols=[c for c in ['Zaman dilimi','Sinyal yönü','Giriş','Stop Loss','TP1','TP2','TP3','ML geçmiş mum','Aday yönü','AL puanı','SAT puanı','Banker Fund','ML puanı','Haftalık trend','Günlük trend','NOSTRADAMUS','Lorentzian','MASTER açıklama','BB Alt 2','BB Alt 3','BB SMA 20','ST kategori','ST uzaklık %','ST uzaklık ATR','ST AL mum yaşı','ST trend','DUAL eşleşme','DUAL kombinasyon','DUAL veri uyarısı']+['DUAL '+n for n in DUAL_NAMES] if c in df.columns]
    if 'DUAL mod' in df.columns:
        front=['Şirket adı','Borsa','DUAL mod','DUAL kombinasyon','DUAL güncel trend']+['DUAL '+n for n in DUAL_NAMES]
        return df[front+[c for c in ['Durum','Değer','Son fiyat','Day Trade','Ort. günlük hacim','Para birimi','RVOL (tam gün bazlı)','Veri zamanı','TradingView','Yahoo Finance','Hata']+extra_cols if c not in front]]
    return df[['Şirket adı','Borsa','Durum','Değer','Son fiyat','Day Trade','Ort. günlük hacim','Para birimi','RVOL (tam gün bazlı)','Veri zamanı','TradingView','Yahoo Finance','Hata']+extra_cols]

links={'TradingView':st.column_config.LinkColumn('TradingView',display_text='Grafik aç'),'Yahoo Finance':st.column_config.LinkColumn('Yahoo Finance',display_text='Bilgi aç')}
mode=None
st.subheader('Banker Fund — değer < 5')
for label,tf in [('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Banker Fund Tara ({tf})',key='bf'+tf,use_container_width=True): mode=('Banker Fund',tf)
st.subheader('SUPER TREND PRO — ATR 10 / Factor 3')
st_categories=st.multiselect('Supertrend kategorileri',ST_CATEGORIES,default=ST_CATEGORIES)
st_distance=st.slider('Supertrend yakınlık hassasiyeti (ATR)',0.25,1.0,0.5,0.05)
st.caption('Çok yakın: seçilen ATR eşiğinin yarısı; hazırlanıyor ve pullback: tam eşik. Taze AL: mevcut mum dahil son 3 mum.')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} SUPER TREND PRO Tara ({tf})',key='st'+tf,use_container_width=True): mode=('Supertrend',tf)
st.subheader('NOSTRADAMUS — Low / Yeni AL ve SAT')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} NOSTRADAMUS Tara ({tf})',key='nostra'+tf,use_container_width=True): mode=('NOSTRADAMUS',tf)
st.subheader('Lorentzian — Yeni AL ve SAT')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Lorentzian Tara ({tf})',key='lc'+tf,use_container_width=True): mode=('Lorentzian',tf)
st.subheader('MASTER FUSION V2 — deneysel sentez')
preset=st.selectbox('FUSION hassasiyeti',['Agresif','Dengeli','Seçici'],index=1)
threshold=st.slider('FUSION minimum puan',40,100,{'Agresif':55,'Dengeli':65,'Seçici':80}[preset],key='fusion_threshold_'+preset)
require_volume=st.checkbox('FUSION: yüksek hacim zorunlu',value=False)
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'⚡ {label} MASTER SİNYAL ({tf})',key='master'+tf,use_container_width=True): mode=('MASTER',tf)
st.subheader('Bollinger — SMA 20 / Alt bant 2–3 STD')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Bollinger Tara ({tf})',key='bb'+tf,use_container_width=True): mode=('Bollinger',tf)
st.subheader('DUAL SIGNAL PRO — İkili indikatör eşleşmesi')
dual_scan_mode=st.radio('DUAL sinyal modu',['Onaylı AL','Erken fırsat','Dip avcısı'],horizontal=True)
dual_mode=st.radio('DUAL tarama tipi',['İki indikatör seç','Tüm kombinasyonlar'],horizontal=True)
if dual_mode=='İki indikatör seç':
    dual_a=st.selectbox('Birinci indikatör',DUAL_NAMES)
    dual_b=st.selectbox('İkinci indikatör',[n for n in DUAL_NAMES if n!=dual_a])
    dual_selected=[dual_a,dual_b]
else:
    dual_selected=DUAL_NAMES
dual_window=st.radio('DUAL sinyal aralığı (mum)',[1,3,5],index=1,horizontal=True)
st.caption('AL sinyalleri son N mumda ve güncel trend AL olmalı. Dip ve erken yaklaşım koşulları güncel mumda aranır. Dip avcısı: Banker Fund + Bollinger. Erken fırsat: Supertrend yaklaşımı + diğer koşul.')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} DUAL PRO ({tf})',key='dual'+tf,use_container_width=True): mode=('DUAL',tf)

if mode:
    kind,tf=mode; symbols=[]; warnings=[]; names={}
    if any(m in markets for m in ['NASDAQ','NYSE']):
        try:
            us, us_names = get_us(); names.update(us_names); symbols.extend((s,e) for s,e in us if e in markets)
        except Exception as exc: warnings.append('ABD liste hatası: '+str(exc))
    if 'Almanya' in markets:
        try:
            de,err,de_names=get_de(); names.update(de_names); symbols.extend(de); warnings.extend(err)
        except Exception as exc: warnings.append('Almanya liste hatası: '+str(exc))
        path=Path(__file__).with_name('xetra_symbols.csv')
        if path.exists():
            try: symbols.extend((s.strip().upper(),'XETRA') for s in pd.read_csv(path,comment='#')['symbol'].dropna() if s.strip().upper().endswith('.DE'))
            except Exception as exc: warnings.append('CSV hatası: '+str(exc))
    if 'BIST' in markets:
        try:
            tr,err,tr_names=get_tr(); names.update(tr_names); symbols.extend(tr); warnings.extend(err)
        except Exception as exc: warnings.append('BIST liste hatası: '+str(exc))
    symbols=list(dict.fromkeys(symbols))
    if top300:
        selected=[]
        for m in markets:
            pool=[x for x in symbols if (x[1]==m if m!='Almanya' else x[1] not in ('NASDAQ','NYSE','BIST'))]
            try:
                ranked=market_cap_rank(pool,m)
                if len(ranked)<300: warnings.append(f'{m}: piyasa değeriyle eşleşen {len(ranked)} şirket bulundu; 300 garanti değil.')
                selected.extend(ranked)
            except Exception as exc: warnings.append(f'{m}: piyasa değeri sıralaması alınamadı; bu piyasa atlandı: {exc}')
        symbols=selected
    for s in ([] if top300 else extra.upper().split(',')):
        s=s.strip()
        if s and not any(x[0]==s for x in symbols): symbols.append((s,'BIST' if s.endswith('.IS') else 'XETRA' if s.endswith('.DE') else 'FRANKFURT' if s.endswith('.F') else 'NASDAQ'))
    for msg in dict.fromkeys(warnings): st.warning(msg)
    if not symbols: st.error('Taranacak hisse yok.'); st.stop()
    rows=[]; progress=st.progress(0)
    timeframes=[tf]
    for ti,tf in enumerate(timeframes):
        for offset in range(0,len(symbols),batch):
            group=symbols[offset:offset+batch]; error=None
            try: frames=download_batch(list(dict.fromkeys(s for s,e in group)),period=('730d' if tf=='4H' else 'max') if kind in ('Lorentzian','MASTER','DUAL') else ('60d' if tf=='4H' else '3y' if tf=='1W' else '9mo'),interval='1h' if tf=='4H' else '1d')
            except Exception as exc: frames={}; error=str(exc)
            daily_frames=frames
            if tf=='4H':
                try: daily_frames=download_batch(list(dict.fromkeys(s for s,e in group)),period='max' if kind=='MASTER' else '1y' if kind=='Supertrend' else '3mo',interval='1d')
                except Exception: daily_frames={}
            for s,e in group:
                row={'Hisse':s,'Şirket adı':names.get(s,''),'Borsa':e,'Durum':'Hata','Değer':None,'Son fiyat':None,'Veri zamanı':None,'Hata':'','Zaman dilimi':tf}
                row.update(liquidity(daily_frames.get(s),e))
                row['Para birimi']='USD' if e in ('NASDAQ','NYSE') else 'TRY' if e=='BIST' else 'EUR'
                try:
                    frame=frames.get(s)
                    if frame is None or frame.empty: raise ValueError(error or 'Veri alınamadı')
                    candles=candles_for(frame,tf,e)
                    if kind=='Banker Fund':
                        val=calc_fundtrend(candles)
                        if not pd.notna(val): raise ValueError('Fundtrend hesaplanamadı / yetersiz mum')
                        hit=val<5
                    elif kind=='NOSTRADAMUS':
                        hit,val,details=nostradamus(candles); row.update(details)
                    elif kind=='MASTER':
                        daily=daily_frames.get(s)
                        if daily is None: raise ValueError('MASTER: günlük veri yok')
                        hit,val,details=master_fusion(daily,candles,tf,e,row,threshold,require_volume); row.update(details)
                    elif kind=='Lorentzian':
                        hit,val,details=lorentzian(candles); row.update(details)
                    elif kind=='DUAL':
                        hit,val,details=dual_signal(candles,e,dual_selected,dual_window,st_distance,st_categories,dual_scan_mode); row.update(details)
                    elif kind=='Bollinger':
                        hit,val,details=bollinger_zone(candles); row.update(details)
                    else: hit,val,details=supertrend_pro(candles,daily_frames.get(s),e,st_categories,st_distance); row.update(details)
                    row.update({'Durum':'Sinyal' if hit else 'Sinyal yok','Değer':round(val,6),'Son fiyat':float(candles.Close.iloc[-1]),'Veri zamanı':str(frame.index[-1])})
                except Exception as exc: row['Hata']=str(exc)[:200]
                rows.append(row)
            progress.progress(min(1,(ti*len(symbols)+offset+len(group))/(len(symbols)*len(timeframes))),text=f'{tf}: {offset+len(group)}/{len(symbols)} tarandı')
    for row in rows:
        if row['Durum']=='Sinyal' and not row['Şirket adı']:
            row['Şirket adı']=lookup_name(row['Hisse'])
    if kind=='MASTER':
        for row in sorted((r for r in rows if r['Durum']=='Sinyal yok'),key=lambda r:r['Değer'],reverse=True)[:20]:
            if not row['Şirket adı']: row['Şirket adı']=lookup_name(row['Hisse'])
        st.session_state['fusion_settings']=(threshold,require_volume)
    st.session_state['results']=(mode,rows,warnings)
    st.session_state['pro_scan_settings']={'st_categories':list(st_categories),'st_distance':st_distance,'dual_selected':list(dual_selected),'dual_window':dual_window,'dual_scan_mode':dual_scan_mode,'threshold':threshold,'require_volume':require_volume}
    for _key in ('pro_results','pro_selected','pro_run_parameters'):
        st.session_state.pop(_key,None)
if 'results' in st.session_state:
    (kind,tf),rows,warnings=st.session_state['results']; df=pd.DataFrame(rows); hits=df[df.Durum=='Sinyal']; errors=df[df.Durum=='Hata']
    st.subheader(f'{kind} — {tf}')
    a,b,c,d=st.columns(4); a.metric('Denenen',len(df)); b.metric('Hesaplanan',len(df)-len(errors)); c.metric('Sinyal',len(hits)); d.metric('Hata',len(errors))
    st.caption('Değer: Banker Fund veya Supertrend çizgisi. NOSTRADAMUS hedefleri sinyal mumunun kapanış fiyatı ve ATR14 üzerinden hesaplanır. Güncel mum değişebilir. Veri zamanı sağlayıcının son mumudur.')
    if kind=='DUAL':
        st.caption('Değer = eşleşen farklı indikatör sayısı. AL modu güncel trendi kontrol eder. Dip ve erken fırsat güncel koşullardır; kesin AL değildir.')
        hits=hits.sort_values('Değer',ascending=False)
    if kind=='Supertrend':
        st.caption('Yeni/Taze AL dışındaki kategoriler kesin AL sinyali değildir. Uzaklık güncel Supertrend çizgisine göre hesaplanır; haftalık trend bilgi amaçlıdır.')
        if 'ST kategori' in hits:
            hits=hits.assign(_order=hits['ST kategori'].map({k:i for i,k in enumerate(ST_CATEGORIES)})).sort_values(['_order','ST uzaklık ATR']).drop(columns='_order')
    if kind=='Bollinger': st.caption('Değer = standart sapma cinsinden fiyat konumu. Sinyal = alt bant 3 ile alt bant 2 arasında fiyat; AL önerisi değildir. SMA20, güncel mum dahil.')
    if kind=='Lorentzian': st.caption('Değer = ML puanı (-8 ile +8). Geçmiş mum sayısı veri sağlayıcısına bağlıdır; TradingView ile farklı sinyal oluşabilir. Orijinal göstergede fiyat bazlı TP/SL yoktur.')
    if kind=='MASTER':
        st.caption('Deneysel puan, başarı olasılığı değildir. Güncel mumlar değişebilir. TP1/2/3 = 1/2/3R; geçmiş performans doğrulanmadı.')
        hits=hits.sort_values('Değer',ascending=False)
    query=st.text_input("Şirket adına göre sinyal ara")
    if high_only and 'Day Trade' in hits: hits=hits[hits['Day Trade'].isin(['Uygun','Çok yüksek'])]
    st.caption('Hacim: önceki 20 günlük kapanış × lot ortalaması; RVOL bugünkü hacim / önceki 20 tam gün ortalaması (seans saatine göre düzeltilmez). BIST için sabit eşikler: 500 milyon TL çok yüksek, 100 milyon TL uygun, 20 milyon TL orta; altı düşük. Bunlar yaklaşık tarama eşikleridir. Spread ölçülmez. Top 300 her seçili piyasa için ayrı; ek kontrol kodları bu modda kapalıdır.')
    shown=display_rows(hits)
    shown=shown[shown["Şirket adı"].str.contains(query,case=False,regex=False)]
    st.dataframe(shown,hide_index=True,use_container_width=True,column_config=links)
    st.download_button('Sinyalleri CSV indir',display_rows(hits).to_csv(index=False).encode('utf-8-sig'),'sinyaller.csv')
    if kind=='MASTER':
        st.caption(f'Taramada kullanılan ayarlar: {st.session_state.get("fusion_settings",(65,False))}')
        candidates=df[df.Durum=='Sinyal yok'].sort_values('Değer',ascending=False).head(20)
        st.subheader('En güçlü 20 fırsat adayı — AL/SAT sinyali değildir')
        st.dataframe(display_rows(candidates),hide_index=True,use_container_width=True,column_config=links)
        if len(errors)==len(df): st.error('Hiçbir hisse hesaplanamadı. Aşağıdaki hata sütununu kontrol edin.')
    with st.expander('Tüm taranan hisseler / WDC kontrolü'):
        query=st.text_input('Şirket adı veya kod ile ara',key='query'); all_rows=display_rows(df); st.dataframe(all_rows[all_rows['Şirket adı'].str.contains(query,case=False,regex=False) | df.Hisse.str.contains(query,case=False,regex=False)],hide_index=True,column_config=links)
        st.download_button('Tüm sonuçları CSV indir',display_rows(df).to_csv(index=False).encode('utf-8-sig'),'tum_sonuclar.csv')
    if len(errors) or warnings: st.warning('Tarama kapsamı eksik olabilir; veri ve liste hatalarını kontrol edin.')

# --- PRO sonuç analizi; taramadan sonra isteğe bağlı, ayrı oturum durumu ---
if 'results' in st.session_state and 'pro_scan_settings' in st.session_state:
    st.divider()
    st.header('BACKTEST PERFORMANCE PRO · FUNDAMENTAL ANALYSIS & FORECAST PRO')
    st.caption('Seçili sinyaller üzerinde, tarama ayarları sabitlenerek çalışır. Ana 20 tarama değişmedi. Analiz için ayrı düğme kullanılır.')
    (pro_kind,pro_tf),pro_rows,_=st.session_state['results']
    pro_hits=[r for r in pro_rows if r['Durum']=='Sinyal']
    if pro_hits:
        pro_names={r['Hisse']:r for r in pro_hits}
        pro_selected=st.multiselect('Analiz edilecek şirketler (en çok 5)',list(pro_names),default=list(pro_names)[:1],format_func=lambda s:(pro_names[s]['Şirket adı'] or s)+' — '+pro_names[s]['Borsa'],key='pro_selected')
        c1,c2,c3=st.columns(3)
        with c1:
            pro_years=st.selectbox('Backtest hedef geçmişi (yıl)',[1,2,5],index=1)
            pro_hold=st.number_input('En fazla açık kalınacak mum',1,60,10)
        with c2:
            pro_max=st.selectbox('En fazla değerlendirilecek son sinyal mumu',[30,60,120,250,500],index=0 if pro_kind in ('MASTER','Lorentzian','DUAL') else 3)
            pro_stop=st.number_input('Stop (ATR14 katsayısı)',0.25,10.,1.,0.25)
        with c3:
            pro_cost=st.number_input('Tek yön maliyet + kayma (bps)',0.,200.,10.,1.)
            pro_target=st.number_input('Hedef (ATR14 katsayısı)',0.25,20.,2.,0.25)
        pro_side_label=st.radio('Backtest yönü',['Mevcut sinyal yönü','AL / long','SAT / varsayımsal short','AL ve SAT'],horizontal=True)
        st.caption('Kapalı mumlar; mevcut gün ve hafta hariç. Sinyal kapanışı → sonraki mum açılışı. Aynı mumda stop ve hedef varsa stop öncelikli. Bir seferde bir pozisyon, kalan süresi eksik işlemler yok. SAT varsayımsal açığa satış; borçlanma maliyeti/temettü yok. Fiyat getirisi, portföy performansı değildir. TP1–3, gerçek çıkışa kadar 1R/2R/3R erişimi; seçilen hedef üzerindeki TP oranları boş bırakılır. Son N sınırı ve veri erişimi hedeflenen yıl sayısını kısaltabilir.')
        if pro_kind in ('MASTER','Lorentzian','DUAL'):st.warning('ML içeren geçmiş sinyaller her tarih için ayrı geçmiş veriyle yeniden hesaplanır; yavaş olabilir. Önce 30 mum ve tek şirket ile deneyin.')
        pro_do_bt=st.checkbox('Backtest hesapla',value=True,key='pro_do_bt')
        pro_do_fin=st.checkbox('Finansal analiz + 2027–2029 projeksiyon hesapla',value=True,key='pro_do_fin')
        if st.button('📊 Seçili şirketleri analiz et',key='pro_run',type='primary'):
            if not pro_selected or len(pro_selected)>5 or not (pro_do_bt or pro_do_fin):st.error('1–5 şirket ve en az bir analiz seçin.')
            else:
                pro_results=[]; bar=st.progress(0); cfg=st.session_state['pro_scan_settings']
                for ix,symbol in enumerate(pro_selected):
                    row=pro_names[symbol]; ex=row['Borsa']; entry={'row':row,'bt':{},'trades':pd.DataFrame(),'history':pd.DataFrame(),'forecast':pd.DataFrame(),'assumptions':{},'note':'','warnings':[],'fund':np.nan,'fund_rules':[],'master':np.nan,'direction':'','source':f'https://finance.yahoo.com/quote/{quote(symbol,safe="")}/financials/','fetch_time':datetime.now(timezone.utc).isoformat()}
                    current=str(row.get('Sinyal yönü','')); side=(-1 if current.endswith('SAT') else 1) if pro_side_label=='Mevcut sinyal yönü' else 1 if pro_side_label=='AL / long' else -1 if pro_side_label.startswith('SAT') else 0
                    entry['direction']='AL' if side==1 else 'SAT' if side==-1 else 'AL ve SAT'
                    if pro_do_bt:
                        try:
                            daily_raw=download_batch([symbol],period='max',interval='1d').get(symbol)
                            if daily_raw is None or daily_raw.empty:raise ValueError('Günlük tarihsel veri yok')
                            daily=pro_closed(daily_raw,'1D',ex)
                            raw=download_batch([symbol],period='730d',interval='1h').get(symbol) if pro_tf=='4H' else daily_raw
                            if raw is None or raw.empty:raise ValueError('Seçilen periyot için tarihsel veri yok')
                            candles=pro_closed(raw,pro_tf,ex)
                            entry['bt'],entry['trades']=pro_backtest(candles,daily,pro_kind,pro_tf,ex,cfg,pro_years,pro_max,int(pro_hold),float(pro_stop),float(pro_target),float(pro_cost),side,lambda f:bar.progress(min(1.,(ix+.8*f)/len(pro_selected)),text=f'{ix+1}/{len(pro_selected)}: {row["Şirket adı"]} backtest'))
                            if entry['bt']['İşlem']<20:entry['warnings'].append('Backtest: 20’den az işlem; istatistiksel güven zayıf.')
                            if pro_tf=='4H' and pro_years>1:entry['warnings'].append('Saatlik geçmiş sağlayıcı tarafından yaklaşık 730 günle sınırlı; daha kısa olabilir.')
                            if pro_kind=='MASTER' and pro_tf=='4H':entry['warnings'].append('MASTER 4H backtest: gün içi günlük/haftalık veriye geleceği taşımamak için önceki günlük kapanışlar kullanılır; canlı koşuldan farklı olabilir.')
                        except Exception as exc:entry['warnings'].append('Backtest: '+str(exc)[:250])
                    if pro_do_fin:
                        try:
                            info,hist,issues=pro_fetch_financial(symbol)
                            entry['history']=hist; entry['warnings'].extend(issues)
                            fc,assumptions,issues=pro_projection(info,hist);entry['forecast']=fc;entry['assumptions']=assumptions;entry['warnings'].extend(issues)
                            entry['fund'],entry['fund_rules'],_=pro_fund_score(info,hist)
                            entry['note']=pro_note(row['Şirket adı'] or symbol,info,hist,fc,assumptions,entry['warnings'])
                        except Exception as exc:entry['warnings'].append('Finansal analiz: '+str(exc)[:250])
                    entry['master']=pro_master_score(entry['bt'],entry['fund'],row.get('Day Trade'),short=(side!=1 or current.endswith('SAT')))
                    pro_results.append(entry);bar.progress((ix+1)/len(pro_selected),text=f'{ix+1}/{len(pro_selected)} analiz tamamlandı')
                st.session_state['pro_results']=pro_results
                st.session_state['pro_run_parameters']={'Yıl':pro_years,'Aday mum üst sınırı':pro_max,'Maks. bekleme mumu':pro_hold,'Stop ATR':pro_stop,'Hedef ATR':pro_target,'Tek yön bps':pro_cost,'Yön':pro_side_label}
        if 'pro_results' in st.session_state:
            results=st.session_state['pro_results']; summary=[]
            for item in results:
                row=item['row']; b=item['bt']; summary.append({'Şirket adı':row['Şirket adı'],'Borsa':row['Borsa'],'Yön':item['direction'],'MASTER INVESTMENT SCORE':item['master'],'Finansal kalite /100':item['fund'],**b,'Veri uyarısı':'; '.join(item['warnings'])})
            summ=pd.DataFrame(summary).sort_values('MASTER INVESTMENT SCORE',ascending=False,na_position='last')
            st.subheader('MASTER INVESTMENT SCORE — analiz sonuçları')
            st.caption('Deneysel uzun yönlü kalite skoru: %45 geçmiş teknik performans, %45 finansal kalite, %10 hacim. En az 20 işlem, hatasız deneme ve yeterli finansal veri gerekir. Eksik veri varsa skor boş; başarı olasılığı, AL önerisi veya doğrulanmış model değildir. Farklı periyot ve sektör skorları doğrudan karşılaştırılmamalıdır.')
            st.write('Kullanılan backtest ayarları:',st.session_state['pro_run_parameters'])
            st.dataframe(summ,hide_index=True,use_container_width=True)
            st.download_button('Analiz sonuçları CSV indir',summ.to_csv(index=False).encode('utf-8-sig'),'pro_sonuclar.csv',key='pro_summary_csv')
            for ix,item in enumerate(results):
                row=item['row']; name=row['Şirket adı'] or row['Hisse']; b=item['bt']
                with st.expander(name+' — detaylı analiz',expanded=ix==0):
                    st.caption(f"Veri çekim zamanı (UTC): {item['fetch_time']} · Kaynak: {item['source']}")
                    st.markdown(f"[Yahoo Finance mali tablolar]({item['source']}) · [yfinance veri erişim belgeleri](https://ranaroussi.github.io/yfinance/reference/yfinance.financials.html)")
                    if b:
                        st.markdown('**BACKTEST PERFORMANCE PRO**')
                        st.dataframe(pd.DataFrame([b]),hide_index=True,use_container_width=True)
                        st.caption('PF = kazançlar / kayıplar (net işlem yüzdeleri). Drawdown yalnızca kapanan işlemlerin bileşik eğrisi; açık pozisyon düşüşü dahil değil. Backtest, tarihsel sinyal performansını test eder; güncel evrende seçim ve sağkalım yanlılığı olabilir. Parametreler dış örneklemde doğrulanmadı.')
                        if not item['trades'].empty:
                            st.dataframe(item['trades'],hide_index=True,use_container_width=True)
                            st.download_button('İşlemleri CSV indir',item['trades'].to_csv(index=False).encode('utf-8-sig'),f"{row['Hisse']}_backtest.csv",key=f'pro_trades_{ix}')
                    if not item['history'].empty:
                        st.markdown('**FUNDAMENTAL ANALYSIS & FORECAST PRO**')
                        st.caption('Yıllık mali dönem sonu; tutarlar raporlama para biriminde, ölçeklenmemiş. Boş = veri yok. Güncel/yeni yayımlanan veya yeniden düzenlenen tablolar; geçmiş tarihte yayımlanmış halini temsil etmez. Backtestte finansal veriler kullanılmaz.')
                        st.dataframe(item['history'],hide_index=True,use_container_width=True)
                        st.download_button('Mali tabloları CSV indir',item['history'].to_csv(index=False).encode('utf-8-sig'),f"{row['Hisse']}_finansal.csv",key=f'pro_hist_{ix}')
                        if item['fund_rules']:st.write('Finansal kalite kriterleri (geçti=100, geçmedi=0):',dict(item['fund_rules']))
                    if not item['forecast'].empty:
                        st.markdown('**2027–2029 · Kötümser / Baz / İyimser**')
                        st.caption('Varsayımlar: tarihsel nominal büyüme (baz ±25% sınırı), kötü/iyi büyüme ±5 yüzde puanı, net marj ±3 puan, güncel çarpan ×0,8/1,0/1,2. EBITDA ve FCF marjı sabit. Pay adedi ve EV/EBITDA modelinde son mali dönem net borcu sabit; finansal şirketlerde defter değeri kârın dağıtılmayan kısmı ile büyütülür. Eksik finansal veri tahminle doldurulmaz. Senaryo fiyatları iskonto edilmemiş gelecekteki nominal değerlerdir, hedef fiyat veya uzman tahmini değildir.')
                        st.write('Varsayımlar:',item['assumptions'])
                        st.dataframe(item['forecast'],hide_index=True,use_container_width=True)
                        st.download_button('Projeksiyonu CSV indir',item['forecast'].to_csv(index=False).encode('utf-8-sig'),f"{row['Hisse']}_2027_2029.csv",key=f'pro_fc_{ix}')
                    if item['note']:
                        st.markdown('**Türkçe şirket bilgi notu**');st.write(item['note'])
                        st.download_button('Bilgi notunu indir',item['note'].encode('utf-8'),f"{row['Hisse']}_bilgi_notu.txt",key=f'pro_note_{ix}')
                    for issue in item['warnings']:st.warning(issue)
    else:st.info('Analiz için önce bir taramada sinyal bulunması gerekir.')
