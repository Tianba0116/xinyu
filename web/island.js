'use strict';
// A mood is always a self-report, separate from video inference.
const moods = {
  开心:['#fff1d8','#a05d14','M7 10q1.6-3 3 0m4 0q1.6-3 3 0M8 14q4 6 8 0'],
  平静:['#ddf5ee','#247964','M6 10q2 2 4 0m4 0q2 2 4 0M10 15q2 1 4 0'],
  疲惫:['#eee9ff','#7353b9','M6 10l4 1m4 0 4-1M10 15h4'],
  低落:['#e7f0ff','#3866ad','M8 10v1m8-1v1m-7 6q3-3 6 0'],
  紧张:['#ffebe4','#a44d33','M7 9l2-1m6 0 2 1m-9 2v1m8-1v1M8 16l2-1 2 1 2-1 2 1'],
  生气:['#fce4ed','#b64467','M6 8l4 2m8-2-4 2m-6 1v1m8-1v1M9 16q3-2 6 0']
};
function tint(node,label) {
  if(!Object.hasOwn(moods,label)) return;
  node.style.setProperty('--mood-bg',moods[label][0]);
  node.style.setProperty('--mood-ink',moods[label][1]);
}
function face(label) {
  const svg=icon('smile');
  if(Object.hasOwn(moods,label)) svg.innerHTML='<circle cx="12" cy="12" r="10"/><path d="'+moods[label][2]+'"/>';
  return svg;
}
function updateMood(){
  const trigger=$('#mood');
  trigger.classList.toggle('chosen',!!current.mood);
  trigger.replaceChildren(face(current.mood),element('span','',current.mood || '说说心情'));
  tint(trigger,current.mood);
  trigger.setAttribute('aria-label',current.mood ? '修改心情，当前'+current.mood : '说说心情');
  $('#starters').hidden=!!current.mood || current.turns.length>0;
  input.placeholder=current.mood?'想多说一点吗？也可以直接发送心情。':'说说发生了什么，也可以拖入图片、语音和视频…';
}
function chooseMood(mood){
  current.mood=mood;
  updateMood();
  $('#picker').close();
  if(!mobile.matches) input.focus();
}
for(const name of Object.keys(moods)) {
  const choice=button(name,'face',()=>chooseMood(name));
  tint(choice,name);
  choice.dataset.label=name;
  choice.prepend(face(name));
  $('#moodChoices').append(choice);
}
$('#mood').onclick=()=>{
  all('.face').forEach(n=>n.classList.toggle('selected',n.dataset.label===current.mood));
  $('#noMood').hidden=!current.mood;
  $('#picker').showModal();
};
$('#noMood').onclick=()=>chooseMood('');
$('#cancelMood').onclick=()=>$('#picker').close();
function grow(){
  input.style.height='auto';
  if(input.value) input.style.height=input.scrollHeight+'px';
}
input.addEventListener('input',grow);
function replyTools(turn){
  const tools=element('div','tools');
  const copy=closeButton('复制回复',async ()=>{
    try{
      await navigator.clipboard.writeText(turn.reply);
      toast('已复制回复');
    }catch{toast('无法访问剪贴板，请选中文字复制。')}
  },'copy');
  tools.append(copy);
  if(turn.source!=='sample'){
    const save=closeButton('',()=>{
      turn.saved=!turn.saved;
      syncSave();
      refreshCount();
      toast(turn.saved?'已收藏到心情手记':'已取消收藏');
    },'bookmark');
    const syncSave=()=>{
      save.classList.toggle('saved',!!turn.saved);
      save.setAttribute('aria-pressed',String(!!turn.saved));
      save.title=turn.saved?'取消收藏':'收藏到心情手记';
      save.setAttribute('aria-label',save.title);
    };
    syncSave();
    tools.append(save);
  }
  return tools;
}
function refreshCount(){
  const n=sessions.reduce((n,s)=>n+s.turns.filter(t=>t.mood || t.saved).length,0);
  $('#count').hidden=n===0;
  $('#count').textContent=String(n);
}
function jumpTo(session,turn){
  drawer.close();
  switchTo(session);
  const article=$('#messages').children[turn.index];
  article.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});
  article.classList.add('focused');
  setTimeout(()=>article.classList.remove('focused'),2100);
}
function openJournal(saved=false){
  const root=openPanel('心情手记');
  const tabs=element('div','tabs');
  tabs.append(button('我的心情',saved?'':'active',()=>openJournal()),button('收藏的回复',saved?'active':'',()=>openJournal(true)));
  root.append(tabs);
  const entries=sessions.flatMap(s=>s.turns.filter(t=>saved?t.saved:t.mood).map(t=>({s,t}))).sort((a,b)=>b.t.sentAt-a.t.sentAt);
  if(entries.length===0){
    root.append(element('h3','',saved?'还没有收藏的回复':'此刻的心情，值得记下来'),
      element('p','',saved?'点击小屿回复下方的书签，就能在这里重读。':'从聊天框里选一种心情，发给小屿。你随时可以回来看看那段对话。'));
    if(!saved) root.append(button('记录现在的心情','panel-action',()=>{drawer.close();$('#mood').click();},'smile'));
  } else {
    const time=new Intl.DateTimeFormat('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
    root.append(element('p','tip','本页共 '+entries.length+' 条，点击回到对话。刷新后清空。'));
    for(const {s,t} of entries){
      const item=button('','journal-row',()=>jumpTo(s,t));
      const label=element('span','',t.mood || '小屿的回复');
      tint(label,t.mood);
      label.prepend(t.mood?face(t.mood):icon('bookmark'));
      item.append(label,element('small','',time.format(t.sentAt)),element('p','',saved?t.reply:t.text || firstFileName(t.media) || '只想记下这一刻。'));
      root.append(item);
    }
  }
}
$('#journal').onclick=()=>openJournal();
$('#relax').onclick=()=>{
  if(mobile.matches) showSidebar(false);
  window.openBreathing();
};

const quotes=['允许自己慢一点，\n花也有自己的时区。','忙了这么久，\n也给自己留一会儿。','今天的烦恼，\n可以一件一件说。','不必每次都想清楚，\n开口就已经很好。','把肩膀放松一点，\n看看窗外的天空。'];
let quoteIndex=0;
$('#another').onclick=()=>{
  quoteIndex=(quoteIndex+1)%quotes.length;
  const p=$('#quote');
  p.textContent=quotes[quoteIndex];
  p.classList.remove('note-in');
  requestAnimationFrame(()=>requestAnimationFrame(()=>p.classList.add('note-in')));
};
const friend=$('#friend');
const greetings=['嗨，我在呢。','送你一颗小心心','今天也辛苦啦！','慢慢说，我在听。'];
let greeted=0,helloTimer;
friend.onclick=()=>{
  const greeting=$('#greeting');
  clearTimeout(helloTimer);
  greeting.textContent=greetings[greeted++%greetings.length];
  friend.classList.add('excited');
  const heart=icon('heart');
  heart.style.setProperty('--x',(Math.random()-.5)*112+'px');
  heart.style.setProperty('--r',(Math.random()-.5)*45+'deg');
  friend.append(heart);
  setTimeout(()=>friend.classList.remove('excited'),650);
  setTimeout(()=>heart.remove(),1250);
  helloTimer=setTimeout(()=>greeting.textContent='',2350);
};
for(let i=0;i<48;i++){
  const wave=i>30, light=element('i',wave?'wave':'');
  light.style.left=Math.random()*100+'%';
  light.style.top=(wave?85+Math.random()*12:Math.random()*80)+'%';
  light.style.setProperty('--s',(wave?9+Math.random()*34:2+Math.random()*4)+'px');
  light.style.setProperty('--delay',-Math.random()*8+'s');
  light.style.setProperty('--t',(wave?2+Math.random()*2:4+Math.random()*4)+'s');
  $('#glow').append(light);
}
render();

// All sound is generated locally, only after a user selects a sound.
function toggleSounds(open){
  $('#sounds').hidden=!open;
  $('#audioMenu').setAttribute('aria-expanded',String(open));
}
$('#audioMenu').onclick=()=>toggleSounds($('#sounds').hidden);
document.addEventListener('click',e=>{if(!e.target.closest('.sound')) toggleSounds(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape') toggleSounds(false)});
let ambience=null;
function refreshSound(){
  const key=ambience?.key;
  all('[data-sound]').forEach(b=>{
    const selected=b.dataset.sound===key;
    b.classList.toggle('active',selected);
    b.setAttribute('aria-pressed',String(selected));
    b.querySelector('.check')?.remove();
    if(selected) b.append(icon('check'));
  });
  $('.equalizer').hidden=!key;
  $('#mute').disabled=!key;
  $('#audioMenu').title=key?'正在播放 · '+ambience.name:'选择环境音';
}
function stopAudio(){
  if(!ambience) return;
  const {ctx,master,interval}=ambience;
  clearInterval(interval);
  master.gain.setTargetAtTime(0,ctx.currentTime,.035);
  setTimeout(()=>ctx.close(),190);
  ambience=null;
  refreshSound();
}
function bellTrack(ctx,master){
  const notes=[528,660,792,880,1056,1320];
  function ring(){
    const freq=notes[Math.floor(Math.random()*notes.length)];
    const now=ctx.currentTime;
    for(const partial of [1,2.01,3.98]){
      const osc=ctx.createOscillator(), env=ctx.createGain();
      osc.frequency.value=freq*partial;
      env.gain.setValueAtTime(0,now);
      env.gain.linearRampToValueAtTime(.15/(partial*partial),now+.018);
      env.gain.exponentialRampToValueAtTime(.0001,now+4.8/partial);
      osc.connect(env).connect(master);
      osc.start();osc.stop(now+5);
    }
  }
  ring();
  return setInterval(ring,2050);
}
function noiseTrack(ctx,master,wave){
  const data=ctx.createBuffer(2,ctx.sampleRate*5,ctx.sampleRate);
  for(let n=0;n<2;n++){
    const ch=data.getChannelData(n);
    for(let i=0;i<ch.length;i++) ch[i]=Math.random()*2-1;
  }
  const noise=ctx.createBufferSource(), filter=ctx.createBiquadFilter(), amp=ctx.createGain();
  noise.buffer=data;
  noise.loop=true;
  filter.type='lowpass';
  filter.frequency.value=wave?670:4100;
  filter.Q.value=-4;
  amp.gain.value=wave ? .95 : .42;
  const tide=ctx.createOscillator(), scale=ctx.createGain();
  tide.frequency.value=wave ? .118 : .058;
  scale.gain.value=wave ? .62 : .06;
  tide.connect(scale).connect(amp.gain);
  tide.start();
  noise.connect(filter).connect(amp).connect(master);
  noise.start();
}
function changeVolume(){
  if(!ambience) return;
  ambience.master.gain.setTargetAtTime(Number($('#volume').value)/100,ambience.ctx.currentTime,.08);
}
$('#volume').oninput=changeVolume;
$('#mute').onclick=stopAudio;
all('[data-sound]').forEach(b=>b.onclick=()=>{
  const key=b.dataset.sound;
  const same=ambience?.key===key;
  stopAudio();
  if(same) return;
  try {
    const ctx=new AudioContext(), master=ctx.createGain();
    master.gain.value=0;
    master.connect(ctx.destination);
    ambience={key,ctx,master,name:b.textContent};
    ctx.resume().catch(()=>{if(ambience?.ctx===ctx){stopAudio();toast('请允许浏览器播放声音后重试。')}});
    if(key==='bell') ambience.interval=bellTrack(ctx,master);
    else noiseTrack(ctx,master,key==='wave');
    changeVolume();
    refreshSound();
  } catch {
    stopAudio();
    toast('当前浏览器无法播放环境音。');
  }
});
window.addEventListener('pagehide',stopAudio);
refreshSound();
