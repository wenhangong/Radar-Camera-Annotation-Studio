// Only the focused canvas or observation list handles editor shortcuts.
export const defaults = {
  'Ctrl+KeyA':'selectVisible', Space:'confirmSelected', Enter:'confirmSelected',
  'Ctrl+Enter':'confirmSelected', 'Ctrl+Space':'next', KeyN:'next', ArrowRight:'next',
  KeyP:'previous', ArrowLeft:'previous', Escape:'cancel', 'Ctrl+KeyZ':'undo',
  'Ctrl+Shift+KeyZ':'redo','Ctrl+KeyY':'redo','Ctrl+KeyS':'save',
  Digit0:'fit', KeyF:'fullscreen', KeyG:'focus', KeyJ:'peekBack', KeyK:'peekAhead',
  KeyC:'camera', KeyR:'radar', KeyB:'radar', KeyV:'select', KeyU:'uncertain', Delete:'remove',
  ...Object.fromEntries(Array.from({length:6},(_,i)=>['Digit'+(i+1),'class'+(i+1)]))
};
export const keys = {...defaults,...JSON.parse(localStorage.getItem('studio.keys')||'{}')};
export const chord = e => (e.ctrlKey?'Ctrl+':'')+(e.shiftKey?'Shift+':'')+e.code;
const pretty = code => code.replace(/Key|Digit/g,'');
export function configure(body) {
  function display() {
    body.innerHTML = '<p>Choose a camera box, then select an amber echo and click Link echo, or draw a return. A dashed link awaits your confirmation. Ctrl+click toggles a selection. Use the wheel to zoom and Shift+drag to pan. J and K preview without editing.</p>'+
      '<p>Click a key to replace it. Escape cancels key capture.</p><button id="defaults">Restore defaults</button> <output></output><div id="map"></div>';
    body.querySelector('#defaults').onclick=()=>{
      for(const k in keys)delete keys[k];
      Object.assign(keys,defaults);localStorage.removeItem('studio.keys');display();
    };
    for(const [code,cmd] of Object.entries(keys)){
      if(!cmd)continue;
      const row=document.createElement('div'),button=document.createElement('button');
      row.className='dialogrow';row.textContent=cmd.replace(/[A-Z]/g,m=>' '+m.toLowerCase());
      button.textContent=pretty(code);row.append(button);body.querySelector('#map').append(row);
      button.onclick=()=>{
        button.textContent='Press a key…';
        button.onblur=()=>{button.onkeydown=null;button.textContent=pretty(code)};
        button.onkeydown=e=>{
          if(e.isComposing||e.repeat||e.keyCode===229||e.altKey||e.metaKey||/^(Shift|Control)/.test(e.code))return;
          e.preventDefault();e.stopPropagation();
          if(e.code==='Escape')return display();
          const next=chord(e);
          if(keys[next]){body.querySelector('output').textContent='Already used by '+keys[next];return}
          keys[code]=null;keys[next]=cmd;localStorage.setItem('studio.keys',JSON.stringify(keys));display();
        };
      };
    }
  }
  display();
}

export function bindWorkspace(root, run) {
  root.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.isComposing||e.keyCode===229||e.altKey||e.metaKey||
       e.target.isContentEditable||!e.target.matches('.observations,.surface canvas')||
       document.querySelector('dialog[open]'))return;
    const cmd=keys[chord(e)];
    if(!cmd)return;
    e.preventDefault();e.stopPropagation();
    if(!e.repeat)run(cmd);
  });
}
