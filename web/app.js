'use strict';
const $ = selector => document.querySelector(selector);
const all = selector => document.querySelectorAll(selector);
const input = $('#prompt'), fileInput = $('#file'), drawer = $('#drawer');
const mobile = matchMedia('(max-width: 780px)');
const sessions = [];
const emptySession = () => ({turns: [], draft: '', mood: '', attachment: null, pending: false});
let current = emptySession(), mode = 'listen', toastTimer;
let status = {model: false, chat: false};
let localStatus = status, activeEngine = 'local', engineVersion = 0;
drawer.addEventListener('close',()=>{engineVersion++;drawer.querySelectorAll('video,audio').forEach(media=>media.pause())});
let selectedModality = 'fusion';
const modalityNames = {fusion:'多模态融合',text:'文本特征',audio:'音频特征',visual:'视觉特征'};
const samples = {
  joy: {title:'开心的一天', label:'开心', probabilities:{开心:.82, 平静:.12, 低落:.04, 紧张:.02}},
  sad: {title:'有点低落的夜晚', label:'低落', probabilities:{低落:.74, 平静:.16, 紧张:.07, 开心:.03}}
};
const sourceNames = {sample:'示例预设', manual:'手动选择', model:'模型识别', meld:'CDCP · MELD', features:'CDCP · 导入特征'};
function element(tag, className='', text='') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}
function icon(id) {
  const wrapper = element('span');
  wrapper.innerHTML = '<svg class="'+id+'" aria-hidden="true"><use href="#i-'+id+'"></use></svg>';
  return wrapper.firstChild;
}
function button(label, style, action, symbol) {
  const b = element('button',style,label);
  b.type = 'button';
  b.onclick = action;
  if (symbol) b.prepend(icon(symbol));
  return b;
}
function closeButton(label, action, symbol='close'){
  const b = button('', 'bare', action, symbol);
  b.setAttribute('aria-label', label);
  b.title = label;
  return b;
}
all('[data-icon]').forEach(node=>node.replaceWith(icon(node.dataset.icon)));
function toast(text) {
  $('#toast').textContent = text;
  $('#toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>$('#toast').hidden = true, 2200);
}
async function request(path, options) {
  const response = await fetch(path,options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || '处理失败，请重试。');
  return data;
}
function applyStatus(data){
  status = data;
  updateDeviceBadge(status.device);
  $('#meld').hidden = !status.sampleCount;
  $('[data-add="features"]').hidden = !status.features;
  $('#meld span').textContent = activeEngine==='remote' ? '远程推理' : '本机推理';
  $('#engineButton').textContent = activeEngine==='remote' ? '识别 · API' : '识别 · 本地';
  $('#deviceButton').disabled = activeEngine==='remote';
  $('#deviceButton').title = activeEngine==='remote' ? '远程设备由服务端管理' : '模型运行设备';
  $('#capabilityStatus').textContent = status.model
    ? status.videoModalities
      ? '视频识别接口已接入，提取流程需要核验。聊天文字和其他附件单独处理。'
      : '视频识别已接入，支持的模态取决于预处理插件和模型。文字聊天与其他附件单独处理。'
    : status.features || status.sampleCount
      ? '可识别 MELD 样本和已提取特征。新视频与聊天文字暂未接入识别。'
      : '情绪识别尚未接入，文字和附件可用于聊天及预览。';
  if(activeEngine==='remote') $('#capabilityStatus').textContent = '当前为远程 API 模式，发送特征或视频前会提示确认。远程识别能力取决于服务端。';
  $('footer span').textContent = activeEngine==='remote' ? '远程识别会发送所选输入，刷新后清空对话' : '仅在本机体验，刷新后清空对话';
  renderAttachment();
}
const ready = request('/api/status').then(data=>{
  localStatus = data;
  applyStatus(data);
}).catch(()=>{
  status.offline = true;
  updateDeviceBadge();
  $('#capabilityStatus').textContent = '本地服务未连接，当前只能使用页面预览和本地预设回复。';
});

function remoteOptions(options={}){
  return {...options, headers:{...(options.headers || {}), 'X-CDCP-Remote':'1'}};
}
$('#engineButton').onclick=async()=>{
  await ready;
  const root=openPanel('识别部署方式');
  root.append(element('p','tip','本地模式在本机处理。远程 API 模式通过 HTTPS 把所选识别输入发送给配置的服务。'));
  root.append(button('本地 CDCP'+(activeEngine==='local'?' · 当前':''),'panel-action',()=>{
    engineVersion++;
    activeEngine='local'; applyStatus(localStatus); drawer.close();
  },'data'));
  if(!localStatus.remoteConfigured){
    root.append(element('p','','远程服务尚未配置。可在服务进程环境变量中设置 HTTPS 地址和令牌后重启服务。'));
    return;
  }
  root.append(element('p','', '远程服务 '+localStatus.remoteOrigin));
  root.append(button('连接远程 CDCP API'+(activeEngine==='remote'?' · 当前':''),'panel-action',async()=>{
    if(!confirm('连接 '+localStatus.remoteOrigin+' 并读取服务状态？之后提交的识别输入将发送到该服务。')) return;
    const version=++engineVersion;
    try{
      const data=await request('/api/remote/status',remoteOptions());
      if(version!==engineVersion) return;
      activeEngine='remote'; applyStatus({...data,chat:false}); drawer.close();
    }catch(error){if(version===engineVersion) toast(error.message || '连接远程服务失败。')}
  },'data'));
};

function showSidebar(open) {
  document.body.classList.toggle(mobile.matches ? 'sidebar-open' : 'collapsed',mobile.matches ? open : !open);
}
$('#expand').onclick = ()=>showSidebar(true);
$('#collapse').onclick = $('#scrim').onclick = ()=>showSidebar(false);
function historyList() {
  const keyword = $('#search').value.trim().toLowerCase();
  const history = $('#history');
  history.replaceChildren();
  for (const session of sessions) {
    if (keyword && ![session.title,...session.turns.flatMap(t=>[t.text,t.reply])].join(' ').toLowerCase().includes(keyword)) continue;
    const row = element('div','row'+(session===current?' active':''));
    const go = button('','',()=>switchTo(session),'chat');
    go.append(element('span','',session.title));
    go.title = session.title;
    row.append(go,closeButton('删除这段对话',()=>removeSession(session),'bin'));
    history.append(row);
  }
  refreshCount();
  if (!history.childElementCount) history.append(element('div','empty',keyword?'没有找到相关对话':'还没有对话记录'));
}
function release(attachment){
  for(const item of Object.values(attachment || {})) if(item?.file && item.url) URL.revokeObjectURL(item.url);
}
function removeSession(session) {
  if(!confirm('删除这段对话以及其中的视频？')) return;
  session.dead = true;
  release(session.attachment);
  session.turns.forEach(turn=>release(turn.media));
  sessions.splice(sessions.indexOf(session),1);
  if(session===current) switchTo(emptySession());
  else historyList();
}
function switchTo(next) {
  current.draft = input.value;
  if (!current.turns.length && current !== next) release(current.attachment);
  if (next !== current) {
    for (const el of all('#feed video, #feed audio')) el.pause();
    $('#messages').replaceChildren();
  }
  current = next;
  input.value = current.draft;
  updateMood();
  grow();
  if (mobile.matches) showSidebar(false);
  renderAttachment();
  render();
}
$('#find').onclick = ()=>{
  const search = $('#search');
  search.hidden = !search.hidden;
  if(search.hidden) search.value = '';
  else search.focus();
  historyList();
};
$('#search').oninput = historyList;
$('#newChat').onclick = ()=>{
  switchTo(emptySession());
  if(!mobile.matches) input.focus();
};
function showModes(open) {
  $('#modes').hidden = !open;
  $('#mode').setAttribute('aria-expanded',String(open));
  all('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode));
}
$('#mode').onclick = ()=>showModes($('#modes').hidden);
all('[data-mode]').forEach(b=>b.onclick = ()=>{
  mode = b.dataset.mode;
  $('#mode span').textContent = b.querySelector('b').textContent;
  showModes(false);
});
document.addEventListener('click',e=>{ if (!e.target.closest('.mode')) showModes(false); });
document.addEventListener('keydown',e=>{
  if(e.key==='Escape') {
    showModes(false);
    if(!$('dialog[open]') && mobile.matches) showSidebar(false);
  }
});

function turnBody(turn) {
  const box = element('article','arriving');
  const user = element('div','user');
  if(turn.meld) user.append(element('small','sample-id','MELD · '+turn.meld+' · 预提取特征'));
  if(turn.media) user.append(mediaMessage(turn.media));
  if(turn.text) user.append(element('div','bubble',turn.text));
  box.append(user,element('div','response'));
  return box;
}

function renderReply(box,turn) {
  const region = box.querySelector('.response');
  const meta = element('div','message-meta');
  if(turn.mood) {
    const tag = button('我的心情 · '+turn.mood,'result manual',()=>openJournal());
    tag.prepend(face(turn.mood));
    tint(tag,turn.mood);
    meta.append(tag);
  }
  if((turn.media || turn.meld) && (!turn.waiting || turn.result)) {
    const label = turn.result ? (turn.engine==='remote' && ['model','meld','features'].includes(turn.source)?'远程 API · ':'')+sourceNames[turn.source]+' · '+turn.result.label :
      turn.error ? '处理失败' : '仅预览 · 未识别';
    meta.append(button(label,'result',()=>insights(turn),'chart'));
  }
  if(turn.text && !turn.media && !turn.meld && !turn.result && !turn.waiting) {
    meta.append(button('聊天文字 · 未识别','result',()=>insights(turn),'chart'));
  }
  region.replaceChildren();
  if(meta.childElementCount) region.append(meta);
  const assistant = element('div','assistant');
  const avatar = element('img');
  avatar.src = 'logo.svg';
  avatar.alt = '小屿';
  const info = element('div');
  info.append(element('small','','小屿  ·  '+(turn.remote?'对话模型':'本地预设回复')));
  const bubble = element('div','reply',turn.error || turn.reply);
  if(turn.waiting){
    bubble.textContent = turn.waiting.includes('识别') ? '正在识别情绪 ' : '';
    bubble.setAttribute('aria-label',turn.waiting);
    for(let i=0;i<3;i++){
      const dot = element('i','wait-dot');
      dot.style.animationDelay = i*.15+'s';
      bubble.append(dot);
    }
  } else bubble.classList.add('arriving');
  info.append(bubble);
  if(turn.error) info.append(button('重新尝试','result',()=>respond(current,turn)));
  else if(!turn.waiting) info.append(replyTools(turn));
  assistant.append(avatar,info);
  region.append(assistant);
}
function render(changed=null) {
  const active = current.turns.length>0;
  document.body.classList.toggle('chat',active);
  $('#welcome').hidden = $('#starters').hidden = active;
  $('#feed').hidden = !active;
  $('#send').disabled = current.pending;
  const list = $('#messages');
  // Keep players mounted so a reply does not interrupt the current video.
  for(const turn of current.turns){
    let box = list.children[turn.index];
    if (box && changed && turn!==changed) continue;
    if (!box) {
      box = turnBody(turn);
      list.append(box);
    }
    renderReply(box,turn);
  }
  grow();
  $('#feed').scrollTop = $('#feed').scrollHeight;
  historyList();
}

function localReply(turn,previous){
  const text = turn.text;
  const advice = turn.mode==='advice' || /怎么做|建议|怎么办|想办法/.test(text);
  if(turn.source==='meld' || (turn.source==='features' && !turn.mood && !text)){
    const answers={
      中性:'这句话听起来比较平静。说这句话的时候，你心里在想什么？',
      喜悦:'听起来有些开心。你最想和我分享哪个瞬间？',
      惊讶:'这件事好像有点出乎意料。当时你是什么感觉？',
      恐惧:'那一刻你是不是有点害怕？如果愿意，我们可以慢慢说。',
      愤怒:'听起来有些生气。是哪句话或哪件事让你这么在意？',
      悲伤:'那一刻可能有些难过。我在听，你可以慢慢讲。',
      厌恶:'听起来有件事让你不太舒服。你最想避开的是什么？'
    };
    return answers[turn.result.label];
  }
  if (/只想|别给.*建议|听我说/.test(text)) return '好，我在听。可以慢慢说，也可以停一会儿。';
  if (/想记下|记住这|留个纪念/.test(text)) return '可以先写下一个最想留住的细节，比如那一刻听见了什么，或者谁在你身边。想从哪一个开始？';
  if (/谢谢|好多了/.test(text)) return '很高兴能陪你聊这一会儿。还有什么想留在这里的话吗？';
  if (/随便聊/.test(text)) return '好呀。假如现在能给自己放半天假，你想去哪儿，或者想把时间留给什么？';
  if (/^(你好|嗨|在吗|哈喽|hello|hi)[！!？?。 ]*$/i.test(text)) return '我在呀，见到你真好。今天有什么想和我分享的吗？';
  if (/结束了/.test(text) && turn.source==='sample' && !advice) {
    return turn.result.label==='开心'
      ? '听起来终于能松一口气了！今天有没有哪个瞬间，让你觉得之前的努力都值了？'
      : '这一天好像过得挺不容易的。可以先歇一会儿，我在这儿陪你。想聊聊最难熬的那一刻吗？';
  }
  const patterns = [
    [/难过|不开心|低落|悲伤|伤心|委屈|孤独|失落|想哭|sad/i,'有些事说出来也需要力气。今天最让你难受的是什么？','先找个舒服的地方坐一会儿。要是愿意，试着写下一句“我现在最需要的是……”'],
    [/累|疲惫|没劲|加班|太忙|疲劳/,'辛苦了。最近是事情太多，还是有件事一直压在心里？','先把手上的事放下五分钟，喝口水。回来后，咱们只挑一件今天必须完成的事。'],
    [/紧张|压力|担心|焦虑|害怕|不安|怕|fear/i,'心里一直悬着很耗力气。你最担心的那个场景是什么？','可以试着把最担心的事写下来，再给它配一个你现在能做的准备。要一起列第一条吗？'],
    [/生气|气死|愤怒|恼火|anger/i,'听起来这件事让你很不好受。你最希望对方能明白什么？','先给自己一点缓冲，等情绪平复些，再用“我希望……”说出你在意的事。'],
    [/开心|高兴|快乐|好消息|幸福|兴奋|成功|喜悦|happy|joy/i,'真想听听这个好消息！是哪件小事让你这么开心？','要不要趁现在记下最开心的那个瞬间？也可以把这份快乐分享给一个你在意的人。'],
    [/平静|放松|中性|neutral/i,'这样平静的时刻也挺好。你今天是怎么度过的？','不妨给自己留十分钟，听首喜欢的歌，让这种平静多待一会儿。']
  ];
  const match = v=>patterns.find(p=>p[0].test(v || ''));
  const entry = match(text) || match(turn.mood) || match(turn.result?.label) ||
    (advice && match(previous?.mood || previous?.result?.label || previous?.text));
  if(entry) {
    if (!advice && previous?.reply===entry[1]) return '我记得你刚才也说到这种感受。它一直都在，还是某个瞬间又涌上来了？';
    return entry[advice?2:1];
  }
  if(turn.media && !turn.result && !text) return '这条消息里的附件只能在本页预览。我想听你说说，里面哪个瞬间对你最重要？';
  if(advice) return '我们可以先把事情拆小一点。现在最想改变的一件事是什么？挑一个五分钟内能开始的步骤就好。';
  if(previous && /累|压力|紧张/.test(previous.text)) return '原来还有这件事。此刻，你更想让我陪你把它说完，还是一起想想怎么减轻一点负担？';
  if(turn.index===0 && /(论文|答辩|实验|毕业)/.test(text)) return '科研和毕业这段时间，常常好几件事赶在一起。哪一件最牵动你的心情？';
  if(previous?.mood==='低落' || previous?.result?.label==='低落') return '谢谢你愿意告诉我。现在你更想让我安静听一会儿，还是一起想想怎样让今晚好过一点？';
  return ['我在听。你最想从哪一段说起？','嗯，能多跟我讲讲当时发生了什么吗？','这件事里，你最希望被理解的是什么？','如果可以给当时的自己留一句话，你会说些什么？'][turn.index%4];
}
async function respond(session,turn) {
  if(session.pending) return;
  session.pending = true;
  turn.error = '';
  turn.waiting = '正在准备回复…';
  render(turn);
  try{
    await ready;
    const isRemote = turn.engine==='remote';
    const prefix = isRemote ? '/api/remote' : '/api';
    const networkOptions = options=>isRemote ? remoteOptions(options) : options;
    if(isRemote && !turn.result && (turn.media?.features || (turn.media?.video?.file && turn.videoAvailable)) &&
       !confirm('将本次'+(turn.media.features?'特征文件':'视频文件')+'发送至 '+localStatus.remoteOrigin+' 进行识别？请确认该服务的隐私政策。')){
      throw Error('已取消向远程服务发送文件。');
    }
    if(turn.meld && !turn.result){
      turn.waiting='正在识别样本情绪…';
      if(session===current) render(turn);
      turn.result=await request(prefix+'/sample',networkOptions({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:turn.meld,modality:turn.modality})}));
      turn.source='meld';
    }
    if(turn.media?.features && !turn.result){
      turn.waiting = '正在识别多模态特征…';
      if(session===current) render(turn);
      turn.result = await request(prefix+'/features?modality='+encodeURIComponent(turn.modality),networkOptions({method:'POST',headers:{'Content-Type':'application/octet-stream'},body:turn.media.features.file}));
      turn.source = 'features';
    }
    if(turn.media?.video?.file && turn.videoAvailable && !turn.result) {
      turn.waiting = '正在识别视频情绪…';
      if(session===current) render(turn);
      const {file} = turn.media.video;
      turn.result = await request(prefix+'/analyze?modality='+encodeURIComponent(turn.modality),networkOptions({method:'POST',headers:{
        'Content-Type':file.type.startsWith('video/') ? file.type : 'video/mp4',
        'X-Filename': encodeURIComponent(file.name)
      },body:file}));
      turn.source = 'model';
    }
    if(session.dead) return;
    if(turn.engine==='local' && localStatus.chat && !turn.media?.video?.sample) {
      turn.remote = true;
      turn.waiting = '正在准备回复…';
      if(session===current) render(turn);
      const messages = [];
      const context = session.turns.slice(0,turn.index+1);
      for (const msg of context) {
        if(msg.error) continue;
        const words = msg.text || msg.result?.transcript || (msg.media ? '分享了'+mediaNames(msg.media) : '');
        messages.push({role:'user',content:[words, msg.mood ? '我现在的心情是'+msg.mood : ''].filter(Boolean).join('\n')});
        if(msg.reply) messages.push({role:'assistant',content:msg.reply});
      }
      const videoTurn = context.findLast(t=>t.media || t.meld);
      const emotion = ['model','meld','features'].includes(videoTurn?.source) ? videoTurn.result : null;
      const data = await request('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages,emotion,mode:turn.mode})});
      turn.reply = data.reply;
    } else {
      turn.reply = localReply(turn,session.turns[turn.index-1]);
      if(!matchMedia('(prefers-reduced-motion: reduce)').matches) await new Promise(done=>setTimeout(done,360));
    }
  } catch(error) {
    turn.error = error instanceof TypeError ? '暂时连不上本地服务，请检查服务后重试。' : error.message;
  } finally {
    turn.waiting = '';
    session.pending = false;
    if(session===current) render(turn);
  }
}
function send(text,media=null,meld=null) {
  const video=media?.video;
  if(current.pending) return;
  if(!text && !media && !current.mood && !meld) {
    input.focus();
    return toast('写一句话、选个心情，或者添加附件。');
  }
  const turn = {text,media,meld,mode,engine:activeEngine,videoAvailable:!!status.model,modality:selectedModality,mood:current.mood,sentAt:Date.now(),index:current.turns.length};
  if(video?.sample) {
    const {label,probabilities} = samples[video.sample];
    turn.source = 'sample';
    turn.result = {label,probabilities,transcript:text};
  }
  if(!current.turns.length) {
    current.title = meld ? 'MELD · '+meld : (video?.sample ? samples[video.sample].title : text || firstFileName(media) || '此刻的心情 · '+turn.mood).slice(0,60);
    sessions.unshift(current);
  } else sessions.unshift(...sessions.splice(sessions.indexOf(current),1));
  current.turns.push(turn);
  current.attachment = null;
  current.mood = current.draft = input.value = '';
  updateMood();
  renderAttachment();
  respond(current,turn);
}
$('#composer').onsubmit = e=>{
  e.preventDefault();
  send(input.value.trim(),current.attachment);
};
input.onkeydown = e=>{
  if(e.key==='Enter' && !e.shiftKey && !e.isComposing && e.keyCode!==229) {
    e.preventDefault();
    $('#composer').requestSubmit();
  }
};
all('[data-start]').forEach(b=>b.onclick=()=>{
  if(input.value.trim()) {input.focus();return;}
  send(b.dataset.start,current.attachment);
});
function demo(id) {
  drawer.close();
  switchTo(emptySession());
  send('今天终于结束了。',{video:{kind:'video',sample:id,name:samples[id].title,url:'samples/'+id+'.mp4'}});
}
all('[data-demo]').forEach(b=>b.onclick=()=>demo(b.dataset.demo));

function openPanel(title) {
  if (mobile.matches) showSidebar(false);
  drawer.scrollTop=0;
  $('#drawerTitle').textContent = title;
  const root = $('#details');
  root.replaceChildren();
  if (!drawer.open) drawer.showModal();
  return root;
}

const meldVideos = [
  {id:'dia0_utt0', label:'中性', text:'Also I was the point person on my company’s transition from the KL-5 to GR-6 system.'},
  {id:'dia0_utt3', label:'中性', text:'So let’s talk a little bit about your duties.'},
  {id:'dia159_utt1', label:'惊讶', text:'What?!', note:'自动转写与标注台词不一致，建议亲自听取核对。'},
  {id:'dia722_utt5', label:'悲伤', text:"So you didn't uh, choose Ross before me."},
  {id:'dia682_utt6', label:'喜悦', text:'Oh, I know. Look at him.'}
];
function meldVideoPicker() {
  const root = openPanel('MELD 视频样例');
  root.append(element('p','tip','以下 5 段来自 MELD 训练集。可播放视频，并用对应的已有特征调用本机 CDCP 模型。这里不实时解析视频，也不发送到远程 API。'));
  const viewer = element('div','meld-video-viewer');
  const list = element('div','meld-video-list');
  function selectVideo(item) {
    // Stop the previous clip before replacing its player.
    viewer.querySelector('video')?.pause();
    viewer.replaceChildren();
    const player = element('video','meld-video-player');
    player.controls = true;
    player.playsInline = true;
    player.preload = 'metadata';
    player.setAttribute('aria-label',item.id+' 视频');
    player.src = 'samples/meld/'+item.id+'.mp4';
    player.onerror = ()=>{
      if(player.isConnected) viewer.append(element('p','tip','视频无法播放，请检查浏览器的视频格式支持。'));
    };
    const heading = element('div','meld-video-heading');
    heading.append(element('strong','',item.id),element('span','meld-video-label','数据集标注 · '+item.label));
    viewer.append(heading,player,element('p','meld-video-caption',item.text));
    if(item.note) viewer.append(element('p','tip',item.note));
    const form = element('div','meld-video-inference');
    const label = element('label','inference-mode');
    label.append(element('span','','识别方式'));
    const select = element('select');
    select.setAttribute('aria-label','选择视频样例识别方式');
    for(const [key,name] of Object.entries(modalityNames)) select.add(new Option(name,key));
    label.append(select);
    const resultArea = element('div','meld-video-result');
    resultArea.setAttribute('aria-live','polite');
    select.onchange = ()=>resultArea.replaceChildren();
    const run = button('运行本机 CDCP 识别','meld-video-run',async()=>{
      run.disabled = true;
      select.disabled = true;
      const modality = select.value;
      resultArea.replaceChildren(element('p','tip','正在使用本机 CDCP 计算情绪…'));
      try {
        const result = await request('/api/video-sample', {method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({id:item.id,modality})});
        resultArea.replaceChildren();
        const summary = element('div','summary');
        summary.append(element('span','','模型预测'),element('strong','',result.label));
        const device = result.device==='cuda' ? 'GPU' : result.device==='cpu' ? 'CPU' : (result.device || '未知');
        resultArea.append(summary,element('p','tip','训练集 · 单句上下文 · '+(modalityNames[result.modality] || modalityNames[modality])+' · '+device+' · '+result.elapsedMs+' ms'),
          element('p','tip','模型使用该视频对应的已有特征实时计算，没有从视频重新提取特征。上方的数据集标注与这里的模型预测分别显示。'),
          element('h3','','七类情绪概率'));
        for(const [emotion,probability] of Object.entries(result.probabilities || {}).sort((a,b)=>b[1]-a[1])) {
          const row = element('div','prob');
          const track = element('div','bar'), fill = element('div');
          fill.style.width = Math.max(0,Math.min(100,probability*100))+'%';
          track.append(fill);
          row.append(element('span','',emotion),track,element('span','',Number((probability*100).toFixed(1))+'%'));
          resultArea.append(row);
        }
      } catch(error) {
        resultArea.replaceChildren(element('p','tip',error instanceof TypeError ? '连接本机服务失败，请检查服务后重试。' : error.message));
      } finally { run.disabled = false; select.disabled = false; }
    },'chart');
    run.disabled = true;
    resultArea.append(element('p','tip','正在检查本机样例识别能力…'));
    ready.then(()=>{
      if(!run.isConnected) return;
      if(localStatus.videoSamples) {
        run.disabled = false;
        resultArea.replaceChildren();
      } else {
        resultArea.replaceChildren(element('p','tip','本机视频样例识别尚未就绪，请检查并重新启动本地服务。'));
      }
    });
    form.append(label,run,resultArea);
    viewer.append(form);
    for(const row of list.children) row.setAttribute('aria-pressed',String(row.dataset.id===item.id));
  }
  for(const item of meldVideos) {
    const row = button('','meld-video-choice',()=>selectVideo(item));
    row.dataset.id = item.id;
    row.append(element('span','',item.id),element('small','','标注 '+item.label));
    list.append(row);
  }
  root.append(viewer,element('h3','','选择其他片段'),list);
  selectVideo(meldVideos[0]);
}
$('#meldVideos').onclick = meldVideoPicker;
function makeModalitySelect(inputKind='features'){
  const container=element('div','inference-mode-box');
  const wrap=element('label','inference-mode');
  wrap.append(element('span','','识别方式'));
  const select=element('select');
  select.setAttribute('aria-label','选择情绪识别方式');
  const allowed=inputKind==='video' ? (status.videoModalities || ['fusion']) : status.modalities;
  for(const [key,label] of Object.entries(modalityNames)){
    const option=new Option(inputKind==='video' ? label.replace('特征','') : label,key);
    option.disabled=Array.isArray(allowed) && !allowed.includes(key);
    select.add(option);
  }
  if(![...select.options].some(option=>option.value===selectedModality && !option.disabled)){
    selectedModality=[...select.options].find(option=>!option.disabled)?.value || 'fusion';
  }
  select.value=selectedModality;
  const help=element('small','modality-help');
  function updateHelp(){
    help.textContent=inputKind==='video'
      ? '视频预处理插件和模型均支持所选方式时才能识别，请查看返回结果中的实际模态。'
      : selectedModality==='fusion'
        ? '需要文本、音频、视觉和说话人特征。'
        : '使用'+modalityNames[selectedModality]+'和说话人特征，调用模型对应的单模态分类头。';
  }
  updateHelp();
  select.onchange=()=>{selectedModality=select.value;updateHelp()};
  wrap.append(select);
  container.append(wrap,help);
  return container;
}
function updateDeviceBadge(device){
  $('#deviceBadge').textContent=device?.actual === 'cuda'?'GPU':device?.actual === 'cpu'?'CPU':'未连接';
}
window.addEventListener('devicechange',event=>{status.device=event.detail;updateDeviceBadge(event.detail)});
$('#deviceButton').onclick=()=>window.openDevicePanel();
let sampleList = {};
async function meldPicker(){
  const root=openPanel('MELD 样本');
  root.append(element('p','tip','选择识别方式和测试集中的一句话。CDCP 会读取对应的预提取特征与说话人信息，计算七类情绪概率。'));
  const search=element('input','meld-search');
  search.type='search';
  search.placeholder='搜索编号或英文台词';
  search.setAttribute('aria-label',search.placeholder);
  const total=element('small','match-count','正在读取样本…');
  const rows=element('div','sample-list');
  root.append(makeModalitySelect(),search,total,rows);
  try{
    const engine=activeEngine;
    const path=engine==='remote'?'/api/remote/samples':'/api/samples';
    sampleList[engine] ||= await request(path,engine==='remote'?remoteOptions():undefined);
    function show(){
      const query=search.value.trim().toLowerCase().replace(/\.mp4$/,'');
      const items=sampleList[engine].filter(s=>(s.id+' '+s.text).toLowerCase().includes(query));
      total.textContent=items.length+' 条匹配 · 点击运行识别';
      rows.replaceChildren();
      let cursor=0;
      function next(){
        const end=Math.min(cursor+30,items.length);
        while(cursor<end){
          const item=items[cursor++];
          const row=button('','meld-row',()=>{
            drawer.close();
            switchTo(emptySession());
            send(item.text,null,item.id);
          });
          row.append(element('small','',item.id),element('span','',item.text));
          rows.append(row);
        }
        if(cursor<items.length){
          const more=button('更多样本','panel-action',()=>{more.remove();next()});
          rows.append(more);
        }
      }
      next();
    }
    search.oninput=show;
    show();
  }catch{
    total.textContent='读取样本失败，请检查本地服务。';
  }
}
$('#meld').onclick=meldPicker;
function insights(turn = current.turns.findLast(t=>t.media || t.meld)) {
  const root = openPanel('情绪分析');
  const {source,result,media} = turn || {};
  if(turn?.engine==='remote' && result && ['model','meld','features'].includes(source)) root.append(element('p','tip','本次情绪结果由远程 API 返回。'));
  const video=media?.video;
  if(turn?.mood) root.append(element('p','tip','我的心情 · '+turn.mood));
  if(media) root.append(element('small','',Object.values(media).map(item=>item.name).join(' · ')));
  if(result) {
    const summary = element('div','summary');
    summary.append(element('span','',sourceNames[source]),element('strong','',result.label));
    root.append(summary);
    if (source==='sample') root.append(element('p','tip','这段视频的情绪和概率由示例预设，未运行识别模型。'));
    if (source==='manual') root.append(element('p','tip','本次对话参考了你手动选择的心情，未运行视频识别。'));
    if (source==='meld') {
      root.append(element('p','tip',result.sampleId+' · '+result.dialogueLength+' 句对话 · '+result.elapsedMs+' ms'),
        element('p','','识别方式 '+(modalityNames[result.modality] || '多模态融合')+' · 实际设备 '+(result.device==='cuda'?'GPU':'CPU')+'。模型使用 MELD 对应的预提取特征进行推理。'));
    }
    if (source==='features') {
      root.append(element('p','tip',result.modelName+' · '+result.dialogueLength+' 句 · '+result.elapsedMs+' ms'),
        element('p','','识别方式 '+(modalityNames[result.modality] || '多模态融合')+' · 实际设备 '+(result.device==='cuda'?'GPU':'CPU')+'。根据导入文件中对应的特征和说话人信息，预测最后一句的情绪。聊天框文字和媒体仅作补充。'),
        button('了解支持的输入模态','panel-action',()=>{drawer.close();settings();},'data'));
    }
    if (source==='model'){
      root.append(element('p','tip',result.modelName+' · 处理耗时 '+result.elapsedMs+' ms'));
      if(result.modality) root.append(element('p','','所选方式 '+(modalityNames[result.modality] || result.modality)));
      if (result.modalities?.length) root.append(element('p','','输入模态　'+result.modalities.join('、')));
      if(result.extractorName) root.append(element('p','','预处理插件 '+String(result.extractorName)));
      if(result.extractorDeviceRequested) {
        const requested={cuda:'GPU',cpu:'CPU',auto:'自动'}[result.extractorDeviceRequested] || String(result.extractorDeviceRequested);
        root.append(element('p','','提取器请求设备 '+requested+'。实际使用设备由提取器决定。'));
      }
      if(result.device) root.append(element('p','','情绪模型实际设备 '+(result.device==='cuda'?'GPU':result.device==='cpu'?'CPU':String(result.device))));
      if(result.source==='raw_media_experimental' || result.preprocessingValidated===false) {
        root.append(element('p','tip','实验性结果。该素材的特征提取流程尚未核验训练一致性及端到端准确率。'));
      }
    }
    if(result.transcript) root.append(element('h3','',source==='meld'?'样本台词':source==='sample'?'视频字幕':'语音转写'),element('p','',result.transcript));
    const values = Object.entries(result.probabilities || {}).sort((a,b)=>b[1]-a[1]);
    if(values.length) {
      root.append(element('h3','',source==='sample'?'示例概率分布':'情绪概率分布'));
      for(const [label,p] of values) {
        const line = element('div','prob');
        const track = element('div','bar'), fill = element('div');
        fill.style.width = p*100+'%';
        track.append(fill);
        line.append(element('span','',label),track,element('span','',Number((p*100).toFixed(1))+'%'));
        root.append(line);
      }
    }
    if(source==='meld') root.append(button('选择其他 MELD 样本','panel-action',meldPicker,'chart'));
    if(source==='sample'){
      const other = video.sample==='joy'?'sad':'joy';
      root.append(button('对比另一段示例 · '+samples[other].title,'panel-action',()=>demo(other),'film'));
    }
  } else {
    if(turn?.text && !media && !turn.meld) root.append(element('p','tip','这条聊天文字没有进行情绪模型识别。小屿的本地回复使用关键词和预设文案。'));
    if (status.features) {
      root.append(button('导入多模态特征 .npz','panel-action',()=>{drawer.close();pickFiles('features');},'data'),
        element('p','tip','CDCP 当前推理文本、视觉、音频和说话人特征，不能直接从普通录音或视频中提取这些特征。可先下载示例包熟悉流程。'),
        button('下载 3 句对话的特征样例','sample-download',()=>{const link=document.createElement('a');link.href='samples/dialogue-features.npz';link.download='dialogue-features.npz';link.click();},'data'));
    }
    if(status.sampleCount) {
      root.append(element('h3','',status.sampleModel+' 已就绪'),
        element('p','','可从 '+status.sampleCount+' 条预提取样本中选择一条，由'+(activeEngine==='remote'?'远程服务':'本机模型')+'实时计算。'),
        button('选择 MELD 样本','panel-action',meldPicker,'chart'));
    }
    root.append(element('h3','',turn?.waiting || (media ? '本条消息' : '新视频识别')));
    root.append(element('p','',turn?.error || (media ? usageNote(media) : status.model?'上传并发送视频，结果会出现在这里。':'新视频还需要配套的特征提取程序。当前可以预览并手选心情。')));
    root.append(element('h3','','试试同一句话的两种心情'),element('p','tip','下面两个视频的情绪和概率均为示例预设。'));
    for(const id of Object.keys(samples)) root.append(button(samples[id].title,'entry',()=>demo(id),id==='joy'?'sun':'rain'));
    root.append(button('上传自己的视频','panel-action',()=>{drawer.close();fileInput.click();},'video'));
  }
}
function settings() {
  const root = openPanel('本地设置');
  if(status.sampleCount) root.append(element('h3','',status.sampleModel),element('p','','可用 '+status.sampleCount+' 句测试集样本进行'+(activeEngine==='remote'?'远程':'本机')+'推理。'));
  if(status.features) root.append(element('h3','','模型支持的输入模态'),element('p','','CDCP 接收预处理后逐句对齐的文本（1024 维）、视觉（342 维）、音频（300 维）和说话人（9 类独热编码）特征，并预测对话最后一句。'),
    element('p','',status.model?'视频可通过已接入的预处理插件识别。具体支持的识别方式取决于插件和模型。普通图片、单独的音频和聊天文字不会自动作为模型输入。':'普通图片、音频与视频可组合加入消息并在页面预览。目前它们本身不会自动转换为模型特征。需要使用训练时的特征提取流程，再通过 .npz 提交给模型。'),
    button('下载对话特征样例','sample-download',()=>{const link=document.createElement('a');link.href='samples/dialogue-features.npz';link.download='dialogue-features.npz';link.click();},'data'));
  root.append(element('h3','','上传新视频'),element('p','',status.model?'已接入 '+status.modelName:'新视频尚不能自动生成训练所需的特征，当前仅供预览。手动选择心情可以用来体验对话。'));
  root.append(element('h3','','陪伴回复'),element('p','',status.chat?'已接入对话模型。视频示例的首条回应使用预设文案。':'小屿使用本地关键词和预设文案回复，理解多轮对话的能力有限。'));
  if(status.offline) root.append(element('p','tip','本地服务不可用，当前仅能使用原型功能。'));
  root.append(element('h3','','对话记录'),element('p','','对话、附件、心情手记和收藏仅保留在本页。刷新或关闭后清空。'));
  root.append(button('清空对话','panel-action',()=>{
    if(confirm('删除本页所有对话、草稿和视频？')){
      sessions.forEach(s=>{
        s.dead = true;
        release(s.attachment);
        s.turns.forEach(t=>release(t.media));
      });
      sessions.length = 0;
      drawer.close();
      switchTo(emptySession());
    }
  },'bin'));
}
$('#settings').onclick = settings;
$('#insights').onclick = ()=>insights();
$('#capabilityDetails').onclick = settings;
$('#close').onclick = ()=>drawer.close();
drawer.addEventListener('click',event=>{
  if(event.target===drawer && event.clientX < drawer.getBoundingClientRect().left) drawer.close();
});
