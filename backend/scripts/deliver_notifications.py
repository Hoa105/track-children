"""Run every minute: python -m scripts.deliver_notifications.

FCM uses Application Default Credentials. Missing credentials leave the outbox queued.
"""
import json
from datetime import datetime, timedelta, timezone
from app.core.database import get_db
from app.features.notifications import repository, service
from app.features.notifications.entities import PendingPushNotifications, PushOutboxEntry, UnregisteredDevice


def run():
    connections = get_db()
    conn = next(connections)
    try:
        with conn, conn.cursor() as cur:
            # One generator/dispatcher at a time, including overlapping cron runs.
            if not repository.lock_delivery_batch(cur, 927027):
                return
            for user_id in repository.active_user_ids(cur):
                service.generate(conn,user_id)
            repository.enqueue_pushes(cur, PendingPushNotifications())
        try:
            import os
            import firebase_admin
            from firebase_admin import messaging
            if 'GOOGLE_APPLICATION_CREDENTIALS' not in os.environ:
                backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                env_path = os.path.join(backend_dir, '.env')
                if os.path.exists(env_path):
                    with open(env_path, 'r', encoding='utf-8') as f:
                        for line in f:
                            clean = line.strip()
                            if clean.startswith('GOOGLE_APPLICATION_CREDENTIALS='):
                                val = clean.split('=', 1)[1].strip().strip('"').strip("'")
                                if val:
                                    if not os.path.isabs(val):
                                        val = os.path.normpath(os.path.join(backend_dir, val))
                                    os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = val
                                break
                if 'GOOGLE_APPLICATION_CREDENTIALS' not in os.environ:
                    default_key = os.path.join(backend_dir, 'firebase-service-account.json')
                    if os.path.exists(default_key):
                        os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = default_key

            if not firebase_admin._apps:
                firebase_admin.initialize_app()
            # Validate credentials before taking any attempts.
            firebase_admin.get_app().credential.get_access_token()
        except Exception as exc:
            print(f'Push unavailable; inbox remains active: {type(exc).__name__}')
            return
        with conn, conn.cursor() as cur:
            if not repository.lock_delivery_batch(cur, 927028):
                return
            for row in repository.lock_pending_pushes(cur):
                status,error='cancelled',None
                if row['allowed'] and row['device_user']==row['user_id']:
                    try:
                        messaging.send(messaging.Message(token=row['fcm_token'],
                            notification=messaging.Notification(title=row['title'],body=row['body']),
                            data={'notification_id':str(row['notification_id']),'kind':row['target_type'],
                                  'child_id':row['target_id'],'payload':json.dumps(row['data'] or {})},
                            android=messaging.AndroidConfig(notification=messaging.AndroidNotification(
                                channel_id='care_reminders',tag=str(row['notification_id'])))))
                        status='sent'
                    except messaging.UnregisteredError:
                        repository.deactivate_unregistered_device(cur, UnregisteredDevice(row['device_token_id']))
                        status,error='failed','unregistered'
                    except Exception as exc:
                        status='failed' if row['attempts']>=4 else 'queued'
                        error=type(exc).__name__
                repository.update_push_outcome(cur, PushOutboxEntry(
                    notification_id=row['notification_id'], device_token_id=row['device_token_id'],
                    attempts=row['attempts']+1, status=status, last_error=error,
                    next_attempt_at=datetime.now(timezone.utc)+timedelta(minutes=2**row['attempts']),
                ))
    finally:
        connections.close()

if __name__ == '__main__':
    run()
