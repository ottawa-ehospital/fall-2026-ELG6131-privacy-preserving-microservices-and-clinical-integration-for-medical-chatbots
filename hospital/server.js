// Runs supplied e-Hospital secure route handlers + original security middleware
// against isolated synthetic fixtures, without the original databases or UI.
const http=require('http');const crypto=require('crypto');
if(!process.env.JWT_SECRET)process.env.JWT_SECRET=crypto.randomBytes(32).toString('hex');
const {sign}=require('./app/utils/auth');const router=require('./app/routes/secureRoutes');
const secret=process.env.HOSPITAL_KEY||'local-hospital-demo-only';
http.createServer(async(req,res)=>{const send=(status,data)=>{if(!res.writableEnded){res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data))}};try{
let raw='';for await(const c of req){raw+=c;if(raw.length>12000)return send(413,{error:'too_large'})}req.body=raw?JSON.parse(raw):{};req.params={};req.query={};const path=new URL(req.url,'http://localhost').pathname;
if(path==='/health')return send(200,{status:'ok',mode:'original_route_synthetic_fixture'});
if(path==='/demo/token'&&req.method==='POST'){if(req.headers['x-hospital-key']!==secret)return send(401,{error:'invalid_service_key'});const id=req.body.actor;if(![10,20].includes(id))return send(403,{error:'unknown_actor'});return send(200,{token:sign({id,role:'Doctor',email:`doctor${id}@example.test`},120)})}
if(path!=='/api/secure/patientRecord'||req.method!=='POST')return send(404,{error:'not_found'});
let code=200;const wrapped={status(n){code=n;return wrapped},json(d){send(code,d);return wrapped}};const handlers=router.routes['POST /patientRecord'];let i=0;const next=async()=>{const fn=handlers[i++];if(fn)await fn(req,wrapped,next)};await next();
}catch(e){send(500,{error:'hospital_demo_error'})}}).listen(Number(process.env.PORT||8106),process.env.BIND_HOST||'127.0.0.1');
