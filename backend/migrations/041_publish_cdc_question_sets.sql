-- =====================================================================
-- 041 – Kích hoạt và xuất bản 12 bộ câu hỏi đánh giá phát triển CDC
--       (cdc-02m-v1 .. cdc-60m-v1, 159 kỹ năng) từ migration 022.
--
-- Ghi chú:
--   - Tất cả 159 content_items thuộc 12 bộ cdc-% đã có đầy đủ payload,
--     source_refs và mô tả media (alt + attribution) ở current_revision.
--   - Idempotent: an toàn khi chạy lại nhiều lần.
-- =====================================================================

UPDATE assessment.content_items ci
SET is_active = true,
    published_revision = COALESCE(ci.published_revision, ci.current_revision)
FROM assessment.question_sets qs
WHERE ci.question_set_id = qs.id
  AND qs.code LIKE 'cdc-%'
  AND ci.deleted_at IS NULL
  AND (ci.is_active IS DISTINCT FROM true OR ci.published_revision IS NULL);

UPDATE assessment.question_sets
SET status = 'published',
    is_active = true
WHERE code LIKE 'cdc-%'
  AND deleted_at IS NULL
  AND (status IS DISTINCT FROM 'published' OR is_active IS DISTINCT FROM true);
