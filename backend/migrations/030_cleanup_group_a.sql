-- Remove unused database objects associated with Group A admin-web features
-- (community, nutrition milk rules, reference sources, daily stats, legacy notifications, admin invitations).

-- 1. Community module (never implemented)
DROP TABLE IF EXISTS community.moderation_actions;
DROP TABLE IF EXISTS community.content_reports;
DROP TABLE IF EXISTS community.post_saves;
DROP TABLE IF EXISTS community.post_likes;
DROP TABLE IF EXISTS community.post_comments;
DROP TABLE IF EXISTS community.post_media;
DROP TABLE IF EXISTS community.posts;
DROP SCHEMA IF EXISTS community;

-- 2. Nutrition milk rules & reference module (never implemented)
DROP TABLE IF EXISTS health.milk_reference_rules;
DROP TABLE IF EXISTS reference.reference_contents CASCADE;
DROP TABLE IF EXISTS reference.reference_data_versions;
DROP TABLE IF EXISTS reference.reference_sources;
DROP SCHEMA IF EXISTS reference;

-- 3. Unused report table
DROP TABLE IF EXISTS report.daily_stats;
DROP SCHEMA IF EXISTS report;

-- 4. Legacy notification tables superseded by 027_notification_delivery.sql
ALTER TABLE notification.notifications DROP COLUMN IF EXISTS reminder_id;
DROP TABLE IF EXISTS notification.notification_delivery_logs;
DROP TABLE IF EXISTS notification.notification_templates;
DROP TABLE IF EXISTS notification.reminder_rules;
DROP TABLE IF EXISTS notification.user_notification_settings;
DROP TABLE IF EXISTS notification.reminders;

-- 5. Unused admin invitations (invite flow removed)
DROP TABLE IF EXISTS admin.admin_invitations;
