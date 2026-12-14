from pathlib import Path
import pandas as pd
import yfinance as yf
from urllib.parse import quote
import streamlit as st
from scanner_core import us_symbols, german_symbols, turkish_symbols, download_batch, candles_for, calc_fundtrend, supertrend, liquidity, market_cap_rank, nostradamus, lorentzian, master_fusion, binance_symbols, binance_rank, binance_candles
st.set_page_config(page_title='Banker Fund & Supertrend & NOSTRADAMUS & Lorentzian',page_icon='📈',layout='wide')
st.title('📈 Banker Fund & Supertrend & NOSTRADAMUS & Lorentzian Tarayıcı')
st.caption('NASDAQ · NYSE · Almanya · BIST · Binance | Güncel mum dahil')
st.warning('Ücretsiz veriler gecikebilir veya eksik olabilir. Almanya otomatik sembol kaynağı resmî API değildir; tüm hisseler garanti edilmez. 4H mumları saatlik veriden oluşturulur ve TradingView ile farklı olabilir.')
@st.cache_data(ttl=3600,show_spinner=False)
def get_us(): return us_symbols(with_names=True)
@st.cache_data(ttl=3600,show_spinner=False)
def get_de(): return german_symbols(with_names=True)
@st.cache_data(ttl=3600,show_spinner=False)
def get_tr(): return turkish_symbols()
@st.cache_data(ttl=3600,show_spinner=False)
def get_crypto(): return binance_symbols()
with st.sidebar:
    markets=st.multiselect('Borsalar',['NASDAQ','NYSE','Almanya','BIST','BINANCE'],default=['NASDAQ','NYSE','Almanya'])
    top300=st.checkbox('Top 300 tara (hisse: piyasa değeri, Binance: 24s hacim)',value=False)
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
    df['Yahoo Finance']=[('https://www.binance.com/en/trade/'+s[:-4]+'_USDT' if e=='BINANCE' else 'https://finance.yahoo.com/quote/'+quote(s,safe='')) for s,e in zip(df.Hisse,df.Borsa)]
    venues={'BIST':'BIST','XETRA':'XETR','FRANKFURT':'FWB','BERLIN':'BER','DÜSSELDORF':'DUS','HAMBURG':'HAM','HANNOVER':'HAN','MÜNCHEN':'MUN','STUTTGART':'STU'}
    df['TradingView']=[ 'https://www.tradingview.com/chart/?symbol='+quote(venues.get(e,e)+':'+(s.rsplit('.',1)[0] if e in venues else s.replace('-','.')),safe='') for s,e in zip(df.Hisse,df.Borsa)]
    extra_cols=[c for c in ['Zaman dilimi','Sinyal yönü','Giriş','Stop Loss','TP1','TP2','TP3','ML geçmiş mum','Aday yönü','AL puanı','SAT puanı','Banker Fund','ML puanı','Haftalık trend','Günlük trend','NOSTRADAMUS','Lorentzian','MASTER açıklama'] if c in df.columns]
    return df[['Şirket adı','Borsa','Durum','Değer','Son fiyat','Day Trade','Ort. günlük hacim','Para birimi','RVOL (tam gün bazlı)','Veri zamanı','TradingView','Yahoo Finance','Hata']+extra_cols]

links={'TradingView':st.column_config.LinkColumn('TradingView',display_text='Grafik aç'),'Yahoo Finance':st.column_config.LinkColumn('Yahoo / Binance',display_text='Bilgi aç')}
mode=None
st.subheader('Banker Fund — değer < 5')
for label,tf in [('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Banker Fund Tara ({tf})',key='bf'+tf,use_container_width=True): mode=('Banker Fund',tf)
st.subheader('Supertrend — ATR 10 / Factor 3 / Yeni AL')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Supertrend Tara ({tf})',key='st'+tf,use_container_width=True): mode=('Supertrend',tf)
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
    if 'BINANCE' in markets:
        try:
            crypto,crypto_names=get_crypto(); symbols.extend(crypto); names.update(crypto_names)
        except Exception as exc: warnings.append('Binance liste hatası: '+str(exc))
    symbols=list(dict.fromkeys(symbols))
    if top300:
        selected=[]
        for m in markets:
            pool=[x for x in symbols if (x[1]==m if m!='Almanya' else x[1] not in ('NASDAQ','NYSE','BIST','BINANCE'))]
            try:
                ranked=binance_rank(pool) if m=='BINANCE' else market_cap_rank(pool,m)
                if len(ranked)<300: warnings.append(f'{m}: sıralamayla eşleşen {len(ranked)} şirket bulundu; 300 garanti değil.')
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
            stocks=list(dict.fromkeys(s for s,e in group if e!='BINANCE'))
            try: frames=download_batch(stocks,period=('730d' if tf=='4H' else 'max') if kind in ('Lorentzian','MASTER') else ('60d' if tf=='4H' else '3y' if tf=='1W' else '9mo'),interval='1h' if tf=='4H' else '1d') if stocks else {}
            except Exception as exc: frames={}; error=str(exc)
            daily_frames=frames
            if tf=='4H':
                try: daily_frames=download_batch(stocks,period='max' if kind=='MASTER' else '3mo',interval='1d') if stocks else {}
                except Exception: daily_frames={}
            crypto_errors={}
            for s,e in group:
                if e!='BINANCE': continue
                try:
                    long=kind in ('Lorentzian','MASTER')
                    daily_frames[s]=binance_candles(s,'1d', min(6000, 7*2001) if tf=='1W' and long else 2001 if long else 730 if tf=='1W' else 300)
                    frames[s]=binance_candles(s,'4h',2001 if long else 360) if tf=='4H' else daily_frames[s]
                except Exception as exc: crypto_errors[s]=str(exc)
            for s,e in group:
                row={'Hisse':s,'Şirket adı':names.get(s,''),'Borsa':e,'Durum':'Hata','Değer':None,'Son fiyat':None,'Veri zamanı':None,'Hata':'','Zaman dilimi':tf}
                row.update(liquidity(daily_frames.get(s),e))
                row['Para birimi']='USDT' if e=='BINANCE' else 'USD' if e in ('NASDAQ','NYSE') else 'TRY' if e=='BIST' else 'EUR'
                try:
                    frame=frames.get(s)
                    if frame is None or frame.empty: raise ValueError(crypto_errors.get(s) or error or 'Veri alınamadı')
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
                    else: hit,val=supertrend(candles)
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
    if kind=='Lorentzian': st.caption('Değer = ML puanı (-8 ile +8). Geçmiş mum sayısı veri sağlayıcısına bağlıdır; TradingView ile farklı sinyal oluşabilir. Orijinal göstergede fiyat bazlı TP/SL yoktur.')
    if kind=='MASTER':
        st.caption('Deneysel puan, başarı olasılığı değildir. Güncel mumlar değişebilir. TP1/2/3 = 1/2/3R; geçmiş performans doğrulanmadı.')
        hits=hits.sort_values('Değer',ascending=False)
    query=st.text_input("Şirket / coin adına göre sinyal ara")
    if high_only and 'Day Trade' in hits: hits=hits[hits['Day Trade'].isin(['Uygun','Çok yüksek'])]
    st.caption('Hacim: önceki 20 günlük kapanış × lot ortalaması; RVOL bugünkü hacim / önceki 20 tam gün ortalaması (seans saatine göre düzeltilmez). BIST için sabit eşikler: 500 milyon TL çok yüksek, 100 milyon TL uygun, 20 milyon TL orta; altı düşük. Bunlar yaklaşık tarama eşikleridir. Spread ölçülmez. Binance: USDT eşikleri 50/10/2 milyon; Top 300 son 24 saat USDT işlem hacmine göre. Top 300 her seçili piyasa için ayrı; ek kontrol kodları bu modda kapalıdır.')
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
