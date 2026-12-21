"use strict";

// Edit a private copy until the server validates the complete revision.
async function editor(original){
 const data=structuredClone(original||{plant:{name:"My plant",width:120,height:60,clearance:6},
   units:{length:"ft",time:"s"}});
 const columns=await api("columns");
 const equipment={},properties={};
 for(const [kind,spec] of Object.entries(home.equipment)){
   equipment[kind]=Object.keys(spec);
   for(const [name,field] of Object.entries(spec)){
     properties[name]=field.enum||({number:"float",integer:"int",boolean:["true","false"]}[field.type]||"str");
   }
 }
 const fields={plant:{name:"str",width:"float",height:"float",clearance:"float",length:["ft","m"],time:["s","min"],
   distance_method:["manhattan","euclidean"],daily_hours:"float",conwip_limit:"int"},
   components:{id:"str",type:Object.keys(equipment),name:"str",x:"float",y:"float",width:"float",depth:"float",
   ...properties},
   products:{id:"str",route:"str"},connections:{edge:"str",handler:"str"},pools:{id:"str",members:"str"},...columns};
 Object.assign(fields.inventory,{rotation:["fifo","fefo"]});
 Object.assign(fields.receipts,{supply:["independent","confirmed"]});
 Object.assign(fields.inventory_policy,{dispatch:["ready","fifo"],rejected_kit:["hold","return","quarantine","scrap"]});
 Object.assign(fields.stock_actions,{action:["count","quarantine","clear","discard","cancel"]});
 const entries=obj=>Object.entries(obj||{});
 const tables={plant:[{...data.plant,...data.units}],
   components:entries(data.components).map(([id,{position,...c}])=>({id,...c,x:position?.[0],y:position?.[1]})),
   products:entries(data.products).map(([id,r])=>({id,route:r.join(", ")})),
   connections:entries(data.connections).map(([edge,handler])=>({edge,handler})),
   pools:entries(data.pools).map(([id,r])=>({id,members:r.join(", ")}))};
 for(const k in columns)tables[k]=data.production?.[k]||[];
 const hints={
   plant:"Enter floor dimensions and units. Equipment times use the selected unit. All production tables use seconds.",
   components:"Use short IDs such as press1. Coordinates mark the lower-left corner. Choose an equipment type and enter base processing time. Cuts use tool:seconds pairs. Enter shifts as 0-240,270-480 in plant units. Select unattended to release the worker during processing. Enter worker skills separated by commas. Use Worker IDs for the operator and handlers. Semi-automatic equipment needs a handler and a positive handling time.",
   products:"One product per row. Enter component IDs in travel order, separated by commas. Components end at a combiner. Its output starts there.",
   connections:"Use edges like input>press. Enter direct, a worker, carrier or pool ID. Manual equipment needs an operator ID or vehicle+driver. Default manual carriers include "+home.driven.join(", ")+". Fill handoffs creates missing edges as direct.",
   pools:"Give each pool an ID and a comma-separated list of mobile equipment or worker IDs.",
   bom:"List each component required for one parent product. Use product IDs.",
   orders:"Enter name, product, quantity and due time. Release defaults to zero. Higher priority goes first.",
   inventory:"Enter one row per SKU and location. The first supplies production. Use buffer or ASRS names for storage and worker names for pickers. Enter pick times in seconds.",
   suppliers:"Automatic purchases use supplier names. Reliability and fill rate are fractions. Delay adds seconds to late deliveries.",
   inventory_policy:"One row. Ready skips unavailable requests. FIFO waits. Choose how to handle sibling parts after a rejection. No automatic replacement.",
   transfers:"Use SKU and inventory location names. Assign physical storage in inventory and use Fill handoffs under connections to add the route.",
   stock_actions:"Count sets physical quantity. Quarantine blocks stock. Clear releases it. Discard removes held stock. Cancel releases unissued order reservations.",
   schedules:"Use ArrivalSchedule or RateSchedule. Repeat is the cycle length. Blank limits mean unlimited.",
   calendars:"Use source names (ID if unnamed). Windows include start and exclude end. Orders determine quantity.",
   arrivals:"Enter timed batches in order. Use the source name and product ID.",
   rates:"Set the arrival rate per hour over non-overlapping windows.",
   triggers:"Events are machine, fulfilled or inventory. Target a machine name, order name or SKU. Default limit is one event.",
   receipts:"Record delivery seconds, SKU, quantity and lot. Confirmed receipts count toward replenishment. Expiry is an absolute time in seconds.",
   injections:"Schedule additional demand at a source without production orders."};
 view.innerHTML='<div class=tag>Plant editor · Local draft</div><h1>Build your plant</h1>'+
 '<div class="split"><div class=panel><h2>Floor plan</h2><div id=floor></div></div>'+
 '<div class=panel><h2>Model review</h2><div id=feedback role=status></div><div class=row><button class=primary id=savePlant>Save and review</button><button id=cancelPlant>Cancel</button></div></div></div>'+
 '<section class=panel><div class=row><label>Table<select id=sheet>'+Object.keys(fields).map(k=>'<option>'+k+'</option>').join("")+'</select></label>'+
 '<label>Find rows<input id=filter type=search></label><button id=addRow>Add row</button><button id=links>Fill handoffs</button></div>'+
 '<p id=hint></p><div id=grid></div><div class=row id=csvTools><button id=csvOut>Download CSV</button><label>Replace rows from CSV<input type=file id=csvIn accept=".csv"></label></div></section>';
 let key="plant",timer,revision=0;
 const split=s=>(s||"").split(",").map(v=>v.trim()).filter(Boolean);
 function records(rows,field,convert){
   const out=Object.create(null);
   for(const r of rows){
     if(!r[field]||Object.hasOwn(out,r[field]))throw Error("Missing or duplicate "+field+" in "+JSON.stringify(r));
     out[r[field]]=convert(r);
   }
   return out;
 }
 function draft(){
   const {length="ft",time="s",...plant}=tables.plant[0];
   const production=Object.fromEntries(Object.keys(columns).filter(k=>tables[k].length).map(k=>[k,tables[k]]));
   const model={draft_version:2,plant,units:{length,time},production,
     components:records(tables.components,"id",({id,x,y,...c})=>({...c,position:[x,y]})),
     products:records(tables.products,"id",r=>split(r.route)),
     pools:records(tables.pools,"id",r=>split(r.members)),
     connections:records(tables.connections,"edge",r=>r.handler||"direct")};
   for(const [path,origin] of entries(data.provenance)){
     const get=o=>path.split(".").reduce((v,k)=>v?.[k],o);
     if(get(model)!==undefined && JSON.stringify(get(model))===JSON.stringify(get(data)))
       (model.provenance??={})[path]=origin;
   }
   return model;
 }
 function check(){
   const {width:w,height:h}=tables.plant[0];
   const seq=++revision,feedback=$("#feedback");
   $("#floor").innerHTML=w>0&&h>0?'<svg role=img aria-label="Floor plan" viewBox="0 0 '+w+' '+h+'">'+
    tables.components.map(({x,y,width=2,depth=2,id})=>Number.isFinite(x+y)?
    '<g transform="translate('+x+' '+(h-y-depth)+')"><rect width="'+width+'" height="'+depth+'"/><text y="-0.6" font-size="'+w/52+'">'+esc(id)+'</text></g>':"").join("")+'</svg>':"";
   clearTimeout(timer);
   feedback.textContent="Checking…";
   timer=setTimeout(async()=>{
     try{
       const res=await api("manual",{draft:draft(),preview:true});
       if(seq===revision)feedback.textContent=res.questions.join(" ")||"Ready for review.";
     }catch(e){if(seq===revision)feedback.textContent=e.message}
   },400);
 }
 function draw(){
   $("#hint").textContent=hints[key];
   $("#csvTools").hidden=!(key in columns || ["products","connections"].includes(key));
   $("#links").hidden=key!=="connections";
   $("#addRow").hidden=key==="plant";
   const grid=$("#grid"),cols=entries(fields[key]).filter(([k])=>key!=="components" ||
     ["id","name","type","x","y","width","depth"].includes(k)||tables.components.some(r=>equipment[r.type]?.includes(k)));
   grid.innerHTML="<table><thead><tr><th></th>"+cols.map(([k])=>"<th>"+esc(k.replaceAll("_"," "))+"</th>").join("")+"</tr></thead><tbody></tbody></table>";
   tables[key].forEach((row,i)=>{
     if(!JSON.stringify(row).toLowerCase().includes($("#filter").value.toLowerCase()))return;
     const tr=grid.querySelector("tbody").insertRow(),cell=tr.insertCell();
     if(key!=="plant"){
       const del=document.createElement("button");del.textContent="Remove";
       del.onclick=()=>{tables[key].splice(i,1);draw();check()};cell.append(del);
     }
     for(const [k,type] of cols){
       const td=tr.insertCell();
       if(key==="components" && !["id","name","type","x","y","width","depth",...equipment[row.type]||[]].includes(k))continue;
       const options=key==="components"?(home.equipment[row.type]?.[k]?.enum||type):type;
       const choice=Array.isArray(options),numeric=["int","float"].includes(type);
       const el=document.createElement(choice?"select":"input");
       if(choice)for(const v of ["",...options])el.add(new Option(v,v));
       if(numeric){el.type="number";el.step=type==="int"?1:"any"}
       el.setAttribute("aria-label",k+" row "+(i+1));
       el.value=type==="dict"&&row[k]?JSON.stringify(row[k]):row[k]??"";
       el.oninput=()=>{
         if(!el.value)delete row[k];
         else if(type==="dict"){try{row[k]=JSON.parse(el.value)}catch{row[k]=el.value}}
         else row[k]=numeric?Number(el.value):home.equipment[row.type]?.[k]?.type==="boolean"?el.value==="true":el.value;
         if(k==="type"){
           if(!home.equipment[row.type]?.operating_mode?.enum.includes(row.operating_mode))delete row.operating_mode;
           for(const old of Object.keys(row))if(!["id","name","type","x","y","width","depth",...equipment[row.type]||[]].includes(old))delete row[old];
           draw();
         }
         check();
       };
       td.append(el);
     }
   });
 }
 $("#sheet").onchange=e=>{key=e.target.value;$("#filter").value="";draw()};
 $("#filter").oninput=draw;
 on("addRow",()=>{$("#filter").value="";tables[key].push(key==="components"?{type:"Source",width:4,depth:4}:{});draw();check()});
 on("links",()=>{
   const routes=tables.products.map(p=>split(p.route));
   for(const t of tables.transfers){
     const pair=[t.source,t.destination].map(loc=>{
       const store=tables.inventory.find(r=>r.sku===t.sku&&r.location===loc)?.storage;
       return store&&tables.components.find(c=>(c.name||c.id)===store)?.id;
     });
     if(pair.every(Boolean))routes.push(pair);
   }
   for(const route of routes){
     route.slice(1).forEach((v,i)=>{
       const edge=route[i]+">"+v;
       if(!tables.connections.some(r=>r.edge===edge))tables.connections.push({edge,handler:"direct"});
     });
   }
   draw();check();
 });
 on("csvOut",async()=>download(await api("table",{table:key,rows:tables[key]},true),key+".csv"));
 $("#csvIn").onchange=async e=>{
   const table=key;
   try{tables[table]=(await api("table",{table,csv:await e.target.files[0].text()})).rows;draw();check()}
   catch(err){notice(err.message,true)}finally{e.target.value=""}
 };
 on("savePlant",async()=>show(await api("manual",{draft:draft()})));
 on("cancelPlant",()=>original?show(project):welcome());
 draw();check();
}
