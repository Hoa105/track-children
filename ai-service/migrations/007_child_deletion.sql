CREATE TABLE ai_vision.deleted_children (
    child_id uuid PRIMARY KEY,
    deleted_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_vision.deleted_child_videos (
    child_id uuid NOT NULL REFERENCES ai_vision.deleted_children (child_id),
    video_path text NOT NULL,
    PRIMARY KEY (child_id, video_path)
);

CREATE FUNCTION ai_vision.lock_child_deletion(target uuid)
RETURNS void LANGUAGE sql AS $$
    SELECT pg_advisory_xact_lock(hashtextextended(target::text, 71507))
$$;

CREATE FUNCTION ai_vision.reject_deleted_child_insert()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM ai_vision.lock_child_deletion(NEW.child_id);
    IF EXISTS (SELECT FROM ai_vision.deleted_children WHERE child_id = NEW.child_id) THEN
        RAISE check_violation USING MESSAGE = 'Child was deleted', CONSTRAINT = 'ai_child_deleted';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER reject_deleted_child_insight BEFORE INSERT ON ai_vision.diary_video_insights
FOR EACH ROW EXECUTE FUNCTION ai_vision.reject_deleted_child_insert();

CREATE TRIGGER reject_deleted_child_review BEFORE INSERT ON ai_vision.progress_reviews
FOR EACH ROW EXECUTE FUNCTION ai_vision.reject_deleted_child_insert();
