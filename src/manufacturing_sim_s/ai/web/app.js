"use strict";
const $=s=>document.querySelector(s), view=$("article"), dialog=$("dialog"), panel=$("dialog section");
const key=location.hash.slice(1)||sessionStorage.launch;
sessionStorage.launch=key; history.replaceState(null,"","/");
let project, home, profile=localStorage.profile||"", imageUrl;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const on=(id,fn)=>{const el=document.getElementById(id);if(el)el.onclick=async()=>{
  el.disabled=true;notice("");try{await fn()}catch(e){dialog.close();notice(e.message,true)}finally{el.disabled=false}
}};
function notice(text,error=false){$("#notice").className=error?"error":"";$("#notice").textContent=text}
function modal(html){panel.innerHTML=html;dialog.showModal()}
const headers={Authorization:"Bearer "+key,"Content-Type":"application/json"};
async function api(action,data={},blob=false){
 const response=await fetch("/api/"+action,{method:"POST",headers,body:JSON.stringify({
  name:project?.name,revision:project?.revision,profile,...data})});
 if(!response.ok){const err=await response.json().catch(()=>({}));throw Error(err.error||"Request failed. Reopen the app or check the file size.")}
 return blob?response.blob():response.json();
}
async function fileData(file){
 if(!file)return "";
 if(file.size>32*1024*1024)throw Error("Choose a file under 32 MiB.");
 return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file)});
}
function download(blob,name){const a=document.createElement("a");a.download=name;a.href=URL.createObjectURL(blob);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),60000)}
function connection(){
 const p=home.profiles[profile];$("#connection").textContent=p?(p.offline?"Local":"Remote")+" · "+p.model:"Local workspace · AI disconnected";
}
async function refresh(){home=await api("home");connection()}
async function welcome(){
 project=null;await refresh();
 view.innerHTML='<div class="hero"><div class="tag">Local workspace</div><h1>What would you like to simulate?</h1>Build a plant with coordinates and tables, try an example or connect an optional assistant.</div>'+
 '<div class="cards">'+[["manual","Create plant manually","Build a layout, assembly routes and production orders offline."],["upload","Upload a layout","Use a photo, sketch or floor plan."],["describe","Describe a plant","Tell the assistant about your process."],["demo","Try an example","Review a machining line. No model or API key needed."],["import","Open a project","Restore an exported project ZIP."]].map(([id,title,hint])=>
 '<button class="card" id="'+id+'">'+title+' ↗<small>'+hint+'</small></button>').join("")+'</div>'+
 '<h2>Saved projects</h2><div class="row">'+(home.projects.map((id,i)=>'<button id="project'+i+'">'+esc(home.titles[id]||id)+'<small>'+esc(id)+'</small></button>').join("")||"Your projects will appear here.")+'</div>';
 home.projects.forEach((name,i)=>on("project"+i,async()=>show(await api("open",{name}))));
 on("manual",()=>editor());on("demo",async()=>show(await api("demo")));on("upload",()=>create(true));on("describe",()=>create(false));
 on("import",()=>{modal('<h2>Restore a project</h2><p>Opens the draft for fresh review. Original run files remain in your ZIP.</p><input type=file id=archive accept=".zip"><button id=restore>Restore</button>');on("restore",async()=>show(await api("import",{file:await fileData($("#archive").files[0])})))});
}
function configure(){
 modal('<h2>AI settings</h2><p>Choose a saved connection or test a new profile. Keys are stored in your system credential manager. Testing may send several small requests, including a synthetic color image for vision models.</p>'+
 '<div class="row">'+Object.keys(home.profiles).map((id,i)=>'<button id="profile'+i+'">'+esc(id)+'</button>').join("")+'</div>'+
 '<label>Profile name<input id=nickname value="default"></label><label>Provider<select id=provider><option>ollama</option><option>openai</option><option>anthropic</option><option>gemini</option><option>openai_compatible</option></select></label>'+
 '<label>Model ID<input id=model list=models></label><datalist id=models></datalist><button id=detect>Find local Ollama models</button>'+
 '<label>API base URL (optional for standard providers)<input id=endpoint></label><label>API key (if required)<input id=secret type=password autocomplete=off></label>'+
 '<label><input type=checkbox id=vision checked> Model can read images</label><label><input type=checkbox id=cloud> Allow this endpoint to receive drawings and project details. Remote services may charge fees.</label><button class=primary id=save>Test and connect</button>');
 function choose(id){profile=localStorage.profile=id;connection();dialog.close();if(project)show(project)}
 Object.keys(home.profiles).forEach((id,i)=>on("profile"+i,()=>choose(id)));
 on("detect",async()=>{$("#models").innerHTML=(await api("detect")).map(s=>'<option>'+esc(s)+'</option>').join("");$("#model").focus()});
 on("save",async()=>{const id=$("#nickname").value;const caps=await api("profile",{profile:id,key:$("#secret").value,settings:{provider:$("#provider").value,model:$("#model").value,base_url:$("#endpoint").value,offline:!$("#cloud").checked,vision:$("#vision").checked}});
 await refresh();choose(id);notice("Connected · "+(caps.vision?"Vision enabled":"Text only")+(caps.structured?" · JSON":"")+(caps.tools?" · Tools":""))});
}
function create(image){
 if(!home.profiles[profile])return configure();
 modal('<h2>'+ (image?"Upload a drawing":"Describe your plant")+'</h2><p>'+esc($("#connection").textContent)+' will receive these details.</p>'+
 (image?'<input type=file id=drawing accept="image/png,image/jpeg,image/webp">':'')+
 '<label>Process, dimensions and timing<textarea id=prompt></textarea></label><button class=primary id=start>Prepare draft</button>');
 on("start",async()=>{const file=await fileData($("#drawing")?.files[0]);if(image&&!file)throw Error("Select a drawing first.");
 notice("Reading your plant…");await show(await api("create",{file,text:$("#prompt").value}))});
}
function inputFor(issue){
 const path=issue.path, k=path.split(".").pop(), components=project.draft.components||{};
 const workers=Object.keys(components).filter(id=>components[id].type==="Worker");
 const handlers=["direct",...workers];
 const needsDriver=c=>c&&!c.operator&&(c.operating_mode?c.operating_mode==="manual":home.driven.includes(c.type));
 for(const [id,c] of Object.entries(components)){
   if(home.vehicles.includes(c.type)&&needsDriver(c))handlers.push(...workers.map(w=>id+"+"+w));
   else if(home.vehicles.includes(c.type))handlers.push(id);
 }
 for(const [id,ids] of Object.entries(project.draft.pools||{})){
   if(ids.some(m=>needsDriver(components[m])))handlers.push(...workers.map(w=>id+"+"+w));
   else handlers.push(id);
 }
 const options=["operator","loading_worker","unloading_worker"].includes(k)?workers:path==="units.length"?["ft","m"]:path==="units.time"?["s","min"]:path.startsWith("connections.")?handlers:null;
 const current=path.split(".").reduce((a,b)=>a?.[b],project.draft);
 const attrs=' data-path="'+esc(path)+'"';
 if(options)return '<select'+attrs+'><option value="">Choose…</option>'+options.map(x=>'<option>'+esc(x)+'</option>').join("")+'</select>';
 if(["width","height","depth","arrivals","processing_time","capacity","speed","clearance"].includes(k)){
  const u=project.draft.units||{},time=u.time||"s",length=u.length||"ft";
  const suffix=k==="capacity"?"slots":k==="speed"?length+"/"+time:["arrivals","processing_time"].includes(k)?time:length;
  return '<input type=number step=any min=0'+attrs+' placeholder="'+esc(current??"")+'"><small>'+esc(suffix)+'</small>';
 }
 return '<input'+attrs+' placeholder="'+esc(JSON.stringify(current)??(k==="position"?"[x, y]":"Enter answer"))+'">';
}
function parse(s){try{return JSON.parse(s)}catch{return s}}
async function show(p){
 dialog.close();notice("");project=p;
 const demo=p.history[0]?.startsWith("Guided example"), issues=p.issues.filter(i=>i.level!=="info").sort((a,b)=>(b.level==="blocking")-(a.level==="blocking"));
 view.innerHTML='<div class="tag">Clarify → Review → Simulate → Results</div><h1>'+esc(p.draft.plant?.name||p.name)+'</h1><div class="row"><small>Saved locally · '+esc(p.name)+'</small><button id=editor>Edit plant</button><button id=export>Export project</button><button id=addons>Add-ons</button></div>'+
 '<div class="split"><div class=panel><h2>Review the details</h2>'+
 (demo?'<div class=status>Guided example · prepared interpretation. Try a 0.75 minute cycle with one slot at [11, 4].</div>':'')+
 p.history.map(x=>'<div class=line>'+esc(x)+'</div>').join("")+
 issues.slice(0,4).map(i=>'<label>'+esc(i.message)+(i.path.includes(".")?inputFor(i):"")+'</label>').join("")+
 (issues.length?'<button id=answer>Apply answers</button> ':'')+(demo?'<button id=prepared>Use prepared answers</button>':'')+
 (home.profiles[profile]?'<label>Describe a correction<textarea id=message></textarea></label><small>Sends the draft, conversation and correction to '+esc(home.profiles[profile].model)+'</small><button id=chat>Update with AI</button>':'<p><button id=connect>Connect an AI assistant</button></p>')+
 '<details><summary>Working hours and flow limits</summary><label>Daily machine availability (hours from midnight)<input id=daily type=number min=.25 max=24 step=.25 value="'+esc(p.draft.plant?.daily_hours??24)+'"></label><label>Maximum parts in process (blank for no limit)<input type=number min=1 id=limit value="'+esc(p.draft.plant?.conwip_limit??"")+'"></label><button id=limits>Update settings</button></details>'+
 '<details><summary>Manual fields</summary><label>Field path<input id=path placeholder="components.mill.capacity"></label><label>Value<input id=value placeholder="2"></label><button id=change>Apply change</button></details></div>'+
 '<div class=panel><h2>Layout</h2><div class=row><button id=original>Original</button><button id=preview>Reconstructed</button></div><img id=layout alt="Plant drawing"><p id=hint></p>'+
 '<h3>Equipment and flow</h3>'+Object.entries(p.draft.components||{}).map(([id,c])=>'<div class=line>'+esc(c.name||id)+' · '+esc(c.type)+' · '+esc(c.position?.join(", ")||"position missing")+'</div>').join("")+
 '<p>'+esc(Object.values(p.draft.products||{}).map(r=>r.join(" → ")).join(" / "))+'</p><details><summary>All inputs and assumptions</summary><pre>'+esc(JSON.stringify(p.draft,null,2))+'</pre></details></div></div>'+
 (p.ready?runForm():'<p class=status>Resolve the blocking questions to enable simulation.</p>')+'<section id=results></section><section id=study></section>';
 on("connect",configure);on("addons",addons);
 const edit=async changes=>show(await api("edit",{changes}));
 on("limits",()=>edit({"plant.daily_hours":+$("#daily").value,"plant.conwip_limit":$("#limit").value?+$("#limit").value:null}));
 on("answer",()=>edit(Object.fromEntries([...view.querySelectorAll("[data-path]")].filter(e=>e.value).map(e=>[e.dataset.path,parse(e.value)]))));
 on("change",()=>edit({[$("#path").value]:parse($("#value").value)}));
 on("editor",()=>editor(p.draft));on("prepared",()=>edit({"components.mill.position":[11,4],"components.mill.capacity":1,"components.mill.processing_time":.75}));
 on("chat",async()=>{notice("Reviewing changes…");await show(await api("chat",{text:$("#message").value}))});
 on("export",()=>{modal('<h2>Portable project</h2><label><input id=draw type=checkbox> Include drawing</label><label><input type=checkbox id=history> Include conversation</label><button id=zip>Download ZIP</button>');on("zip",async()=>{download(await api("export",{drawing:$("#draw").checked,conversation:$("#history").checked},true),p.name+".zip");dialog.close()})});
 async function layout(original){
  if(imageUrl)URL.revokeObjectURL(imageUrl);
  const el=$("#layout");el.hidden=false;
  if(original&&demo){el.src="/assets/sketch.svg";return}
  el.src=imageUrl=URL.createObjectURL(await api(original?"drawing":"preview",{},true));
 }
 $("#original").disabled=!(demo||p.original);$("#preview").disabled=!p.ready;
 on("original",()=>layout(true));on("preview",()=>layout(false));
 on("run",run);if(p.latest)results(p.latest);analysisPanel(p);
 if(!p.original&&!demo&&!p.ready)$("#layout").hidden=true;
 if(p.ready||p.original||demo)await layout(!p.ready);

}
function runForm(){
 const model=home.profiles[profile];
 return '<div class=panel><h2>Approve and run</h2>'+project.issues.map(i=>'<div class=line>'+esc(i.message)+'</div>').join("")+
 '<div class=metrics><label>Shift length (hours)<input id=hours type=number min=.01 value=8></label><label>Shifts<input id=shifts type=number min=1 value=1></label><label>Replications<input id=reps type=number min=1 max=50 value=1></label></div>'+
 '<label>Production target (optional units)<input id=target type=number min=0></label>'+
 '<details><summary>Advanced settings</summary><label>Seed<input type=number value=42 id=seed></label><label>Warm-up (seconds)<input type=number value=0 id=warm></label><label>Timeout (seconds)<input type=number value=180 id=timeout></label><label><input type=checkbox checked id=traces> Record replay</label></details>'+
 '<label><input type=checkbox id=analyze '+(model?'':'disabled')+'> Generate AI analysis after simulation</label>'+
 '<small>'+(model?'Sends metrics, costs, shipment target and equipment names to '+esc(model.model)+' ('+(model.offline?'local':'remote')+'). Saves the interpretation in the report and project.':'Connect a model in AI settings to interpret results. You can run offline without one.')+'</small>'+
 '<label><input type=checkbox id=approve> I approve the layout, settings and listed assumptions.</label><button class=primary id=run>Run simulation</button> <button id=cancel hidden>Cancel</button></div>';
}
async function run(){
 if(!$("#approve").checked)throw Error("Review the model and check the approval box first.");
 return execute({target:$("#target").value?+$("#target").value:null,duration:$("#hours").value*$("#shifts").value*3600,seed:+$("#seed").value,replications:+$("#reps").value,warm_up:+$("#warm").value,record_traces:$("#traces").checked},$("#analyze").checked);
}
async function execute(settings,analyze=false){
 const name=project.name;
 const {job}=await api("run",{timeout:+$("#timeout").value,settings,analyze});
 $("#cancel").hidden=false;on("cancel",()=>api("cancel",{job}));
 const response=await fetch("/api/events/"+job,{headers}), reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
 let buffer="";
 while(true){const chunk=await reader.read();if(chunk.done)break;
 buffer+=chunk.value;const lines=buffer.split("\n\n");buffer=lines.pop();
 for(const line of lines){const status=JSON.parse(line.slice(6));if(name!==project?.name)return;notice(status.message+" · "+status.elapsed+" s",status.state==="error");
 if(status.state==="done"){await show(await api("open"));$("#results").scrollIntoView();if(status.message!=="Results saved")notice(status.message)}}}
 if($("#cancel"))$("#cancel").hidden=true;
}
function interpretation(a){
 if(!a)return "";
 if(a.error)return '<p class=status>'+esc(a.error)+'</p>';
 return '<div class="panel interpretation"><h3>AI interpretation</h3><small>'+esc(a.scope)+'</small>'+
 a.sections.map(s=>'<h4>'+esc(s.title)+'</h4><p>'+esc(s.text)+'</p><small>Simulation evidence · '+
 s.evidence.map(ref=>esc(ref.label)+' = '+esc(ref.value)).join(' · ')+'</small>').join("")+'</div>';
}
function results(r){
 $("#results").innerHTML='<h2>Latest results</h2>'+(r.revision!==project.revision?'<p>From an earlier revision.</p>':'')+
 (r.target!==null&&r.target!==undefined?'<p>Target '+esc(r.target)+' units · '+(r.headline[0].value>=r.target?"Met":"Missed")+'</p>':'')+
 '<div class=metrics>'+r.headline.slice(0,8).map(m=>'<div class=panel><small>'+esc(m.metric)+'</small><div class=metric>'+Number(m.value).toLocaleString()+'</div>'+esc(m.unit)+'</div>').join("")+'</div>'+
 '<details><summary>Equipment utilization and illustrative costs</summary>'+r.machines.map(m=>'<div class=line>'+esc(m.machine)+' · '+(100*m.elapsed_utilization).toFixed(1)+'% utilization</div>').join("")+'<p>Illustrative cost $'+Number(r.economics?.total_cost).toFixed(2)+'</p></details>'+
 (r.statistics?.length?'<details><summary>Replication means and 95% intervals</summary>'+r.statistics.map(row=>'<div class=line>'+esc(row.metric)+' · '+row.mean.toFixed(2)+' ['+row.ci_95_low.toFixed(2)+', '+row.ci_95_high.toFixed(2)+']</div>').join("")+'</details>':'')+
 '<div class=row>'+(r.settings.record_traces?'<button class=primary id=watch>Watch simulation</button>':'')+'<button id=report>View report</button><button id=summary>Download results</button></div>'+interpretation(r.ai_analysis);
 for(const [id,file] of [["watch","viewer.html"],["report","report.html"],["summary","summary.json"]])on(id,async()=>{
  const blob=await api("file",{file},true);if(id==="summary")return download(blob,file);
  modal('<button id=download>Download HTML</button><iframe sandbox="allow-scripts allow-modals" title="Simulation output"></iframe>');
  panel.querySelector("iframe").srcdoc=await blob.text();on("download",()=>download(blob,file));
 });
}
on("settings",configure);on("home",welcome);welcome().catch(e=>notice(e.message,true));

async function addons(){
 const list=await api("addon",{op:"list"});
 modal('<h2>Project add-ons</h2><p>These rules stay on your device. Review and test each rule before enabling it.</p>'+
 list.project.map((id,i)=>'<button id="local'+i+'">'+esc(id)+(list.enabled[id]?" · enabled":"")+'</button>').join(" ")+
 '<h3>Personal library</h3>'+list.personal.map((id,i)=>'<button id="copy'+i+'">Copy '+esc(id)+'</button>').join(" ")+
 '<h3>Add a rule</h3><button id=example>Try furnace cleaning</button>'+
 (home.profiles[profile]?'<label>Describe the behavior<textarea id=need></textarea></label><small>Sends your request, draft and add-on names to the selected model.</small><button id=generate>Propose rule</button>':'')+
 '<label>Import a rule ZIP<input type=file id=addonFile accept=".zip"></label><button id=uploadRule>Import for review</button>');
 list.project.forEach((addon,i)=>on("local"+i,async()=>inspectRule(await api("addon",{op:"review",addon}))));
 list.personal.forEach((addon,i)=>on("copy"+i,async()=>inspectRule(await api("addon",{op:"copy",addon}))));
 on("uploadRule",async()=>inspectRule(await api("addon",{op:"import",file:await fileData($("#addonFile").files[0])})));
 on("example",async()=>inspectRule(await api("addon",{op:"create",spec:{name:"cleaning",description:"Clean after each fifth cycle on a machine slot.",version:1,target:Object.keys(project.draft.components||{}).find(k=>project.draft.components[k].type==="Machine")||"mill",hook:"maintenance",parameters:{interval:5,seconds:900},expression:"seconds if cycles % interval == 0 else 0",tests:[{inputs:{cycles:5},expected:900},{inputs:{cycles:4},expected:0}]}})));
 on("generate",async()=>{const reply=await api("addon",{op:"generate",request:$("#need").value});if(reply.advice){panel.innerHTML='<h2>Assistant</h2><p>'+esc(reply.advice)+'</p>';return}inspectRule(reply)});
}
function inspectRule(info){
 const addon=info.spec.name, action=op=>api("addon",{op,addon,hash:info.hash});
 modal('<h2>'+esc(addon)+'</h2><p>'+esc(info.spec.description)+'</p><p>Restricted numeric rule · no external dependencies</p><pre>'+esc(info.source)+'\n'+esc(JSON.stringify(info.spec,null,2))+'</pre>'+
 '<label><input type=checkbox id=trust> I trust this exact rule and its tests.</label><div class=row><button class=primary id=enable>Test and enable</button><button id=disable>Disable</button><button id=install>Save to personal library</button><button id=share>Export rule</button><button id=remove>Remove local copy</button></div>');
 for(const op of ["enable","disable","install","remove"])on(op,async()=>{
   if(op==="enable"&&!$("#trust").checked)throw Error("Review and trust this rule first.");
   if(op==="remove"&&!confirm("Remove this local copy?"))return;
   await action(op);await show(await api("open"));notice("Updated "+addon);
 });
 on("share",async()=>download(await api("addon",{op:"export",addon},true),addon+".zip"));
}

function analysisPanel(p){
 const fresh=p.latest?.revision===p.revision, c=p.comparison;
 const target=Object.keys(p.draft.components||{}).find(k=>p.draft.components[k].type==="Machine");
 $("#study").innerHTML=(fresh?'<h2>Investigate this run</h2><div class=panel><p>Likely bottleneck · '+esc(p.latest.bottlenecks[0]?.machine||"No machine")+' · First run, illustrative cost rates</p>'+
 (home.profiles[profile]?'<label>Ask about the recorded results<textarea id=question></textarea></label><small>The selected provider receives your question and metrics.</small>':'')+
 '<button id=ask>'+(home.profiles[profile]?"Ask about results":"Show bottleneck evidence")+'</button><div id=evidence></div>'+
 '<h3>Create an alternative</h3><p>Keep this baseline and review a separate design.</p>'+
 (home.profiles[profile]?'<label>Describe the design change<textarea id=revision></textarea></label>':'')+
 '<button id=fork>Copy as new design</button></div>':'')+
 (p.baseline&&p.ready?'<div class=panel><h3>Compare with '+esc(p.baseline.name)+'</h3>Matched runs use the saved baseline duration and seed. Check approval above first.<label>Paired replications<input id=pairs type=number min=2 max=50 value=3></label><button id=compare>Run paired comparison</button></div>':'')+
 (c?'<h3>Last comparison · difference from baseline</h3>'+(c.revision!==p.revision?"Previous revision":"")+
 c.paired.map(r=>'<div class=line>'+esc(r.metric)+' · '+r.mean_difference.toFixed(2)+' (95% interval '+r.ci_95_low.toFixed(2)+' to '+r.ci_95_high.toFixed(2)+')</div>').join("")+'<button id=paired>Download synchronized replay</button>':'');
 on("ask",async()=>{const r=await api("question",{text:$("#question")?.value||"What is the likely bottleneck?"});
 $("#evidence").innerHTML='<p>'+esc(r.explanation)+'</p><pre>'+esc(JSON.stringify(r.evidence,null,2))+'</pre>'});
 on("fork",async()=>show(await api("scenario",{request:$("#revision")?.value||""})));
 on("compare",async()=>{if(!$("#approve").checked)throw Error("Approve this design first.");
 await execute({comparison:{baseline_name:p.baseline.name,baseline_revision:p.baseline.revision,replications:+$("#pairs").value}})});
 on("paired",async()=>download(await api("comparison",{},true),"comparison.html"));
 if(fresh&&target)experiment(p,target);
}

function experiment(p,target){
 const el=document.createElement("section");$("#study").append(el);
 el.innerHTML='<h2>Explore design options</h2><div class=panel><p>Test a bounded set of changes with matched seeds. The leading feasible design gets a second check with fresh seeds. Economic metrics use illustrative rates.</p>'+
 (home.profiles[profile]?'<label>Describe the goal, limits and choices<textarea id=goal placeholder="Try one or two mill slots and minimize average lead time."></textarea></label><button id=propose>Propose with AI</button>':'')+
 '<label>Objective<select id=objective><option>average_lead_time</option><option>average_waiting_time</option><option>average_wip</option><option>total_cost</option><option>kwh</option></select></label>'+
 '<label>Capacity choices for '+esc(target)+' (comma separated)<input id=choices value="1,2"></label><label>Minimum output<input type=number id=minimum min=0 value=0></label>'+
 '<button id=plan>Review experiment</button><section id=ranking></section></div>';
 async function review(data){
  const proposal=await api("plan",data);if(proposal.advice){modal("<p>"+esc(proposal.advice)+"</p>");return}
  modal('<h2>Review experiment</h2><p>Up to '+proposal.max_runs+' simulator runs including verification. The baseline stays unchanged.</p><pre>'+esc(JSON.stringify(proposal.plan,null,2))+'</pre><button id=optimize class=primary>Approve and evaluate</button>');
  on("optimize",async()=>{dialog.close();await execute({experiment:proposal})});
 }
 on("propose",()=>review({text:$("#goal").value}));
 on("plan",()=>review({plan:{objective:$("#objective").value,direction:"minimize",constraints:[["units_produced",">=",+$("#minimum").value]],factors:{["components."+target+".capacity"]:$("#choices").value.split(",").map(Number)},replications:3,budget:10}}));
 const r=p.study;if(!r||r.revision!==p.revision||r.baseline!==p.latest.run)return;
 $("#ranking").innerHTML='<h3>'+esc(r.plan.objective)+'</h3>'+r.ranked.map(row=>'<p class=line>'+esc(JSON.stringify(row.changes))+' · '+(row.feasible?"Feasible":"Outside limits")+' · '+esc(row.score??row.reason)+'</p>').join("")+
 '<details><summary>95% intervals and verification</summary><pre>'+esc(JSON.stringify(r,null,2))+'</pre></details>'+
 (r.best?'<button id=best>Open verified design as a copy</button>':'<p>No design passed verification.</p>');
 on("best",async()=>show(await api("scenario",{changes:r.best})));
}
