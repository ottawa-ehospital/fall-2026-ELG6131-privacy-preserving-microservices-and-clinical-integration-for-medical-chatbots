// Minimal HTTP routing interface for the supplied secureRoutes.js (demo only).
exports.Router=()=>{const routes={};return {routes,get:(p,...f)=>routes['GET '+p]=f,post:(p,...f)=>routes['POST '+p]=f}};
