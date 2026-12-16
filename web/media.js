'use strict';
const types = {
  video: {label:'视频',accept:'video/*,.mov,.mkv',suffix:/\.(mp4|webm|m4v|mov|mkv|avi|mpg|mpeg|ogv)$/i},
  audio: {label:'音频',accept:'audio/*',suffix:/\.(mp3|wav|m4a|aac|ogg|oga|flac|weba|opus)$/i},
  image: {label:'图片',accept:'image/jpeg,image/png,image/webp,image/gif',suffix:/\.(jpe?g|png|webp|gif)$/i},
  features: {label:'多模态特征',accept:'.npz',suffix:/\.npz$/i}
};
function firstFileName(media){
  return Object.values(media || {})[0]?.name;
}
function mediaNames(media){
  return Object.keys(media).map(k=>types[k].label).join('、');
}
function usageNote(media){
  if(media.features) return '发送后模型使用特征文件预测最后一句的情绪。聊天文字和其他附件不会参与该次识别。';
  if(media.video && status.model) return (status.videoModalities?'视频提取流程尚需核验，识别结果供实验参考。':'发送时使用所选方式分析视频。')+'实际模态取决于预处理插件和模型。聊天文字、图片和单独的音频不会参与该次识别。';
  return '附件仅在本页预览，未用于情绪识别。聊天文字也不会送入情绪模型。';
}
function mediaElement(item){
  if(item.kind==='features'){
    const badge=element('div','feature-file');
    badge.append(icon('data'),element('span','',item.name));
    return badge;
  }
  const isImage=item.kind==='image';
  const el=element(isImage?'img':item.kind);
  el.setAttribute('aria-label',item.name);
  if(isImage) el.alt=item.name;
  else{
    el.controls=true;
    el.playsInline=true;
    el.preload='metadata';
  }
  el.onerror=()=>{
    if(el.isConnected) el.replaceWith(element('small','bad-video','浏览器无法预览这份'+types[item.kind].label+'，请检查文件格式。'));
  };
  el.src=item.url;
  return el;
}
function mediaMessage(media){
  const group=element('div','media-message');
  for(const item of Object.values(media)) group.append(mediaElement(item));
  return group;
}
function removeAttachment(kind){
  const media=current.attachment;
  release({[kind]:media[kind]});
  delete media[kind];
  if(!Object.keys(media).length) current.attachment=null;
  renderAttachment();
}
function renderAttachment(){
  const area=$('#attachment'), media=current.attachment;
  area.querySelectorAll('audio, video').forEach(el=>el.pause());
  area.replaceChildren();
  area.hidden=!media;
  document.body.classList.toggle('attaching',!!media);
  $('#upload').lastChild.textContent=media?.video?'更换视频':'上传视频';
  if(!media) return;
  for(const [kind,item] of Object.entries(media)){
    const row=element('div','media-row'), meta=element('div','meta');
    const preview=mediaElement(item);
    const size=item.file.size<1048576?Math.max(1,Math.ceil(item.file.size/1024))+' KiB':(item.file.size/1048576).toFixed(2)+' MiB';
    const info=element('small','',types[kind].label+' · '+size);
    preview.addEventListener('loadedmetadata',()=>{
      if(!Number.isFinite(preview.duration)) return;
      const s=Math.ceil(preview.duration);
      info.textContent=[Math.floor(s/60)+':'+String(s%60).padStart(2,'0'),size,preview.videoWidth?preview.videoWidth+' × '+preview.videoHeight:''].filter(Boolean).join(' · ');
    });
    meta.append(element('b','',item.name),info);
    row.append(preview,meta,closeButton('移除'+types[kind].label,()=>removeAttachment(kind)));
    area.append(row);
  }
  if(media.features) area.append(makeModalitySelect());
  else if(media.video && status.model) area.append(makeModalitySelect('video'));
  area.append(element('small','media-tip',usageNote(media)));
}
function fileKind(file){
  if(file.type.startsWith('audio/') && /\.webm$/i.test(file.name)) return 'audio';
  return Object.keys(types).find(k=>types[k].suffix.test(file.name));
}
async function addFiles(files){
  if(!files.length) return;
  const session=current;
  await ready;
  if(current!==session || session.dead) return;
  const additions={};
  for(const file of files){
    const kind=fileKind(file);
    if(!kind || !file.size) return toast('请选择有效的图片、音频、视频或 .npz 特征文件。');
    if(kind==='features' && !status.features) return toast('当前服务未启用特征识别。');
    if(additions[kind]) return toast('每条消息只能添加一份同类文件，请分开发送。');
    if(kind==='features' && file.size>8*1048576) return toast('特征文件不能超过 8 MiB。');
    additions[kind]={file,name:file.name,kind};
  }
  const merged={...current.attachment,...additions};
  if(Object.values(merged).reduce((n,x)=>n+x.file.size,0)>200*1048576) return toast('每条消息的附件合计不能超过 200 MiB。');
  for(const [kind,item] of Object.entries(additions)){
    if(kind!=='features') item.url=URL.createObjectURL(item.file);
    release({[kind]:current.attachment?.[kind]});
  }
  current.attachment=merged;
  renderAttachment();
}
$('#upload').onclick=()=>fileInput.click();
for(const el of [fileInput,$('#extras')]) el.onchange=()=>{
  addFiles([...el.files]);
  el.value='';
  if(el.id==='extras') el.multiple=true;
};
const mediaMenu=$('#mediaOptions');
function pickFiles(kind){
  mediaMenu.close();
  const extra=$('#extras');
  extra.multiple=kind==='all';
  extra.accept=kind==='all'?['audio','video','image'].map(k=>types[k].accept).join(','):types[kind].accept;
  extra.click();
}
$('#moreMedia').onclick=()=>mediaMenu.showModal();
$('#closeOptions').onclick=()=>mediaMenu.close();
all('[data-add]').forEach(b=>b.onclick=()=>pickFiles(b.dataset.add));
all('[data-record]').forEach(b=>b.onclick=()=>{
  if(!window.openRecorder) return toast('录制工具暂不可用，仍可添加本机文件。');
  const session=current;
  window.openRecorder(b.dataset.record,file=>{
    if(session===current && !session.dead) addFiles([file]);
  });
});
input.addEventListener('paste',e=>{
  const files=[...e.clipboardData.files];
  if(files.length){e.preventDefault();addFiles(files)}
});
document.addEventListener('dragover',e=>{
  e.preventDefault();
  if (!$('dialog[open]') && e.dataTransfer.types.includes('Files')) $('#drop').hidden = false;
});
document.addEventListener('dragleave',e=>{if (!e.relatedTarget) $('#drop').hidden=true});
document.addEventListener('drop',e=>{
  e.preventDefault();
  $('#drop').hidden=true;
  if(!$('dialog[open]')) addFiles([...e.dataTransfer.files]);
});
