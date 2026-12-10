-- Keep any historical data encountered outside the audited installation.
DO $$
DECLARE
    retired_table regclass;
    has_rows boolean;
BEGIN
    FOR retired_table IN
        SELECT to_regclass(name)
        FROM unnest(ARRAY[
            'assessment_legacy.assessment_answers',
            'assessment_legacy.assessment_domain_results',
            'assessment_legacy.assessments',
            'criteria.criteria_questions',
            'criteria.criterion_references',
            'criteria.criteria',
            'criteria.criteria_versions',
            'criteria.age_milestones',
            'growth.reminder_notices'
        ]) AS tables(name)
        WHERE to_regclass(name) IS NOT NULL
    LOOP
        EXECUTE format('LOCK TABLE %s IN ACCESS EXCLUSIVE MODE', retired_table);
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', retired_table) INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION 'Unused-storage migration would remove data from %', retired_table;
        END IF;
    END LOOP;
END $$;

LOCK TABLE activity.activities, activity.activity_media, activity.child_activity_progress,
    assessment.assessments, child.children, criteria.developmental_domains,
    diary.diary_entries, diary.diary_media, health.child_vaccinations IN ACCESS EXCLUSIVE MODE;

DO $$
DECLARE
    target record;
    has_values boolean;
BEGIN
    FOR target IN SELECT * FROM (VALUES
        ('activity.activities'::regclass, 'movement_tip IS NOT NULL OR story_paragraphs IS NOT NULL OR questions_to_ask IS NOT NULL OR ai_rubric IS NOT NULL OR ai_assessable IS DISTINCT FROM false'),
        ('activity.activity_media'::regclass, 'thumbnail_url IS NOT NULL OR duration_seconds IS NOT NULL'),
        ('activity.child_activity_progress'::regclass, 'note IS NOT NULL'),
        ('assessment.assessments'::regclass, 'due_date_used IS NOT NULL'),
        ('child.children'::regclass, 'blood_type IS NOT NULL OR allergies IS NOT NULL'),
        ('criteria.developmental_domains'::regclass, 'description IS NOT NULL OR icon_url IS NOT NULL OR color_hex IS NOT NULL'),
        ('diary.diary_entries'::regclass, 'tags IS NOT NULL'),
        ('diary.diary_media'::regclass, 'thumbnail_url IS NOT NULL OR duration_seconds IS NOT NULL'),
        ('health.child_vaccinations'::regclass, 'lot_number IS NOT NULL')
    ) AS targets(relation, predicate)
    LOOP
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE %s)',
            target.relation, target.predicate) INTO has_values;
        IF has_values THEN
            RAISE EXCEPTION 'Unused-storage migration would remove data from columns of %', target.relation;
        END IF;
    END LOOP;
END $$;

DROP TABLE IF EXISTS assessment_legacy.assessment_answers,
    assessment_legacy.assessment_domain_results, assessment_legacy.assessments,
    criteria.criteria_questions, criteria.criterion_references, criteria.criteria,
    criteria.criteria_versions, criteria.age_milestones, growth.reminder_notices;
DROP SCHEMA IF EXISTS assessment_legacy;

ALTER TABLE activity.activities
    DROP COLUMN movement_tip,
    DROP COLUMN story_paragraphs,
    DROP COLUMN questions_to_ask,
    DROP COLUMN ai_rubric,
    DROP COLUMN ai_assessable;

ALTER TABLE activity.activity_media
    DROP COLUMN thumbnail_url,
    DROP COLUMN duration_seconds;
ALTER TABLE activity.child_activity_progress DROP COLUMN note;
ALTER TABLE assessment.assessments DROP COLUMN due_date_used;
ALTER TABLE child.children DROP COLUMN blood_type, DROP COLUMN allergies;
ALTER TABLE criteria.developmental_domains
    DROP COLUMN description,
    DROP COLUMN icon_url,
    DROP COLUMN color_hex;
ALTER TABLE diary.diary_entries DROP COLUMN tags;
ALTER TABLE diary.diary_media DROP COLUMN thumbnail_url, DROP COLUMN duration_seconds;
ALTER TABLE health.child_vaccinations DROP COLUMN lot_number;
