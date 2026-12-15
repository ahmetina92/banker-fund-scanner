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

# Streamlit arayuzu
from pathlib import Path
import pandas as pd
import yfinance as yf
from urllib.parse import quote
import streamlit as st
st.set_page_config(page_title='Banker Fund & Supertrend & NOSTRADAMUS & Lorentzian',page_icon='📈',layout='wide')
st.title('📈 Hisse Tarayıcı — DUAL SIGNAL PRO V2 / 20 Tarama')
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