CREATE TABLE child.ai_cleanup (
    child_id uuid PRIMARY KEY,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'failed', 'done')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_id uuid,
    last_error text,
    completed_at timestamptz
);

CREATE INDEX child_ai_cleanup_available_idx ON child.ai_cleanup (available_at)
    WHERE status <> 'done';

INSERT INTO child.ai_cleanup (child_id)
SELECT id FROM child.children WHERE deleted_at IS NOT NULL
ON CONFLICT DO NOTHING;
