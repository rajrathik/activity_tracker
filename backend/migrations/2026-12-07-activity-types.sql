-- Activity types beyond travel: travel, work, health, family, social, home, exercise, reading, other.
-- ('event' is dropped: no activity used it; a meeting or appointment is an activity of its type.)
-- Run once per schema that already has the activities table, logged in as that schema's own login.
-- New schemas get the new rule from init_db() and need nothing.
-- Run on at_dev on 2026-12-07 (approved by the user). at_prod had no tables yet.
ALTER TABLE activities DROP CONSTRAINT IF EXISTS ck_activities_type;
ALTER TABLE activities ADD CONSTRAINT ck_activities_type
    CHECK (type IN ('travel', 'work', 'health', 'family', 'social', 'home', 'exercise', 'reading', 'other'));
