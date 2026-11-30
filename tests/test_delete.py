"""รัน: python tests/test_delete.py — ทดสอบการลบค่าใช้จ่ายบ้าน / งวดผ่อน / แผนผ่อน"""
import harness

def fresh(): return harness.load()

def test_delete_house_expense():
    db=fresh()
    a=db.add_house_expense('u',1,{'expense_type':'ค่าน้ำ','amount':100})
    b=db.add_house_expense('u',1,{'expense_type':'ค่าไฟ','amount':200})
    assert len(db.get_house_expenses(1))==2
    assert db.delete_house_expense('u',1,a['id']) is True
    left=db.get_house_expenses(1); assert [x['id'] for x in left]==[b['id']]
    assert db.delete_house_expense('u',2,b['id']) is False      # คนละบ้านลบไม่ได้
    assert db.delete_house_expense('u',1,9999) is False

def test_delete_house_expense_needs_feature():
    db=fresh(); a=db.add_house_expense('u',1,{'expense_type':'ค่าน้ำ','amount':100})
    db.user_has_feature=lambda *x,**k: False
    assert db.delete_house_expense('u',1,a['id']) is False
    assert len(db.get_house_expenses(1))==1

def _plan(db,hid=1):
    db.add_installment('u',hid,{'name':'iPhone','financed_amount':30000,'total_installments':10,'monthly_payment':3000,'interest_type':'none'})
    return db.get_installments(hid)[0]

def test_delete_installment_payment():
    db=fresh(); p=_plan(db)
    db.add_installment_payment('u',1,{'plan_id':p['id'],'amount':3000,'principal':3000,'payment_date':'2026-11-01'})
    db.add_installment_payment('u',1,{'plan_id':p['id'],'amount':999,'principal':999,'payment_date':'2026-11-02'})   # ใส่ผิด
    pl=db.get_installments(1)[0]; assert pl['paid_count']==2
    wrong=[x for x in pl['payments'] if x['amount']==999][0]
    assert db.delete_installment_payment('u',1,wrong['id']) is True
    pl=db.get_installments(1)[0]; assert pl['paid_count']==1 and pl['remaining']==27000
    assert db.delete_installment_payment('u',2,pl['payments'][0]['id']) is False   # คนละบ้าน

def test_delete_installment_plan():
    db=fresh(); p=_plan(db)
    db.add_installment_payment('u',1,{'plan_id':p['id'],'amount':3000,'principal':3000,'payment_date':'2026-11-01'})
    assert db.delete_installment('u',2,p['id']) is False                 # คนละบ้าน
    db.is_household_admin=lambda *a,**k: False
    assert db.delete_installment('u',1,p['id']) is False                 # ไม่ใช่แอดมิน
    db.is_household_admin=lambda *a,**k: True
    assert db.delete_installment('u',1,p['id']) is True
    assert db.get_installments(1)==[]
    assert db.conn().execute('SELECT COUNT(*) FROM installment_payments').fetchone()[0]==0

if __name__=='__main__':
    for n,f in list(globals().items()):
        if n.startswith('test_'): f(); print('ok',n)
