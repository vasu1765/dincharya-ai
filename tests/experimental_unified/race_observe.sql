-- Observer (third, superuser session) while A is post-write, pre-commit and B is queued. (The label suffix 'mid-batch' is
-- kept unchanged for continuity with preserved native evidence; it means after all writes, before commit.) Variables: apid bpid rule gate.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\pset footer off
SELECT t_lr.chk('UD-race-approver-holds-the-writer-lock-and-the-proposal-row-mid-batch',
 EXISTS(SELECT 1 FROM pg_locks l WHERE l.pid=:apid AND l.locktype='advisory' AND l.granted AND l.classid=0
        AND l.objid=18890421 AND l.objsubid=1 AND l.mode='ExclusiveLock')
 AND t_u.row_locked(:'rule'::uuid)
 AND EXISTS(SELECT 1 FROM pg_stat_activity a WHERE a.pid=:apid AND a.state='active' AND a.wait_event_type='Lock'
        AND a.wait_event='advisory' AND a.backend_xid IS NOT NULL)
 AND EXISTS(SELECT 1 FROM pg_locks l WHERE l.pid=:apid AND NOT l.granted AND l.locktype='advisory' AND l.objid=:gate));
SELECT t_lr.chk('UD-race-uncommitted-batch-is-invisible-to-other-sessions',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid)=0
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision)
 AND NOT EXISTS(SELECT 1 FROM beta.journal_operation));
SELECT t_lr.chk('UD-race-second-session-is-blocked-on-the-first-sessions-advisory-lock',
 (SELECT a.wait_event_type='Lock' AND a.wait_event='advisory' AND a.backend_xid IS NULL
         AND :apid=ANY(pg_blocking_pids(a.pid))
         AND EXISTS(SELECT 1 FROM pg_locks l WHERE l.pid=a.pid AND NOT l.granted AND l.locktype='advisory'
                    AND l.classid=0 AND l.objid=18890421 AND l.objsubid=1 AND l.mode='ExclusiveLock')
  FROM pg_stat_activity a WHERE a.pid=:bpid));
\pset format aligned
\pset tuples_only off
SELECT a.pid,a.usename,a.state,a.wait_event_type,a.wait_event,a.backend_xid,pg_blocking_pids(a.pid) AS blocked_by,
 left(a.query,48) AS query
FROM pg_stat_activity a WHERE a.pid IN (:apid,:bpid) ORDER BY a.pid;
SELECT l.pid,l.locktype,l.classid,l.objid,l.objsubid,l.mode,l.granted FROM pg_locks l
WHERE l.pid IN (:apid,:bpid) AND l.locktype='advisory' ORDER BY l.pid,l.objid,l.granted DESC;
