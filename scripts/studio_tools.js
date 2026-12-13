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
  vinylHint:['支持一键自动上传指南、收藏并装配至「收藏的指南」，也支持本地导出 record.gif 与 player.txt。','Supports one-click Favorite Guide upload & auto-equip, or local record.gif + player.txt export.','ワンクリックでお気に入りガイドへ自動アップロード＆配置、またはローカル保存に対応。','Автозагрузка в «Избранное руководство» или локальный экспорт record.gif и player.txt.'],
  vstyle_clean:['纯净全图','Full cover','フルカバー','Чистый'],
  vstyle_grooves:['黑胶纹路','LP grooves','レコード溝','Бороздки'],
  vstyle_tonearm:['唱针黑胶','Tonearm LP','トーンアーム','Тонарм'],
  vstyle_pulse:['声波光环','Audio halo','音波リング','Неон-волна'],
  qual_title:['画质增强、补帧与调色微调','Upscale, Interpolation & Color Grading','画質強化・補間・色調補正','Апскейл, интерполяция и цветокоррекция'],
  lbl_upscale:['2× 动漫超分','2× Anime Upscale','2× アニメ超解像','2× Аниме-апскейл'],
  up_none:['关闭','Off','オフ','Выкл'],
  up_fast:['2× 快速锐化（离线）','2× Fast Sharpen (Offline)','2× 高速シャープ（オフライン）','2× Быстрое (офлайн)'],
  up_ai:['2× AI 动漫超分（2.4MB）','2× AI Super-Res (2.4MB)','2× AI 超解像（2.4MB）','2× ИИ-апскейл (2.4 МБ)'],
  lbl_dither:['GIF 抖动','GIF Dither','GIF ディザ','Дизеринг GIF'],
  dith_auto:['智能默认','Auto','自動','Авто'],
  dith_none:['无抖动（二次元平涂更净）','None (Clean Cel-Shading)','なし（アニメ塗り向け）','Нет (чистое аниме)'],
  dith_bayer:['Bayer 锐利网格','Bayer Crisp Grid','Bayer シャープ','Bayer сетка'],
  dith_sierra:['Sierra 经典均衡','Sierra Balanced','Sierra 標準','Sierra баланс'],
  dith_floyd:['Floyd 平滑渐变','Floyd Smooth Gradients','Floyd 滑らか','Floyd плавный'],
  sw_smooth_interp:['低帧流畅补帧（≤24 FPS）','Smooth Frame Interpolation (≤24 FPS)','滑らかフレーム補間（≤24 FPS）','Плавная интерполяция (≤24 FPS)'],
  lbl_brightness:['亮度','Brightness','明るさ','Яркость'],
  lbl_contrast:['对比度','Contrast','コントラスト','Контраст'],
  lbl_saturation:['饱和度','Saturation','彩度','Насыщенность'],
  lbl_temperature:['色温','Temperature','色温度','Температура'],
  btn_reset_grade:['重置调色','Reset Color','色調リセット','Сбросить цвет'],
  dl_sr_desc:['本地尚未检测到 realesr-animevideov3.onnx（仅约 2.4 MB）。下载后会缓存到本地目录，后续离线秒用。支持国内 hf-mirror → HuggingFace 自动兜底并校验 SHA256。','realesr-animevideov3.onnx (~2.4 MB) is not downloaded yet. It will be cached locally for offline 2× anime upscaling with SHA256 verification.','realesr-animevideov3.onnx（約 2.4 MB）が未ダウンロードです。取得後はローカル保存されオフラインで利用できます（SHA256 検証済）。','Модель realesr-animevideov3.onnx (~2.4 МБ) не загружена. После загрузки она кэшируется локально с проверкой SHA256.'],
  sr_cancel_toast:['已取消下载，可改用离线「2× 快速锐化」','Download cancelled. You can use offline 2× Fast Sharpen.','キャンセルしました。オフライン 2× 高速シャープも利用できます。','Отменено. Можно выбрать офлайн 2× быстрое.'],
  btn_points_shop:['点数商店试衣间','Points Shop Try-On','ポイントショップ試着室','Примерка фонов Steam'],
  shop_title:['Steam 点数商店背景试衣间','Steam Points Shop Background Try-On','Steam ポイントショップ背景試着室','Примерка фонов Магазина очков Steam'],
  shop_hint:['按游戏名或关键词搜索点数商店动态/静态背景，点「试穿」直接套进工作台预览上身效果','Search Steam Points Shop animated & static backgrounds by game or keyword, and click Try On to preview live.','ゲーム名やキーワードで背景を検索し、「試着」でプレビューに即反映できます。','Ищите анимированные и статичные фоны по игре или слову и примеряйте в один клик.'],
  ph_shop_query:['输入游戏名或关键词（如 赛博朋克 / 樱花 / NieR）','Search game or keyword (e.g. Cyberpunk / Sakura / NieR)','ゲーム名・キーワード（例: Cyberpunk / Sakura / NieR）','Игра или слово (напр. Cyberpunk / Sakura / NieR)'],
  shop_all:['全部','All','すべて','Все'],
  shop_anim:['仅动态','Animated','動画のみ','Аним.'],
  shop_static:['仅静态','Static','静止のみ','Статич.'],
  badge_anim:['动态','Animated','動画','Аним.'],
  badge_static:['静态','Static','静止','Статич.'],
  btn_search:['搜索','Search','検索','Поиск'],
  tag_featured:['热门精选','Featured','人気おすすめ','Популярное'],
  shop_tryon:['试穿','Try On','試着','Примерить'],
  shop_buy:['去商店 ↗','Shop ↗','ストア ↗','Магазин ↗'],
  shop_loading:['正在从 Steam 点数商店加载背景…','Loading backgrounds from Steam Points Shop…','Steam ポイントショップから読み込み中…','Загрузка фонов из Магазина очков Steam…'],
  shop_empty:['未找到匹配的背景，换个游戏名或英文关键词试试','No matching backgrounds found. Try another game or keyword.','一致する背景が見つかりません。別キーワードをお試しください。','Ничего не найдено. Попробуйте другой запрос.'],
  shop_pts:['点数','pts','pt','очк.'],
  shop_trying:['正在试穿','Trying on','試着中','Примерка'],
  lite_no_ai:['当前为无 AI 轻量版（Lite），不含 AI 抠图/超分引擎；可用暗底去黑或 2× 快速锐化，或前往 GitHub 下载完整版','Lite build does not include the AI runtime. Use Auto-Dark / 2× Fast Sharpen, or download the Full build on GitHub.','軽量版（Lite）は AI エンジン非搭載です。暗底除去や 2× 高速シャープを使うか、GitHub の完全版をご利用ください。','Облегчённая сборка (Lite) без ИИ-движка. Используйте Auto-Dark / 2× быстрый апскейл или скачайте полную версию с GitHub.'],
  lite_badge:['Lite 无 AI 版','Lite (No AI)','Lite 軽量版','Lite (без ИИ)'],
  trim:['入点 / 出点','In / out','開始・終了','Начало / конец'],
  draftPreview:['预览成品','Render preview','プレビュー','Просмотр'],
  autoPreview:['自动更新','Auto update','自動更新','Авто'],
  profilePreview:['模拟主页','Profile view','プロフィール','Профиль'],
  result:['合成效果','Composite','合成','Результат'],
  source:['原片','Original','元画像','Оригинал'],
  reduce:['超过 5 MB，建议缩短时长或降低帧率','Over 5 MB. Shorten or reduce FPS.','5 MB 超過。短くするか FPS を下げてください','Более 5 МБ. Уменьшите длину или FPS.'],
  reduce2mb:['超过 2 MB（Steam 指南封面上限），建议缩小尺寸或降低帧率','Over 2 MB Steam Guide limit. Reduce size or FPS.','Steam ガイド上限 2 MB 超過。サイズか FPS を下げてください','Превышен лимит 2 МБ для руководства Steam. Уменьшите размер или FPS.'],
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
  const result = {
    mode:'vinyl',
    input_path:state.filePath,
    deploy:state.deploy || 'local',
    equip_slot:(byId('opt-equip-slot') || {}).value || null,
    reverse:byId('v-reverse').checked,
    vinyl_style:(byId('v-finish') || {}).value || 'clean',
    dither:(byId('opt-dither') || {}).value || 'auto',
    brightness:Number((byId('opt-brightness') || {}).value || 0),
    contrast:Number((byId('opt-contrast') || {}).value || 0),
    saturation:Number((byId('opt-saturation') || {}).value || 0),
    temperature:Number((byId('opt-temperature') || {}).value || 0),
  };
  for(const key of ['size','fps','duration','title','artist','length','lyrics']) {
    result[key] = byId('v-'+key).value.trim();
  }
  return result;
}
function liveGradeFilter() {
  const b = Number((byId('opt-brightness') || {}).value || 0);
  const c = Number((byId('opt-contrast') || {}).value || 0);
  const s = Number((byId('opt-saturation') || {}).value || 0);
  const tp = Number((byId('opt-temperature') || {}).value || 0);
  if (!b && !c && !s && !tp) return '';
  const parts = [];
  if (b) parts.push(`brightness(${(1 + b / 100).toFixed(2)})`);
  if (c) parts.push(`contrast(${(1 + c / 75).toFixed(2)})`);
  if (s) parts.push(`saturate(${Math.max(0, 1 + s / 50).toFixed(2)})`);
  if (tp > 0) parts.push(`sepia(${(tp / 140).toFixed(2)})`);
  if (tp < 0) parts.push(`hue-rotate(${(tp * 0.45).toFixed(1)}deg)`);
  return parts.join(' ');
}
function updateGradeUI() {
  for (const k of ['brightness', 'contrast', 'saturation', 'temperature']) {
    const inp = byId('opt-' + k);
    const out = byId('val-' + k);
    if (inp && out) out.textContent = Number(inp.value) > 0 ? `+${inp.value}` : String(inp.value);
  }
  const flt = liveGradeFilter();
  const slotMedia = document.querySelector('#slice-media-slot img, #slice-media-slot video');
  if (slotMedia) slotMedia.style.filter = flt;
  const discArt = byId('disc')?.firstElementChild;
  if (discArt) discArt.style.filter = flt;
}
function updateRecord() {
  if(state.mode !== 'vinyl') {
    byId('disc').querySelector('video')?.pause();
    return;
  }
  const v = vinylPayload();
  const disc = byId('disc');
  disc.dataset.style = v.vinyl_style || 'clean';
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
    art.style.filter = liveGradeFilter();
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
  if(state.cutout==='ai' && state.aiRuntime===false) {
    byId('preview-status').textContent=t('lite_no_ai');
    return;
  }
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
    if(job.status==='error' && job.over_limit) detail.textContent+=' · '+t(job.manifest?.mode==='vinyl'?'reduce2mb':'reduce');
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
  if(state.mode!=='vinyl' && state.aiRuntime===false && (state.cutout==='ai' || options.upscale==='ai')) {
    showToast(t('lite_no_ai'));
    return;
  }
  if(state.mode!=='vinyl' && state.cutout==='ai' && !state.aiModelReady) {
    if(!await askDownloadConfirm('cutout')) return;
    options.download_ai_model=true;
  }
  if(state.mode!=='vinyl' && options.upscale==='ai' && !state.srModelReady) {
    if(!await askDownloadConfirm('sr')) return;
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

let shopType = 'all', shopLoadedOnce = false;
async function openPointsShopModal() {
  openModal('shop-scrim');
  if (!shopLoadedOnce) {
    shopLoadedOnce = true;
    await searchPointsShop();
  }
}
async function searchPointsShop() {
  const q = (byId('shop-query')?.value || '').trim();
  const status = byId('shop-status');
  const grid = byId('shop-grid');
  if (status) status.textContent = t('shop_loading');
  if (grid) grid.textContent = '';
  try {
    const url = `/api/steam/points-shop/search?q=${encodeURIComponent(q)}&type=${encodeURIComponent(shopType)}&lang=${encodeURIComponent(state.lang || 'zh')}&limit=24`;
    const data = await studioRequest(url);
    const items = data.items || [];
    if (!items.length) {
      if (status) status.textContent = t('shop_empty');
      return;
    }
    if (status) status.textContent = `${items.length} / ${data.total || items.length}`;
    for (const item of items) {
      const card = document.createElement('div');
      card.className = 'shop-card';
      const thumb = document.createElement('div');
      thumb.className = 'shop-thumb';
      const img = document.createElement('img');
      img.loading = 'lazy';
      img.src = (item.thumb_url || '').startsWith('https://')
        ? `/api/steam/points-shop/thumb?url=${encodeURIComponent(item.thumb_url)}`
        : item.thumb_url;
      img.alt = item.title;
      const badge = document.createElement('span');
      badge.className = 'shop-badge' + (item.animated ? ' anim' : '');
      badge.textContent = item.animated ? t('badge_anim') : t('badge_static');
      thumb.append(img, badge);

      const body = document.createElement('div');
      body.className = 'shop-body';
      const ttl = document.createElement('div');
      ttl.className = 'shop-title';
      ttl.textContent = item.title;
      ttl.title = item.title;
      const meta = document.createElement('div');
      meta.className = 'shop-meta';
      const gm = document.createElement('span');
      gm.textContent = item.game_name || '';
      const pts = document.createElement('span');
      pts.textContent = item.point_cost ? `${item.point_cost} ${t('shop_pts')}` : '';
      meta.append(gm, pts);

      const acts = document.createElement('div');
      acts.className = 'shop-actions';
      const tryBtn = document.createElement('button');
      tryBtn.type = 'button';
      tryBtn.className = 'btn btn-primary btn-compact';
      tryBtn.textContent = t('shop_tryon');
      tryBtn.onclick = () => applyPointsShopTryOn(item);
      const buyLink = document.createElement('a');
      buyLink.className = 'btn btn-ghost btn-compact';
      buyLink.href = item.shop_url;
      buyLink.target = '_blank';
      buyLink.rel = 'noopener noreferrer';
      buyLink.textContent = t('shop_buy');
      acts.append(tryBtn, buyLink);

      body.append(ttl, meta, acts);
      card.append(thumb, body);
      grid.append(card);
    }
  } catch (e) {
    if (status) status.textContent = e.message;
  }
}
function applyEditionUI() {
  if (state.aiRuntime !== false) return;
  const aiCutBtn = document.querySelector('#cutout-seg .seg-btn[data-val="ai"]');
  if (aiCutBtn) {
    aiCutBtn.title = t('lite_no_ai');
    aiCutBtn.style.opacity = '0.55';
    if (!aiCutBtn.dataset.liteBound) {
      aiCutBtn.dataset.liteBound = '1';
      aiCutBtn.addEventListener('click', e => {
        if (state.aiRuntime === false) {
          e.stopImmediatePropagation();
          showToast(t('lite_no_ai'));
          const darkBtn = document.querySelector('#cutout-seg .seg-btn[data-val="auto-dark"]');
          if (darkBtn) darkBtn.click();
        }
      }, true);
    }
  }
  const srOpt = document.querySelector('#opt-upscale option[value="ai"]');
  if (srOpt) {
    srOpt.disabled = true;
    const baseTxt = t('up_ai');
    srOpt.textContent = `${baseTxt} · ${t('lite_badge')}`;
  }
}

async function applyPointsShopTryOn(item) {
  closeModal('shop-scrim');
  if (state.cutout === 'none') {
    const targetCut = state.aiRuntime === false ? 'auto-dark' : 'ai';
    const cutBtn = document.querySelector(`#cutout-seg .seg-btn[data-val="${targetCut}"]`);
    if (cutBtn) cutBtn.click();
  }
  const customBtn = document.querySelector('#bg-seg .seg-btn[data-val="custom"]');
  if (customBtn) customBtn.click();
  const inp = byId('opt-bg-custom');
  if (inp) inp.value = item.bg_url;
  const bar = byId('tryon-active-bar');
  if (bar) {
    bar.hidden = false;
    bar.textContent = '';
    const txt = document.createElement('span');
    txt.textContent = `${t('shop_trying')}: ${item.title}${item.point_cost ? ' (' + item.point_cost + ' ' + t('shop_pts') + ')' : ''}`;
    const lnk = document.createElement('a');
    lnk.href = item.shop_url;
    lnk.target = '_blank';
    lnk.rel = 'noopener noreferrer';
    lnk.textContent = t('shop_buy');
    bar.append(txt, lnk);
  }
  changed();
  await loadSteamBgBackdrop();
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
  action('btn-shop-search',searchPointsShop);
  action('btn-reset-grade',()=>{
    for (const k of ['brightness','contrast','saturation','temperature']) {
      const inp = byId('opt-'+k);
      if (inp) inp.value = '0';
    }
    updateGradeUI();
    changed();
  });
  byId('shop-query')?.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); searchPointsShop(); } });
  document.querySelectorAll('#shop-type-seg .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#shop-type-seg .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
      shopType = btn.dataset.val || 'all';
      searchPointsShop();
    });
  });
  document.querySelectorAll('#shop-tags .shop-tag').forEach(tag => {
    tag.addEventListener('click', () => {
      document.querySelectorAll('#shop-tags .shop-tag').forEach(b => b.classList.toggle('active', b === tag));
      if (byId('shop-query')) byId('shop-query').value = tag.dataset.q || '';
      searchPointsShop();
    });
  });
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
    if(['opt-brightness','opt-contrast','opt-saturation','opt-temperature'].includes(e.target.id)) updateGradeUI();
    changed();
  });
  document.addEventListener('change',e=>{
    if(!e.target.matches(settingsSelector)) return;
    if(e.target.id.startsWith('v-')) updateRecord();
    changed();
  });
  document.addEventListener('click',e=>{
    if(e.target.closest('.nav-item,.seg-btn,.fx-btn,#btn-reset-focus')) changed();
  });
  byId('slice-viewport').addEventListener('pointerup',changed);
  updateGradeUI();
  await refreshJobs();
}
