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


OHLC = {'Open':'first','High':'max','Low':'min','Close':'last'}
def candles_for(df, timeframe, exchange):
    df = df.sort_index().copy()
    idx = pd.DatetimeIndex(df.index)
    zone = 'America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Berlin'
    if idx.tz is not None:
        idx = idx.tz_convert(zone).tz_localize(None)
    df.index = idx
    if timeframe == '1W':
        return df.resample('W-FRI').agg(OHLC).dropna()
    if timeframe == '4H':
        # Regular-session anchored buckets, reset each trading day.
        anchor = 570 if exchange in ('NASDAQ','NYSE') else (540 if exchange == 'XETRA' else 480)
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
    zone='America/New_York' if exchange in ('NASDAQ','NYSE') else 'Europe/Berlin'
    now=pd.Timestamp.now(tz=zone)
    idx=pd.DatetimeIndex(frame.index)
    dates=idx.tz_convert(zone).date if idx.tz is not None else idx.date
    closed=frame.loc[dates < now.date()]
    hist=closed.tail(20)
    if len(hist)<20 or hist.Volume.isna().any():
        return {'Day Trade':'Veri yok','Ort. günlük hacim':None,'RVOL (tam gün bazlı)':None}
    amount=float((hist.Close*hist.Volume).mean())
    base=float(hist.Volume.mean())
    status='Çok yüksek' if amount>=50e6 else 'Uygun' if amount>=10e6 else 'Orta' if amount>=2e6 else 'Düşük'
    return {'Day Trade':status,'Ort. günlük hacim':round(amount,2),'RVOL (tam gün bazlı)':round(float(frame.Volume.iloc[-1])/base,2) if base>0 and dates[-1]==now.date() and pd.notna(frame.Volume.iloc[-1]) else None}


def market_cap_rank(symbols, market):
    # Rank the discovered universe using screener market capitalization.
    venue_map={'NASDAQ':'NASDAQ','NYSE':'NYSE','XETR':'XETRA','XETRA':'XETRA','FWB':'FRANKFURT','FRA':'FRANKFURT','FWB2':'FRANKFURT','BER':'BERLIN','DUS':'DÜSSELDORF','HAM':'HAMBURG','HAN':'HANNOVER','MUN':'MÜNCHEN','STU':'STUTTGART'}
    suffix={'XETRA':'.DE','FRANKFURT':'.F','BERLIN':'.BE','DÜSSELDORF':'.DU','HAMBURG':'.HM','HANNOVER':'.HA','MÜNCHEN':'.MU','STUTTGART':'.SG'}
    universe=set(symbols); ranked=[]; seen=set(); issuers=set()
    for start in range(0,20000,1000):
        filters=[{'left':'type','operation':'equal','right':'stock'}]
        if market!='Almanya': filters.append({'left':'exchange','operation':'equal','right':market})
        payload={'filter':filters,'options':{'lang':'en'},'symbols':{'query':{'types':[]},'tickers':[]},'columns':['name','exchange','market_cap_basic','description'],'sort':{'sortBy':'market_cap_basic','sortOrder':'desc'},'range':[start,start+999]}
        r=requests.post('https://scanner.tradingview.com/'+('germany' if market=='Almanya' else 'america')+'/scan',json=payload,headers=HEADERS,timeout=35); r.raise_for_status()
        rows=r.json().get('data',[])
        for item in rows:
            name,ex,cap,description=item['d']; venue=venue_map.get(ex); ticker=str(name).replace('.','-') if market!='Almanya' else str(name)+suffix.get(venue,'')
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
