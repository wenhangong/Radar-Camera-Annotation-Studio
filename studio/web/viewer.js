// All geometry in this module is expressed in source pixels or CSS pixels.
// The backing store is scaled only for device pixel density.
const clamp=(v,lo,hi)=>Math.max(lo,Math.min(v,hi));
const handles=[[0,0],[.5,0],[1,0],[1,.5],[1,1],[.5,1],[0,1],[0,.5]];
const ht=['nwse','ns','nesw','ew','nwse','ns','nesw','ew'];
export function color(t){
  return t?['#45ffcd','#f3beff','#fff165','#5ccaff','#ffab79','#e6fb93'][(Number(t)-1)%6]:'#72d9ff';
}
function setup(canvas){
  const w=canvas.clientWidth,h=canvas.clientHeight,d=window.devicePixelRatio||1;
  if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){
    canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
  }
  const ctx=canvas.getContext('2d');
  ctx.setTransform(d,0,0,d,0,0);
  ctx.clearRect(0,0,w,h);
  return ctx;
}
function contains([x,y,w,h],a,b,m=0){return x-m<=a&&x+w+m>=a&&y-m<=b&&y+h+m>=b}
export class Viewer{
  constructor(canvas,crop,events){
    this.c=canvas;this.crop=crop;this.events=events;
    this.panel=canvas.closest('article');
    this.label=this.panel.querySelector('.zoom');
    this.overlay=this.panel.querySelector('.loading');
    this.reset();
    canvas.oncontextmenu=e=>e.preventDefault();
    canvas.onwheel=e=>{
      e.preventDefault();
      if(this.gesture)return;
      this.zoom(Math.exp(-clamp(e.deltaY,-150,150)*.0028),...this.xy(e));
    };
    canvas.onpointerdown=e=>this.down(e);
    canvas.onpointermove=e=>this.move(e);
    canvas.onpointerup=e=>this.up(e);
    canvas.onpointercancel=()=>this.cancel();
    this.resize=new ResizeObserver(()=>this.paint());
    this.resize.observe(canvas);this.resize.observe(crop);
  }
  get w(){return this.c.clientWidth}
  get h(){return this.c.clientHeight}
  get scale(){return this.im?Math.min(this.w/this.im.width,this.h/this.im.height)*this.z:1}
  xy(e){const rect=this.c.getBoundingClientRect();return [(e.clientX-rect.left)*this.w/rect.width,(e.clientY-rect.top)*this.h/rect.height]}
  source(a,b){return [(a-this.w/2)/this.scale+this.x,(b-this.h/2)/this.scale+this.y]}
  screen([x,y,w,h]){
    return [(x-this.x)*this.scale+this.w/2,(y-this.y)*this.scale+this.h/2,w*this.scale,h*this.scale];
  }
  reset(zoom=1){
    this.x=this.im?.width/2||0;this.y=this.im?.height/2||0;this.z=zoom;this.paint();
  }
  zoom(mult,a=this.w/2,b=this.h/2){
    if(!this.im)return;
    const [x,y]=this.source(a,b);
    this.z=clamp(this.z*mult,.65,160);
    this.x=x-(a-this.w/2)/this.scale;this.y=y-(b-this.h/2)/this.scale;this.paint();
  }
  focus(box,keepZoom=false){
    if(!box||!this.im)return;
    const [x,y,w,h]=box;
    this.x=x+w/2;this.y=y+h/2;
    if(!keepZoom)this.z=clamp(Math.min(this.w/w,this.h/h)*.33/(this.scale/this.z),1,64);
    this.paint();
  }
  set(im,id,error){
    this.gesture=null;this.preview=null;this.im=im;this.c.dataset.frame=id;
    this.overlay.textContent=error||'';
    if(im&&!this.started){this.reset();this.started=true}
    this.paint();
  }
  editable(item){return !!item && !!this.events.edit?.(item)}
  active(){return this.events.items().find(i=>i.selected)}
  paint(){
    const ctx=setup(this.c),im=this.im;
    this.labelHits=[];
    this.label.textContent=Math.round(100*this.scale)+'%';
    if(!im){this.drawCrop(null);return}
    const s=this.scale;
    this.x=clamp(this.x,0,im.width);this.y=clamp(this.y,0,im.height);
    ctx.imageSmoothingEnabled=s<2;
    ctx.drawImage(im,...this.screen([0,0,im.width,im.height]));
    this.events.guide?.(ctx,this);
    let items=this.events.items();
    const active=items.find(i=>i.selected);
    if(this.preview)items=[...items.filter(i=>!i.selected||this.gesture?.mode==='create'),{...this.preview,selected:true}];
    const rects=items.map(i=>this.screen(i.box));
    const occupied=rects.slice();
    for(let i=0;i<items.length;i++){
      const it=items[i],rect=rects[i];
      if(it.hidden)continue;
      const [x,y,w,h]=rect;
      if(x>this.w||y>this.h||x+w<0||y+h<0)continue;
      const col=it.color||color(it.target);
      ctx.strokeStyle='#061521a0';ctx.lineWidth=it.selected?4:3;ctx.strokeRect(...rect);
      ctx.strokeStyle=col;ctx.lineWidth=it.selected?2.3:1.55;
      if(it.pending)ctx.setLineDash([5,3]);
      ctx.strokeRect(...rect);ctx.setLineDash([]);
      if(it.batch){
        ctx.strokeStyle='#fff';ctx.lineWidth=1.5;ctx.strokeRect(x-4,y-4,w+8,h+8);
        ctx.fillStyle=col+'35';ctx.fillRect(...rect);
      }
      if(it.selected&&this.editable(it)){
        for(const [u,v] of handles){
          const x1=x+w*u,y1=y+h*v;
          ctx.fillStyle=col;ctx.fillRect(x1-3,y1-3,6,6);
          ctx.strokeStyle='#132838';ctx.lineWidth=1;ctx.strokeRect(x1-3,y1-3,6,6);
        }
      }
      if(it.selected&&!this.editable(it)){
        ctx.strokeStyle='#fff';ctx.lineWidth=1;ctx.strokeRect(x-3,y-3,w+6,h+6);
      }
      if(!it.label)continue;
      ctx.font='600 11px system-ui';
      const len=ctx.measureText(it.label).width+11;
      for(const [l,top] of [[x,y-22],[x,y+h+5],[x+w+5,y],[x-len-5,y],[x,y-42],[x,y+h+25]]){
        if(top<0||l+len>this.w||l<0||top+17>this.h||
          occupied.some(([a,b,c,d])=>a<l+len+1&&a+c>l-1&&b<top+18&&b+d>top-1))continue;
        const labelRect=[l,top,len,17];
        occupied.push(labelRect);
        this.labelHits.push({id:it.id,rect:labelRect});
        ctx.fillStyle='#061827eb';ctx.beginPath();ctx.roundRect(l,top,len,17,3);ctx.fill();
        ctx.fillStyle=col;ctx.fillText(it.label,l+5,top+12);break;
      }
    }
    this.drawCrop(this.preview||active);
  }
  drawCrop(item){
    const c=this.crop,ctx=setup(c),w=c.clientWidth,h=c.clientHeight;
    if(!this.im||!item){
      ctx.fillStyle='#60798b';ctx.font='12px system-ui';ctx.textAlign='center';
      ctx.fillText(this.c.id==='rad'?'Radar crop':'Camera crop',w/2,h/2+4);ctx.textAlign='left';return;
    }
    const [x,y,b,d]=item.box;
    const s=Math.min(w/(b*2.35),h/(d*2.35),10);
    ctx.imageSmoothingEnabled=s<4;
    ctx.fillStyle='#0f1319';ctx.fillRect(0,0,w,h);
    ctx.drawImage(this.im,w/2-(x+b/2)*s,h/2-(y+d/2)*s,this.im.width*s,this.im.height*s);
    ctx.strokeStyle=item.color||color(item.target);ctx.lineWidth=1.5;
    ctx.strokeRect(w/2-b*s/2,h/2-d*s/2,b*s,d*s);
  }
  hit(x,y){
    const items=this.events.items().filter(i=>!i.hidden);
    const current=items.find(i=>i.selected);
    if(!this.editable(current)){
      const label=this.labelHits.find(v=>contains(v.rect,x,y));
      if(label)return {item:items.find(i=>i.id===label.id),handle:-1};
    }
    if(current&&this.editable(current)){
      const [l,t,w,h]=this.screen(current.box);
      if(w>12&&h>12&&contains([l,t,w,h],x,y,-4))return {item:current,handle:-1};
      const index=handles.findIndex(([u,v])=>Math.hypot(x-l-u*w,y-t-v*h)<=5);
      if(index>=0)return {item:current,handle:index};
    }
    const hits=items.filter(i=>contains(this.screen(i.box),x,y,3))
      .sort((a,b)=>a.box[2]*a.box[3]-b.box[2]*b.box[3]);
    const j=hits.indexOf(current);
    return {item:hits[current&&this.editable(current)?0:(j+1)%hits.length],handle:-1};
  }
  down(e){
    if(!this.im||this.gesture||this.events.busy())return;
    this.events.stop();this.c.setPointerCapture(e.pointerId);
    const [a,b]=this.xy(e),[x,y]=this.source(a,b);
    const {item,handle}=this.hit(a,b);
    if((e.ctrlKey||e.metaKey)&&this.events.toggle){
      const label=this.labelHits.find(v=>contains(v.rect,a,b));
      const hit=label?this.events.items().find(i=>i.id===label.id):item;
      if(hit)this.events.toggle(hit);
      e.preventDefault();return;
    }
    const draw=this.events.drawing();
    let mode='pan';
    if(e.button===0&&!e.shiftKey){
      if(draw)mode='create';
      else if(item)mode=this.editable(item)?(handle<0?'move':'resize'):'select';
    }
    this.gesture={a,b,x,y,ox:this.x,oy:this.y,mode,item,handle};
    if((mode==='move'||mode==='resize')&&this.c.id==='rad')this.events.select(item);
  }
  move(e){
    const [a,b]=this.xy(e),g=this.gesture;
    if(!this.im)return;
    if(!g){
      const {item,handle}=this.hit(a,b);
      this.c.style.cursor=this.events.drawing()?'crosshair':handle>=0?ht[handle]+'-resize':item?(this.editable(item)?'move':'pointer'):'grab';
      return;
    }
    const threshold=g.mode==='select'?5:2;
    if(Math.hypot(a-g.a,b-g.b)<threshold&&!g.moved)return;
    g.moved=true;
    if(g.mode==='pan'||g.mode==='select'){
      this.x=g.ox-(a-g.a)/this.scale;this.y=g.oy-(b-g.b)/this.scale;this.paint();return;
    }
    const [x,y]=this.source(a,b);
    let box;
    if(g.mode==='move'){
      let [l,t,w,h]=g.item.box;
      box=[l+x-g.x,t+y-g.y,w,h];
    }else{
      let l=g.x,t=g.y,r=x,d=y;
      if(g.mode==='resize'){
        const [u,v]=handles[g.handle];
        const [a0,b0,w,h]=g.item.box;
        l=u===0?x:a0;t=v===0?y:b0;r=u===1?x:a0+w;d=v===1?y:b0+h;
      }
      box=[Math.min(l,r),Math.min(t,d),Math.abs(l-r),Math.abs(t-d)];
    }
    if(this.c.id==='cam'){
      const [x0,y0,w0,h0]=box,W=this.im.width,H=this.im.height;
      if(g.mode==='move')box=[clamp(x0,0,W-w0),clamp(y0,0,H-h0),w0,h0];
      else{
        const l=clamp(x0,0,W),t=clamp(y0,0,H);
        box=[l,t,clamp(x0+w0,0,W)-l,clamp(y0+h0,0,H)-t];
      }
    }
    this.preview={box,target:this.events.target()};this.paint();
  }
  up(e){
    if(!this.gesture)return;
    const g=this.gesture,box=this.preview?.box;
    this.cancel();
    if(g.mode==='select'&&!g.moved)this.events.select(g.item);
    if(box&&box[2]>0&&box[3]>0)this.events.save(this.c.id==='cam'?box:box.map(n=>Math.round(n*1000)/1000),g.mode==='create'?null:g.item);
  }
  cancel(){this.preview=null;this.gesture=null;this.paint()}
}
