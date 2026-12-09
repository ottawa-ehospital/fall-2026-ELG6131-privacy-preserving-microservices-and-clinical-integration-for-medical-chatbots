// app/middleware/consentCheck.js
// The enforcement layer described in the design meeting: when a clinician
// requests a patient's information, the consent directive is checked on the
// backend BEFORE the target controller runs. One function, applied to every
// route that returns patient data.
//
// Usage in a routes file:
//   const { requireConsent } = require("../middleware/consentCheck");
//   router.post("/getPatientProfile", requireConsent("accdr"), userController.getPatientProfile);

const db = require("../../db_login");
const { evaluateConsent } = require("../controllers/ConsentController");

const CLINICIAN_ROLES = ["Doctor", "Clinic", "ClinicalReasoning"];

function extractPatientId(req) {
  return (
    (req.body && (req.body.patientId || req.body.patient_id)) ||
    (req.params && req.params.patientId) ||
    (req.query && req.query.patientId) ||
    null
  );
}

// requireConsent("dics") -> Express middleware guarding that category.
function requireConsent(category) {
  return async (req, res, next) => {
    const patientId = extractPatientId(req);
    if (!patientId) {
      return res.status(400).json({ error: "patientId is required for the consent check" });
    }

    try {
      // A patient is never blocked from their own record by their own directive.
      const requesterRole = (req.user && req.user.role) || (req.session && req.session.identity);
      const requesterId = req.user && req.user.id;
      if (
        requesterRole === "Patient" &&
        requesterId != null &&
        String(requesterId) === String(patientId)
      ) {
        return next();
      }

      const result = await evaluateConsent(db, patientId, category);

      if (result.allowed) {
        return next();
      }

      // Blocked by a directive. This is a hard block: no override is available.
      // Log the blocked attempt and refuse.
      await db("consent_audit_log").insert({
        patient_id: patientId,
        action: "check_block",
        actor_role: requesterRole || null,
        actor_email: (req.user && req.user.email) || (req.session && req.session.email) || null,
        category,
        detail: result.reason,
      });

      return res.status(403).json({
        error: "access_blocked_by_consent_directive",
        category,
        reason: result.reason,
        message: "The patient has restricted access to this category of information.",
      });
    } catch (e) {
      console.error("Consent check error:", e);
      return res.status(500).json({ error: "consent_check_error" });
    }
  };
}

module.exports = { requireConsent };
