// app/utils/accessAudit.js
// Records authentication and authorization decisions to access_audit_log.
// Logging never blocks or fails a request: errors are swallowed and logged.

const db = require("../../db_login");

async function logAccess(entry) {
  try {
    await db("access_audit_log").insert({
      event_type: entry.event_type,
      decision: entry.decision,
      actor_id: entry.actor_id != null ? entry.actor_id : null,
      actor_role: entry.actor_role || null,
      actor_email: entry.actor_email || null,
      resource: entry.resource || null,
      action: entry.action || null,
      target_patient_id:
        entry.target_patient_id != null ? entry.target_patient_id : null,
      reason: entry.reason || null,
    });
  } catch (e) {
    console.error("access audit log failed:", e.message);
  }
}

module.exports = { logAccess };
