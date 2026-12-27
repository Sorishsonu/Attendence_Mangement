CREATE TABLE IF NOT EXISTS vdms_push_devices (
 endpoint TEXT PRIMARY KEY, member TEXT NOT NULL, device_hash TEXT NOT NULL,
 last_id INTEGER NOT NULL, pending INTEGER NOT NULL DEFAULT 0, next_try INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS vdms_push_due ON vdms_push_devices(next_try);
CREATE TRIGGER IF NOT EXISTS vdms_push_notification_insert AFTER INSERT ON notifications
BEGIN
 UPDATE vdms_push_devices SET pending=pending+1 WHERE member=NEW.member;
END;
CREATE TRIGGER IF NOT EXISTS vdms_push_member_delete AFTER DELETE ON members
BEGIN
 DELETE FROM vdms_push_devices WHERE member=OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS vdms_push_member_suspend AFTER UPDATE OF status ON members WHEN NEW.status!='Active'
BEGIN
 DELETE FROM vdms_push_devices WHERE member=NEW.id;
END;
