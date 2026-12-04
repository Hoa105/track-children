BEGIN;

-- Preserve text already captured in completed results before removing the old format.
ALTER TABLE assessment.assessment_results DISABLE TRIGGER trg_assessment_result_immutable;

WITH saved AS (
    SELECT id, view_snapshot,
           view_snapshot #> '{sections,next_steps}' AS next_steps
    FROM assessment.assessment_results
    WHERE NOT view_snapshot ? 'recommendation'
), archived AS (
    SELECT s.id,
           COALESCE(contact.entry->>'body', contact.entry->>'body_text') AS professional,
           NULLIF(concat_ws(' ',
               NULLIF(COALESCE(observe.entry->>'body', observe.entry->>'body_text'), ''),
               NULLIF(s.next_steps #>> '{action_plan,observation_timing}', '')
           ), '') AS observation,
           COALESCE(prepare.entry->'items', '[]'::jsonb) AS preparation
    FROM saved s
    CROSS JOIN LATERAL (
        SELECT COALESCE(s.next_steps #> '{action_plan,actions}', '[]'::jsonb) AS actions,
               COALESCE(s.next_steps->'advice_items', '[]'::jsonb) AS templates
    ) AS source
    LEFT JOIN LATERAL (
        SELECT value AS entry FROM jsonb_array_elements(source.actions || source.templates)
        WHERE value->>'id' = 'contact' OR value->>'action_kind' = 'contact_healthcare'
        LIMIT 1
    ) AS contact ON true
    LEFT JOIN LATERAL (
        SELECT value AS entry FROM jsonb_array_elements(source.actions || source.templates)
        WHERE value->>'id' = 'observe' OR value->>'action_kind' = 'observe_skills'
        LIMIT 1
    ) AS observe ON true
    LEFT JOIN LATERAL (
        SELECT value AS entry FROM jsonb_array_elements(source.actions)
        WHERE value->>'id' = 'prepare'
        LIMIT 1
    ) AS prepare ON true
)
UPDATE assessment.assessment_results AS result
SET view_snapshot = (result.view_snapshot - 'advice_content_version' - 'preview_diagnostics'
                        #- '{sections,next_steps}')
    || jsonb_build_object('schema_version', 'assessment-result-view-v2.0.0', 'recommendation', CASE
        WHEN archived.professional IS NOT NULL OR archived.observation IS NOT NULL
             OR archived.preparation <> '[]'::jsonb THEN jsonb_build_object(
            'version', 'legacy-assessment-snapshot',
            'title', 'Khuyến cáo',
            'reasons', '[]'::jsonb,
            'professional_advice', archived.professional,
            'observation_advice', archived.observation,
            'preparation_title', CASE WHEN archived.preparation <> '[]'::jsonb
                THEN 'Thông tin ba mẹ có thể chuẩn bị khi trao đổi' END,
            'preparation', archived.preparation
        ) ELSE NULL END),
    engine_snapshot = result.engine_snapshot - 'advice_mapping_keys',
    snapshot_schema_version = 'assessment-result-view-v2.0.0'
FROM archived
WHERE result.id = archived.id;

ALTER TABLE assessment.assessment_results ENABLE TRIGGER trg_assessment_result_immutable;
ALTER TABLE assessment.assessment_results DROP COLUMN advice_content_versions;

-- Advice and questions shared the same tables. Delete only the retired kind.
ALTER TABLE assessment.content_revisions DISABLE TRIGGER trg_assessment_content_revision_immutable;
ALTER TABLE assessment.content_reviews DISABLE TRIGGER trg_assessment_content_review_immutable;

DELETE FROM admin.admin_audit_logs AS log
USING assessment.content_items AS item
WHERE item.kind = 'advice' AND log.entity_id = item.id::text
  AND log.entity_type IN ('assessment.content_item', 'development.content_item');
UPDATE assessment.content_items SET published_revision = NULL WHERE kind = 'advice';
DELETE FROM assessment.content_reviews AS review
USING assessment.content_items AS item
WHERE item.kind = 'advice' AND review.content_item_id = item.id;
DELETE FROM assessment.content_revisions AS revision
USING assessment.content_items AS item
WHERE item.kind = 'advice' AND revision.content_item_id = item.id;
DELETE FROM assessment.content_items WHERE kind = 'advice';

SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE assessment.content_revisions ENABLE TRIGGER trg_assessment_content_revision_immutable;
ALTER TABLE assessment.content_reviews ENABLE TRIGGER trg_assessment_content_review_immutable;

ALTER TABLE assessment.content_items
    DROP CONSTRAINT content_items_kind_check,
    DROP CONSTRAINT content_items_check,
    ALTER COLUMN question_set_id SET NOT NULL,
    ALTER COLUMN order_index SET NOT NULL,
    ADD CONSTRAINT content_items_skill_only CHECK (kind = 'skill');

COMMIT;
