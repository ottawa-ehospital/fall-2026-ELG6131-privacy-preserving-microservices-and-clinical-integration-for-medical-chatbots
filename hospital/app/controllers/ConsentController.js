// app/controllers/ConsentController.js
// eHospital consent directive management.
// Adapted from the Ontario Health EHR Consent Directive Request Form, with an
// added AI / clinical decision support consent section (purpose-based).
//
// Style follows the existing controllers: knex `db("table")` calls with
// async/await, functions invoked from routes as (req, res, db).

const REPOSITORY_CATEGORIES = ["accdr", "dics", "olis", "dhdr"];
const AI_CATEGORIES = ["ai_diagnosis", "ai_triage", "ai_documentation"];

// Maps a consent category to its column in consent_directives.
const CATEGORY_COLUMN = {
  accdr: "accdr_decision",
  dics: "dics_decision",
  olis: "olis_decision",
  dhdr: "dhdr_decision",
  ai_diagnosis: "ai_diagnosis_decision",
  ai_triage: "ai_triage_decision",
  ai_documentation: "ai_documentation_decision",
};

async function writeAudit(db, entry) {
  try {
    await db("consent_audit_log").insert({
      patient_id: entry.patient_id,
      action: entry.action,
      actor_role: entry.actor_role || null,
      actor_email: entry.actor_email || null,
      category: entry.category || null,
      detail: entry.detail || null,
    });
  } catch (e) {
    console.error("Failed to write consent audit entry:", e);
  }
}

// ---- Patient (or SDM) submits or updates a directive: Sections 1-4 ----
exports.submitConsentDirective = async (req, res, db) => {
  const b = req.body;
  const patientId = b.patientId || b.patient_id;

  if (!patientId) {
    return res.status(400).json({ error: "patientId is required" });
  }
  // Section 4: statement of understanding must be acknowledged.
  if (!b.acknowledged) {
    return res
      .status(400)
      .json({ error: "Statement of understanding must be acknowledged before submitting." });
  }
  if (!b.submittedByName) {
    return res
      .status(400)
      .json({ error: "Name of the person submitting the request is required (Section 4B)." });
  }

  const scope = b.scope === "global" ? "global" : "repository";

  const record = {
    patient_id: patientId,
    scope,
    global_decision:
      scope === "global" ? (b.globalDecision === "allow" ? "allow" : "block") : null,

    // Repositories default to allow (PHIPA implied consent for care).
    accdr_decision: b.accdr === "block" ? "block" : "allow",
    dics_decision: b.dics === "block" ? "block" : "allow",
    olis_decision: b.olis === "block" ? "block" : "allow",
    dhdr_decision: b.dhdr === "block" ? "block" : "allow",

    // AI purposes are opt-in: anything other than an explicit "allow" stays blocked.
    ai_diagnosis_decision: b.aiDiagnosis === "allow" ? "allow" : "block",
    ai_triage_decision: b.aiTriage === "allow" ? "allow" : "block",
    ai_documentation_decision: b.aiDocumentation === "allow" ? "allow" : "block",

    acknowledged: 1,
    submitted_by_name: b.submittedByName,
    is_sdm: b.isSdm ? 1 : 0,
    sdm_relationship: b.sdmRelationship || null,

    status: "active",
    effective_date: b.effectiveDate || new Date().toISOString().slice(0, 10),
    expiry_date: b.expiryDate || null,
    version: 1,
  };

  try {
    // One active directive per patient: retire any existing active one first.
    const existing = await db("consent_directives")
      .where({ patient_id: patientId, status: "active" })
      .orderBy("id", "desc")
      .first();

    let action = "create";
    if (existing) {
      action = "modify";
      record.version = (existing.version || 1) + 1;
      // Retire the previous version as "expired" (superseded), reserving
      // "withdrawn" to mean the patient actively revoked consent.
      await db("consent_directives").where({ id: existing.id }).update({ status: "expired" });
    }

    const inserted = await db("consent_directives").insert(record);
    const newId = Array.isArray(inserted) ? inserted[0] : inserted;

    await writeAudit(db, {
      patient_id: patientId,
      action,
      actor_role: (req.session && req.session.identity) || (b.isSdm ? "SDM" : "Patient"),
      actor_email: (req.session && req.session.email) || null,
      detail: JSON.stringify(record),
    });

    return res
      .status(200)
      .json({ message: "Consent directive saved.", id: newId, version: record.version });
  } catch (error) {
    console.error("Error saving consent directive:", error);
    return res.status(500).json({ error: "Error saving consent directive" });
  }
};

// ---- Fetch a patient's current directive (patient views own; clinician checks status) ----
exports.getConsentDirective = async (req, res, db) => {
  const patientId = req.body.patientId || req.body.patient_id || req.query.patientId;
  if (!patientId) return res.status(400).json({ error: "patientId is required" });

  try {
    const directive = await db("consent_directives")
      .where({ patient_id: patientId, status: "active" })
      .orderBy("id", "desc")
      .first();

    if (!directive) {
      return res.json({ exists: false, message: "No active consent directive on file." });
    }
    return res.json({ exists: true, directive });
  } catch (error) {
    console.error("Error fetching consent directive:", error);
    return res.status(500).json({ error: "Error fetching consent directive" });
  }
};

// ---- Withdraw the active directive ----
exports.withdrawConsentDirective = async (req, res, db) => {
  const patientId = req.body.patientId || req.body.patient_id;
  if (!patientId) return res.status(400).json({ error: "patientId is required" });

  // Withdrawing consent means the patient no longer permits access to their
  // record. We record this as an ACTIVE directive that blocks every category
  // and every AI purpose, so any clinician access is denied. This is
  // deliberately different from deleting the directive, which would revert to
  // the default-for-care behaviour and let clinicians back in.
  const denyRecord = {
    patient_id: patientId,
    scope: "global",
    global_decision: "block",
    accdr_decision: "block",
    dics_decision: "block",
    olis_decision: "block",
    dhdr_decision: "block",
    ai_diagnosis_decision: "block",
    ai_triage_decision: "block",
    ai_documentation_decision: "block",
    acknowledged: 1,
    submitted_by_name:
      (req.session && req.session.email) || "Withdrawn by patient",
    status: "active",
    effective_date: new Date().toISOString().slice(0, 10),
    version: 1,
  };

  try {
    const existing = await db("consent_directives")
      .where({ patient_id: patientId, status: "active" })
      .orderBy("id", "desc")
      .first();

    if (existing) {
      denyRecord.version = (existing.version || 1) + 1;
      await db("consent_directives")
        .where({ id: existing.id })
        .update({ status: "withdrawn" });
    }

    await db("consent_directives").insert(denyRecord);

    await writeAudit(db, {
      patient_id: patientId,
      action: "withdraw",
      actor_role: (req.session && req.session.identity) || "Patient",
      actor_email: (req.session && req.session.email) || null,
      detail: "Consent withdrawn; all access blocked.",
    });

    return res.json({
      message: "Consent withdrawn. Access to your record is now blocked.",
    });
  } catch (error) {
    console.error("Error withdrawing consent directive:", error);
    return res.status(500).json({ error: "Error withdrawing consent directive" });
  }
};

// ---- Admin: read the audit trail for a patient ----
exports.getConsentAuditLog = async (req, res, db) => {
  const patientId = req.body.patientId || req.query.patientId;
  if (!patientId) return res.status(400).json({ error: "patientId is required" });
  try {
    const log = await db("consent_audit_log")
      .where({ patient_id: patientId })
      .orderBy("created_at", "desc");
    return res.json(log);
  } catch (error) {
    console.error("Error fetching consent audit log:", error);
    return res.status(500).json({ error: "Error fetching consent audit log" });
  }
};

// ---- Core evaluation used by the enforcement middleware ----
// Returns { allowed: boolean, reason: string }.
async function evaluateConsent(db, patientId, category) {
  const column = CATEGORY_COLUMN[category];
  if (!column) {
    // Unknown category: fail open but flag it, so a typo never silently blocks care.
    return { allowed: true, reason: "unknown_category_default_allow" };
  }

  // Look at the most recent directive of ANY status so we can tell the
  // difference between "never set one" and "set one, then withdrew it".
  const directive = await db("consent_directives")
    .where({ patient_id: patientId })
    .orderBy("id", "desc")
    .first();

  // No directive ever on file -> PHIPA implied consent: information flows for care.
  if (!directive) return { allowed: true, reason: "no_directive_default_allow" };

  // The patient explicitly withdrew consent -> deny all access.
  if (directive.status === "withdrawn") {
    return { allowed: false, reason: "directive_withdrawn_deny_all" };
  }

  // An expired directive no longer restricts.
  if (
    directive.status === "expired" ||
    (directive.expiry_date && new Date(directive.expiry_date) < new Date())
  ) {
    return { allowed: true, reason: "directive_expired_default_allow" };
  }

  const isAi = AI_CATEGORIES.includes(category);

  // The global instruction (Option 2) governs the four data repositories only,
  // matching the Ontario form, which is about *viewing* PHI. AI purposes are
  // always governed by their own opt-in fields regardless of scope.
  if (!isAi && directive.scope === "global") {
    return {
      allowed: directive.global_decision === "allow",
      reason: "global_" + directive.global_decision,
    };
  }

  const decision = directive[column];
  return { allowed: decision === "allow", reason: category + "_" + decision };
}

exports.evaluateConsent = evaluateConsent;
exports.writeAudit = writeAudit;
exports.REPOSITORY_CATEGORIES = REPOSITORY_CATEGORIES;
exports.AI_CATEGORIES = AI_CATEGORIES;
exports.CATEGORY_COLUMN = CATEGORY_COLUMN;
