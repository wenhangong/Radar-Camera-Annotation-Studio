import {Viewer,color} from './viewer.js';
const $=id=>document.getElementById(id);
const paths={
  clock:'M12 3a9 9 0 1 1-8 5M3 3v6h6M12 7v5l3 2',
  keys:'M2 5h20v14H2zM5 9h1m3 0h1m3 0h1m3 0h1M5 12h1m3 0h1m3 0h1m3 0h1M8 15h8',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',targets:'M4 5h4v4H4zM4 15h4v4H4zM12 7h8M12 17h8',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',plus:'M4 12h16M12 4v16',
  link:'M10 14l4-4M7 10l-3 3a5 5 0 0 0 7 7l3-3M10 7l3-3a5 5 0 0 1 7 7l-3 3',
  more:'M5 12h.4m6.6 0h.4m6.6 0h.4',undo:'M4 12h10a6 6 0 0 1 6 6M10 6l-6 6 6 6',
  redo:'M20 12H10a6 6 0 0 0-6 6M14 6l6 6-6 6',compare:'M3 5h7v14H3zM14 5h7v14h-7z',
  camera:'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  radar:'M21 12a9 9 0 1 1-9-9M17 12a5 5 0 1 1-5-5M12 12 20 4',
  box:'M3 4h18v16H3zM2 3h3v3H2zM19 18h3v3h-3z',label:'M3 4h9l9 9-8 8-10-10zM8 8h.1',
  focus:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  trash:'M3 6h18M6 6l1 15h10l1-15M10 10v7m4-7v7M9 5V3h6v2',pointer:'M4 3l16 9-7 1-3 7z',
  note:'M4 3h16v13l-5 5H4zM8 8h8m-8 4h6m1 9v-5h5',check:'M4 12l5 5L20 6',
  prev:'M6 5v14M19 5 9 12l10 7z',next:'M18 5v14M5 5l10 7-10 7z',play:'M6 4l13 8-13 8z',
  pause:'M8 5v14m8-14v14',close:'M5 5l14 14M19 5 5 19',expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  minus:'M4 12h16'
};
const icon=k=>'<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="'+(k==='more'?4:1.9)+'" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(n=>n.insertAdjacentHTML('afterbegin',icon(n.dataset.icon)));
for(const p of document.querySelectorAll('.viewTools')){
  p.innerHTML='<button title="Zoom out">'+icon('minus')+'</button><span class="zoom"></span><button title="Zoom in">'+icon('plus')+'</button><button title="Fit full image (0)">Fit</button><button title="Full screen (F)">'+icon('expand')+'</button>';
}
const esc=s=>String(s??'').replace(/[<>"'&]/g,a=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[a]));
const option=(id,title)=>'<option value="'+esc(id)+'">'+esc(title)+'</option>';
const human=s=>s.toLowerCase().replaceAll('_',' ').replace(/^./,x=>x.toUpperCase());
const bounds=(i,max)=>Math.min(max,Math.max(0,i));
const rectText=b=>b.map(x=>Math.round(x*10)/10).join(' · ')+' px';
import {bindWorkspace,configure} from './shortcuts.js';
const classes=['ship','boat','sailboat','seamarks','unknown','jetski'];
const root=$('workspaceRoot'), batch=new Set();
let info, state, rev, history, idx, frame, anchor, origin, selected='', component='', offer='', tool='select';
let side='cam', pending=false, loading=true, queued=0, draft=null, storagePrefix, currentID='', activeView;
const record=(r=selected)=>state?.obs[frame.id+'|'+r];
const isSolo=r=>r.startsWith('@radar:');
const permitted=cls=>$('filter').value==='all'||$('filter').value===cls;
const preview=()=>origin!==undefined;
const blocked=()=>pending||loading||preview()||!!draft;
const primary=()=>cameras().find(b=>b.id===selected);
const target=()=>record()?.target||'';
function message(s,bad=false){
  $('message').textContent=s;$('message').classList.toggle('error',bad);
}
function saved(text,bad=false){
  $('saved').textContent=text;$('saved').classList.toggle('error',bad);
}
function focusCanvas(){ $(side).focus({preventScroll:true}) }
function cameras(){
  if(!frame)return [];
  const all=new Map(frame.regions.map(b=>[b.id,b]));
  for(const [k,b] of Object.entries(state.camera)){
    if(k.startsWith(frame.id+'|'))all.set(b.id,b);
  }
  return [...all.values()].filter(b=>!b.deleted&&permitted(b.cls));
}
function camItems(){
  return cameras().map(b=>{
    const o=record(b.id), t=o?.target;
    return {...b,rid:b.id,token:'c:'+b.id,target:t,selected:b.id===selected,
      color:t?color(t):b.cls==='seamarks'?'#ffcd53':'#76cdff',
      batch:batch.has('c:'+b.id),label:t?'#'+t+' '+b.cls:b.cls};
  });
}
function radarItems(){
  if(!frame)return [];
  const out=[],used=new Set();
  for(const [key,o] of Object.entries(state.obs)){
    if(!key.startsWith(frame.id+'|'))continue;
    const rid=key.slice(5);
    for(const b of o.boxes){
      if(b.source_id)used.add(b.source_id);
      const cls=state.targets[o.target].cls;
      if(!permitted(cls)||(!isSolo(rid)&&!cameras().some(c=>c.id===rid)))continue;
      out.push({...b,cls,rid,target:o.target,token:'r:'+b.id,selected:component===b.id&&!offer,
        batch:batch.has('r:'+b.id),label:'#'+o.target+(isSolo(rid)?' R':o.status==='MATCHED'?'':' ?'),
        pending:o.status!=='MATCHED'});
    }
  }
  for(const b of frame.candidates){
    if(used.has(b.id)||!permitted(b.cls))continue;
    out.push({...b,rid:'',id:'@'+b.id,candidate:b.id,token:'p:'+b.id,
      selected:offer==='p:'+b.id,batch:batch.has('p:'+b.id),color:'#ffca5c',
      label:'? '+b.cls,pending:true});
  }
  for(const it of out)if(offer===it.token)it.selected=true;
  return out;
}
function toggle(item){
  if(blocked())return;
  if(!batch.delete(item.token))batch.add(item.token);
  render();
}
function pick(item,sensor){
  if(pending||loading)return;
  tool='select';batch.clear();side=sensor;
  if(sensor==='rad' && (item.candidate || (isSolo(item.rid)&&primary()))){
    offer=item.token;component='';
    if(!primary()&&item.candidate)selected='';
    message(primary()?'Use Link echo to associate the selected return.':'Choose a camera first, then select the echo.');
  }else{
    offer='';selected=item.rid;
    component=sensor==='rad'?item.id:record()?.boxes[0]?.id||'';
    const cls=primary()?.cls||state.targets[target()]?.cls;
    if(cls)$('cls').value=cls;
    message(sensor==='cam'?'Select an amber echo and link it, or draw a radar box.':'Select Edit to move or resize this box.');
  }
  if(target())currentID=target();
  render();
}
const baseEvents={busy:()=>loading||pending,stop:()=>{},target,
  toggle:item=>toggle(item)};
const cam=new Viewer($('cam'),$('camCrop'),{...baseEvents,items:camItems,
  drawing:()=>!blocked()&&tool==='camera', edit:item=>!blocked()&&tool==='edit'&&item.selected&&side==='cam',
  select:item=>pick(item,'cam'),save:(box,item)=>edit(item?'camera_edit':'camera_add',{box,cls:$('cls').value})});
const rad=new Viewer($('rad'),$('radCrop'),{...baseEvents,items:radarItems,
  drawing:()=>!blocked()&&['draw','group','draw_only'].includes(tool),
  edit:item=>!blocked()&&tool==='edit'&&side==='rad'&&item.id===component&&!offer,
  select:item=>{if(tool!=='edit')pick(item,'rad')},
  save:(box,item)=>edit(item?'edit':tool,{box,component:item?.id,
    ...(tool==='draw_only'?{cls:$('cls').value,target:''}:{})})});
function listing(el,items,sensor){
  el.innerHTML=items.map((b,i)=>{
    const o=record(b.rid),status=o?.status||'UNREVIEWED';
    const name=b.candidate?'? '+b.cls+' · ref '+(b.track||i+1):
      (b.target?'#'+b.target+' · ':'')+b.cls+(sensor==='rad'?' · '+(i+1):'');
    return '<div role="option" data-i="'+i+'" data-source="'+(b.candidate?'offer':'manual')+
      '" aria-selected="'+(batch.size?b.batch:b.selected)+'" data-status="'+status+
      '" title="'+esc((b.candidate?'Source '+b.status+' · unadopted':human(status))+' · '+b.id)+'">'+esc(name)+'</div>';
  }).join('')||'<small>No visible '+(sensor==='cam'?'objects':'echoes')+'</small>';
  el.onclick=e=>{
    const row=e.target.closest('[data-i]');if(!row)return;
    el.focus({preventScroll:true});
    const item=items[Number(row.dataset.i)];
    if(e.ctrlKey)toggle(item);else pick(item,sensor);
  };
  if(!batch.size){
    const active=el.querySelector('[aria-selected=true]');
    if(active)el.scrollLeft+=active.getBoundingClientRect().left-el.getBoundingClientRect().left-(el.clientWidth-active.offsetWidth)/2;
  }
}
function render(){
  const o=record(),c=primary(),ci=camItems(),ri=radarItems(),r=ri.find(i=>i.selected),t=target();
  const candidates=ri.filter(i=>i.candidate);
  const solo=isSolo(selected);
  $('count').textContent=ci.length+' objects';
  $('heading').textContent='HDG ↑ · '+(frame.display==='red-hdg-display-v2'?'v2':frame.display)+(frame.warning?' ⚠':'');
  $('heading').title=frame.warning||frame.heading;
  $('camInfo').textContent=c?c.cls+' · '+c.id+(t?' · #'+t:''):solo?'Radar only':'Choose a camera object';
  $('camInfo').title=c?rectText(c.box):'';
  $('radInfo').textContent=r?(offer?'Unlinked · ':'#'+t+' · ')+rectText(r.box):'Choose an echo or draw a return';
  $('parts').textContent=r?.candidate?'Source '+r.status+' · not adopted':ri.length+' echoes · '+candidates.length+' suggestions';
  $('status').textContent=(o?human(o.status):'Unreviewed')+(o?.notes?' · '+o.notes:'');
  $('status').dataset.status=o?.status||'';
  $('edit').title=side==='rad'?'Edit selected radar geometry or target class':'Edit selected camera geometry or class';
  $('summary').textContent=batch.size?batch.size+' selected':ci.filter(b=>record(b.id)?.status==='MATCHED').length+' confirmed';
  $('target').innerHTML=option('','Choose ID')+Object.entries(state.targets).map(([id,t])=>option(id,'#'+id+' · '+t.cls)).join('');
  $('target').value=state.targets[currentID]?currentID:'';
  const decisions=solo?['RADAR_ONLY','UNCERTAIN','NOT_OBSERVED','REJECTED']:
    ['PENDING','UNCERTAIN','NOT_OBSERVED','REJECTED','CAMERA_ONLY','RADAR_NOT_VISIBLE','REVIEW_LATER'];
  $('decision').innerHTML=option('', 'Set status…')+decisions.map(d=>option(d,human(d))).join('');
  if(o?.boxes.length)for(const item of $('decision').options){
    if(['CAMERA_ONLY','RADAR_NOT_VISIBLE'].includes(item.value))item.disabled=true;
  }
  listing($('cList'),ci,'cam');listing($('rList'),ri,'rad');
  const disabled={new:!c,reuse:!c||!$('target').value||$('target').value===t,unlink:!c||!t,
    camDelete:!c,radDelete:!component||!!offer,edit:!(c||component)||!!offer,
    cut:!!offer||!(side==='rad'?component:c),
    note:!selected,decision:!selected,draw:!c||!!o?.boxes.length,group:!o?.boxes.length,
    separate:!component||o?.boxes.length<2,link:!c||!offer,confirm:!batch.size&&!selected&&!offer,
    undo:!history.undo,redo:!history.redo,all:false,camDraw:false,solo:false,cls:false};
  for(const [id,value] of Object.entries(disabled))$(id).disabled=!!value||blocked();
  $('link').lastChild.textContent=o?.boxes.length?'Group echo':'Link echo';
  $('confirm').lastChild.textContent=batch.size?'Confirm batch':'Confirm';
  for(const [id,kind] of Object.entries({select:'select',camDraw:'camera',edit:'edit',draw:'draw',solo:'draw_only',group:'group'})){
    $(id).setAttribute('aria-pressed',String(tool===kind));
  }
  $('filter').disabled=loading||pending||preview();
  $('target').disabled=blocked();
  $('focus').disabled=!c&&!r;
  $('prev').disabled=blocked()||idx===0;$('next').disabled=blocked()||idx===info.frames.length-1;
  $('jump').disabled=blocked();$('jump').value=frame.id;
  $('delta').textContent='Δ '+Number(frame.delta).toFixed(3)+' ms · Task '+frame.task;
  $('camTime').textContent=frame.camera+' ns';$('radTime').textContent=frame.radar+' ns';
  $('camSize').textContent=frame.cameraSize.join(' × ');$('radSize').textContent=frame.size.join(' × ');
  $('draft').hidden=!draft;
  $('retry').disabled=$('discard').disabled=pending;
  $('retry').textContent=draft&&draft.revision!==rev?'Review and reapply':'Retry';
  $('saved').title=info.snapshot;
  root.classList.toggle('preview',preview());
  const lo=Math.max(0,anchor-30),hi=Math.min(info.frames.length-1,anchor+30);
  $('context').textContent=preview()?'Read-only · '+frame.id+' / edit '+info.frames[anchor].id:
    'Preview · −'+(anchor-lo)+' / +'+(hi-anchor);
  $('back').disabled=loading||pending||!!draft||idx<=lo;
  $('ahead').disabled=loading||pending||!!draft||idx>=hi;
  $('return').disabled=!preview()||loading;
  $('strip').innerHTML=info.frames.slice(lo,hi+1).map((f,n)=>{
    const seen=Object.keys(state.obs).some(k=>k.startsWith(f.id+'|'));
    return '<button class="'+(n+lo===anchor?'anchor':seen?'seen':'')+'" data-index="'+(n+lo)+
      '" title="Preview '+f.id+'" aria-label="Preview '+f.id+'" aria-current="'+(n+lo===idx)+'"></button>';
  }).join('');
  cam.paint();rad.paint();
}
async function request(path,data){
  const res=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
  const result=await res.json();
  if(!res.ok)throw Error(result.error||'Save failed');
  return result;
}
const post=p=>request('/api/edit',p);
const payload=()=>({snapshot:info.snapshot,revision:rev,frame:frame.id,region:selected,target:target()});
function remember(p){
  localStorage.setItem(storagePrefix+p.request_id,JSON.stringify(p));
}
function failure(p,e){
  draft=p;queued=0;
  $('problem').textContent='Draft · '+e.message;
  saved('Not saved · r'+rev,true);
  message('This frame stays open. Inspect the draft before retrying or discarding.',true);
}
function applyState(data){
  if(data.snapshot!==info.snapshot)throw Error('Source changed. Refresh this page.');
  state=data.state;rev=data.revision;history=data;
}
async function edit(op,extra={},retry=null){
  if(!op||loading||pending||preview()||(!retry&&draft))return false;
  const p=retry||{...payload(),op,...extra,request_id:crypto.randomUUID()};
  pending=true;saved('Saving…');
  let success=false;
  try{
    if(op!=='restore')remember(p);
    const reply=await post(p);
    if(reply.duplicate||op==='restore'){
      applyState(await request('/api/state'));
    }else{
      for(const [table,k,,v] of reply.changes){
        if(v===null)delete state[table][k];else state[table][k]=v;
      }
      rev=reply.revision;history=reply;
    }
    localStorage.removeItem(storagePrefix+p.request_id);
    draft=null;
    tool='select';offer='';batch.clear();
    if(op==='camera_add')selected=reply.region||'';
    if(op==='draw_only')selected=reply.changes?.find(([t,k])=>t==='obs'&&k.startsWith(frame.id+'|@radar:'))?.[1].slice(5)||'';
    if(!isSolo(selected)&&selected&&!primary())$('filter').value='all';
    if(op==='restore'||(!record()&&!primary()))selected='';
    if(target())currentID=target();
    const parts=record()?.boxes||[];
    component=(['draw','group','link','adopt'].includes(op)?parts.at(-1):parts.find(b=>b.id===component)||parts[0])?.id||'';
    saved('Saved · r'+rev);
    success=true;
    if(reply.batch){
      const {confirmed,skipped,issues}=reply.batch;
      const reasons=[...(p.skips||[]),...issues,...skipped.map(v=>'#'+v+' already confirmed')];
      message(confirmed.length+' confirmed'+(reasons.length?' · Skipped '+reasons.join(', '):''));
      success=confirmed.length>0;
    }else{
      message(reply.duplicate?'This draft was already saved. Latest state loaded.':
        ['draw','adopt','link','group','edit'].includes(op)?'Saved as pending. Check the link, then confirm.':'Saved · '+human(op));
    }
  }catch(e){
    if(op==='restore'){saved('Import failed',true);message(e.message,true)}
    else failure(p,e);
  }finally{
    pending=false;
    const step=queued;queued=0;
    render();focusCanvas();
    if(step&&success)await navigate(idx+step);
  }
  return success;
}
async function navigate(i){
  if(preview()||draft||loading||i<0||i>=info.frames.length)return;
  if(pending){if(!queued)queued=Math.sign(i-idx);return}
  pending=true;
  const p={...payload(),op:'cursor',frame:info.frames[i].id,region:'',target:''};
  try{
    saved('Saving…');await post(p);saved('Saved · r'+rev);
    if(idx!==i)await show(i);
  }catch(e){
    failure({...payload(),op:'cursor',request_id:crypto.randomUUID()},e);
  }finally{
    pending=false;queued=0;render();focusCanvas();
  }
}
function confirmSelected(){
  if(blocked())return;
  const items=[...camItems(),...radarItems()];
  const components=new Set(),skips=new Set();
  for(const item of items){
    if(batch.size?!batch.has(item.token):offer?item.token!==offer:!item.selected)continue;
    const o=record(item.rid);
    if(item.candidate)skips.add('unadopted '+item.cls);
    else if(isSolo(item.rid))skips.add('radar only #'+o.target);
    else if(!o?.boxes.length)skips.add(item.id+' · '+(o?.status||'no pair'));
    else if(item.token.startsWith('c:')||!batch.size)o.boxes.forEach(b=>components.add(b.id));
    else components.add(item.id);
  }
  if(!components.size){
    message('0 confirmed · '+([...skips].join(', ')||'Select a manual pair first.'));return;
  }
  return edit('batch_confirm',{components:[...components],skips:[...skips]});
}
function selectVisible(){
  if(blocked())return;
  batch.clear();tool='select';
  for(const b of [...camItems(),...radarItems()])batch.add(b.token);
  render();message(batch.size+' visible items selected. Only pending manual pairs can be confirmed.');
}
function mode(kind){
  if(blocked())return;
  batch.clear();cam.cancel();rad.cancel();
  if(kind==='camera')side='cam';
  if(kind==='camera'||kind==='draw_only')$('filter').value='all';
  if(['draw','draw_only','group'].includes(kind))side='rad';
  if(kind==='edit'&&(!component||offer))side='cam';
  tool=kind;
  if(kind==='draw_only'||kind==='camera')clearSelection();
  if(kind==='edit'&&primary())$('cls').value=primary().cls;
  render();focusCanvas();
  message(kind==='edit'?'Drag the selected box or a handle. Change the class in the menu.':
    kind==='select'?'Click a camera object to begin.':'Drag a rectangle. Shift+drag pans. Escape cancels.');
}
function clearSelection(){selected='';component='';offer='';batch.clear()}
function cancel(){
  if(preview())return leavePreview();
  if(pending){queued=0;return}
  if(tool==='select')clearSelection();
  mode('select');
}
function fitSelected(){
  const c=primary(),r=radarItems().find(b=>b.selected);
  if(c)cam.focus(c.box);
  if(r)rad.focus(r.box);
}
function viewState(v){return {x:v.x,y:v.y,z:v.z}}
async function show(i,peek=false,returning=false){
  loading=true;
  const before=origin;
  if(!peek)anchor=i;
  idx=i;frame=info.frames[i];
  cam.set(null,frame.id,'Loading…');rad.set(null,frame.id,'Loading…');
  tool='select';clearSelection();
  if(peek&&before?.target){
    selected=Object.keys(state.obs).find(k=>k.startsWith(frame.id+'|')&&state.obs[k].target===before.target)?.slice(5)||'';
    component=record()?.boxes[0]?.id||'';
  }
  if(returning){
    ({selected,component,offer,tool,side,currentID}=before);
    before.batch.forEach(k=>batch.add(k));
    origin=undefined;
  }
  render();
  const result=await Promise.all([['camera',cam],['radar',rad]].map(async([sensor,v])=>{
    const im=new Image();
    im.src='/image/'+info.snapshot+'/'+sensor+'/'+frame.id;
    try{
      await im.decode();v.set(im,frame.id);
      if(returning)Object.assign(v,before[v.c.id]);
      else if(!peek)v.reset();
      return true;
    }catch{v.set(null,frame.id,'Image unavailable · verify source');return false}
  }));
  loading=false;
  render();focusCanvas();
  if(!result.every(Boolean))message('A source image is missing or changed. Check this frame.',true);
  else if(preview())message('Read-only preview. Escape returns to '+info.frames[anchor].id+'.');
  else message(frame.warning||'Select a camera box, then link an echo or draw on the radar. J / K previews nearby frames.');
}
async function peek(i){
  if(loading||pending||draft||i===idx||i<0||i>=info.frames.length||Math.abs(i-anchor)>30)return;
  if(i===anchor)return leavePreview();
  origin??={selected,component,offer,tool,side,currentID,batch:[...batch],target:target(),
    cam:viewState(cam),rad:viewState(rad)};
  return show(i,true);
}
function leavePreview(){if(preview()&&!loading)return show(anchor,false,true)}
function modal(title,html){
  $('title').textContent=title;$('body').innerHTML=html;
  $('modal').showModal();
}
$('close').onclick=()=>{$('modal').close();focusCanvas()};
$('modal').onclose=focusCanvas;
$('help').onclick=()=>{modal('Keyboard shortcuts','');configure($('body'))};
$('export').onclick=()=>{
  modal('Export and restore','<p>Downloads reflect saved revisions only. Keep the same source files to restore this workspace.</p>'+
    ['all.zip','annotation_backup.json','confirmed_pairs.csv','review_status.csv','issues.csv'].map(n=>
      '<a class="download" href="/export/'+n+'" download>'+n+'</a>').join('')+
    '<p>Restore a Studio JSON backup for this snapshot</p><input type="file" id="restore" accept=".json"><p id="restoreError"></p>');
  $('restore').disabled=blocked();
  $('restore').onchange=async e=>{
    try{
      const backup=JSON.parse(await e.target.files[0].text());
      if(backup.snapshot!==info.snapshot||backup.schema!=='radar-camera-studio/1')throw Error('Incompatible snapshot or version');
      if(!confirm('Replace the current saved state with this backup?'))return;
      $('modal').close();
      await edit('restore',{backup,confirm:true});
    }catch(e){$('restoreError').textContent=e.message}
  };
};
$('note').onclick=()=>{
  modal('Observation note','<p><textarea maxlength="2000" id="text"></textarea></p><button class="primary" id="saveNote">Save note</button>');
  $('text').value=record()?.notes||'';$('text').focus();
  $('saveNote').onclick=()=>{$('modal').close();edit('note',{notes:$('text').value})};
};
$('inspect').onclick=()=>modal('Unsent operation','<pre>'+esc(JSON.stringify(draft,null,2))+'</pre>');
$('reload').onclick=()=>location.reload();
$('discard').onclick=()=>{
  if(!draft||!confirm('Discard this unsent draft and reload saved progress?'))return;
  localStorage.removeItem(storagePrefix+draft.request_id);location.reload();
};
$('retry').onclick=async()=>{
  if(!draft||pending)return;
  if(draft.revision!==rev){
    if(['undo','redo','batch_confirm'].includes(draft.op)){
      return message('Stale history or confirmation. Inspect and discard this draft, then reselect on the latest revision.',true);
    }
    if(!confirm('Reapply '+draft.op+' on '+draft.frame+' to revision '+rev+'? Check the latest saved data first.'))return;
  }
  await edit(draft.op,{}, {...draft,revision:rev});
};
$('filter').innerHTML=option('all','All classes')+classes.map(c=>option(c,human(c))).join('');
$('filter').onchange=()=>{clearSelection();mode('select');focusCanvas()};
$('cls').innerHTML=classes.map((c,i)=>option(c,(i+1)+' · '+human(c))).join('');
$('cls').value='boat';
function chooseClass(cls){
  if(blocked())return;
  $('cls').value=cls;
  if(tool==='edit'&&selected){
    $('filter').value='all';
    edit(isSolo(selected)?'radar_class':'camera_edit',{cls});
  }else if(tool==='select')message('Class for new boxes. Select Edit to change the current object.');
  focusCanvas();
}
$('cls').onchange=e=>chooseClass(e.target.value);
$('decision').onchange=e=>{
  if(e.target.value)edit('decide',{status:e.target.value});
};
$('target').onchange=e=>{currentID=e.target.value;render();focusCanvas()};
$('new').onclick=()=>target()?edit('reassign',{new_id:true,from_target:target()}):edit('new');
$('reuse').onclick=()=>edit(target()?'reassign':'reuse',{target:$('target').value,from_target:target()});
$('unlink').onclick=()=>{
  if(record()?.status!=='MATCHED'||confirm('Unlink this pair? Radar boxes will remain.'))edit('unassign',{confirm:true});
};
$('link').onclick=()=>{
  const item=radarItems().find(v=>v.token===offer);
  if(!item||!primary())return;
  edit(item.candidate?'adopt':'link',{candidate:item.candidate,source:item.rid,confirm:true,group:!!record()?.boxes.length});
};
$('separate').onclick=()=>edit('separate',{component});
$('cut').onclick=()=>{
  const sensor=side==='rad'?'radar':'camera';
  modal('Cut selected '+sensor+' box',
    '<p>The first part keeps its ID. The second stays unpaired. The old match returns to review.</p>'+
    '<div class="inline"><select id="axis" aria-label="Cut direction"><option value="x">Left / right</option><option value="y">Top / bottom</option></select>'+
    '<input aria-label="Cut position" id="fraction" type="number" value="50" min="1" max="99">%'+
    '<button id="applyCut" class="primary">Cut box</button></div>');
  $('applyCut').onclick=()=>{
    const fraction=Number($('fraction').value)/100;
    const axis=$('axis').value;
    if(!(fraction>0&&fraction<1))return $('fraction').focus();
    $('modal').close();edit('split_box',{component,sensor,axis,fraction});
  };
};
$('camDelete').onclick=()=>{
  if(!record()?.boxes.length||confirm('Delete this camera box and keep the radar group?'))edit('camera_delete',{confirm:true});
};
$('radDelete').onclick=()=>edit('delete',{component});
for(const [id,kind] of Object.entries({camDraw:'camera',select:'select',draw:'draw',solo:'draw_only',edit:'edit',group:'group'})){
  $(id).onclick=()=>mode(kind);
}
$('all').onclick=selectVisible;
$('confirm').onclick=confirmSelected;
$('undo').onclick=()=>edit('undo');$('redo').onclick=()=>edit('redo');
$('focus').onclick=fitSelected;
$('reset').onclick=()=>{cam.reset();rad.reset()};
$('next').onclick=()=>navigate(idx+1);$('prev').onclick=()=>navigate(idx-1);
$('jump').onkeydown=e=>{
  if(e.key!=='Enter'||e.ctrlKey||e.altKey||e.metaKey||e.isComposing||e.keyCode===229||e.repeat)return;
  const i=info.frames.findIndex(f=>f.id===e.target.value.padStart(4,'0'));
  if(i<0)message('Frame outside this dataset.',true);else navigate(i);
};
$('back').onclick=()=>peek(idx-1);$('ahead').onclick=()=>peek(idx+1);
$('strip').onclick=e=>{const b=e.target.closest('button');if(b)peek(Number(b.dataset.index))};
$('return').onclick=leavePreview;
const full=v=>document.fullscreenElement?document.exitFullscreen():v.panel.requestFullscreen();
for(const v of [cam,rad]){
  const [out,plus,fit,fullscreen]=v.panel.querySelectorAll('.viewTools button');
  out.onclick=()=>v.zoom(1/1.5);plus.onclick=()=>v.zoom(1.5);
  fit.onclick=()=>v.reset();fullscreen.onclick=()=>full(v);
  v.c.addEventListener('pointerenter',()=>activeView=v);
  v.c.addEventListener('pointerdown',()=>v.c.focus({preventScroll:true}));
}
$('split').onpointerdown=e=>$('split').setPointerCapture(e.pointerId);
$('split').onpointermove=e=>{
  if(!$('split').hasPointerCapture(e.pointerId))return;
  const b=$('workspace').getBoundingClientRect();
  $('workspace').style.setProperty('--left',Math.max(420,Math.min(b.width-432,e.clientX-b.left))+'px');
};
$('split').ondblclick=()=>$('workspace').style.removeProperty('--left');
root.addEventListener('click',e=>{
  if(e.target.closest('button')&&!$('modal').open)focusCanvas();
});
bindWorkspace(root,cmd=>{
  if(!frame||loading)return;
  if(cmd==='cancel')return cancel();
  if(cam.gesture||rad.gesture)return;
  if(cmd==='peekBack'||cmd==='peekAhead')return peek(idx+(cmd==='peekBack'?-1:1));
  if(cmd==='fit')return $('reset').click();
  if(cmd==='focus')return fitSelected();
  if(cmd==='fullscreen')return full(activeView||cam);
  if(preview()||draft)return;
  if(cmd==='next'||cmd==='previous')return navigate(idx+(cmd==='next'?1:-1));
  if(pending)return;
  if(cmd.startsWith('class'))return chooseClass(classes[Number(cmd.slice(-1))-1]);
  if(cmd==='save')return navigate(idx);
  if(cmd==='uncertain'&&selected)return edit('decide',{status:'UNCERTAIN'});
  const id={selectVisible:'all',confirmSelected:'confirm',camera:'camDraw',radar:'draw',
    select:'select',remove:side==='cam'?'camDelete':'radDelete',undo:'undo',redo:'redo'}[cmd];
  if(id)$(id).click();
});
async function start(){
  const [meta,data]=await Promise.all([request('/api/frames'),request('/api/state')]);
  info=meta;applyState(data);
  $('member').textContent=[info.dataset,info.demo?'Harbor':info.voyage,info.member].join(' / ');
  storagePrefix='studio.draft.'+info.snapshot+'.';
  const key=Object.keys(localStorage).find(k=>k.startsWith(storagePrefix));
  if(key)draft=JSON.parse(localStorage.getItem(key));
  const g=draft?.frame||new URLSearchParams(location.search).get('frame')||data.cursor.frame;
  const i=info.frames.findIndex(f=>f.id===g);
  saved('Saved · r'+rev);
  await show(i<0?(info.demo?30:0):i);
  if(draft){
    selected=draft.region||'';
    failure(draft,Error('Recovered '+draft.op+' on '+draft.frame+' at r'+draft.revision));render();
  }
}
start().catch(e=>{saved('Load failed',true);message(e.message,true);console.error(e)});
