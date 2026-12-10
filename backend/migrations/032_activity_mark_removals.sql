-- Keep explicit removals so an old device importing local marks cannot restore them.
ALTER TABLE activity.child_activity_progress
    ADD COLUMN is_cleared boolean NOT NULL DEFAULT false;

ALTER TABLE activity.activity_favorites
    ADD COLUMN is_favorite boolean NOT NULL DEFAULT true;
