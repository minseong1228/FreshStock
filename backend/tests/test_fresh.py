import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import psycopg,pytest
from fastapi.testclient import TestClient
URL=os.environ.get('TEST_DATABASE_URL')
if not URL: pytest.skip('TEST_DATABASE_URL is required', allow_module_level=True)
os.environ['DATABASE_URL']=URL
from fresh_main import app
@pytest.fixture(autouse=True)
def setup():
    # 사용자 1(owner1, 관리자)이 상추 200g(로트 2개)을 가지고, 사용자 2(other, 재고 담당자)는 빈 재고로 시작한다.
    app.state.test_bypass_auth=True
    app.state.test_user_id=1
    app.state.test_role='admin'
    with psycopg.connect(URL,autocommit=True) as db:
        db.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public')
        db.execute((Path(__file__).resolve().parents[2]/'sql/schema.sql').read_text(encoding='utf-8'))
    with psycopg.connect(URL) as db:
        db.execute("INSERT INTO app_users(username,password_hash,role) VALUES ('owner1','x','admin'),('other','x','staff')")
        db.execute("INSERT INTO storage_locations(owner_id,name) VALUES (1,'냉장고'),(1,'1층'),(1,'2층'),(1,'3층'),(1,'야채칸'),(2,'냉장고')")
        db.execute("INSERT INTO ingredients(owner_id,name,unit,stock,threshold) VALUES (1,'상추','g',200,0)")
        db.execute("INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_at,received_by,expires_on,initial_amount,remaining,request_key,request_hash) VALUES (1,1,1,now()-interval '2 days',1,(now() AT TIME ZONE 'Asia/Seoul')::date+20,100,100,gen_random_uuid(),'t'),(1,1,1,now()-interval '1 day',1,(now() AT TIME ZONE 'Asia/Seoul')::date+2,100,100,gen_random_uuid(),'t')")
    yield
    app.state.test_user_id=1
    app.state.test_role='admin'

def usage(amount=70,policy='FIFO',key=None):
    with TestClient(app) as c: return c.post('/api/usages',headers={'Idempotency-Key':str(key or uuid4())},json={'ingredient_id':1,'amount':amount,'policy':policy})

def receive(c,ingredient_id,body,key=None):
    return c.post(f'/api/ingredients/{ingredient_id}/receipts',headers={'Idempotency-Key':str(key or uuid4())},json=body)

def as_user(user_id,role='staff'):
    app.state.test_user_id=user_id
    app.state.test_role=role

def test_unit_change_keeps_numbers_and_preserves_history_units():
    used=usage(30,'FIFO')
    with TestClient(app) as c:
        changed=c.put('/api/ingredients/1/unit',json={'new_unit':'개','expected_unit_revision':0})
        assert changed.status_code==200 and changed.json()['stock']==170
        assert changed.json()['unit']=='개' and changed.json()['unit_revision']==1
        history=c.get('/api/usages').json()
        assert history[0]['amount']==30 and history[0]['unit']=='g'
        assert c.post(f"/api/usages/{used.json()['id']}/cancel").status_code==200
        assert c.post('/api/usages',headers={'Idempotency-Key':str(uuid4())},json={'ingredient_id':1,'amount':5,'policy':'FIFO','expected_unit_revision':0}).status_code==409
        assert c.post('/api/usages',headers={'Idempotency-Key':str(uuid4())},json={'ingredient_id':1,'amount':5,'policy':'FIFO','expected_unit_revision':1}).status_code==201
        movements=c.get('/api/ingredients/1/movements').json()
        assert any(x['reason']=='USE' and x['unit_snapshot']=='g' for x in movements)
        assert any(x['reason']=='USE_CANCEL' and x['unit_snapshot']=='개' for x in movements)
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==195
        assert db.execute('SELECT old_unit,new_unit FROM ingredient_unit_changes').fetchone()==('g','개')

def test_simultaneous_unit_changes_reject_stale_version():
    def change(unit):
        with TestClient(app) as c:
            return c.put('/api/ingredients/1/unit',json={'new_unit':unit,'expected_unit_revision':0})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(change,['개','kg']))
    assert sorted(r.status_code for r in results)==[200,409]

def test_archived_ingredient_can_be_restored_without_losing_inventory_or_history():
    used=usage(30)
    assert used.status_code==201
    with TestClient(app) as c:
        assert c.delete('/api/ingredients/1').status_code==200
        assert not c.get('/api/ingredients').json()
        assert not c.get('/api/storage/lots').json()
        archived=c.get('/api/ingredients/archived').json()
        assert archived[0]['id']==1 and archived[0]['stock']==170
        assert receive(c,1,{'amount':1,'expires_on':'2099-01-01','location':'냉장고'}).status_code==409
        assert c.get('/api/usages').json()[0]['id']==used.json()['id']
        assert c.post('/api/ingredients/1/restore').status_code==200
        assert c.get('/api/ingredients').json()[0]['stock']==170
        assert c.post(f"/api/usages/{used.json()['id']}/cancel").status_code==200
        assert c.get('/api/ingredients').json()[0]['stock']==200
        assert c.post('/api/ingredients/1/restore').status_code==409
def test_ai_search_missing_key_is_explicit(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    with TestClient(app) as c:
        assert c.post('/api/search/interpret',json={'query':'상추'}).status_code==503

def test_ai_search_validates_model_response(monkeypatch):
    import json
    import fresh_main
    monkeypatch.setenv('GEMINI_API_KEY','test-key')
    fresh_main.gemini_requests.clear()
    result={'ingredient_ids':[1],'location':'냉장고','low_only':False,'expiring_only':True,'no_match':False,'intent':'SEARCH','days_back':0,'days_span':1,'answer':''}
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'candidates':[{'content':{'parts':[{'text':json.dumps(result)}]}}]}
    class FakeClient:
        def __init__(self,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def post(self,*args,**kwargs): return FakeResponse()
    monkeypatch.setattr(fresh_main.httpx,'AsyncClient',FakeClient)
    with TestClient(app) as c:
        response=c.post('/api/search/interpret',json={'query':'냉장고의 임박 상추'})
        assert response.status_code==200 and response.json()['ingredient_ids']==[1]
        result['ingredient_ids']=[999]
        assert c.post('/api/search/interpret',json={'query':'다른 재료'}).status_code==503
        result.update({'ingredient_ids':[],'location':'','expiring_only':False,'intent':'HISTORY'})
        with psycopg.connect(URL) as db:
            db.execute("INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,actor_id) VALUES (1,1,10,'RECEIPT',1)")
        answer=c.post('/api/search/interpret',json={'query':'오늘 재고 변화 있었어?'}).json()
        assert answer['intent']=='HISTORY' and '상추' in answer['answer'] and '+10' in answer['answer']
        result.update({'intent':'GENERAL','answer':'FIFO는 먼저 입고한 재고를 먼저 사용하는 방식입니다.'})
        assert c.post('/api/search/interpret',json={'query':'FIFO가 뭐야?'}).json()['answer'].startswith('FIFO')
        result.update({'intent':'ADD_INGREDIENT','proposed_name':'우동사리','answer':'','no_match':True})
        proposal=c.post('/api/search/interpret',json={'query':'우동사리 식재료로 추가해줘'}).json()
        assert proposal['intent']=='ADD_INGREDIENT' and proposal['proposed_name']=='우동사리'
        with psycopg.connect(URL) as db:
            assert db.execute("SELECT count(*) FROM ingredients WHERE name='우동사리'").fetchone()[0]==0
        result.update({'intent':'RECEIPT','ingredient_ids':[1],'no_match':False,'proposed_name':'상추','quantity':'30','unit':'g','expiry':'2027-01-01'})
        proposal=c.post('/api/search/interpret',json={'query':'상추 30g 입고해줘'}).json()
        assert proposal['intent']=='RECEIPT' and proposal['quantity']=='30' and proposal['ingredient_ids']==[1]

def test_storage_lots_returns_only_remaining_lots():
    with psycopg.connect(URL) as db:
        db.execute("UPDATE inventory_lots SET remaining=0 WHERE id=1")
        db.execute("UPDATE ingredients SET stock=100 WHERE id=1")
    with TestClient(app) as c:
        response=c.get('/api/storage/lots')
        assert response.status_code==200
        result=response.json()
        assert len(result)==1
        assert result[0]['id']==2 and result[0]['name']=='상추'
        assert result[0]['location']=='냉장고' and result[0]['status']=='EXPIRING'

def test_storage_location_configuration_and_receipt():
    with TestClient(app) as c:
        initial=c.get('/api/storage').json()
        assert {'1층','2층','3층','야채칸'} <= {x['name'] for x in initial['locations']}
        created=c.post('/api/storage/locations',json={'name':'4층'})
        assert created.status_code==201
        assert c.post('/api/storage/locations',json={'name':'4층'}).status_code==409
        from datetime import datetime,timedelta,timezone
        expiry=(datetime.now(timezone.utc)+timedelta(days=30)).date().isoformat()
        assert receive(c,1,{'amount':10,'expires_on':expiry,'location':'4층'}).status_code==200
        assert c.delete(f"/api/storage/locations/{created.json()['id']}").status_code==409
        assert any(x['location']=='4층' for x in c.get('/api/storage').json()['lots'])
        assert receive(c,1,{'amount':10,'expires_on':expiry,'location':'없는 위치'}).status_code==422
        unused=c.post('/api/storage/locations',json={'name':'5층'}).json()
        assert c.delete(f"/api/storage/locations/{unused['id']}").status_code==200

def test_count_is_audited_idempotent_and_rejects_stale_values():
    key=str(uuid4())
    payload={'expected_remaining':100,'actual_remaining':75,'reason':'실사 확인'}
    with TestClient(app) as c:
        response=c.post('/api/lots/1/count',headers={'Idempotency-Key':key},json=payload)
        assert response.status_code==201
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':key},json=payload).json()['id']==response.json()['id']
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json=payload).status_code==409
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':75,'actual_remaining':125,'reason':'실사 확인'}).status_code==422
        assert c.get('/api/adjustments').json()[0]['reason']=='실사 확인'
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==175
        assert db.execute('SELECT remaining,initial_amount FROM inventory_lots WHERE id=1').fetchone()==(75,100)
        assert db.execute("SELECT count(*) FROM stock_movements WHERE reason='ADJUSTMENT'").fetchone()[0]==1

def test_simultaneous_counts_only_one_succeeds():
    def count(amount):
        with TestClient(app) as c:
            return c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':100,'actual_remaining':amount,'reason':'실사'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(count,[80,90]))
    assert sorted(r.status_code for r in results)==[201,409]

def test_count_preserves_space_for_usage_cancellation():
    result=usage(30,'FIFO')
    with TestClient(app) as c:
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':70,'actual_remaining':90,'reason':'실사'}).status_code==422
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':70,'actual_remaining':60,'reason':'실사'}).status_code==201
        assert c.post(f"/api/usages/{result.json()['id']}/cancel").status_code==200
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT remaining FROM inventory_lots WHERE id=1').fetchone()[0]==90

def test_count_rolls_back_if_movement_fails():
    with psycopg.connect(URL) as db:
        db.execute("CREATE FUNCTION fail_adjustment() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.reason='ADJUSTMENT' THEN RAISE EXCEPTION 'test'; END IF; RETURN NEW; END $$")
        db.execute('CREATE TRIGGER fail_adjustment BEFORE INSERT ON stock_movements FOR EACH ROW EXECUTE FUNCTION fail_adjustment()')
    with TestClient(app) as c, pytest.raises(psycopg.Error):
        c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':100,'actual_remaining':80,'reason':'실사'})
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT remaining FROM inventory_lots WHERE id=1').fetchone()[0]==100
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==200
        assert db.execute('SELECT count(*) FROM stock_adjustments').fetchone()[0]==0

def test_fifo_fefo():
    a,b=usage(30,'FIFO'),usage(30,'FEFO'); assert a.status_code==b.status_code==201
    with psycopg.connect(URL) as db:
        assert db.execute('select lot_id from usage_lot_allocations where usage_id=%s',(a.json()['id'],)).fetchone()[0]==1
        assert db.execute('select lot_id from usage_lot_allocations where usage_id=%s',(b.json()['id'],)).fetchone()[0]==2

def test_db_rejects_stock_that_differs_from_lot_total():
    with TestClient(app) as c:
        result=c.get('/api/reports/stock-consistency').json()
        assert result['mismatch_count']==0 and result['items'][0]['lot_total']==200
    # 총재고만 바꾸거나 로트만 바꾸면 COMMIT 시점에 지연 제약 트리거가 거부한다.
    for sql in ('UPDATE ingredients SET stock=190 WHERE id=1','UPDATE inventory_lots SET remaining=90 WHERE id=1'):
        with pytest.raises(psycopg.errors.CheckViolation):
            with psycopg.connect(URL) as db: db.execute(sql)
    # 둘을 한 트랜잭션에서 함께 바꾸면 허용된다.
    with psycopg.connect(URL) as db:
        db.execute('UPDATE inventory_lots SET remaining=90 WHERE id=1')
        db.execute('UPDATE ingredients SET stock=190 WHERE id=1')
    with psycopg.connect(URL) as db: assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==190

def test_account_login_and_server_role_checks(monkeypatch):
    monkeypatch.setenv('AUTH_ADMIN_CODE','test-admin-code-12345')
    monkeypatch.setenv('AUTH_SIGNING_SECRET','test-signing-secret-longer-than-32-bytes')
    app.state.test_bypass_auth=False
    try:
        with TestClient(app) as c:
            assert c.get('/api/ingredients').status_code==401
            staff_data={'username':'staff1','password':'strong-test-password','role':'staff'}
            admin_data={'username':'admin1','password':'strong-test-password','role':'admin','admin_code':'test-admin-code-12345'}
            assert c.post('/api/auth/register',json={**admin_data,'admin_code':'wrong'}).status_code==403
            assert c.post('/api/auth/register',json=staff_data).status_code==201
            assert c.post('/api/auth/register',json=staff_data).status_code==409
            assert c.post('/api/auth/register',json=admin_data).status_code==201
            assert c.post('/api/auth/login',json={'username':'staff1','password':'wrong'}).status_code==401
            staff=c.post('/api/auth/login',json={'username':'staff1','password':'strong-test-password'}).json()['token']
            admin=c.post('/api/auth/login',json={'username':'admin1','password':'strong-test-password'}).json()['token']
            staff_h={'Authorization':'Bearer '+staff}; admin_h={'Authorization':'Bearer '+admin}
            # 새 계정은 빈 재고와 기본 보관 위치 4곳으로 시작하며 다른 계정의 재고(상추)는 보이지 않는다.
            assert c.get('/api/ingredients',headers=staff_h).json()==[]
            assert [x['name'] for x in c.get('/api/storage',headers=staff_h).json()['locations']]==['1층','2층','3층','야채칸']
            assert c.delete('/api/ingredients/1',headers=staff_h).status_code==403
            assert c.put('/api/ingredients/1/unit',headers=staff_h,json={'new_unit':'개','expected_unit_revision':0}).status_code==403
            assert c.delete('/api/ingredients/1',headers=admin_h).status_code==404
            own=c.post('/api/ingredients',headers=admin_h,json={'name':'상추','unit':'g','threshold':0})
            assert own.status_code==201
            assert c.delete(f"/api/ingredients/{own.json()['id']}",headers=admin_h).status_code==200
            with psycopg.connect(URL) as db:
                stored=db.execute("SELECT password_hash FROM app_users WHERE username='staff1'").fetchone()[0]
                assert stored.startswith('pbkdf2_sha256$') and 'strong-test-password' not in stored
    finally: app.state.test_bypass_auth=True

def test_reports_filter_pagination_and_unit_separation():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
    assert usage(10).status_code==201
    assert usage(20).status_code==201
    with TestClient(app) as c:
        url=f'/api/reports/movements?start={today}&end={today}&ingredient_id=1&reason=USE&page_size=1'
        first=c.get(url).json(); second=c.get(url+'&page=2').json()
        assert first['total']==2 and len(first['items'])==1 and len(second['items'])==1
        assert first['items'][0]['id'] != second['items'][0]['id']
        assert first['summary'][0]['amount']==-30 and first['summary'][0]['unit']=='g'
        assert c.get(f'/api/reports/movements?start={today}&end=2000-01-01').status_code==422
def test_invalid_api_inputs_are_rejected_without_changes():
    from datetime import date,timedelta
    future=(date.today()+timedelta(days=10)).isoformat()
    with TestClient(app) as c:
        assert receive(c,1,{'amount':-5,'expires_on':future,'location':'냉장고'}).status_code==422
        assert receive(c,1,{'amount':10,'expires_on':'2000-01-01','location':'냉장고'}).status_code==422
        assert receive(c,1,{'amount':10,'expires_on':future,'location':'없는위치'}).status_code==422
        assert receive(c,999,{'amount':10,'expires_on':future,'location':'냉장고'}).status_code==404
        assert c.post('/api/ingredients/1/receipts',json={'amount':10,'expires_on':future,'location':'냉장고'}).status_code==422
        assert c.post('/api/ingredients',json={'name':'상추','unit':'g','threshold':0}).status_code==409
        assert c.post('/api/ingredients',json={'name':'   ','unit':'g','threshold':0}).status_code==422
    assert usage(0).status_code==422
    assert usage(500).status_code==409
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==200
        assert db.execute('SELECT count(*) FROM inventory_lots').fetchone()[0]==2
        assert db.execute('SELECT count(*) FROM stock_usages').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM stock_movements').fetchone()[0]==0

def test_db_constraints_reject_invalid_rows():
    lot="INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_by,expires_on,initial_amount,remaining,request_key,request_hash) VALUES "
    cases=[
        (psycopg.errors.CheckViolation,lot+"(1,1,1,1,current_date+5,-1,0,gen_random_uuid(),'x')"),
        (psycopg.errors.CheckViolation,"UPDATE inventory_lots SET remaining=initial_amount+1 WHERE id=1"),
        (psycopg.errors.CheckViolation,"UPDATE ingredients SET stock=-1 WHERE id=1"),
        (psycopg.errors.CheckViolation,"INSERT INTO stock_usages(ingredient_id,amount,policy,request_key,request_hash,used_by) VALUES (1,10,'LIFO',gen_random_uuid(),'x',1)"),
        (psycopg.errors.NotNullViolation,"INSERT INTO stock_usages(ingredient_id,amount,policy,request_key,request_hash) VALUES (1,10,'FIFO',gen_random_uuid(),'x')"),
        (psycopg.errors.CheckViolation,"INSERT INTO stock_movements(ingredient_id,delta,reason) VALUES (1,10,'RECEIPT')"),
        (psycopg.errors.ForeignKeyViolation,lot+"(999,1,1,1,current_date+5,10,10,gen_random_uuid(),'x')"),
        # 다른 사용자(2)의 보관 위치(6)나 등록되지 않은 위치(999)는 참조할 수 없다.
        (psycopg.errors.ForeignKeyViolation,lot+"(1,1,6,1,current_date+5,10,10,gen_random_uuid(),'x')"),
        (psycopg.errors.ForeignKeyViolation,lot+"(1,1,999,1,current_date+5,10,10,gen_random_uuid(),'x')"),
        (psycopg.errors.UniqueViolation,"INSERT INTO ingredients(owner_id,name,unit) VALUES (1,'상추','g')"),
        (psycopg.errors.UniqueViolation,lot+"(1,1,1,1,current_date+5,10,10,(SELECT request_key FROM inventory_lots WHERE id=1),'x')"),
    ]
    for error,sql in cases:
        with psycopg.connect(URL) as db:
            with pytest.raises(error): db.execute(sql)
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==200
        assert db.execute('SELECT count(*),sum(remaining) FROM inventory_lots').fetchone()==(2,200)

def test_concurrent_and_cancel():
    with ThreadPoolExecutor(max_workers=2) as ex: r=list(ex.map(lambda _:usage(150),range(2)))
    assert sorted(x.status_code for x in r)==[201,409]
    with TestClient(app) as c:
        id=next(x.json()['id'] for x in r if x.status_code==201)
        assert c.post(f'/api/usages/{id}/cancel').status_code==200
        assert c.post(f'/api/usages/{id}/cancel').status_code==409
    with psycopg.connect(URL) as db: assert db.execute('select stock from ingredients where id=1').fetchone()[0]==200
def test_retry_and_error_rollback():
    key=uuid4(); a=usage(10,key=key); assert usage(10,key=key).json()['id']==a.json()['id']; assert usage(20,key=key).status_code==409
    with psycopg.connect(URL) as db:
        db.execute("CREATE FUNCTION fail_use() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.reason='USE' THEN RAISE EXCEPTION 'test'; END IF; RETURN NEW; END $$")
        db.execute('CREATE TRIGGER fail_use BEFORE INSERT ON stock_movements FOR EACH ROW EXECUTE FUNCTION fail_use()')
    with pytest.raises(psycopg.Error): usage(5)
    with psycopg.connect(URL) as db: assert db.execute('select stock from ingredients where id=1').fetchone()[0]==190

def test_cancel_usage_discards_expired_allocation_only():
    result=usage(150,'FIFO'); assert result.status_code==201
    with psycopg.connect(URL) as db:
        db.execute("UPDATE inventory_lots SET expires_on=(now() AT TIME ZONE 'Asia/Seoul')::date-1 WHERE id=1")
    with TestClient(app) as c:
        assert c.post(f"/api/usages/{result.json()['id']}/cancel").status_code==200
        assert c.post(f"/api/usages/{result.json()['id']}/cancel").status_code==409
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==100
        assert db.execute('SELECT remaining FROM inventory_lots WHERE id=1').fetchone()[0]==0
        assert db.execute('SELECT remaining FROM inventory_lots WHERE id=2').fetchone()[0]==100
        assert db.execute("SELECT delta FROM stock_movements WHERE reason='DISPOSE' AND usage_id=%s",(result.json()['id'],)).fetchone()[0]==-100

def test_alert_lots():
    with psycopg.connect(URL) as db:
        db.execute("UPDATE inventory_lots SET expires_on=(now() AT TIME ZONE 'Asia/Seoul')::date WHERE id=1")
    with TestClient(app) as c:
        alerts=c.get('/api/alerts').json()
        assert [(a['lot_id'],a['urgency'],a['location']) for a in alerts]==[(1,'TODAY','냉장고'),(2,'SOON','냉장고')]

def test_inventory_is_separated_per_user():
    with TestClient(app) as c:
        as_user(2)
        # 사용자 2에게는 사용자 1의 상추가 보이지 않고, 조회·출고·실사·취소도 할 수 없다.
        assert c.get('/api/ingredients').json()==[]
        assert c.get('/api/storage/lots').json()==[] and c.get('/api/alerts').json()==[]
        assert c.get('/api/ingredients/1/lots').json()==[]
        assert c.get('/api/ingredients/1/movements').json()==[]
        assert c.post('/api/usages',headers={'Idempotency-Key':str(uuid4())},json={'ingredient_id':1,'amount':10}).status_code==404
        assert c.post('/api/lots/1/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':100,'actual_remaining':90,'reason':'x'}).status_code==404
        assert receive(c,1,{'amount':10,'expires_on':'2099-01-01','location':'냉장고'}).status_code==404
        # 같은 이름의 재료를 따로 등록해 자기 재고로 관리한다.
        mine=c.post('/api/ingredients',json={'name':'상추','unit':'g','threshold':0})
        assert mine.status_code==201
        assert receive(c,mine.json()['id'],{'amount':30,'expires_on':'2099-01-01','location':'냉장고'}).status_code==200
        assert [(x['name'],x['stock']) for x in c.get('/api/ingredients').json()]==[('상추',30)]
        assert c.get('/api/reports/stock-consistency').json()['mismatch_count']==0
        as_user(1,'admin')
        used=usage(10); assert used.status_code==201
        as_user(2)
        assert c.post(f"/api/usages/{used.json()['id']}/cancel").status_code==404
        assert c.get('/api/usages').json()==[]
        as_user(1,'admin')
        assert [(x['name'],x['stock']) for x in c.get('/api/ingredients').json()]==[('상추',190)]

def test_receipt_is_idempotent():
    key=uuid4(); body={'amount':50,'expires_on':'2099-01-01','location':'냉장고'}
    with TestClient(app) as c:
        first=receive(c,1,body,key)
        assert first.status_code==200 and first.json()['stock']==250 and not first.json()['replayed']
        again=receive(c,1,body,key)
        assert again.json()['lot_id']==first.json()['lot_id'] and again.json()['replayed']
        assert receive(c,1,{**body,'amount':60},key).status_code==409
        as_user(2)
        assert receive(c,1,body,key).status_code==409
    with psycopg.connect(URL) as db:
        assert db.execute('SELECT stock FROM ingredients WHERE id=1').fetchone()[0]==250
        assert db.execute("SELECT count(*) FROM stock_movements WHERE reason='RECEIPT'").fetchone()[0]==1

def test_simultaneous_same_receipt_is_saved_once():
    key=uuid4(); body={'amount':50,'expires_on':'2099-01-01','location':'냉장고'}
    def send(_):
        with TestClient(app) as c: return receive(c,1,body,key)
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(send,range(4)))
    assert all(r.status_code==200 for r in results) and len({r.json()['lot_id'] for r in results})==1
    with psycopg.connect(URL) as db: assert db.execute('SELECT count(*) FROM inventory_lots').fetchone()[0]==3

def test_usage_and_count_record_who_processed_them():
    used=usage(20); assert used.status_code==201
    with TestClient(app) as c:
        assert c.post('/api/lots/2/count',headers={'Idempotency-Key':str(uuid4())},json={'expected_remaining':100,'actual_remaining':95,'reason':'파손'}).status_code==201
        assert c.post(f"/api/usages/{used.json()['id']}/cancel").status_code==200
        history=c.get('/api/usages').json()[0]
        assert history['used_by_name']=='owner1' and history['cancelled_by_name']=='owner1'
        assert c.get('/api/adjustments').json()[0]['adjusted_by_name']=='owner1'
        lots=c.get('/api/ingredients/1/lots').json()
        assert lots[0]['received_by_name']=='owner1' and lots[0]['location']=='냉장고'
    with psycopg.connect(URL) as db:
        assert db.execute("SELECT count(*) FROM stock_movements WHERE actor_id IS NULL AND reason<>'DISPOSE'").fetchone()[0]==0

def test_ingredient_analysis_cte_report():
    assert usage(30).status_code==201
    with psycopg.connect(URL) as db:
        db.execute("INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,actor_id) VALUES (1,1,200,'RECEIPT',1)")
    with TestClient(app) as c:
        rows=c.get('/api/reports/ingredient-analysis?days=30').json()
        assert len(rows)==1 and rows[0]['name']=='상추'
        assert float(rows[0]['used'])==30 and float(rows[0]['received'])==200
        assert float(rows[0]['avg_daily_use'])==1 and float(rows[0]['days_left'])==170
        as_user(2)
        assert c.get('/api/reports/ingredient-analysis').json()==[]

