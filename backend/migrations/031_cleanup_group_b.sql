-- Remove unused database objects associated with Group B admin-web features
-- (admin contact-change recovery, admin deletion cancellation, audit ip_address).

DROP TABLE IF EXISTS account.contact_change_requests;

ALTER TABLE account.data_deletion_requests
    DROP COLUMN IF EXISTS cancelled_by_admin,
    DROP COLUMN IF EXISTS cancel_note;

ALTER TABLE admin.admin_audit_logs
    DROP COLUMN IF EXISTS ip_address;
