/* Editor tools. Inserted in the token-protected local workbench by studio.py. */
const byId = id => document.getElementById(id);
const labels = {
  needsModel:['请先点击预览并确认下载模型','Click preview to download the model','プレビューでモデルをダウンロード','Загрузите модель через просмотр'],
  palette:['色','colors','色','цветов'],
  mode_vinyl:['黑胶唱片','Vinyl record','レコード','Пластинка'],
  sub_vinyl:['收藏的指南 · 单张透明 GIF','Collected guide · transparent GIF','お気に入りガイド · 透過 GIF','Избранное руководство · GIF'],
  vinylExport:['生成黑胶 GIF','Export vinyl GIF','GIF を生成','Создать GIF'],
  tasks:['任务与历史','Queue & history','タスクと履歴','Задачи и история'],
  batchLocal:['批量本地制作','Local batch','一括作成','Пакетная обработка'],
  readyFile:['查看成品','View files','出力を見る','Результат'],
  reverse:['逆时针','Reverse','逆回転','Обратно'],
  song:['歌曲名','Track','曲名','Трек'],
  artist:['歌手','Artist','歌手','Исполнитель'],
  lyrics:['歌词或介绍','Lyrics or description','歌詞・説明','Описание'],
  copyPlayer:['复制播放器文案','Copy player text','テキストをコピー','Скопировать текст'],
  vinylHint:['本地导出 record.gif 和 player.txt，适用于收藏的指南。转速按每圈秒数设置。','Local record.gif and player.txt for a collected guide. Seconds per turn.','1 回転の秒数を指定。record.gif と player.txt を保存。','Секунд на оборот. Локальный экспорт record.gif и player.txt.'],
  trim:['入点 / 出点','In / out','開始・終了','Начало / конец'],
  draftPreview:['预览成品','Render preview','プレビュー','Просмотр'],
  autoPreview:['自动更新','Auto update','自動更新','Авто'],
  profilePreview:['模拟主页','Profile view','プロフィール','Профиль'],
  result:['合成效果','Composite','合成','Результат'],
  source:['原片','Original','元画像','Оригинал'],
  reduce:['超过 5 MB，建议缩短时长或降低帧率','Over 5 MB. Shorten or reduce FPS.','5 MB 超過。短くするか FPS を下げてください','Более 5 МБ. Уменьшите длину или FPS.'],
  retry:['重试','Retry','再試行','Повтор'],
  equipOnly:['仅重试装柜','Retry equip only','再配置','Только размещение'],
  resume:['继续上传','Resume upload','再開','Продолжить'],
  empty:['暂无任务','No jobs yet','履歴なし','Нет задач'],
  copied:['已复制','Copied','コピー済み','Скопировано'],
  queued:['排队中','Queued','待機中','В очереди'],
  running:['制作中','Running','処理中','В работе'],
  done:['已完成','Complete','完了','Готово'],
  cancelled:['已取消','Cancelled','キャンセル','Отменено'],
  error:['未完成','Failed','エラー','Ошибка'],
};
for(const [key, words] of Object.entries(labels)) {
  ['zh','en','ja','ru'].forEach((lang,i)=> I18N[lang][key]=words[i]);
}

async function studioRequest(url, data) {
  const options = data === undefined ? {} : {
    method:'POST', headers:postHeaders({'Content-Type':'application/json'}), body:JSON.stringify(data)
  };
  const res = await fetch(url, options);
  const body = await res.json();
  if(!res.ok) throw Error(body.error || res.statusText);
  return body;
}

function action(id, fn) {
  byId(id).onclick = async () => {
    try { await fn(); } catch(e) { showToast(e.message); }
  };
}
async function copyText(text) {
  await navigator.clipboard.writeText(text);
  showToast(t('copied'));
}

function vinylPayload() {
  const result = {mode:'vinyl',input_path:state.filePath,deploy:'local',
    reverse:byId('v-reverse').checked};
  for(const key of ['size','fps','duration','title','artist','length','lyrics']) {
    result[key] = byId('v-'+key).value.trim();
  }
  return result;
}
function updateRecord() {
  if(state.mode !== 'vinyl') {
    byId('disc').querySelector('video')?.pause();
    return;
  }
  const v = vinylPayload();
  const disc = byId('disc');
  const original = byId('cover-front').firstElementChild;
  if(original && state.mediaUrl && disc.dataset.src !== state.mediaUrl) {
    disc.dataset.src = state.mediaUrl;
    const cover = original.cloneNode(true);
    if(cover.tagName === 'VIDEO') cover.muted = true;
    disc.replaceChildren(cover);
  }
  if(disc.firstElementChild) {
    const art = disc.firstElementChild;
    if(art.tagName==='VIDEO') art.play().catch(()=>{});
    art.style.animationDuration = (v.duration || 6)+'s';
    art.style.animationDirection = v.reverse ? 'reverse' : 'normal';
  }
  byId('player').textContent = [v.title,v.artist,v.lyrics,'━━●━━━━━━━━━━━━━━━━━━',
    '⏮   Ⅱ   ⏭      00:00 / '+(v.length || '03:30')+'     ♫'].filter(Boolean).join('\n');
}

let previewVersion=0, previewTimer, rendering=false, renderAgain=false;
function mediaTools() {
  previewVersion++;
  byId('preview-tools').hidden=false;
  byId('compare').hidden=true;
  byId('preview-status').textContent='';
  byId('time-tools').hidden=!(state.mediaInfo.duration > 0);
  updateTrim();
  updateRecord();
  changed();
}
function updateTrim() {
  const length=state.mediaInfo?.duration;
  if(!length) return;
  const start=Math.min(length,Math.max(0,Number(byId('opt-start').value)));
  const end=Math.min(length,start+(Number(byId('opt-duration').value)||length));
  for(const [id,time] of [['trim-in',start],['trim-out',end]]) {
    byId(id).max=length;
    byId(id).value=time;
  }
  byId('trim-label').textContent=start.toFixed(2)+' – '+end.toFixed(2)+' s';
  const video=document.querySelector('#slice-media-slot video');
  if(video) {
    const seek=()=> { video.currentTime=start; };
    if(video.readyState) seek(); else video.onloadedmetadata=seek;
    video.ontimeupdate=()=>{ if(video.currentTime >= end && end > start) seek(); };
  }
}

function profileView() {
  const on=byId('profile-preview').checked;
  byId('compare').classList.toggle('profile',on);
  byId('after-label').textContent=on ? (state.steam.account_name || 'Steam')+'  ·  '+modeTitle(state.mode):t('result');
  const bg=byId('compare').dataset.background;
  byId('compare').style.backgroundImage=on && bg ? 'url("'+bg+'")':'';
}

async function preview(trigger) {
  if(!state.filePath || state.mode==='vinyl') return;
  if(rendering) {renderAgain=true; return;}
  if(state.cutout==='ai' && !state.aiModelReady) {
    byId('preview-status').textContent=t('needsModel');
    if(trigger !== 'auto') {
      if(!await askDownloadConfirm()) return;
    } else return;
  }
  const version=previewVersion;
  rendering=true;
  const status=byId('preview-status');
  status.textContent=t('running')+'…';
  try {
    const p={...collectPayload(state.cutout==='ai' && !state.aiModelReady),deploy:'local',
      media_duration:state.mediaInfo.duration,media_fps:state.mediaInfo.fps};
    if(p.media_duration) p.media_duration=Math.max(.1,p.media_duration-Number(p.start||0));
    const {job_id}=await studioRequest('/api/draft',p);
    let job;
    do {
      await new Promise(resolve=>setTimeout(resolve,400));
      job=await studioRequest('/api/job/'+job_id);
      if(version!==previewVersion) return;
    } while(['queued','running'].includes(job.status));
    if(job.status!=='done') throw Error(job.logs.trim().split('\n').filter(l=>!l.startsWith('[退出码')).at(-1)||job.stage);
    if(state.cutout==='ai') state.aiModelReady=true;
    const original=byId('cover-front').firstElementChild.cloneNode(true);
    if(original.tagName==='VIDEO') {
      original.muted=true;
      original.onloadedmetadata=()=>{original.currentTime=Number(p.start||0);};
      original.ontimeupdate=()=>{if(original.currentTime>=Number(p.start||0)+Math.min(3,Number(p.duration||3))) original.currentTime=Number(p.start||0);};
    }
    byId('before').replaceChildren(original);
    const img=new Image();
    img.src='/api/media?job='+job_id+'&file=draft.webp';
    byId('after').replaceChildren(img);
    for(const [left,width] of job.manifest.gaps || []) {
      const gap=document.createElement('span');
      gap.className='cut';
      gap.style.left=left+'%';
      gap.style.width=width+'%';
      byId('after').append(gap);
    }
    byId('compare').dataset.background=job.manifest.profile ? '/api/media?job='+job_id+'&file=profile.webp' : '';
    byId('compare').hidden=false;
    profileView();
    status.textContent='';
  } catch(e) { status.textContent=e.message; }
  finally {
    rendering=false;
    if(renderAgain) {
      renderAgain=false;
      if(byId('auto-preview').checked) preview('auto');
    }
  }
}
function showStats(job,parts) {
  for(const [i,file] of job.manifest.files.entries()) {
    if(file.fps) parts[i]+=' · '+file.fps+' FPS · '+file.colors+' '+t('palette');
  }
}

const settingsSelector='input[id^=opt-],select[id^=opt-],#vinyl-tools input,#vinyl-tools select,#vinyl-tools textarea';
function changed() {
  previewVersion++;
  byId('compare').hidden=true;
  byId('preview-status').textContent='';
  clearTimeout(previewTimer);
  if(byId('auto-preview').checked) previewTimer=setTimeout(()=>preview('auto'),700);
}

async function watchJob(id) {
  const job=await studioRequest('/api/job/'+id);
  if(job.manifest && !['running','queued'].includes(job.status)) renderResult(job);
  else {
    state.jobId=id;
    byId('btn-cancel-job').style.display='inline-flex';
    byId('btn-cancel-job').disabled=false;
    byId('btn-cancel-job').textContent=t('btn_cancel');
    openLogSheet();
    pollJob();
  }
}
let queueTimer;
async function refreshJobs() {
  clearTimeout(queueTimer);
  const {jobs}=await studioRequest('/api/jobs',{});
  const busy=jobs.filter(j=>['queued','running'].includes(j.status));
  byId('task-count').textContent=busy.length || '';
  const list=byId('task-list');
  list.textContent=jobs.length?'':t('empty');
  for(const job of jobs.reverse()) {
    const row=document.createElement('div');
    row.className='studio-row';
    const label=document.createElement('div');
    label.className='grow';
    label.textContent=job.name;
    label.title=job.out_dir;
    const detail=document.createElement('small');
    detail.textContent=t(job.status)+' · '+job.progress+'% · '+t(job.deploy==='local'?'dep_local':job.deploy==='upload'?'dep_upload':'dep_equip');
    if(job.status==='error' && job.over_limit) detail.textContent+=' · '+t('reduce');
    label.append(detail);
    row.append(label);
    const add=(key,fn)=>{
      const btn=document.createElement('button');
      btn.className='btn btn-secondary btn-compact';
      btn.textContent=t(key);
      btn.onclick=async()=>{btn.disabled=true;try{await fn();}catch(e){showToast(e.message);}finally{btn.disabled=false;}};
      row.append(btn);
    };
    add(job.ready?'readyFile':'btn_logs',()=>watchJob(job.id));
    if(['running','queued'].includes(job.status)) {
      add('btn_cancel',async()=>{await studioRequest('/api/job/'+job.id+'/cancel',{});await refreshJobs();});
    } else if(['error','cancelled'].includes(job.status) && job.retryable && !job.over_limit) {
      const key=job.equippable?'equipOnly':job.ready && job.deploy!=='local'?'resume':'retry';
      add(key,async()=>{const r=await studioRequest('/api/retry',{job_id:job.id});await refreshJobs();await watchJob(r.job_id);});
    }
    list.append(row);
  }
  if(busy.length) queueTimer=setTimeout(()=>refreshJobs().catch(e=>showToast(e.message)),1100);
}

async function batchLocal(files) {
  if(!files.length) return;
  const options={...collectPayload(),deploy:'local'};
  const useMask=state.cutout==='ai' && byId('opt-ai-static').checked && state.anim!=='static';
  if(state.mode!=='vinyl' && state.cutout==='ai' && !state.aiModelReady) {
    if(!await askDownloadConfirm()) return;
    options.download_ai_model=true;
  }
  byId('tasks').hidden=false;
  const failed=[];
  for(const file of files) {
    try {
      const resp=await fetch('/api/import-upload?name='+encodeURIComponent(file.name),
        {method:'POST',headers:postHeaders(),body:file});
      const info=await resp.json();
      if(!resp.ok) throw Error(info.error);
      const payload={...options,input_path:info.path};
      if(options.mode!=='vinyl' && useMask) payload.cutout=info.kind==='image'?'ai':'ai-static';
      await studioRequest('/api/build',payload);
    } catch(e) {failed.push(file.name+' · '+e.message);}
    await refreshJobs();
  }
  if(failed.length) showToast(failed.join(' / '));
}

async function initTools() {
  action('tasks-toggle',()=>{byId('tasks').hidden=!byId('tasks').hidden;return refreshJobs();});
  action('batch-btn',()=>byId('batch-files').click());
  byId('batch-files').onchange=async e=>{
    const files=Array.from(e.target.files);
    e.target.value='';
    await batchLocal(files);
  };
  action('copy-player',()=>copyText(byId('player').textContent));
  action('preview-btn',preview);
  byId('profile-preview').onchange=profileView;
  byId('auto-preview').onchange=()=>{ if(!byId('auto-preview').checked) renderAgain=false; changed(); };
  for(const id of ['trim-in','trim-out']) {
    byId(id).oninput=()=>{
      const length=state.mediaInfo.duration;
      const start=Math.min(+byId('trim-in').value,Math.max(0,length-.5));
      const end=Math.min(length,Math.max(start+.5,+byId('trim-out').value));
      byId('opt-start').value=start.toFixed(2);
      byId('opt-duration').value=(end-start).toFixed(2);
      byId('opt-auto-loop').checked=false;
      updateTrim();
      changed();
    };
  }
  document.addEventListener('input',e=>{
    if(!e.target.matches(settingsSelector)) return;
    if(e.target.id.startsWith('v-')) updateRecord();
    if(['opt-start','opt-duration'].includes(e.target.id)) updateTrim();
    changed();
  });
  document.addEventListener('click',e=>{
    if(e.target.closest('.nav-item,.seg-btn,.fx-btn,#btn-reset-focus')) changed();
  });
  byId('slice-viewport').addEventListener('pointerup',changed);
  await refreshJobs();
}
