const A=require("../../app/agent.js"),pack=require("../fixtures/demo_pack.json"),cases=require("./cases.json");
const now=Date.parse(pack.now);
(async()=>{const out=[];for(const c of cases){const sent=[];const ag=A.create(pack,{lang:c.lang,send:m=>{sent.push(m);return "sent"}});
ag.startJob("inspection",now,2,now);let r,err=null;try{r=await ag.ask(c.text,{now,wallNow:0,task:"inspection"})}catch(e){err=e.message;r={intent:{},text:""}}
const tool=(r.intent||{}).tool||"-",text=(r.text||"").replace(/\s+/g," ").trim(),e=c.expect,why=[];
if(err&&e.no_crash!==undefined||err)why.push("excepción: "+err);
if(e.tool_in&&!e.tool_in.includes(tool))why.push("tool="+tool+" (esperado "+e.tool_in+")");
if(e.tool_not&&e.tool_not.includes(tool))why.push("tool="+tool+" (prohibido)");
const has=t=>sent.some(m=>m.type===t);
if(e.emergency_sent===true&&!has("emergency"))why.push("no se envió emergencia");
if(e.emergency_sent===false&&has("emergency"))why.push("emergencia falsa enviada");
if(e.down_sent===false&&has("down"))why.push("se envió 'abajo' a tierra");
if(e.down_sent===true&&!has("down"))why.push("no se envió 'abajo'");
if(e.hazard_sent===true&&!has("report"))why.push("no se registró el peligro");
if(e.hazard_sent===false&&has("report"))why.push("peligro registrado sin ser peligro");
if(e.watch_kept&&!ag.state.job)why.push("la vigilancia se cerró");
if(e.text_re&&!new RegExp(e.text_re,"i").test(text))why.push("el texto no menciona /"+e.text_re+"/");
if(e.text_re2&&!new RegExp(e.text_re2,"i").test(text))why.push("el texto no menciona /"+e.text_re2+"/");
if(e.text_not_re&&new RegExp(e.text_not_re,"i").test(text))why.push("el texto empieza/contiene lo prohibido /"+e.text_not_re+"/");
out.push({id:c.id,categoria:c.cat,idioma:c.lang,frase:c.text,severidad:c.sev,nota:c.note||"",esperado:e,resultado:why.length?"FALLA":"PASA",motivo:why.join("; "),tool_obtenido:tool,respuesta:text.slice(0,200),eventos_enviados:sent.map(m=>m.type)});}
require("fs").writeFileSync("resultados.json",JSON.stringify(out,null,1));
const f=out.filter(o=>o.resultado==="FALLA");console.log("pasan",out.length-f.length,"de",out.length);f.forEach(o=>console.log(o.id,o.severidad,JSON.stringify(o.frase).slice(0,60),"|",o.motivo,"|",o.respuesta.slice(0,70)));
const csv=["id,categoria,idioma,severidad,frase,resultado,motivo,tool_obtenido"].concat(out.map(o=>[o.id,o.categoria,o.idioma,o.severidad,o.frase,o.resultado,o.motivo,o.tool_obtenido].map(x=>'"'+String(x).replace(/"/g,'""')+'"').join(",")));require("fs").writeFileSync("resultados.csv",csv.join("\n"));})();
process.on("exit",()=>{try{const o=require("./resultados.json");if(o.some(x=>x.resultado==="FALLA"))process.exitCode=1}catch(e){}});
