"""Normalized assessment content administration. All authenticated admins are equal."""
import csv
import hashlib
import io
import re
from dataclasses import replace
from uuid import UUID
from psycopg2 import errors
from app.shared.admin_audit_repository import append_audit
from app.shared.entities import AdminAuditLog
from ..content import (AGES, DOMAINS, fail, validate_media, _validate_payload, revision_blockers)
from ..entities import ContentItem, ContentReview, ContentRevision, QuestionSet
from . import repository
from .repository import ContentItemIds, ContentItemsForSet


REVIEW_TYPES = ('medical','language','media_rights','qa')


def actor_id(actor):
    return actor['id'] if isinstance(actor,dict) else None

def log(cur, actor, action, entity, entity_id, before=None, after=None):
    append_audit(cur, AdminAuditLog(
        action=action, entity_type='assessment.'+entity, entity_id=str(entity_id),
        admin_user_id=actor_id(actor), before_data=before, after_data=after,
    ))

def integrity(error):
    if isinstance(error,errors.UniqueViolation): fail('Mã, phiên bản hoặc thứ tự đã tồn tại',409)
    if isinstance(error,errors.ForeignKeyViolation): fail('Dữ liệu đang được tham chiếu',409)
    fail('Dữ liệu không hợp lệ')


def require_content(row):
    if row is None:
        fail("Không tìm thấy nội dung", 404)
    return row


def lock_item(cur, item_id, repo=repository):
    # Lock the question set before the item, as publication and imports do.
    item = require_content(repo.get_item(cur, item_id))
    if item["question_set_id"]:
        require_content(repo.get_set(cur, item["question_set_id"], lock=True))
    return require_content(repo.get_item(cur, item_id, lock=True))


def editable_parent(cur, item, repo=repository):
    if item["question_set_id"]:
        parent = require_content(repo.get_set(cur, item["question_set_id"], lock=True))
        if parent["deleted_at"]:
            fail("Khôi phục bộ câu hỏi trước khi thay đổi câu hỏi", 409)
        return parent


def blockers(cur, item, revision=None, *, repo=repository):
    row = require_content(repo.get_revision(cur, item["id"], revision or item["current_revision"]))
    return revision_blockers(item, row)


def list_question_sets(conn, status_filter=None, *, repo=repository):
    with conn.cursor() as cur:
        return repo.list_sets(cur, status_filter)


def get_question_set(conn, set_id, *, repo=repository):
    with conn.cursor() as cur:
        return require_content(repo.get_set_summary(cur, set_id))


def create_question_set(conn,actor,body,*,repo=repository):
    try:
        with conn,conn.cursor() as cur:
            row=repo.insert_question_set(cur,QuestionSet(
                body.code,body.age_months,body.version,body.locale,body.source_name,actor_id(actor),
            ))
            log(cur,actor,'create','question_set',row['id'],after=row)
            row.update(content_count=0,published_count=0)
            return row
    except errors.IntegrityError as error: integrity(error)

def update_question_set(conn,actor,set_id,body,*,repo=repository):
    with conn,conn.cursor() as cur:
        before=require_content(repo.get_set(cur,set_id,lock=True))
        if before['deleted_at']: fail('Khôi phục bộ câu hỏi trước khi sửa',409)
        if body.source_name is not None:
            repo.update_set_source(cur,replace(QuestionSet(**before),source_name=body.source_name))
            log(cur,actor,'update','question_set',set_id,before,body.model_dump())
    return get_question_set(conn,set_id,repo=repo)

def list_content(conn, question_set_id=None, kind=None, active_only=False, *, repo=repository):
    with conn.cursor() as cur:
        if question_set_id:
            require_content(repo.get_set(cur, question_set_id))
        return repo.list_content(cur, question_set_id, kind, active_only)


def get_content(conn, item_id, *, repo=repository):
    with conn.cursor() as cur:
        return require_content(repo.get_content(cur, item_id))


def list_content_revisions(conn, item_id, *, repo=repository):
    with conn.cursor() as cur:
        require_content(repo.get_item(cur, item_id))
        return repo.list_revisions(cur, item_id)


def create_content(conn,actor,set_id,body,*,repo=repository):
    try:
        if body.kind!='skill': fail('Chỉ thêm câu hỏi vào bộ tuổi')
        if body.app_domain not in DOMAINS: fail('Chọn một trong 5 lĩnh vực phát triển')
        _validate_payload(body.payload)
        with conn,conn.cursor() as cur:
            qs=require_content(repo.get_set(cur,set_id,lock=True))
            if qs['deleted_at']: fail('Không thêm câu vào bộ đã xóa',409)
            code=body.stable_code.upper()
            if not re.fullmatch(r'BLK-'+str(qs['age_months'])+r'-[A-Z0-9_-]+',code): fail('Câu tự biên soạn phải dùng mã BLK-'+str(qs['age_months'])+'-...')
            payload={**body.payload,'source_name':'app_authored'}
            actor_user=actor_id(actor)
            source_domain='movement_physical' if body.app_domain in ('gross_motor','fine_motor') else body.app_domain
            item_id=repo.insert_content(cur,ContentItem(
                'skill',code,set_id,source_domain,body.app_domain,body.order_index,actor_user,actor_user,
            ))
            repo.insert_revision(cur,ContentRevision(item_id,1,qs['locale'],payload,body.source_refs,actor_user))
            log(cur,actor,'create','content_item',item_id,after={'code':code})
        return get_content(conn,item_id,repo=repo)
    except errors.IntegrityError as error: integrity(error)

def create_content_revision(conn,actor,item_id,body,*,repo=repository):
    try:
        with conn,conn.cursor() as cur:
            item=lock_item(cur,item_id,repo)
            if item['deleted_at']: fail('Khôi phục nội dung trước khi sửa',409)
            parent=editable_parent(cur,item,repo)
            if item['current_revision']!=body.expected_revision: fail('Nội dung đã thay đổi. Tải lại trước khi lưu',409)
            if item['published_revision'] and body.app_domain is not None and body.app_domain!=item['app_domain']:
                fail('Không đổi lĩnh vực câu đã công bố. Tạo câu mới để giữ đúng lịch sử',409)
            if item['stable_code'].startswith('BLK-'):
                body.payload['source_name']='app_authored'
            _validate_payload(body.payload)
            old_content=require_content(repo.get_revision(cur,item_id,item['current_revision']))
            revision=item['current_revision']+1
            actor_user=actor_id(actor)
            locale=parent['locale'] if parent else old_content['locale']
            repo.insert_revision(cur,ContentRevision(item_id,revision,locale,body.payload,body.source_refs,actor_user))
            source_domain='movement_physical' if body.app_domain in ('gross_motor','fine_motor') else body.app_domain
            repo.advance_revision(cur,replace(
                ContentItem(**item),current_revision=revision,updated_by=actor_user,
                app_domain=body.app_domain,source_domain=source_domain,
            ))
            log(cur,actor,'create_revision','content_item',item_id,
                {'revision':item['current_revision'],'payload':old_content['payload'],'source_refs':old_content['source_refs'],'app_domain':item['app_domain']},
                {'revision':revision,'payload':body.payload,'source_refs':body.source_refs,'app_domain':body.app_domain or item['app_domain']})
        return get_content(conn,item_id,repo=repo)
    except errors.IntegrityError as error: integrity(error)

def get_gate(conn,item_id,*,repo=repository):
    with conn.cursor() as cur:
        item=require_content(repo.get_item(cur,item_id))
        reasons=blockers(cur,item,repo=repo)
        if item['deleted_at']: reasons.append('Nội dung đã xóa')
        if item['question_set_id'] and require_content(repo.get_set(cur,item['question_set_id']))['deleted_at']:
            reasons.append('Bộ câu hỏi đã xóa')
        return {'revision':item['current_revision'],'blockers':reasons,'reviews':repo.latest_reviews(cur,item_id,item['current_revision'])}

def create_review(conn,reviewer_id,actor,item_id,body,*,repo=repository):
    with conn,conn.cursor() as cur:
        item=lock_item(cur,item_id,repo)
        if item['deleted_at']: fail('Không duyệt nội dung đã xóa',409)
        if item['current_revision']!=body.revision: fail('Phiên bản đã thay đổi. Tải lại trước khi duyệt',409)
        if body.decision=='approved' and not (body.evidence_ref or '').strip(): fail('Nhập căn cứ phê duyệt: tài liệu hoặc xác nhận người kiểm tra')
        repo.insert_review(cur,ContentReview(
            item_id,body.revision,body.review_type,body.decision,reviewer_id,body.evidence_ref,body.note,
        ))
        log(cur,actor,'review','content_item',item_id,after=body.model_dump())
        return {'saved':True}

def list_review_queue(conn,question_set_id=None,review_type=None,*,repo=repository):
    result=[]
    with conn.cursor() as cur:
        for item in list_content(conn,question_set_id,repo=repo):
            if item['deleted_at']: continue
            reviews=repo.latest_reviews(cur,item['id'],item['current_revision'])
            if review_type and reviews.get(review_type,{}).get('decision')=='approved': continue
            result.append(dict(content_item_id=item['id'],stable_code=item['stable_code'],kind=item['kind'],question_set_id=item['question_set_id'],revision=item['current_revision'],payload=item['payload'],source_refs=item['source_refs'],reviews=reviews,created_at=item['revision_created_at']))
    return result

def publish_content(conn,actor,item_id,expected_revision,*,repo=repository):
    with conn,conn.cursor() as cur:
        item=lock_item(cur,item_id,repo)
        if item['deleted_at']: fail('Khôi phục nội dung trước khi công bố',409)
        editable_parent(cur,item,repo)
        if item['current_revision']!=expected_revision: fail('Phiên bản đã thay đổi. Tải lại trước khi công bố',409)
        reasons=blockers(cur,item,repo=repo)
        if reasons: fail('; '.join(reasons),409)
        repo.publish_item(cur,replace(ContentItem(**item),published_revision=expected_revision))
        log(cur,actor,'publish','content_item',item_id,after={'revision':expected_revision})
    return get_content(conn,item_id,repo=repo)

def release_content(conn,actor,item_id,expected_revision,*,repo=repository):
    """Publish valid content and enable it atomically without a review workflow."""
    with conn,conn.cursor() as cur:
        item=lock_item(cur,item_id,repo)
        if item['deleted_at']: fail('Khôi phục nội dung trước khi xuất bản',409)
        if item['kind']=='skill':
            parent=require_content(repo.get_set(cur,item['question_set_id'],lock=True))
            if parent['deleted_at']: fail('Khôi phục bộ câu hỏi trước khi xuất bản câu',409)
        if item['current_revision']!=expected_revision: fail('Phiên bản đã thay đổi. Tải lại trước khi xuất bản',409)
        reasons=blockers(cur,item,repo=repo)
        if reasons: fail('; '.join(reasons),409)
        repo.publish_item(cur,replace(ContentItem(**item),published_revision=expected_revision,is_active=True))
        log(cur,actor,'release','content_item',item_id,after={'revision':expected_revision,'is_active':True})
    return get_content(conn,item_id,repo=repo)

def _publish_question_set(cur,actor,set_id,repo):
    qs=require_content(repo.get_set(cur,set_id,lock=True))
    if qs['deleted_at']: fail('Khôi phục bộ trước khi công bố',409)
    items=repo.items_for_set(cur,set_id,lock=True)
    if not items: fail('Bộ chưa có câu hỏi')
    reasons=[]
    for item in items:
        problems=blockers(cur,item,repo=repo)
        if problems: reasons.append(item['stable_code']+': '+', '.join(problems))
    if reasons: fail('; '.join(reasons),409)
    repo.publish_items_for_set(cur,ContentItemsForSet(set_id))
    repo.publish_set(cur,replace(QuestionSet(**qs),status='published'))
    log(cur,actor,'publish','question_set',set_id,after={'count':len(items)})
    return {'question_set_id':set_id,'status':'published','published_revision_count':len(items)}


def publish_question_set(conn,actor,set_id,*,repo=repository):
    with conn,conn.cursor() as cur:
        return _publish_question_set(cur,actor,set_id,repo)

def lifecycle(conn,actor,entity,entity_id,action,active=None,*,repo=repository):
    with conn,conn.cursor() as cur:
        item=require_content(repo.get_set(cur,entity_id,lock=True)) if entity=='question_set' else lock_item(cur,entity_id,repo)
        entry=QuestionSet(**item) if entity=='question_set' else ContentItem(**item)
        if action=='availability':
            if item['deleted_at']: fail('Khôi phục trước khi bật sử dụng',409)
            if active:
                if entity!='question_set': editable_parent(cur,item,repo)
                if entity=='question_set':
                    if item['status']!='published': fail('Công bố bộ trước khi bật sử dụng',409)
                    children=repo.items_for_set(cur,entity_id,active_only=True)
                    if not children: fail('Bật ít nhất một câu đã công bố trước khi bật bộ',409)
                    for child in children:
                        if not child['published_revision'] or blockers(cur,child,child['published_revision'],repo=repo): fail('Có câu chưa đủ điều kiện sử dụng',409)
                elif not item['published_revision'] or blockers(cur,item,item['published_revision'],repo=repo): fail('Công bố nội dung hợp lệ trước khi bật sử dụng',409)
            repo.set_availability(cur,replace(entry,is_active=active))
        elif action=='delete':
            repo.soft_delete(cur,entry)
        else:
            if not item['deleted_at']: fail('Nội dung chưa bị xóa',409)
            if entity!='question_set':
                editable_parent(cur,item,repo)
                if item['kind']=='skill':
                    if repo.item_at_position(cur,item['question_set_id'],item['order_index']):
                        position=repo.next_position(cur,item['question_set_id'])
                        repo.move_content(cur,replace(entry,order_index=position),touch=False)
            repo.restore(cur,entry)
        after=require_content(repo.get_set(cur,entity_id) if entity=='question_set' else repo.get_item(cur,entity_id))
        log(cur,actor,action,entity,entity_id,item,after)
    return {'saved':True}

def delete_content(conn,actor,item_id): return lifecycle(conn,actor,'content_item',item_id,'delete')
def restore_content(conn,actor,item_id): return lifecycle(conn,actor,'content_item',item_id,'restore')

def reorder(conn,actor,set_id,ids,*,repo=repository):
    if len(ids)!=len(set(ids)): fail('Danh sách thứ tự có câu bị trùng')
    with conn,conn.cursor() as cur:
        qs=require_content(repo.get_set(cur,set_id,lock=True))
        if qs['deleted_at']: fail('Khôi phục bộ trước khi sắp xếp',409)
        existing={row['id']:ContentItem(**row) for row in repo.items_for_set(cur,set_id,lock=True)}
        if set(ids)!=existing.keys(): fail('Danh sách câu đã thay đổi. Tải lại trước khi sắp xếp',409)
        # Temporary negative positions avoid the partial unique order index.
        repo.move_order_out_of_way(cur,ContentItemsForSet(set_id))
        for index,item_id in enumerate(ids,1):
            repo.move_content(cur,replace(existing[item_id],order_index=index))
        log(cur,actor,'reorder','question_set',set_id,after={'ids':[str(x) for x in ids]})
    return {'saved':True}

def audit_rows(conn, item_id, *, repo=repository):
    with conn.cursor() as cur:
        return repo.audit_rows(cur, item_id)


def release_question_set(conn,actor,set_id,*,repo=repository):
    """Publish and enable one set atomically. Previously hidden questions stay hidden."""
    with conn,conn.cursor() as cur:
        qs=require_content(repo.get_set(cur,set_id,lock=True))
        if qs['deleted_at']: fail('Khôi phục bộ trước khi xuất bản',409)
        newly_published=repo.unpublished_ids_for_release(cur,set_id)
        _publish_question_set(cur,actor,set_id,repo)
        # Newly published questions become available; intentional hiding of old ones is preserved.
        if newly_published:
            repo.show_items(cur,ContentItemIds(tuple(newly_published)))
        if repo.visible_item_count(cur,set_id)==0: fail('Chọn ít nhất một câu hiển thị trong bộ trước khi xuất bản',409)
        repo.publish_set(cur,replace(QuestionSet(**qs),is_active=True,status='published'))
        log(cur,actor,'release','question_set',set_id,qs,{'is_active':True,'status':'published'})
    return get_question_set(conn,set_id,repo=repo)
