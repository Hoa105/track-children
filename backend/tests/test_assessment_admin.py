"""Business regression tests; live cases use an explicitly disposable test DB."""
import copy
import os
from uuid import uuid4
import pytest
from fastapi import HTTPException
from app.features.assessment.admin import service as s, transfer
from app.features.assessment.admin.schema import AdminContentRevisionCreate, AdminReviewCreate


def test_bundled_drafts_have_all_159_skills():
    rows,errors=transfer.normalize(transfer.bundled())
    assert not errors, errors
    assert len(rows)==159
    assert sum(x['kind']=='skill' for x in rows)==159
    assert {x['age_months'] for x in rows if x['kind']=='skill'}==set(s.AGES)


def test_recommendation_migration_preserves_saved_text_and_retires_only_advice(db, actor):
    from pathlib import Path
    from psycopg2.errors import RaiseException
    from psycopg2.extras import Json

    migrations = Path(__file__).resolve().parents[1] / 'migrations'

    def statements(name):
        return (migrations / name).read_text(encoding='utf-8-sig').replace('BEGIN;', '').replace('COMMIT;', '')

    child = uuid4()
    with db, db.cursor() as cur:
        # Restore the old schema shape in this disposable database to exercise the upgrade.
        cur.execute("""
            ALTER TABLE assessment.content_items
                DROP CONSTRAINT content_items_skill_only,
                ALTER COLUMN question_set_id DROP NOT NULL,
                ALTER COLUMN order_index DROP NOT NULL,
                ADD CONSTRAINT content_items_kind_check CHECK (kind IN ('skill','advice')),
                ADD CONSTRAINT content_items_check CHECK (
                    (kind = 'skill' AND question_set_id IS NOT NULL AND order_index IS NOT NULL)
                    OR (kind = 'advice' AND question_set_id IS NULL AND order_index IS NULL));
            ALTER TABLE assessment.assessment_results ADD COLUMN advice_content_versions jsonb NOT NULL;
        """)
        cur.execute(statements('022_assessment_sample_data.sql'))
        cur.execute("SELECT id FROM assessment.content_items WHERE kind='advice' LIMIT 1")
        retired_id = cur.fetchone()['id']
        cur.execute("UPDATE assessment.content_items SET published_revision=1,is_active=true WHERE id=%s", (retired_id,))
        cur.execute("SELECT id FROM assessment.content_items WHERE kind='skill' LIMIT 1")
        surviving_id = cur.fetchone()['id']
        for item_id in (retired_id, surviving_id):
            s.log(cur, actor, 'publish', 'content_item', item_id)
            cur.execute("""INSERT INTO assessment.content_reviews
                (content_item_id,revision,review_type,decision,reviewer_id)
                VALUES (%s,1,'qa','approved',%s)""", (item_id, actor['id']))
        cur.execute("SELECT id FROM assessment.question_sets ORDER BY code LIMIT 1")
        set_id = cur.fetchone()['id']
        cur.execute("INSERT INTO account.users(id,email,password_hash) VALUES (%s,%s,'not-a-password-hash')", (actor['id'], f"user-{actor['id']}@example.test"))
        cur.execute("INSERT INTO child.children(id,owner_user_id,full_name,date_of_birth,gender) VALUES (%s,%s,'Bé thử nghiệm','2025-11-15','male')", (child, actor['id']))
        cur.execute("""INSERT INTO assessment.assessments(child_id,question_set_id,status)
            VALUES (%s,%s,'completed'),(%s,%s,'completed')
            RETURNING id""", (child, set_id, child, set_id))
        reviewed, clear = (row['id'] for row in cur.fetchall())
        for attempt_id, actions in (
            (reviewed, [
                {'id': 'contact', 'body': 'Nội dung đã lưu.'},
                {'id': 'prepare', 'items': ['Thông tin đã lưu.']},
                {'id': 'observe', 'body': 'Quan sát đã lưu.'},
            ]),
            (clear, [{'id': 'continue', 'body': 'Tiếp tục theo dõi.'}]),
        ):
            old = {'sections': {'overview': {'total': 1}, 'next_steps': {'action_plan': {'actions': actions}}},
                   'question_snapshot': [{'code': 'historic'}], 'advice_content_version': 'legacy'}
            cur.execute("""INSERT INTO assessment.assessment_results
                (assessment_id,rules_version,question_set_version,skill_content_versions,advice_content_versions,
                 engine_snapshot,view_snapshot,snapshot_schema_version)
                VALUES (%s,'v1','questions','{}','{}',%s,%s,'v1')""",
                (attempt_id, Json({'advice_mapping_keys': ['OLD'], 'summary': {'total': 1}}), Json(old)))

    with db, db.cursor() as cur:
        cur.execute(statements('029_assessment_recommendation.sql'))
        cur.execute("SELECT count(*) AS count FROM assessment.content_items WHERE kind='skill'")
        assert cur.fetchone()['count'] == 165
        cur.execute('SELECT content_item_id FROM assessment.content_reviews')
        assert cur.fetchall() == [{'content_item_id': surviving_id}]
        cur.execute("SELECT entity_id FROM admin.admin_audit_logs WHERE action='publish'")
        assert cur.fetchall() == [{'entity_id': str(surviving_id)}]
        cur.execute('SELECT assessment_id, view_snapshot, engine_snapshot FROM assessment.assessment_results')
        results = {row['assessment_id']: row for row in cur.fetchall()}
        migrated = results[reviewed]['view_snapshot']
        assert migrated['recommendation']['professional_advice'] == 'Nội dung đã lưu.'
        assert migrated['recommendation']['observation_advice'] == 'Quan sát đã lưu.'
        assert migrated['recommendation']['preparation'] == ['Thông tin đã lưu.']
        assert migrated['question_snapshot'] == [{'code': 'historic'}]
        assert migrated['sections'] == {'overview': {'total': 1}}
        assert results[reviewed]['engine_snapshot'] == {'summary': {'total': 1}}
        assert results[clear]['view_snapshot']['recommendation'] is None

    with pytest.raises(RaiseException, match='append-only'), db, db.cursor() as cur:
        cur.execute('UPDATE assessment.assessment_results SET view_snapshot=view_snapshot WHERE assessment_id=%s', (reviewed,))


@pytest.mark.parametrize('url',['https://user:secret@www.cdc.gov/a.png','http://www.cdc.gov/a.png','https://localhost/a.png','https://cdc.gov.attacker.example/a.png','https://127.0.0.1/a.png'])
def test_unsafe_media_rejected(url):
    with pytest.raises(HTTPException):s.validate_media({'type':'image','url':url})


def test_missing_alt_can_save_draft_but_cannot_publish_media():
    media={'type':'image','url':'https://www.cdc.gov/a.png'}
    s.validate_media(media)
    with pytest.raises(HTTPException):s.validate_media(media,strict=True)


def test_import_duplicate_codes_rejected_before_writes():
    row=transfer.bundled()[0]
    _,errors=transfer.normalize([row,row]);assert errors


@pytest.fixture
def db():
    import psycopg2
    url=os.environ.get('ASSESSMENT_TEST_DATABASE_URL')
    if not url:pytest.skip('ASSESSMENT_TEST_DATABASE_URL required')
    from psycopg2.extras import RealDictCursor
    conn=psycopg2.connect(url,cursor_factory=RealDictCursor)
    if not conn.info.dbname.startswith('assessment_admin_test_'):raise RuntimeError('Disposable assessment_admin_test_* database required')
    with conn,conn.cursor() as cur:
        cur.execute('TRUNCATE assessment.question_sets,assessment.content_items,admin.admin_users RESTART IDENTITY CASCADE')
    yield conn
    conn.close()


@pytest.fixture
def actor(db):
    uid=uuid4()
    with db,db.cursor() as cur:
        cur.execute('INSERT INTO admin.admin_users(id,email,password_hash,full_name) VALUES (%s,%s,%s,%s)',(str(uid),f'admin-{uid}@example.test','not-a-password-hash','Admin kiểm thử'))
    return {'id':uid,'permission':'assessment.read'}


def seed(db,actor):
    p=transfer.preview(db,transfer.bundled());assert not p['errors'],p['errors']
    return transfer.commit(db,actor,p['rows'],p['fingerprint'])


def approve(db,actor,item):
    for kind in s.REVIEW_TYPES:s.create_review(db,actor['id'],actor,item['id'],AdminReviewCreate(revision=item['current_revision'],reviewType=kind,decision='approved',evidenceRef='Xác nhận giả lập trong CSDL kiểm thử'))


def test_live_import_idempotency_and_atomic_stale_preview(db,actor):
    result=seed(db,actor);assert result['created'] in (0,159)
    p=transfer.preview(db,transfer.bundled());assert not p['errors']
    result=transfer.commit(db,actor,p['rows'],p['fingerprint']);assert result=={'created':0,'revised':0,'unchanged':159}
    item=s.list_content(db)[0]
    changed={**item['payload'],'question_vi':'Nội dung câu hỏi đã được chỉnh sửa.'}
    s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=item['current_revision'],payload=changed,sourceRefs=item['source_refs']))
    with pytest.raises(HTTPException) as e:transfer.commit(db,actor,p['rows'],p['fingerprint'])
    assert e.value.status_code==409


def test_live_reviews_publish_revisions_and_restore_off(db,actor):
    _,item=small_workspace(db,actor)
    approve(db,actor,item)
    s.publish_content(db,actor,item['id'],item['current_revision'])
    s.lifecycle(db,actor,'content_item',item['id'],'availability',True)
    payload={**item['payload'],'question_vi':'Bản sửa của câu hỏi giữ lịch sử.'}
    new=s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=item['current_revision'],payload=payload,sourceRefs=item['source_refs']))
    assert new['published_revision']==item['current_revision']
    assert not s.get_gate(db,item['id'])['blockers']
    with pytest.raises(HTTPException) as e:s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=item['current_revision'],payload=payload))
    assert e.value.status_code==409
    with pytest.raises(HTTPException):s.create_review(db,actor['id'],actor,item['id'],AdminReviewCreate(revision=item['current_revision'],reviewType='qa',decision='approved',evidenceRef='old'))
    s.delete_content(db,actor,item['id']);s.restore_content(db,actor,item['id'])
    restored=s.get_content(db,item['id']);assert not restored['is_active'];assert restored['published_revision']==item['current_revision']
    assert s.audit_rows(db,item['id'])[0]['actor']=='Admin kiểm thử'


def test_legacy_review_history_does_not_block_valid_content(db,actor):
    _,item=small_workspace(db,actor);approve(db,actor,item)
    s.create_review(db,actor['id'],actor,item['id'],AdminReviewCreate(revision=item['current_revision'],reviewType='qa',decision='rejected',note='Cần kiểm tra lại'))
    assert item['id'] in {r['content_item_id'] for r in s.list_review_queue(db,review_type='qa')}
    assert s.publish_content(db,actor,item['id'],item['current_revision'])['published_revision']==item['current_revision']


def test_live_order_validation_and_set_restore(db,actor):
    seed(db,actor);qs=s.list_question_sets(db)[0];items=s.list_content(db,qs['id']);ids=[x['id'] for x in items]
    with pytest.raises(HTTPException):s.reorder(db,actor,qs['id'],ids[:-1])
    s.reorder(db,actor,qs['id'],list(reversed(ids)))
    assert [x['id'] for x in s.list_content(db,qs['id'])]==list(reversed(ids))
    s.lifecycle(db,actor,'question_set',qs['id'],'delete');s.lifecycle(db,actor,'question_set',qs['id'],'restore')
    assert not s.get_question_set(db,qs['id'])['is_active']
    assert [x['id'] for x in s.list_content(db,qs['id'])]==list(reversed(ids))

def test_live_http_editor_and_sandbox_result(db,actor):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.features.assessment.admin.router import admin_router,admin
    from app.core.database import get_db
    seed(db,actor)
    app=FastAPI();app.include_router(admin_router)
    app.dependency_overrides[admin]=lambda:actor
    def connection():yield db
    app.dependency_overrides[get_db]=connection
    with TestClient(app) as client:
        sets=client.get('/admin/assessment/question-sets');assert sets.status_code==200,sets.text
        qs=sets.json()[-1]
        response=client.get('/admin/assessment/question-sets/'+qs['id']+'/content');assert response.status_code==200,response.text
        rows=response.json();assert rows
        item=rows[0]
        response=client.get('/admin/assessment/content/'+item['id']+'/gate');assert response.status_code==200,response.text
        assert response.json()['blockers']
        # API serialization, pin validation and exact reference engine are exercised.
        answers={x['stableCode']:'achieved' for x in rows}
        for regression,concern,reason in [('no','no',None),('yes','no','từng có'),('unsure','no','chưa chắc'),('no','yes','lo lắng')]:
            response=client.post('/admin/assessment/preview-result',json={'question_set_id':qs['id'],'answers':answers,'regression':regression,'caregiver_concern':concern})
            assert response.status_code==200,response.text
            view=response.json();assert view['release_status']=='sandbox_only'
            recommendation=view['recommendation']
            if reason is None:
                assert recommendation is None
            else:
                assert reason in ' '.join(recommendation['reasons'])
        enriched={**rows[0]['payload'],'skill_guidance':{'explanation':'Giải thích kỹ năng kiểm thử','support_steps':['Bước hỗ trợ kiểm thử 1','Bước hỗ trợ kiểm thử 2'],'discussion_points':'Ghi nhận kiểm thử'}}
        saved=client.post('/admin/assessment/content/'+rows[0]['id']+'/revisions',json={'expectedRevision':rows[0]['currentRevision'],'payload':enriched,'sourceRefs':rows[0]['sourceRefs']})
        assert saved.status_code==200,saved.text
        history=client.get('/admin/assessment/content/'+rows[0]['id']+'/revisions').json()
        assert 'skill_guidance' not in history[-1]['payload']
        keys=list(answers);answers[keys[0]]='not_yet';answers[keys[1]]='not_observed'
        response=client.post('/admin/assessment/preview-result',json={'question_set_id':qs['id'],'answers':answers,'regression':'no','caregiver_concern':'no'})
        assert response.status_code==200,response.text
        view=response.json()
        assert view['sections']['skills_to_note']['total']==2
        assert set(view['sections'])=={'overview','overall_comment','skills_to_note'}
        assert view['recommendation']['professional_advice']
        assert view['recommendation']['observation_advice']
        assert len(view['recommendation']['preparation'])==2
        assert 'Bước hỗ trợ kiểm thử 1' not in str(view['recommendation'])
        del answers[keys[0]]
        assert client.post('/admin/assessment/preview-result',json={'question_set_id':qs['id'],'answers':answers,'regression':'no','caregiver_concern':'no'}).status_code==422
        assert client.post('/admin/assessment/question-sets',json={'code':'bad-age','ageMonths':3,'version':'v1','sourceName':'Test'}).status_code==422


def test_live_unpublished_set_cannot_be_enabled(db,actor):
    seed(db,actor);qs=s.list_question_sets(db)[-1]
    with pytest.raises(HTTPException) as error:s.lifecycle(db,actor,'question_set',qs['id'],'availability',True)
    assert error.value.status_code==409

def test_live_http_review_queue_uses_frontend_contract(db,actor):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.features.assessment.admin.router import admin_router,admin
    from app.core.database import get_db
    seed(db,actor)
    app=FastAPI();app.include_router(admin_router)
    app.dependency_overrides[admin]=lambda:actor
    def connection():yield db
    app.dependency_overrides[get_db]=connection
    with TestClient(app) as client:
        response=client.get('/admin/assessment/review-queue')
        assert response.status_code==200,response.text
        rows=response.json()
        assert len(rows)==159
        question=next(row for row in rows if row['kind']=='skill')
        assert question['contentItemId']
        assert question['stableCode'].startswith('CDC-')
        assert question['questionSetId']
        assert question['payload']['question_vi']
        assert 'content_item_id' not in question


def test_live_http_set_and_question_can_both_turn_on_and_off(db,actor):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.features.assessment.admin.router import admin_router,admin
    from app.features.assessment.admin.schema import AdminQuestionSetCreate,AdminContentCreate
    from app.core.database import get_db
    qs=s.create_question_set(db,actor,AdminQuestionSetCreate(code='blk-test-12',ageMonths=12,version='test-v1',sourceName='Dữ liệu kiểm thử'))
    payload={**next(row['payload'] for row in transfer.bundled() if row['kind']=='skill'),'media':[],'source_name':'app_authored'}
    item=s.create_content(db,actor,qs['id'],AdminContentCreate(kind='skill',stableCode='BLK-12-TEST',sourceDomain='cognitive',appDomain='cognitive',orderIndex=1,payload=payload,sourceRefs=[{'document':'Nội dung kiểm thử giả lập'}]))
    released=s.release_question_set(db,actor,qs['id'])
    assert released['is_active'] is True
    assert released['status']=='published'
    assert s.get_content(db,item['id'])['is_active'] is True
    app=FastAPI();app.include_router(admin_router)
    app.dependency_overrides[admin]=lambda:actor
    def connection():yield db
    app.dependency_overrides[get_db]=connection
    with TestClient(app) as client:
        for path in [f"/content/{item['id']}",f"/question-sets/{qs['id']}"]:
            for active in (True,False,True):
                response=client.patch('/admin/assessment'+path+'/availability',json={'isActive':active})
                assert response.status_code==200,response.text
                row=client.get('/admin/assessment'+path).json()
                assert row['isActive'] is active
                listed=client.get('/admin/assessment/question-sets').json()
                summary=next(record for record in listed if record['id']==str(qs['id']))
                assert summary['visibleQuestionCount']==(int(active) if path.startswith('/content/') else 1)
        response=client.post(f"/admin/assessment/question-sets/{qs['id']}/release")
        assert response.status_code==200,response.text
        assert response.json()['isActive'] is True
        assert response.json()['status']=='published'
        client.patch(f"/admin/assessment/content/{item['id']}/availability",json={'isActive':False})
        rejected=client.post(f"/admin/assessment/question-sets/{qs['id']}/release")
        assert rejected.status_code==409,rejected.text
        assert client.get(f"/admin/assessment/content/{item['id']}").json()['isActive'] is False


def test_live_release_failure_preserves_draft_and_question_visibility(db,actor):
    seed(db,actor)
    qs=s.list_question_sets(db)[0]
    before=s.list_content(db,qs['id'])
    with pytest.raises(HTTPException):s.release_question_set(db,actor,qs['id'])
    after=s.get_question_set(db,qs['id'])
    assert after['status']=='draft'
    assert after['is_active'] is False
    assert [(x['id'],x['published_revision'],x['is_active']) for x in before]==[(x['id'],x['published_revision'],x['is_active']) for x in s.list_content(db,qs['id'])]

def test_import_template_matches_fixed_contract_without_mutating_bundled_data():
    rows=transfer.template()
    normalized,errors=transfer.normalize(rows)
    assert not errors,errors
    assert len(normalized)==1
    assert normalized[0]['kind']=='skill'
    assert rows[0]['stable_code']=='BLK-2-MAU-01'
    assert transfer.bundled()[0]['stable_code']=='CDC-02-01'


def test_live_template_and_export_respect_kind_scope_and_soft_deletion(db,actor):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.features.assessment.admin.router import admin_router,admin
    from app.core.database import get_db
    seed(db,actor)
    app=FastAPI();app.include_router(admin_router)
    app.dependency_overrides[admin]=lambda:actor
    def connection():yield db
    app.dependency_overrides[get_db]=connection
    qs=s.list_question_sets(db)[0]
    questions=s.list_content(db,qs['id'])
    with TestClient(app) as client:
        response=client.get('/admin/assessment/import/template?kind=skill')
        assert response.status_code==200,response.text
        assert not transfer.normalize(response.json())[1]
        assert client.get('/admin/assessment/import/template?kind=invalid').status_code==422
        all_rows=client.get('/admin/assessment/export?kind=skill').json()
        assert len(all_rows)==159
        params={'kind':'skill','set_ids':str(qs['id'])}
        scoped=client.get('/admin/assessment/export',params=params).json()
        assert len(scoped)==len(questions)
        assert {row['set_code'] for row in scoped}=={qs['code']}
        s.delete_content(db,actor,questions[0]['id'])
        assert len(client.get('/admin/assessment/export',params=params).json())==len(questions)-1
        s.lifecycle(db,actor,'question_set',qs['id'],'delete')
        assert client.get('/admin/assessment/export',params=params).json()==[]
        exported=client.get('/admin/assessment/export?kind=skill').json()
        assert qs['code'] not in {row['set_code'] for row in exported}

def test_question_release_validates_data_without_reviews_and_preserves_visibility_on_failure(db,actor):
    seed(db,actor)
    item=next(x for x in s.list_content(db) if x['kind']=='skill')
    with pytest.raises(HTTPException) as rejected:
        s.release_content(db,actor,item['id'],item['current_revision'])
    assert rejected.value.status_code==409
    unchanged=s.get_content(db,item['id'])
    assert unchanged['published_revision'] is None and unchanged['is_active'] is False
    item=s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=item['current_revision'],payload={**item['payload'],'media':[]},sourceRefs=item['source_refs']))
    with pytest.raises(HTTPException):
        s.release_content(db,actor,item['id'],item['current_revision']+1)
    released=s.release_content(db,actor,item['id'],item['current_revision'])
    assert released['published_revision']==item['current_revision']
    assert released['is_active'] is True
    revised=s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=item['current_revision'],payload={**item['payload'],'skill_name':''},sourceRefs=item['source_refs']))
    with pytest.raises(HTTPException):
        s.release_content(db,actor,item['id'],revised['current_revision'])
    unchanged=s.get_content(db,item['id'])
    assert unchanged['published_revision']==item['current_revision']
    assert unchanged['is_active'] is True

@pytest.mark.parametrize('guidance',[None,[],{'explanation':'Legacy draft','support_steps':[]}])
def test_removed_skill_advice_does_not_block_question_validation(guidance):
    row=copy.deepcopy(next(x for x in transfer.bundled() if x['kind']=='skill'))
    row['payload']['skill_guidance']=guidance
    s._validate_payload(row['payload'])
    assert row['payload']['skill_guidance']==guidance

@pytest.mark.parametrize('mode',['all_achieved','not_yet','not_observed','mixed'])
@pytest.mark.parametrize('regression',['no','yes','unsure'])
@pytest.mark.parametrize('concern',['no','yes'])
def test_recommendation_is_composed_from_all_relevant_inputs(mode,regression,concern):
    from app.features.assessment.recommendation import build_recommendation, VERSION
    n,o={'all_achieved':(0,0),'not_yet':(2,0),'not_observed':(0,2),'mixed':(1,1)}[mode]
    view=build_recommendation(not_yet=n,not_observed=o,regression=regression,concern=concern)
    contact=bool(n or regression!='no' or concern=='yes')
    if not (contact or o):
        assert view is None
        return
    assert view['version']==VERSION
    assert bool(view['professional_advice'])==contact
    assert bool(view['observation_advice'])==bool(o)
    assert len(view['preparation'])==((regression!='no')+bool(n)+(concern=='yes')+1 if contact else 0)
    assert len(view['preparation'])==len(set(view['preparation']))
    reasons=' '.join(view['reasons'])
    assert ('lo lắng' in reasons)==(concern=='yes')
    assert ('chưa làm được' in reasons)==bool(n)
    if n==2:
        assert '2 kỹ năng' in reasons
    if regression=='yes':
        assert 'không còn làm được' in view['reasons'][0]
        assert 'nên sớm trao đổi' in view['professional_advice']
    if regression=='unsure':
        assert 'chưa chắc bé có mất' in view['reasons'][0]
    if regression!='no' and (n or concern=='yes'):
        assert view['reasons'][1].startswith('Kết quả đánh giá cũng ghi nhận')
    if contact and o:
        assert view['observation_advice'].startswith('Trong lúc sắp xếp trao đổi')


def test_recommendation_config_controls_visibility_priority_and_content(tmp_path, monkeypatch):
    import yaml
    from app.features.assessment import recommendation

    path = recommendation.CONFIG_PATH
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    data['version'] = 'vi-VN-recommendation-v2'
    data['show_when'] = ['regression_reported', 'not_yet']
    data['minimum_counts']['not_yet'] = 2
    data['professional_advice'].insert(0, {
        'all_of': ['regression_reported', 'not_yet'],
        'text': 'Nội dung riêng cho {not_yet_count} kỹ năng.',
    })
    path = tmp_path / path.name
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf-8')
    monkeypatch.setattr(recommendation, '_CONFIG', recommendation._load_config(path))

    mixed = recommendation.build_recommendation(not_yet=2, not_observed=1, regression='yes', concern='yes')
    assert mixed['version'] == 'vi-VN-recommendation-v2'
    assert mixed['professional_advice'] == 'Nội dung riêng cho 2 kỹ năng.'
    assert mixed['observation_advice'] == (
        'Trong lúc sắp xếp trao đổi, ba mẹ có thể tiếp tục quan sát và ghi lại những gì bé thực hiện '
        'được với một kỹ năng còn chưa chắc chắn.'
    )
    assert recommendation.build_recommendation(not_yet=0, not_observed=1, regression='no', concern='no') is None
    assert recommendation.build_recommendation(not_yet=1, not_observed=0, regression='no', concern='no') is None


@pytest.mark.parametrize(('rule', 'message'), [
    ({'all_of': ['unknown_signal'], 'text': 'Nội dung.'}, 'unknown_signal'),
    ({'all_of': ['not_yet'], 'text': 'Nội dung {not_yet_count.__class__}.'}, 'unsupported placeholder'),
    ({'all_of': ['not_yet'], 'text': 'Nội dung {findings}.'}, 'unsupported placeholder'),
    ({'text': 'Nội dung.'}, 'unconditional rule last'),
])
def test_invalid_recommendation_config_is_rejected_at_load(tmp_path, rule, message):
    import yaml
    from pydantic import ValidationError
    from app.features.assessment import recommendation

    path = recommendation.CONFIG_PATH
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    data['professional_advice'].insert(0, rule)
    path = tmp_path / path.name
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf-8')
    with pytest.raises(ValidationError, match=message):
        recommendation._load_config(path)


@pytest.mark.parametrize('mode',['all_achieved','not_yet','all_not_yet','not_observed','mixed','all_unobserved'])
@pytest.mark.parametrize('regression',['no','yes','unsure'])
@pytest.mark.parametrize('concern',['no','yes'])
def test_overall_commentary_is_descriptive_source_based_and_keeps_all_parent_signals(mode,regression,concern):
    from app.features.assessment.rule_engine import evaluate
    from app.features.assessment.overall_commentary import build_overall_commentary
    patterns={'all_achieved':['achieved','achieved'],'not_yet':['not_yet','achieved'],'all_not_yet':['not_yet','not_yet'],'not_observed':['not_observed','achieved'],'mixed':['not_yet','not_observed'],'all_unobserved':['not_observed','not_observed']}
    answers=dict(zip(['q1','q2'],patterns[mode]));n=list(answers.values()).count('not_yet');o=list(answers.values()).count('not_observed')
    engine=evaluate(expected_question_ids=['q1','q2'],answers=answers,regression=regression,caregiver_concern=concern,question_set_age_months=12)
    comment=build_overall_commentary(step1_result=engine,skills_by_id={'q1':{'app_domain':'gross_motor'},'q2':{'app_domain':'language_communication'}})
    ids=[row['id'] for row in comment['paragraphs']]
    assert len(ids)==len(set(ids))
    assert ('regression_yes' in ids)==(regression=='yes')
    assert ('regression_unsure' in ids)==(regression=='unsure')
    assert ('caregiver_concern' in ids)==(concern=='yes')
    contact=bool(n or regression!='no' or concern=='yes')
    assert comment['professional_review_recommended']==contact
    assert ('professional_contact' in ids)==contact
    if mode=='all_unobserved':assert ids[0]=='all_unobserved'
    if mode=='mixed':assert ids[0]=='mixed'
    if mode=='all_achieved':assert ids[0]==('all_recorded_context' if contact else 'all_recorded')
    assert sum(row['total'] for row in comment['domain_observations'])==2
    assert sum(row['not_observed'] for row in comment['domain_observations'])==o
    source_ids={source['id'] for source in comment['sources']}
    assert all(set(row['source_ids'])<=source_ids for row in comment['paragraphs'])
    assert 'không thay thế việc sàng lọc' in comment['paragraphs'][-1]['text']
    first=comment['paragraphs'][0]['text']
    if mode in ('not_yet','mixed','all_not_yet'):assert 'vận động thô' in first
    if mode=='not_yet':assert 'ngôn ngữ và giao tiếp' not in first
    if mode in ('mixed','all_not_yet'):assert 'ngôn ngữ và giao tiếp' in first
    if mode=='not_observed':
        assert 'vận động thô' in first
        assert 'ngôn ngữ và giao tiếp' not in first
    if mode in ('all_achieved','all_unobserved','not_yet','all_not_yet','mixed'):assert '12 tháng' in first
    assert '{' not in comment['tts_text']
    assert first.startswith(('Kết quả bài đánh giá','Tất cả kỹ năng trong bài đánh giá'))
    assert all(phrase not in comment['tts_text'].lower() for phrase in ['bạn cho biết','gia đình cho biết','phụ huynh cho biết'])
    assert len(comment['tts_text'].split()) <= 230
    assert all(row['text'] not in comment['tts_text'] for row in comment['domain_observations'])
    assert all(word not in comment['tts_text'] for word in ['nguy cơ cao','bé bị chậm','phát triển bình thường'])


def small_workspace(db,actor):
    rows=transfer.template('skill')
    rows[0]['payload']['media']=[]
    rows[0]['set_source_name']='Nguồn bộ kiểm thử'
    checked=transfer.preview(db,rows)
    assert not checked['errors'],checked['errors']
    transfer.commit(db,actor,checked['rows'],checked['fingerprint'])
    qs=s.list_question_sets(db)[0]
    return qs,s.list_content(db,qs['id'])[0]


def test_deleted_parent_blocks_question_mutations_and_restore(db,actor):
    qs,item=small_workspace(db,actor)
    s.release_content(db,actor,item['id'],1)
    s.lifecycle(db,actor,'question_set',qs['id'],'delete')
    actions=[lambda:s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=1,payload=item['payload'],sourceRefs=item['source_refs'])),
             lambda:s.publish_content(db,actor,item['id'],1),lambda:s.release_content(db,actor,item['id'],1),
             lambda:s.lifecycle(db,actor,'content_item',item['id'],'availability',True)]
    for action in actions:
        with pytest.raises(HTTPException) as rejected:action()
        assert rejected.value.status_code==409
    assert len(s.list_content_revisions(db,item['id']))==1
    s.delete_content(db,actor,item['id'])
    with pytest.raises(HTTPException):s.restore_content(db,actor,item['id'])
    s.lifecycle(db,actor,'question_set',qs['id'],'restore')
    s.restore_content(db,actor,item['id'])
    assert s.get_content(db,item['id'])['is_active'] is False


def test_restore_question_relocates_occupied_position_and_records_history(db,actor):
    from app.features.assessment.admin.schema import AdminContentCreate
    qs,item=small_workspace(db,actor)
    s.delete_content(db,actor,item['id'])
    replacement=s.create_content(db,actor,qs['id'],AdminContentCreate(stableCode='BLK-2-REPLACEMENT',appDomain='fine_motor',sourceDomain='cognitive',orderIndex=item['order_index'],payload=item['payload'],sourceRefs=item['source_refs']))
    assert replacement['source_domain']=='movement_physical'
    s.restore_content(db,actor,item['id'])
    restored=s.get_content(db,item['id'])
    assert restored['order_index']>replacement['order_index']
    assert restored['is_active'] is False and restored['published_revision'] is None
    event=next(x for x in s.audit_rows(db,item['id']) if x['action']=='restore')
    assert event['after_data']['order_index']==restored['order_index']
    assert event['after_data']['deleted_at'] is None


def test_revision_audit_includes_content_and_appears_in_parent_history(db,actor):
    qs,item=small_workspace(db,actor)
    payload={**item['payload'],'question_vi':'Nội dung câu hỏi đã được chỉnh sửa để kiểm tra lịch sử'}
    s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=1,payload=payload,sourceRefs=[{'document':'Nguồn mới'}]))
    event=next(x for x in s.audit_rows(db,qs['id']) if x['action']=='create_revision')
    assert event['before_data']['payload']==item['payload']
    assert event['after_data']['payload']==payload
    assert event['after_data']['source_refs']==[{'document':'Nguồn mới'}]
    assert event['after_data']['code']==item['stable_code']
    assert event['actor']=='Admin kiểm thử'


def test_normalized_schema_preserves_legacy_tables_and_is_repeatable(db,actor):
    from pathlib import Path
    qs,item=small_workspace(db,actor)
    migrations=Path(__file__).resolve().parents[1]/'migrations'
    normalized=(migrations/'021_assessment_schema.sql').read_text(encoding='utf-8')
    preserve=normalized[normalized.index('DO $$'):normalized.index('CREATE SCHEMA IF NOT EXISTS assessment;')]
    refresh=normalized
    refresh=refresh.replace('BEGIN;','').replace('COMMIT;','')
    with db,db.cursor() as cur:
        cur.execute('ALTER SCHEMA assessment RENAME TO assessment_test_saved')
        cur.execute('CREATE SCHEMA assessment; CREATE TABLE assessment.assessments(id integer); CREATE TABLE assessment.assessment_answers(id integer); CREATE TABLE assessment.assessment_domain_results(id integer)')
        cur.execute('INSERT INTO assessment.assessments VALUES (42)')
        cur.execute(preserve)
        cur.execute(preserve)
        cur.execute('SELECT id FROM assessment_legacy.assessments')
        assert cur.fetchone()['id']==42
        cur.execute('ALTER SCHEMA assessment_test_saved RENAME TO assessment')
        cur.execute(refresh)
        cur.execute(refresh)
        cur.execute('DROP SCHEMA assessment_legacy CASCADE')
    assert s.get_content(db,item['id'])['payload']==item['payload']
    assert s.get_question_set(db,qs['id'])['id']==qs['id']


@pytest.mark.parametrize('entity_type',['assessment.content_item','development.content_item'])
def test_parent_audit_includes_current_and_legacy_content_events(db,actor,entity_type):
    qs,item=small_workspace(db,actor)
    with db,db.cursor() as cur:
        cur.execute('UPDATE admin.admin_audit_logs SET entity_type=%s WHERE entity_id=%s',(entity_type,str(item['id'])))
    assert any(row['action']=='import' for row in s.audit_rows(db,qs['id']))


@pytest.mark.parametrize('change',[{'age_months':4},{'set_version':'other'},{'locale':'en-US'},{'set_source_name':'Nguồn khác'}])
def test_import_rejects_inconsistent_set_metadata_within_file(change):
    first=transfer.template()[0];second=copy.deepcopy(first)
    second.update(stable_code='BLK-2-MAU-02',order_index=first['order_index']+1,**change)
    _,errors=transfer.normalize([first,second])
    assert errors and errors[0]['row']==2


@pytest.mark.parametrize('change',[{'order_index':1.5},{'order_index':True},{'source_domain':'cognitive'},{'set_source_name':'   '}])
def test_import_rejects_invalid_identity_domain_and_numbers(change):
    row=transfer.template()[0];row.update(change)
    assert transfer.normalize([row])[1]


def test_import_preview_detects_existing_set_identity_collision_before_commit(db,actor):
    qs,item=small_workspace(db,actor)
    row=transfer.template()[0];row.update(set_code='another-set',stable_code='BLK-2-OTHER')
    checked=transfer.preview(db,[{},row])
    assert any(x['row']==2 and 'phiên bản' in x['message'] for x in checked['errors'])
    with pytest.raises(HTTPException) as rejected:transfer.commit(db,actor,[row],checked['fingerprint'])
    assert rejected.value.status_code==422
    assert len(s.list_question_sets(db))==1 and len(s.list_content_revisions(db,item['id']))==1


def test_export_import_preserves_set_source_and_creates_drafts_only(db,actor):
    qs,item=small_workspace(db,actor)
    row=transfer.exported(db,qs['id'],'skill')[0]
    assert row['set_source_name']=='Nguồn bộ kiểm thử'
    row.update(stable_code='BLK-2-CLONE',set_code='clone-set',set_version='clone-v1')
    checked=transfer.preview(db,[row]);assert not checked['errors'],checked['errors']
    transfer.commit(db,actor,checked['rows'],checked['fingerprint'])
    clone=next(x for x in s.list_question_sets(db) if x['code']=='clone-set')
    assert clone['source_name']==qs['source_name']
    assert clone['status']=='draft' and clone['is_active'] is False
    assert s.list_content(db,clone['id'])[0]['published_revision'] is None


def test_preview_http_validates_inputs_and_missing_or_deleted_sets_without_writes(db,actor):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.features.assessment.admin.router import admin_router,admin
    from app.core.database import get_db
    qs,item=small_workspace(db,actor)
    app=FastAPI();app.include_router(admin_router);app.dependency_overrides[admin]=lambda:actor
    def connection():yield db
    app.dependency_overrides[get_db]=connection
    body={'question_set_id':str(qs['id']),'answers':{item['stable_code']:'achieved'},'regression':'no','caregiver_concern':'no'}
    with TestClient(app) as client:
        assert client.post('/admin/assessment/preview-result',json=body).status_code==200
        missing=client.post('/admin/assessment/preview-result',json={**body,'answers':{}})
        assert missing.status_code==422 and 'thiếu 1' in missing.json()['detail']
        assert client.post('/admin/assessment/preview-result',json={**body,'regression':'invalid'}).status_code==422
        assert client.post('/admin/assessment/preview-result',json={**body,'answers':{item['stable_code']:'invalid'}}).status_code==422
        assert client.get('/admin/assessment/question-sets/'+str(uuid4())+'/content').status_code==404
        questions=client.get('/admin/assessment/seed-preview?kind=skill')
        assert questions.status_code==200
        assert len(questions.json()['rows'])==159
        assert {row['kind'] for row in questions.json()['rows']}=={'skill'}
        empty=client.post('/admin/assessment/question-sets',json={'code':'empty-set','ageMonths':2,'version':'empty-v1','sourceName':'Nguồn thử'})
        assert empty.status_code==201
        no_questions=client.post('/admin/assessment/preview-result',json={**body,'question_set_id':empty.json()['id'],'answers':{}})
        assert no_questions.status_code==422 and 'ít nhất một câu' in no_questions.json()['detail']
        s.lifecycle(db,actor,'question_set',qs['id'],'delete')
        assert client.post('/admin/assessment/preview-result',json=body).status_code==409
    with db.cursor() as cur:
        cur.execute('SELECT count(*) AS count FROM assessment.assessments')
        assert cur.fetchone()['count']==0


def test_import_allows_existing_legacy_codes_but_rejects_new_ones(db,actor):
    qs,item=small_workspace(db,actor)
    with db,db.cursor() as cur:
        cur.execute('UPDATE assessment.content_items SET stable_code=%s WHERE id=%s',('legacy-2m-question',item['id']))
    row=transfer.exported(db,qs['id'],'skill')[0]
    assert not transfer.preview(db,[row])['errors']
    row.update(stable_code='new-legacy-question',order_index=row['order_index']+1)
    assert any('Câu mới' in x['message'] for x in transfer.preview(db,[row])['errors'])


def test_import_and_revision_preserve_set_locale(db,actor):
    from app.features.assessment.admin.schema import AdminContentCreate
    row=transfer.template()[0];row['locale']='en-US'
    checked=transfer.preview(db,[row]);assert not checked['errors']
    transfer.commit(db,actor,checked['rows'],checked['fingerprint'])
    qs=s.list_question_sets(db)[0];item=s.list_content(db,qs['id'])[0]
    assert s.list_content_revisions(db,item['id'])[0]['locale']=='en-US'
    edited=s.create_content_revision(db,actor,item['id'],AdminContentRevisionCreate(expectedRevision=1,payload=item['payload'],sourceRefs=item['source_refs']))
    assert s.list_content_revisions(db,edited['id'])[0]['locale']=='en-US'
    created=s.create_content(db,actor,qs['id'],AdminContentCreate(stableCode='BLK-2-LOCALE',appDomain='fine_motor',orderIndex=99,payload=item['payload']))
    assert s.list_content_revisions(db,created['id'])[0]['locale']=='en-US'


def test_unchanged_incomplete_legacy_draft_can_roundtrip_but_cannot_publish_or_change(db,actor):
    qs,item=small_workspace(db,actor)
    legacy={'prompt':'Legacy question without current required fields','answerOptions':['A','B','C']}
    with db,db.cursor() as cur:
        cur.execute('INSERT INTO assessment.content_revisions(content_item_id,revision,payload,source_refs,created_by) VALUES (%s,2,%s::jsonb,%s::jsonb,%s)',(item['id'],__import__('json').dumps(legacy),'[]',actor['id']))
        cur.execute('UPDATE assessment.content_items SET stable_code=%s,current_revision=2 WHERE id=%s',('legacy-incomplete',item['id']))
    rows=transfer.exported(db,qs['id'],'skill')
    checked=transfer.preview(db,rows);assert not checked['errors'],checked['errors']
    assert transfer.commit(db,actor,checked['rows'],checked['fingerprint'])=={'created':0,'revised':0,'unchanged':1}
    assert len(s.list_content_revisions(db,item['id']))==2
    with pytest.raises(HTTPException):s.release_content(db,actor,item['id'],2)
    rows[0]['payload']['prompt']='Changed but still incomplete legacy question'
    assert transfer.preview(db,rows)['errors']
