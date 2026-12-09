// app/middleware/authMiddleware.js
// Authentication and authorization for the eHospital backend.
//
//   requireAuth              -> verifies the JWT and sets req.user
//   authorize(resource, act) -> role-based check against the access_policies table,
//                               with optional ownership and assignment rules.
//
// Typical chain on a patient-data route:
//   requireAuth, authorize("patient_record", "view", {
//     ownership:  { param: "patientId", roles: ["Patient"] },
//     assignment: { param: "patientId", roles: ["Doctor"] },
//   }), requireConsent("accdr"), controller

const db = require("../../db_login");
const { verify } = require("../utils/auth");
const { logAccess } = require("../utils/accessAudit");

// --- Authentication: require a valid Bearer token; populate req.user ---
function requireAuth(req, res, next) {
  const header = req.headers.authorization || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : null;
  if (!token) {
    return res
      .status(401)
      .json({ error: "authentication_required", message: "No token provided." });
  }
  try {
    const payload = verify(token);
    req.user = { id: payload.id, role: payload.role, email: payload.email };
    return next();
  } catch (e) {
    return res.status(401).json({ error: "invalid_token", message: e.message });
  }
}

// Read a named field from body, params, or query.
function getParam(req, name) {
  if (!name) return undefined;
  return (
    (req.body && req.body[name]) ??
    (req.params && req.params[name]) ??
    (req.query && req.query[name])
  );
}

// --- Authorization: role-based, checked against the access_policies table ---
// options.ownership  = { param, roles } -> those roles may act only on their own record.
// options.assignment = { param, roles } -> those roles (e.g. Doctor) may act only
//                                          on patients assigned to them (patient_doctor).
function authorize(resource, action, options = {}) {
  return async (req, res, next) => {
    if (!req.user) {
      return res.status(401).json({ error: "authentication_required" });
    }
    const { role, id, email } = req.user;

    const targetParam =
      (options.ownership && options.ownership.param) ||
      (options.assignment && options.assignment.param);
    const targetId = getParam(req, targetParam);

    const audit = (decision, reason) =>
      logAccess({
        event_type: "authorization",
        decision,
        actor_id: id,
        actor_role: role,
        actor_email: email,
        resource,
        action,
        target_patient_id: targetId != null ? targetId : null,
        reason,
      });

    try {
      // Ownership: restrict certain roles to their own record.
      if (options.ownership && options.ownership.roles.includes(role)) {
        if (String(targetId) !== String(id)) {
          audit("deny", "not_owner");
          return res.status(403).json({
            error: "forbidden_not_owner",
            message: "You may only access your own record.",
          });
        }
      }

      // Assignment: restrict certain roles to patients assigned to them.
      if (options.assignment && options.assignment.roles.includes(role)) {
        if (targetId == null) {
          audit("deny", "no_target");
          return res
            .status(400)
            .json({ error: "patientId_required_for_assignment_check" });
        }
        const link = await db("patient_doctor")
          .where({
            doctor_id: id,
            patient_id: targetId,
            relationship_status: "active",
          })
          .first();
        if (!link) {
          audit("deny", "not_assigned");
          return res.status(403).json({
            error: "forbidden_not_assigned",
            message: "This patient is not assigned to you.",
          });
        }
      }

      // RBAC: match a policy row for this role. '*' wildcards allowed.
      const rows = await db("access_policies")
        .where({ role })
        .andWhere(function () {
          this.where("resource", resource).orWhere("resource", "*");
        })
        .andWhere(function () {
          this.where("action", action).orWhere("action", "*");
        });

      // An explicit deny always wins.
      if (rows.find((r) => r.effect === "deny")) {
        audit("deny", "policy_deny");
        return res
          .status(403)
          .json({ error: "forbidden_by_policy", resource, action });
      }
      if (rows.find((r) => r.effect === "allow")) {
        audit("allow", "policy_allow");
        return next();
      }

      // Default deny when no policy grants access.
      audit("deny", "no_policy");
      return res.status(403).json({
        error: "forbidden_no_policy",
        message: `Role '${role}' has no policy permitting '${action}' on '${resource}'.`,
        resource,
        action,
      });
    } catch (e) {
      console.error("Authorization error:", e);
      return res.status(500).json({ error: "authorization_error" });
    }
  };
}

module.exports = { requireAuth, authorize };
