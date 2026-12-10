-- Align account lifecycle functions with tables removed in 030 and 031.

DROP FUNCTION IF EXISTS account.apply_due_contact_changes();
DROP FUNCTION IF EXISTS account.admin_cancel_deletion(uuid, uuid, text);

CREATE OR REPLACE FUNCTION account.anonymize_user(p_user_id uuid)
 RETURNS void
 LANGUAGE plpgsql
AS $function$
BEGIN
    PERFORM 1 FROM account.users WHERE id = p_user_id AND status <> 'deleted' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'User % not found or already deleted', p_user_id;
    END IF;
    IF EXISTS (SELECT 1 FROM child.children WHERE owner_user_id = p_user_id AND deleted_at IS NULL) THEN
        RAISE EXCEPTION 'User % still owns child profiles: transfer or delete them first', p_user_id;
    END IF;
    DELETE FROM account.user_sessions WHERE user_id = p_user_id;
    DELETE FROM account.device_tokens WHERE user_id = p_user_id;
    DELETE FROM account.auth_transactions WHERE user_id = p_user_id;
    DELETE FROM child.child_members WHERE user_id = p_user_id;
    UPDATE child.child_invitations SET status = 'cancelled', responded_at = now()
      WHERE status = 'pending' AND (inviter_id = p_user_id OR invitee_user_id = p_user_id);
    UPDATE child.ownership_transfers SET status = 'cancelled', responded_at = now()
      WHERE status = 'pending' AND (from_user_id = p_user_id OR to_user_id = p_user_id);
    DELETE FROM activity.activity_favorites WHERE user_id = p_user_id;
    DELETE FROM notification.preferences WHERE user_id = p_user_id;
    DELETE FROM notification.notifications WHERE user_id = p_user_id;
    UPDATE account.users SET email = NULL, phone = NULL, password_hash = '!deleted',
        display_name = 'Người dùng đã xóa', default_relationship = 'mother',
        email_verified_at = NULL, phone_verified_at = NULL,
        failed_login_attempts = 0, locked_until = NULL, status = 'deleted'
      WHERE id = p_user_id;
    UPDATE account.data_deletion_requests SET status = 'completed', completed_at = now()
      WHERE user_id = p_user_id AND status IN ('pending','processing');
END;
$function$;
