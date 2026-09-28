from test_api import client, login
from test_monthly import paper
from test_admin_reports import edit_payload
from mmlab_pipeline.members import DIRECTORY
import store


ORIGIN={'Origin':'http://testserver'}


def sign_in(client, name, password='mmlab'):
    return client.post('/api/login',headers=ORIGIN,json={'username':name,'password':password})


def seed():
    rows=[paper(id='thin-paper',memberId=2,memberIds=[2,7],authors='Dang Thin, Huy Che'),
          paper(id='huy-paper',memberId=7,memberIds=[7],title='A second paper by Huy',authors='Huy Che'),
          paper(id='thin-month',memberId=2,memberIds=[2],type='Báo cáo tháng',title='Báo cáo tháng 09/2026',
                monthlyTasks={'done':[{'date':'','content':'Viết báo cáo'}],'planned':['Chuẩn bị seminar']})]
    with store.mutation() as conn:
        for row in rows:conn.execute(store.insert(store.reports).values(id=row['id'],mailbox=store.mailbox(),payload=row))
    return rows


def test_every_member_account_and_session_role(client):
    for member in DIRECTORY:
        name=member['email'].split('@')[0]
        response=sign_in(client,name)
        assert response.status_code==200
        assert response.json()=={'username':name,'role':'admin' if name=='tiepnv' else 'member','memberId':member['id'],'name':member['name']}
        assert client.get('/api/session').json()==response.json()
        assert client.post('/api/logout',headers=ORIGIN).status_code==200
    assert sign_in(client,'thindv','wrong').status_code==401
    assert sign_in(client,'thindv@uit.edu.vn').status_code==401
    login(client)
    assert client.get('/api/session').json()['role']=='admin'


def test_tiepnv_can_administer_other_members_reports(client):
    rows=seed()
    assert sign_in(client,'tiepnv','wrong').status_code==401
    assert sign_in(client,'tiepnv').json()['role']=='admin'
    edited=client.put('/api/reports/huy-paper',headers=ORIGIN,
                      json=edit_payload(rows[1],venue='Updated conference'))
    assert edited.status_code==200,edited.text
    assert edited.json()['report']['adminEditedBy']=='tiepnv'
    assert client.request('DELETE','/api/reports/huy-paper',headers=ORIGIN,
                          json={'revision':1}).status_code==200
    draft=client.get('/api/monthly/2026-09').json()
    saved=client.put('/api/monthly/2026-09',headers=ORIGIN,json={
        'revision':draft['revision'],'strategyLabel':draft['strategyLabel'],
        'signatory':draft['signatory'],'sections':{'a1':'Updated by lab director','b1':''}})
    assert saved.status_code==200,saved.text


def test_tiepnv_existing_member_session_gets_admin_role(client,monkeypatch):
    import main
    with monkeypatch.context() as change:
        change.setattr(main,'MEMBER_ADMIN_USERS',frozenset())
        assert sign_in(client,'tiepnv').json()['role']=='member'
    assert client.get('/api/session').json()['role']=='admin'
    assert client.get('/api/session').json()['memberId']==1


def test_member_can_view_all_but_edit_only_owned_content(client):
    seed()
    assert sign_in(client,'thindv').status_code==200
    listed=client.get('/api/reports').json()
    assert len(listed['reports'])==3 and listed['intakes']==[]
    assert client.get('/api/monthly/2026-09').status_code==200
    assert client.get('/api/monthly/2026-09/school.docx').status_code==200
    mine=client.put('/api/reports/thin-month/mine',headers=ORIGIN,json={
        'revision':0,'monthlyTasks':{'done':[{'date':'','content':'Hoàn tất báo cáo'}],'planned':['Nộp seminar']}})
    assert mine.status_code==200,mine.text
    assert mine.json()['report']['monthlyTasks']['done'][0]['content']=='Hoàn tất báo cáo'
    assert client.put('/api/reports/thin-month/mine',headers=ORIGIN,json={'revision':0,'title':'stale'}).status_code==409
    own_paper=client.put('/api/reports/thin-paper/mine',headers=ORIGIN,json={'revision':0,'venue':'MAPR 2026'})
    assert own_paper.status_code==200,own_paper.text
    assert own_paper.json()['report']['memberIds']==[2,7]
    assert client.put('/api/reports/huy-paper/mine',headers=ORIGIN,json={'revision':0,'title':'spoof'}).status_code==403
    assert client.put('/api/reports/thin-paper/mine',headers=ORIGIN,json={'revision':1,'memberIds':[2]}).status_code==422
    assert client.put('/api/reports/thin-paper/mine',headers=ORIGIN,json={'revision':1,'monthlyTasks':None}).status_code==422
    assert client.put('/api/reports/thin-paper',headers=ORIGIN,json=edit_payload(own_paper.json()['report'])).status_code==403
    assert client.request('DELETE','/api/reports/thin-paper',headers=ORIGIN,json={'revision':1}).status_code==403
    assert client.post('/api/gmail/sync',headers=ORIGIN).status_code==403
    assert client.post('/api/reports/import',headers=ORIGIN,json={}).status_code==403
    draft=client.get('/api/monthly/2026-09').json()
    assert client.put('/api/monthly/2026-09',headers=ORIGIN,json={
        'revision':draft['revision'],'strategyLabel':draft['strategyLabel'],
        'signatory':draft['signatory'],'sections':{'a1':'change','b1':'change'}}).status_code==403
    client.post('/api/logout',headers=ORIGIN)
    sign_in(client,'huycq')
    assert client.put('/api/reports/thin-paper/mine',headers=ORIGIN,
                      json={'revision':1,'venue':'Another venue'}).status_code==200
    assert client.put('/api/reports/thin-month/mine',headers=ORIGIN,
                      json={'revision':1,'title':'Not my monthly report'}).status_code==403


def test_member_cannot_take_multi_owner_monthly_report(client):
    seed()
    with store.mutation() as conn:
        row=paper(id='group-month',memberId=None,memberIds=[2,7],type='Báo cáo tháng',title='Báo cáo chung')
        conn.execute(store.insert(store.reports).values(id=row['id'],mailbox=store.mailbox(),payload=row))
    sign_in(client,'thindv')
    assert client.put('/api/reports/group-month/mine',headers=ORIGIN,json={'revision':0,'title':'Claim'}).status_code==403
