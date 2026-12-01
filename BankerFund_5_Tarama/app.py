from pathlib import Path
import pandas as pd
import streamlit as st
from scanner_core import us_symbols, german_symbols, download_batch, candles_for, calc_fundtrend, supertrend
st.set_page_config(page_title='Banker Fund & Supertrend',page_icon='📈',layout='wide')
st.title('📈 Banker Fund & Supertrend Tarayıcı')
st.caption('NASDAQ · NYSE · Almanya | Güncel mum dahil')
st.warning('Ücretsiz veriler gecikebilir veya eksik olabilir. Almanya otomatik sembol kaynağı resmî API değildir; tüm hisseler garanti edilmez. 4H mumları saatlik veriden oluşturulur ve TradingView ile farklı olabilir.')
@st.cache_data(ttl=3600,show_spinner=False)
def get_us(): return us_symbols()
@st.cache_data(ttl=3600,show_spinner=False)
def get_de(): return german_symbols()
with st.sidebar:
    markets=st.multiselect('Borsalar',['NASDAQ','NYSE','Almanya'],default=['NASDAQ','NYSE','Almanya'])
    limit=st.number_input('Her seçili piyasa için maksimum hisse (0 = tümü)',0,30000,0,50)
    batch=st.selectbox('İstek grubu',[5,10,20,30],index=1)
    extra=st.text_input('Ek kontrol hisseleri (virgülle)',placeholder='WDC, SAP.DE')
    st.caption('Ek hisseler de taranır. Alman listesi otomatik alınır; CSV yedek olarak kullanılır.')
mode=None
st.subheader('Banker Fund — değer < 5')
for label,tf in [('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Banker Fund Tara ({tf})',key='bf'+tf,use_container_width=True): mode=('Banker Fund',tf)
st.subheader('Supertrend — ATR 10 / Factor 3 / Yeni AL')
for label,tf in [('4 Saatlik','4H'),('Günlük','1D'),('Haftalık','1W')]:
    if st.button(f'🔎 {label} Supertrend Tara ({tf})',key='st'+tf,use_container_width=True): mode=('Supertrend',tf)
if mode:
    kind,tf=mode; symbols=[]; warnings=[]
    if any(m in markets for m in ['NASDAQ','NYSE']):
        try: symbols.extend((s,e) for s,e in get_us() if e in markets)
        except Exception as exc: warnings.append('ABD liste hatası: '+str(exc))
    if 'Almanya' in markets:
        try:
            de,err=get_de(); symbols.extend(de); warnings.extend(err)
        except Exception as exc: warnings.append('Almanya liste hatası: '+str(exc))
        path=Path(__file__).with_name('xetra_symbols.csv')
        if path.exists():
            try: symbols.extend((s.strip().upper(),'XETRA') for s in pd.read_csv(path,comment='#')['symbol'].dropna() if s.strip().upper().endswith('.DE'))
            except Exception as exc: warnings.append('CSV hatası: '+str(exc))
    symbols=list(dict.fromkeys(symbols))
    if limit:
        symbols=[item for m in markets for item in [x for x in symbols if (x[1]==m if m!='Almanya' else x[1] not in ('NASDAQ','NYSE'))][:limit]]
    for s in extra.upper().split(','):
        s=s.strip()
        if s and not any(x[0]==s for x in symbols): symbols.append((s,'XETRA' if s.endswith('.DE') else 'FRANKFURT' if s.endswith('.F') else 'NASDAQ'))
    for msg in dict.fromkeys(warnings): st.warning(msg)
    if not symbols: st.error('Taranacak hisse yok.'); st.stop()
    rows=[]; progress=st.progress(0)
    for offset in range(0,len(symbols),batch):
        group=symbols[offset:offset+batch]; error=None
        try: frames=download_batch(list(dict.fromkeys(s for s,e in group)),period='60d' if tf=='4H' else '3y' if tf=='1W' else '9mo',interval='1h' if tf=='4H' else '1d')
        except Exception as exc: frames={}; error=str(exc)
        for s,e in group:
            row={'Hisse':s,'Borsa':e,'Durum':'Hata','Değer':None,'Son fiyat':None,'Veri zamanı':None,'Hata':''}
            try:
                frame=frames.get(s)
                if frame is None or frame.empty: raise ValueError(error or 'Veri alınamadı')
                candles=candles_for(frame,tf,e)
                if kind=='Banker Fund':
                    val=calc_fundtrend(candles)
                    if not pd.notna(val): raise ValueError('Fundtrend hesaplanamadı / yetersiz mum')
                    hit=val<5
                else: hit,val=supertrend(candles)
                row.update({'Durum':'Sinyal' if hit else 'Sinyal yok','Değer':round(val,6),'Son fiyat':float(candles.Close.iloc[-1]),'Veri zamanı':str(frame.index[-1])})
            except Exception as exc: row['Hata']=str(exc)[:200]
            rows.append(row)
        progress.progress(min(1,(offset+len(group))/len(symbols)),text=f'{offset+len(group)}/{len(symbols)} tarandı')
    st.session_state['results']=(mode,rows,warnings)
if 'results' in st.session_state:
    (kind,tf),rows,warnings=st.session_state['results']; df=pd.DataFrame(rows); hits=df[df.Durum=='Sinyal']; errors=df[df.Durum=='Hata']
    st.subheader(f'{kind} — {tf}')
    a,b,c,d=st.columns(4); a.metric('Denenen',len(df)); b.metric('Hesaplanan',len(df)-len(errors)); c.metric('Sinyal',len(hits)); d.metric('Hata',len(errors))
    st.caption('Değer: Banker Fund veya Supertrend çizgisi. Veri zamanı sağlayıcının son mumudur.')
    st.dataframe(hits,hide_index=True,use_container_width=True)
    st.download_button('Sinyalleri CSV indir',hits.to_csv(index=False).encode('utf-8-sig'),'sinyaller.csv')
    with st.expander('Tüm taranan hisseler / WDC kontrolü'):
        query=st.text_input('Hisse ara',key='query'); st.dataframe(df[df.Hisse.str.contains(query.upper(),regex=False)],hide_index=True)
        st.download_button('Tüm sonuçları CSV indir',df.to_csv(index=False).encode('utf-8-sig'),'tum_sonuclar.csv')
    if len(errors) or warnings: st.warning('Tarama kapsamı eksik olabilir; veri ve liste hatalarını kontrol edin.')
