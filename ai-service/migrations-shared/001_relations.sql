-- Applied only after AI runs against the shared database.
ALTER TABLE ai_vision.diary_video_insights
    ADD CONSTRAINT diary_video_insights_child_fk FOREIGN KEY (child_id)
        REFERENCES child.children (id),
    ADD CONSTRAINT diary_video_insights_requester_fk FOREIGN KEY (requested_by)
        REFERENCES account.users (id),
    ADD CONSTRAINT diary_video_insights_id_child_key UNIQUE (id, child_id),
    ADD COLUMN activity_id uuid REFERENCES activity.activities (id) ON DELETE SET NULL;

ALTER TABLE ai_vision.progress_reviews
    ADD CONSTRAINT progress_reviews_child_fk FOREIGN KEY (child_id)
        REFERENCES child.children (id),
    ADD CONSTRAINT progress_reviews_requester_fk FOREIGN KEY (requested_by)
        REFERENCES account.users (id),
    ADD CONSTRAINT progress_reviews_id_child_key UNIQUE (id, child_id);

CREATE INDEX diary_video_insights_requester_idx ON ai_vision.diary_video_insights (requested_by);
CREATE INDEX diary_video_insights_activity_idx ON ai_vision.diary_video_insights (activity_id)
    WHERE activity_id IS NOT NULL;
CREATE INDEX progress_reviews_requester_idx ON ai_vision.progress_reviews (requested_by);

CREATE TABLE ai_vision.progress_review_insights (
    review_id uuid NOT NULL,
    insight_id uuid NOT NULL,
    child_id uuid NOT NULL,
    PRIMARY KEY (review_id, insight_id),
    FOREIGN KEY (review_id, child_id)
        REFERENCES ai_vision.progress_reviews (id, child_id) ON DELETE CASCADE,
    FOREIGN KEY (insight_id, child_id)
        REFERENCES ai_vision.diary_video_insights (id, child_id)
);

CREATE INDEX progress_review_insights_insight_idx
    ON ai_vision.progress_review_insights (insight_id, child_id);

INSERT INTO ai_vision.progress_review_insights (review_id, insight_id, child_id)
SELECT r.id, i.id, r.child_id
FROM ai_vision.progress_reviews r CROSS JOIN LATERAL unnest(r.insight_ids) i(id);

-- Keep existing array-based API reads and exact-set lookups compatible.
CREATE FUNCTION ai_vision.sync_progress_review_insights() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    DELETE FROM ai_vision.progress_review_insights WHERE review_id = NEW.id;
    INSERT INTO ai_vision.progress_review_insights (review_id, insight_id, child_id)
    SELECT NEW.id, id, NEW.child_id FROM unnest(NEW.insight_ids) AS i(id);
    RETURN NULL;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.sync_progress_review_insights() FROM PUBLIC;

CREATE TRIGGER sync_progress_review_insights
AFTER INSERT OR UPDATE OF insight_ids, child_id ON ai_vision.progress_reviews
FOR EACH ROW EXECUTE FUNCTION ai_vision.sync_progress_review_insights();

CREATE FUNCTION ai_vision.resolve_insight_activity() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.activity_ref ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' THEN
        SELECT id INTO NEW.activity_id FROM activity.activities WHERE id = NEW.activity_ref::uuid;
    ELSE
        NEW.activity_id := NULL;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.resolve_insight_activity() FROM PUBLIC;

CREATE TRIGGER resolve_insight_activity
BEFORE INSERT OR UPDATE OF activity_ref ON ai_vision.diary_video_insights
FOR EACH ROW EXECUTE FUNCTION ai_vision.resolve_insight_activity();

ALTER TABLE ai_vision.diary_video_insights DISABLE TRIGGER trg_diary_video_insights_updated_at;
UPDATE ai_vision.diary_video_insights i
SET activity_id = a.id
FROM activity.activities a WHERE a.id = CASE
    WHEN i.activity_ref ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    THEN i.activity_ref::uuid END;
ALTER TABLE ai_vision.diary_video_insights ENABLE TRIGGER trg_diary_video_insights_updated_at;

ALTER TABLE diary.diary_entries
    ADD COLUMN insight_id uuid,
    ADD CONSTRAINT diary_entries_insight_fk FOREIGN KEY (insight_id, child_id)
        REFERENCES ai_vision.diary_video_insights (id, child_id) ON DELETE SET NULL (insight_id);

CREATE INDEX diary_entries_insight_idx ON diary.diary_entries (insight_id, child_id)
    WHERE insight_id IS NOT NULL;

UPDATE diary.diary_entries e
SET insight_id = i.id
FROM ai_vision.diary_video_insights i
WHERE e.child_id = i.child_id AND i.id = CASE
    WHEN e.video_insight ->> 'id' ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    THEN (e.video_insight ->> 'id')::uuid END;

CREATE FUNCTION ai_vision.resolve_diary_insight() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    reference text := NEW.video_insight ->> 'id';
BEGIN
    IF reference ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' THEN
        SELECT id INTO NEW.insight_id FROM ai_vision.diary_video_insights
        WHERE id = reference::uuid AND child_id = NEW.child_id;
    ELSE
        NEW.insight_id := NULL;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.resolve_diary_insight() FROM PUBLIC;

CREATE TRIGGER resolve_diary_insight
BEFORE INSERT OR UPDATE OF video_insight, child_id ON diary.diary_entries
FOR EACH ROW EXECUTE FUNCTION ai_vision.resolve_diary_insight();

-- These queues deliberately survive removal of their source rows.
CREATE TABLE ai_vision.child_cleanup (
    child_id uuid PRIMARY KEY,
    queued_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_vision.video_cleanup (
    video_path text PRIMARY KEY,
    available_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX video_cleanup_available_idx ON ai_vision.video_cleanup (available_at);

-- Retain the legacy marker and retry paths. The shared worker takes over
-- file cleanup without waiting for a separate legacy backend delivery.
INSERT INTO ai_vision.video_cleanup (video_path)
SELECT DISTINCT video_path FROM ai_vision.deleted_child_videos;

CREATE FUNCTION ai_vision.queue_deleted_child() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO ai_vision.child_cleanup (child_id) VALUES (NEW.id) ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.queue_deleted_child() FROM PUBLIC;

CREATE TRIGGER queue_ai_child_cleanup AFTER UPDATE OF deleted_at ON child.children
FOR EACH ROW WHEN (OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL)
EXECUTE FUNCTION ai_vision.queue_deleted_child();

INSERT INTO ai_vision.child_cleanup (child_id)
SELECT id FROM child.children c WHERE c.deleted_at IS NOT NULL AND (
    EXISTS (SELECT FROM ai_vision.diary_video_insights i WHERE i.child_id = c.id)
    OR EXISTS (SELECT FROM ai_vision.progress_reviews r WHERE r.child_id = c.id)
);

CREATE FUNCTION ai_vision.require_active_child() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    PERFORM 1 FROM child.children WHERE id = NEW.child_id AND deleted_at IS NULL FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'AI requires an active child profile' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.require_active_child() FROM PUBLIC;

CREATE TRIGGER require_active_insight_child BEFORE INSERT OR UPDATE OF child_id
ON ai_vision.diary_video_insights FOR EACH ROW EXECUTE FUNCTION ai_vision.require_active_child();
CREATE TRIGGER require_active_review_child BEFORE INSERT OR UPDATE OF child_id
ON ai_vision.progress_reviews FOR EACH ROW EXECUTE FUNCTION ai_vision.require_active_child();

CREATE FUNCTION ai_vision.queue_deleted_video() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO ai_vision.video_cleanup (video_path) VALUES (OLD.video_path) ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.queue_deleted_video() FROM PUBLIC;

CREATE TRIGGER queue_ai_video_cleanup AFTER DELETE ON ai_vision.diary_video_insights
FOR EACH ROW WHEN (OLD.video_path IS NOT NULL)
EXECUTE FUNCTION ai_vision.queue_deleted_video();

CREATE FUNCTION ai_vision.purge_one_deleted_child() RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    target uuid;
BEGIN
    SELECT child_id INTO target FROM ai_vision.child_cleanup
    ORDER BY queued_at, child_id LIMIT 1 FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN
        RETURN false;
    END IF;
    PERFORM ai_vision.lock_child_deletion(target);
    INSERT INTO ai_vision.deleted_children (child_id) VALUES (target) ON CONFLICT DO NOTHING;
    DELETE FROM ai_vision.progress_reviews WHERE child_id = target;
    DELETE FROM ai_vision.diary_video_insights WHERE child_id = target;
    UPDATE diary.diary_entries SET video_insight = NULL
    WHERE child_id = target AND video_insight IS NOT NULL;
    DELETE FROM ai_vision.child_cleanup WHERE child_id = target;
    RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION ai_vision.purge_one_deleted_child() FROM PUBLIC;

GRANT EXECUTE ON FUNCTION ai_vision.purge_one_deleted_child() TO track_children_ai_app;
GRANT SELECT, DELETE ON ai_vision.video_cleanup TO track_children_ai_app;
GRANT UPDATE (available_at) ON ai_vision.video_cleanup TO track_children_ai_app;
