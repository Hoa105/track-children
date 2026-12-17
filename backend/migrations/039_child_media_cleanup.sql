CREATE TABLE child.media_cleanup (
    child_id uuid PRIMARY KEY,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'failed', 'done')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_id uuid,
    completed_at timestamptz
);

CREATE INDEX child_media_cleanup_available_idx ON child.media_cleanup (available_at)
    WHERE status <> 'done';

-- AI cleanup retains the deletion ID even after an authorized hard purge.
INSERT INTO child.media_cleanup (child_id)
SELECT child_id FROM child.ai_cleanup
ON CONFLICT DO NOTHING;
