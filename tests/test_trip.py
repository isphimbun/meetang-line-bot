import os, sys, types, asyncio
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT)
import harness
from datetime import date
harness.load()
import fx, chat_trip, chat_query
from chat_trip import classify

class R:
    def __init__(s,status=200,body=None): s.status_code=status; s._b=body
    def json(s): return s._b

def setup(rate=0.231, today=None):
    db=harness.load()
    for m in (fx, chat_trip, chat_query): m.db=db
    chat_trip.fx=fx; fx.db=db
    calls=[]
    def get(url,params=None,timeout=None):
        calls.append(url)
        if 'frankfurter.dev' in url: return R(200,{'amount':1.0,'base':'JPY','date':'2026-11-17','rates':{'THB':rate}})
        return R(500,{})
    fx._get=get
    return db,calls

# ---------- classify ----------
def test_classify_converter_and_rate():
    t=lambda x: classify(x)
    assert t('1000 เยน กี่บาท')==('conv',{'amount':1000.0,'cur':'JPY','dir':'to_thb'})
    assert t('1,000เยนเป็นบาท')[1]['amount']==1000.0 and t('¥1500 กี่บาท')==('conv',{'amount':1500.0,'cur':'JPY','dir':'to_thb'})
    assert t('5000 บาท กี่เยน')==('conv',{'amount':5000.0,'cur':'JPY','dir':'from_thb'})
    assert t('$20 เป็นบาท')[1]['cur']=='USD' and t('100 ดอลลาร์สิงคโปร์ กี่บาท')[1]['cur']=='SGD'
    for x in ('เรทเยน','เยนวันนี้','เยนเท่าไหร่','ค่าเงินเยน','เรทญี่ปุ่น'): assert t(x)==('rate',{'cur':'JPY'}),x
    for x in ('ราเมง 1000 เยน','ค่ารถ 120','กี่บาท','เยนเยน','ซื้อเยนวันนี้ 500','กินข้าว 120'): assert t(x) is None,x

def test_classify_trip_commands():
    assert classify('เริ่มทริปญี่ปุ่น')==('trip_start',{'cur':'JPY','days':14,'name':'ทริปญี่ปุ่น'})
    assert classify('เริ่มทริป ญี่ปุ่น โตเกียว 7 วัน')==('trip_start',{'cur':'JPY','days':7,'name':'โตเกียว'})
    assert classify('เริ่มทริปไปเกาหลี 5 วัน')==('trip_start',{'cur':'KRW','days':5,'name':'ทริปเกาหลี'})
    assert classify('เริ่มทริปดอลลาร์สิงคโปร์')[1]['cur']=='SGD' and 'error' in classify('เริ่มทริป')[1]
    assert classify('เริ่มทริปญี่ปุ่น 500 วัน')[1]['days']==90
    assert classify('จบทริป')==('trip_end',{}) and classify('ทริป')==('trip_info',{}) and classify('สรุปทริป')==('trip_summary',{})
    assert classify('ตั้งเรททริป 0.23')==('trip_rate',{'rate':0.23}) and classify('ตั้งเรททริป อัตโนมัติ')==('trip_rate',{'rate':None})

# ---------- fx ----------
def test_fx_parse_shapes_and_fallback_chain():
    assert fx._parse_frankfurter({'date':'2026-11-17','rates':{'THB':0.23}},'THB')==(0.23,'2026-11-17')
    assert fx._parse_frankfurter([{'date':'2026-11-17','base':'JPY','quote':'THB','rate':0.23}],'THB')==(0.23,'2026-11-17')
    assert fx._parse_frankfurter({'rates':{}},'THB') is None
    db,calls=setup()
    r=fx.get_rate('JPY'); assert r['rate']==0.231 and r['source']=='ECB' and r['date']=='2026-11-17' and not r['stale'] and len(calls)==1
    r=fx.get_rate('JPY'); assert len(calls)==1                               # แคชสด ไม่เรียกซ้ำ
    # frankfurter ล่มทั้งคู่ → open.er-api
    db,calls=setup()
    def get(url,params=None,timeout=None):
        calls.append(url)
        if 'er-api' in url: return R(200,{'result':'success','rates':{'THB':0.2222}})
        raise RuntimeError('down')
    fx._get=get; r=fx.get_rate('JPY'); assert r['rate']==0.2222 and r['source']=='open.er-api.com' and calls[-1].startswith('https://open.er-api.com')
    # ล่มหมด แต่มีแคชเก่า → stale; ไม่มีแคช → None
    db,_=setup(); fx._get=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('down'))
    db.fx_cache_put('JPY/THB','2026-11-10',0.2,'ECB:2026-11-10'); r=fx.get_rate('JPY'); assert r['stale'] and r['rate']==0.2 and r['date']=='2026-11-10'
    # แคชของวันนี้แต่เก่าเกิน 3 ชม. + ดึงใหม่ไม่ได้ → ใช้ต่อแต่ติดธง stale
    today=__import__('datetime').datetime.now(fx.TZ).date().isoformat(); db.fx_cache_put('JPY/THB',today,0.21,'ECB:'+today)
    with db.conn() as c: c.execute("UPDATE fx_rates SET fetched_at='2020-01-01T00:00:00+07:00' WHERE rate_date=?",(today,))
    r=fx.get_rate('JPY'); assert r['stale'] and r['rate']==0.21
    db,_=setup(); fx._get=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('down')); assert fx.get_rate('JPY') is None
    assert fx.get_rate('THB')['rate']==1.0
    db,calls=setup(); fx._get=lambda url,params=None,timeout=None:R(200,{'rates':{'THB':-5}}); assert fx.get_rate('JPY') is None   # เรทผิดปกติถูกปฏิเสธ

# ---------- prepare_entry ----------
def test_prepare_entry_explicit_and_rate_override():
    db,_=setup(0.231)
    r=chat_trip.prepare_entry('ราเมง 1000 เยน','U1','2026-11-18')
    assert r['thb']==231.0 and r['text']=='ราเมง 231.00 บาท' and r['fields']=={'currency':'JPY','original_amount':1000.0,'fx_rate':0.231,'trip_id':None,'pay_method':None}
    assert '¥1,000 × 0.2310 = ฿231.00' in r['notice'] and 'ECB' in r['notice']
    r=chat_trip.prepare_entry('¥1,500 ค่ารถไฟ','U1','2026-11-18'); assert r['thb']==346.5 and r['text']=='346.50 บาท ค่ารถไฟ'
    r=chat_trip.prepare_entry('ราเมง 1000 เยน เรท 0.23','U1','2026-11-18'); assert r['thb']==230.0 and 'เรทที่คุณระบุ' in r['notice'] and 'เรท' not in r['text']
    r=chat_trip.prepare_entry('ราเมง เรท 0.23 1000 เยน','U1','2026-11-18'); assert r['thb']==230.0
    assert chat_trip.prepare_entry('กินข้าว 120','U1','2026-11-18') is None and chat_trip.prepare_entry('ซื้อของ 500 บาท','U1','2026-11-18') is None
    fx._get=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('down'))
    db.fx_cache_latest=lambda pair:None; db.fx_cache_get=lambda pair,d:None
    assert 'ดึงเรทเยนไม่ได้' in chat_trip.prepare_entry('ราเมง 1000 เยน','U1','2026-11-18')['error']

def test_trip_mode_implicit_currency():
    db,_=setup(0.231); today='2026-11-18'
    out=chat_trip.run('trip_start',{'cur':'JPY','days':7,'name':'โตเกียว'},'U1',None,1,today)
    assert 'เริ่มโตเกียวแล้ว' in out and 'ถึง 24 พ.ย.' in out and '0.2310' in out
    r=chat_trip.prepare_entry('ราเมง 1000','U1',today); assert r['thb']==231.0 and r['fields']['trip_id'] and 'โตเกียว · วันที่ 1/7' in r['notice']
    assert chat_trip.prepare_entry('แท็กซี่ 300 บาท','U1',today) is None and chat_trip.prepare_entry('แท็กซี่ ฿300','U1',today) is None   # บาทชัดเจน → ไม่แปลง
    r=chat_trip.prepare_entry('แท็กซี่ 20 ดอลลาร์','U1',today); assert r['fields']['currency']=='USD' and r['fields']['trip_id']
    assert chat_trip.prepare_entry('สวัสดี','U1',today) is None                                  # ไม่มียอด
    assert chat_trip.prepare_entry('ราเมง 1000','U2',today) is None                              # ทริปเป็นรายคน ไม่กระทบคนอื่น

def test_trip_lifecycle_expiry_rate_and_summary():
    db,_=setup(0.231); today='2026-11-18'
    t,prev=db.start_trip('U1',1,'โตเกียว','JPY',3,today); assert prev is None and t['end_date']=='2026-11-20' and t['active']
    t2,prev=db.start_trip('U1',1,'โอซาก้า','JPY',3,today); assert prev['name']=='โตเกียว' and db.get_active_trip('U1',today)['name']=='โอซาก้า'
    for amt,cat in ((1000,'อาหาร'),(2500,'เดินทาง'),(500,'อาหาร')):
        r=chat_trip.prepare_entry(f'x {amt}','U1',today)
        db.add_transaction(user_id='U1',household_id=1,type='expense',amount=r['thb'],category=cat,occurred_at='2026-11-18T10:00:00',**r['fields'])
    db.add_transaction(user_id='U1',household_id=1,type='expense',amount=300,category='เดินทาง',occurred_at='2026-11-18T11:00:00',trip_id=t2['id'])   # จ่ายเป็นบาทในทริป
    sm=db.trip_summary(db.get_active_trip('U1',today),today)
    assert sm['count']==4 and sm['total_foreign']==4000.0 and round(sm['total_thb'],2)==round(4000*0.231+300,2) and sm['categories'][0]['category']=='เดินทาง'
    # ตั้งเรททริป → ปรับรายการเดิมที่เป็นเยน (ไม่แตะรายการบาท)
    t3,n=db.set_trip_rate('U1',0.25,today); assert n==3 and t3['fixed_rate']==0.25
    sm=db.trip_summary(db.get_active_trip('U1',today),today); assert round(sm['total_thb'],2)==4000*0.25+300 and sm['avg_rate'] is not None
    r=chat_trip.prepare_entry('ราเมง 1000','U1',today); assert r['thb']==250.0 and 'เรทของทริป' in r['notice']    # รายการใหม่ใช้เรททริป
    txt=chat_trip.run('trip_summary',{},'U1',None,1,today); assert '¥' in txt and 'เรทเฉลี่ย' in txt and 'เฉลี่ยวันละ' in txt
    # หมดอายุอัตโนมัติ
    assert db.get_active_trip('U1','2026-11-21') is None and chat_trip.prepare_entry('ราเมง 1000','U1','2026-11-21') is None
    assert 'ไม่ได้อยู่ในโหมดทริป' in chat_trip.run('trip_end',{},'U1',None,1,'2026-11-21')
    t,_=db.start_trip('U1',1,'ใหม่','JPY',5,'2026-11-22'); e=chat_trip.run('trip_end',{},'U1',None,1,'2026-11-23'); assert 'จบทริปแล้ว' in e and db.get_active_trip('U1','2026-11-23') is None

def test_edit_rate_and_foreign_amount_via_chat():
    db,_=setup(0.231)
    tx=db.add_transaction(user_id='U1',household_id=1,type='expense',amount=231.0,category='อาหาร',merchant='ราเมง',occurred_at='2026-11-18T10:00:00',currency='JPY',original_amount=1000.0,fx_rate=0.231)
    assert chat_query.classify('แก้ล่าสุด เรท 0.235')[1]=={'id':None,'amount':None,'category':None,'fx_rate':0.235,'original_amount':None,'pay_method':None}
    assert chat_query.classify(f'แก้ {tx["id"]} 1500 เยน')[1]['original_amount']==1500.0
    r=chat_query.run('edit',{'id':None,'amount':None,'category':None,'fx_rate':0.235,'original_amount':None,'pay_method':None},'U1',None,1)
    assert 'เรท 0.2310 → 0.2350' in r and '231 → 235' in r, r
    r=chat_query.run('edit',{'id':tx['id'],'amount':None,'category':None,'fx_rate':None,'original_amount':1500.0,'pay_method':None},'U1',None,1)
    assert '¥1,000 → ¥1,500' in r and '352.5' in r.replace(',',''), r
    plain=db.add_transaction(user_id='U1',household_id=1,type='expense',amount=100.0,category='อื่นๆ',occurred_at='2026-11-18T10:00:00')
    assert 'ไม่ได้บันทึกเป็นเงินต่างประเทศ' in chat_query.run('edit',{'id':plain['id'],'amount':None,'category':None,'fx_rate':0.2,'original_amount':None,'pay_method':None},'U1',None,1)
    assert 'ยอดหรือเรทไม่ถูกต้อง' in chat_query.run('edit',{'id':tx['id'],'amount':None,'category':None,'fx_rate':-1.0,'original_amount':None,'pay_method':None},'U1',None,1)

def test_converter_replies():
    db,_=setup(0.231)
    r=chat_trip.run('conv',{'amount':1000.0,'cur':'JPY','dir':'to_thb'},'U1'); assert '¥1,000 ≈ ฿231.00' in r and 'ไม่ใช่เรทบัตร' in r
    r=chat_trip.run('conv',{'amount':231.0,'cur':'JPY','dir':'from_thb'},'U1'); assert '฿231.00 ≈ ¥1,000' in r
    r=chat_trip.run('rate',{'cur':'JPY'},'U1'); assert '100 เยน = 23.10 บาท' in r and '1 บาท = 4.33 เยน' in r, r

def test_handle_text_entry_flow():
    db,_=setup(0.231)
    class Dummy(types.ModuleType):
        def __getattr__(s,n):
            if n.startswith('__'): raise AttributeError(n)
            return lambda *a,**k: None
    fa=types.ModuleType('fastapi')
    class FastAPI:
        def __init__(s,*a,**k): pass
        def _d(s,*a,**k): return lambda f:f
        get=post=put=delete=patch=api_route=on_event=_d
        def add_middleware(s,*a,**k): pass
        def mount(s,*a,**k): pass
    fa.FastAPI=FastAPI; fa.Request=object; fa.HTTPException=type('HTTPException',(Exception,),{'__init__':lambda s,status_code=0,detail='':None})
    fr=types.ModuleType('fastapi.responses'); fr.FileResponse=fr.JSONResponse=fr.Response=lambda *a,**k:None
    sys.modules.update({'fastapi':fa,'fastapi.responses':fr})
    dm=types.ModuleType('dotenv'); dm.load_dotenv=lambda *a,**k:None; sys.modules['dotenv']=dm
    stub=Dummy('database')      # app.py นำเข้า database แบบ stub (เราเทสต์เฉพาะ handle_text_entry); chat_trip/fx ใช้ฐานข้อมูลจำลองจริงอยู่แล้ว
    os.environ['LINE_CHANNEL_SECRET']='s'
    saved=sys.modules['database']; sys.modules['database']=stub
    try:
        sys.modules.pop('app',None); import importlib; app=importlib.import_module('app')
    finally: sys.modules['database']=saved
    sent=[]; txs=[]
    app.reply=lambda tok,msgs: sent.append(msgs)
    app.add_transaction=lambda **kw:(txs.append(kw) or {'id':1,**kw}); app.transaction_flex=lambda *a:{'type':'flex'}; app.notify_transaction=lambda *a:None
    app.parse_split_instruction=lambda *a,**k:None
    app.prepare_entry=lambda text,uid,today,method=None: chat_trip.prepare_entry(text,uid,today,method)
    ev={'replyToken':'t'}
    asyncio.run(app.handle_text_entry(ev,'U1','ราเมง 1000 เยน',{'members':[]},1))
    kw=txs[-1]; assert kw['amount']==231.0 and kw['currency']=='JPY' and kw['original_amount']==1000.0 and kw['fx_rate']==0.231 and kw['category'] is not None
    assert sent[-1][0]['type']=='flex' and '¥1,000 × 0.2310 = ฿231.00' in sent[-1][1]['text']
    n=len(txs); asyncio.run(app.handle_text_entry(ev,'U1','กินข้าว 120',{'members':[]},1))
    assert txs[-1]['amount']==120.0 and 'currency' not in txs[-1] and 'pay_method' not in txs[-1] and len(sent[-1])==1      # บาทปกติไม่ถูกแตะ
    asyncio.run(app.handle_text_entry(ev,'U1','กินข้าว 120 เงินสด',{'members':[]},1))
    assert txs[-1]['amount']==120.0 and txs[-1]['pay_method']=='cash' and 'currency' not in txs[-1] and txs[-1]['merchant'] in ('กินข้าว','') or txs[-1]['pay_method']=='cash'
    asyncio.run(app.handle_text_entry(ev,'U1','ราเมง 1000 เยน แตะบัตร',{'members':[]},1))
    assert txs[-1]['currency']=='JPY' and txs[-1]['pay_method']=='card' and txs[-1]['amount']==231.0 and '💳 บัตร' in sent[-1][1]['text']
    fx._get=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('down')); db.fx_cache_latest=lambda p:None; db.fx_cache_get=lambda p,d:None
    n=len(txs); asyncio.run(app.handle_text_entry(ev,'U1','ราเมง 1000 เยน',{'members':[]},1))
    assert len(txs)==n and 'ดึงเรทเยนไม่ได้' in sent[-1][0]['text']                                      # ไม่มีเรท → ไม่บันทึกผิดๆ

def test_classify_cash_commands():
    assert classify('กดเงินสด 20000 เยน 4720 บาท')==('cash_in',{'cur':'JPY','foreign':20000.0,'thb':4720.0})
    assert classify('กดเงิน 4720 บาท 20,000 เยน')==('cash_in',{'cur':'JPY','foreign':20000.0,'thb':4720.0})
    assert classify('แลกเงิน ¥10000')==('cash_in',{'cur':'JPY','foreign':10000.0,'thb':None})
    assert 'error' in classify('กดเงินสด 5000')[1]
    assert classify('เงินสดเหลือ')==('cash_balance',{}) and classify('ปรับเรทเงินสด')==('cash_recalc',{}) and classify('ลบกดเงินล่าสุด')==('cash_undo',{})
    assert classify('ตั้งจ่ายด้วย บัตร')==('trip_pay',{'method':'card'}) and classify('ตั้งจ่ายด้วย ไม่ระบุ')==('trip_pay',{'method':''})
    assert classify('ถอนเงิน 5000') is None            # คำสั่งเดิมของระบบ ไม่ถูกแย่ง

def test_cash_wallet_average_rate_and_pay_methods():
    db,_=setup(0.231); today='2026-11-18'
    db.start_trip('U1',1,'โตเกียว','JPY',7,today)
    assert 'ต้องอยู่ในโหมดทริป' in chat_trip.run('cash_balance',{},'U2',None,1,today)
    out=chat_trip.run('cash_in',{'cur':'JPY','foreign':20000.0,'thb':4720.0},'U1',None,1,today)
    assert 'เรท 0.2360' in out and 'เหลือ ¥20,000' in out
    chat_trip.run('cash_in',{'cur':'JPY','foreign':10000.0,'thb':2300.0},'U1',None,1,today)      # เรท 0.23 → เฉลี่ย 7020/30000 = 0.234
    w=db.cash_wallet(db.get_active_trip('U1',today)); assert w['avg_rate']==0.234 and w['withdrawn_foreign']==30000.0 and w['balance_foreign']==30000.0
    # เงินสด → เรทเฉลี่ยเงินสด, บัตร → เรทตลาด
    c=chat_trip.prepare_entry('ราเมง 1000','U1',today,'cash'); assert c['thb']==234.0 and c['fields']['pay_method']=='cash' and 'เรทเฉลี่ยเงินสด' in c['notice'] and 'เหลือ ≈ ¥29,000' in c['notice']
    k=chat_trip.prepare_entry('ของ 1000 เยน','U1',today,'card'); assert k['thb']==231.0 and k['fields']['pay_method']=='card' and '💳 บัตร' in k['notice']
    r=chat_trip.prepare_entry('ของ 1000 เยน เรท 0.24','U1',today,'card'); assert r['thb']==240.0
    for pm,amt in (('cash',1000),('cash',2000),('card',3000),(None,500)):
        r=chat_trip.prepare_entry(f'x {amt}','U1',today,pm)
        db.add_transaction(user_id='U1',household_id=1,type='expense',amount=r['thb'],category='อาหาร',occurred_at='2026-11-18T10:00:00',**r['fields'])
    w=db.cash_wallet(db.get_active_trip('U1',today)); assert w['spent_foreign']==3000.0 and w['balance_foreign']==27000.0
    sm=db.trip_summary(db.get_active_trip('U1',today),today)
    assert sm['by_method']['cash']['foreign']==3000.0 and sm['by_method']['card']['foreign']==3000.0 and sm['by_method']['none']['foreign']==500.0
    txt=chat_trip.run('trip_summary',{},'U1',None,1,today); assert '💵 เงินสด ¥3,000' in txt and '💳 บัตร ¥3,000' in txt and 'เหลือ ¥27,000' in txt, txt
    assert '27,000' in chat_trip.run('cash_balance',{},'U1',None,1,today)
    # ตั้งเรททริป: ข้ามรายการเงินสดเมื่อมีการกดเงินสด
    t,n=db.set_trip_rate('U1',0.25,today); assert n==2        # card + none (ไม่แตะ cash 2 รายการ)
    cash_rows=[r for r in db.get_recent(50,household_id=1) if r.get('pay_method')=='cash']; assert all(abs(r['fx_rate']-0.234)<1e-9 for r in cash_rows)
    # กดเงินเพิ่ม → ปรับเรทเงินสดใหม่ให้ตรงค่าเฉลี่ย
    chat_trip.run('cash_in',{'cur':'JPY','foreign':10000.0,'thb':2600.0},'U1',None,1,today)    # เฉลี่ยใหม่ 9620/40000 = 0.2405
    assert 'ปรับรายการ “เงินสด” 2 รายการ' in chat_trip.run('cash_recalc',{},'U1',None,1,today)
    cash_rows=[r for r in db.get_recent(50,household_id=1) if r.get('pay_method')=='cash']; assert all(abs(r['fx_rate']-0.2405)<1e-9 for r in cash_rows)
    assert 'ลบการกดเงินสดล่าสุดแล้ว' in chat_trip.run('cash_undo',{},'U1',None,1,today) and db.cash_wallet(db.get_active_trip('U1',today))['withdrawn_foreign']==30000.0
    # เงินสดเกินที่กดมา → เตือน
    db.start_trip('U2',1,'ทดสอบ','JPY',3,today); chat_trip.run('cash_in',{'cur':'JPY','foreign':500.0,'thb':115.0},'U2',None,1,today)
    assert 'เงินสดที่ใช้เกินที่กดมา' in chat_trip.prepare_entry('ราเมง 1000','U2',today,'cash')['notice']
    # ไม่มีการกดเงิน: เงินสดใช้เรทตลาด/เรททริปตามปกติ
    db.start_trip('U3',1,'ไม่กดเงิน','JPY',3,today); r=chat_trip.prepare_entry('ราเมง 1000','U3',today,'cash'); assert r['thb']==231.0
    assert 'เยน' in chat_trip.run('cash_in',{'cur':'USD','foreign':100.0,'thb':3500.0},'U3',None,1,today)    # สกุลไม่ตรงทริป
    est=chat_trip.run('cash_in',{'cur':'JPY','foreign':1000.0,'thb':None},'U3',None,1,today); assert 'ประมาณจากเรทตลาด' in est and 'ลบกดเงินล่าสุด' in est

def test_trip_default_pay_and_edit_method():
    db,_=setup(0.231); today='2026-11-18'
    db.start_trip('U1',1,'โตเกียว','JPY',7,today); assert 'บัตร' in chat_trip.run('trip_pay',{'method':'card'},'U1',None,1,today)
    r=chat_trip.prepare_entry('ราเมง 1000','U1',today); assert r['fields']['pay_method']=='card'                 # ใช้ค่าเริ่มต้นของทริป
    r=chat_trip.prepare_entry('ราเมง 1000','U1',today,'cash'); assert r['fields']['pay_method']=='cash'           # ระบุเองชนะค่าเริ่มต้น
    r=chat_trip.prepare_entry('แท็กซี่ 20 ดอลลาร์','U1',today); assert r['fields']['pay_method'] is None            # ค่าเริ่มต้นใช้กับสกุลของทริปเท่านั้น
    tx=db.add_transaction(user_id='U1',household_id=1,type='expense',amount=231.0,category='อาหาร',occurred_at='2026-11-18T10:00:00',currency='JPY',original_amount=1000.0,fx_rate=0.231,pay_method='card')
    assert chat_query.classify('แก้ล่าสุด เงินสด')[1]['pay_method']=='cash' and chat_query.classify('แก้ 5 บัตร')[1]['pay_method']=='card' and chat_query.classify('แก้ล่าสุด ไม่ระบุ')[1]['pay_method']==''
    out=chat_query.run('edit',{'id':None,'amount':None,'category':None,'fx_rate':None,'original_amount':None,'pay_method':'cash'},'U1',None,1); assert '💵 เงินสด' in out
    assert db.get_recent(1,household_id=1)[0]['pay_method']=='cash'
    chat_query.run('edit',{'id':None,'amount':None,'category':None,'fx_rate':None,'original_amount':None,'pay_method':''},'U1',None,1); assert db.get_recent(1,household_id=1)[0]['pay_method'] is None


if __name__=='__main__':
    for k,v in list(globals().items()):
        if k.startswith('test_'): v(); print('ok',k)
