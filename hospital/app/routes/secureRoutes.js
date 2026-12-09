// app/routes/secureRoutes.js
// Demonstration routes that show the full access-control chain working.
// Mounted at /api/secure in server.js.

const express = require("../../demo-router");
const router = express.Router();
const db = require("../../db_login");
const { requireAuth, authorize } = require("../middleware/authMiddleware");
const { requireConsent } = require("../middleware/consentCheck");

// Authenticated only: echoes who you are, decoded from the token.
router.get("/whoami", requireAuth, (req, res) => {
  res.json({ user: req.user });
});

// Full chain: authenticated -> authorized (RBAC) -> consent-checked.
// A Doctor/Clinic may view a patient record only if the patient's consent
// directive permits the clinical-records (acCDR) category. A Patient may
// only view their own record.
router.post(
  "/patientRecord",
  requireAuth,
  authorize("patient_record", "view", {
    ownership: { param: "patientId", roles: ["Patient"] },
    assignment: { param: "patientId", roles: ["Doctor"] },
  }),
  requireConsent("accdr"),
  async (req, res) => {
    const patientId = req.body.patientId;
    try {
      const patient = await db("patients_registration")
        .where({ id: patientId })
        .first();
      if (!patient) return res.status(404).json({ error: "patient_not_found" });

      res.json({
        message: "Access granted: authenticated, authorized, and consent-checked.",
        patient: {
          id: patient.id,
          name: patient.FName,
          email: patient.EmailId,
          // Added for this synthetic classroom fixture only.
          syntheticContext: { temperature: patient.DemoTemperature },
        },
        accessedBy: req.user,
      });
    } catch (e) {
      console.error("secure/patientRecord error:", e);
      res.status(500).json({ error: "server_error" });
    }
  }
);

// Lightweight gate the UI calls before opening a patient record.
// Runs authentication + consent and returns allow/deny (no data returned).
// A patient viewing their own record is never blocked (owner-skip in requireConsent).
router.post("/consentGate", requireAuth, requireConsent("accdr"), (req, res) => {
  res.json({ allowed: true, patientId: req.body.patientId });
});

// Admin: read the access audit log (authentication + authorization decisions).
router.get("/auditLog", requireAuth, authorize("admin_panel", "view"), async (req, res) => {
  try {
    const rows = await db("access_audit_log")
      .orderBy("created_at", "desc")
      .limit(100);
    res.json(rows);
  } catch (e) {
    console.error("secure/auditLog error:", e);
    res.status(500).json({ error: "server_error" });
  }
});

module.exports = router;
