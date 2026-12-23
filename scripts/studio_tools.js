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
  vinylHint:['歌名与歌手将作为 Steam 指南大标题展示，不会重复写入正文；Steam 主页「收藏的指南」会自动折叠描述中的普通换行，上方预览已按 Steam 真实效果 1:1 还原。','Title & artist become the Steam Guide headline (not repeated in description). Preview matches Steam Favorite Guide whitespace folding 1:1.','曲名とアーティストはガイド見出しに表示され本文には重複しません。上のプレビューは Steam の実表示を 1:1 再現します。','Название и исполнитель идут в заголовок руководства (без дублирования в описании). Превью 1:1 соответствует отображению в Steam.'],
  vinyl_sg_header:['收藏的指南','Favorite Guide','お気に入りガイド','Избранное руководство'],
  vinyl_sg_preview_tag:['Steam 主页 1:1 预览','1:1 Steam Profile Preview','Steam 実表示 1:1 プレビュー','1:1 превью профиля Steam'],
  vinyl_sg_creator:['创建者','Created by','作成者','Автор'],
  vinyl_sg_ratings:['☆☆☆☆☆ 0 个评分','☆☆☆☆☆ 0 ratings','☆☆☆☆☆ 0 件の評価','☆☆☆☆☆ 0 оценок'],
  manageGuides:['管理已传指南','Manage Guides','ガイド管理','Управление'],
  guides_title:['管理已上传的 Steam 指南','Manage Uploaded Steam Guides','アップロード済みガイド管理','Управление руководствами Steam'],
  guides_hint:['直接通过网页版 Steam 官方接口删除冗余的黑胶 / 指南并自动取消收藏（解决 Steam 客户端偶发无法删除的问题）','Deletes redundant vinyl/showcase guides via Web Steam & auto-unfavorites (avoids Steam Client delete bugs).','Web 版 Steam 公式 API で不要なガイドを削除しお気に入りも解除します（クライアント側の削除不具合を回避）。','Удаляет лишние руководства напрямую через веб-Steam и снимает избранное (обходит баг клиента Steam).'],
  guides_sync:['从 Steam 拉取全部','Sync from Steam','Steam から全件取得','Загрузить из Steam'],
  guides_open_web:['网页版指南列表 ↗','Open Web Steam ↗','Web 版一覧を開く ↗','Открыть в веб-Steam ↗'],
  guides_loading:['正在读取指南列表…','Loading guides…','読み込み中…','Загрузка списка…'],
  guides_empty:['暂无记录（可点「从 Steam 拉取全部」同步账号内已上传指南）','No local records yet. Click Sync from Steam to load all guides.','履歴なし（「Steam から全件取得」で同期できます）','Нет локальных записей. Нажмите «Загрузить из Steam».'],
  guides_open_item:['网页打开 ↗','Open ↗','開く ↗','Открыть ↗'],
  guides_delete:['删除','Delete','削除','Удалить'],
  guides_deleting:['删除中…','Deleting…','削除中…','Удаление…'],
  guides_deleted:['指南已彻底删除 ✓','Guide deleted ✓','ガイドを削除しました ✓','Руководство удалено ✓'],
  guides_confirm:['确定要从 Steam 永久删除指南「{title}」(#{id}) 并取消收藏吗？此操作不可撤销。','Permanently delete Steam Guide "{title}" (#{id}) and unfavorite it? This cannot be undone.','Steam ガイド「{title}」(#{id}) を完全削除してお気に入り解除しますか？元に戻せません。','Навсегда удалить руководство Steam «{title}» (#{id}) и убрать из избранного? Это необратимо.'],
  guides_count:['共 {n} 条指南','{n} guides','全 {n} 件','Всего: {n}'],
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
  lite_no_ai:['尚未安装 AI 推理引擎（ONNX Runtime ~16 MB），点击「组件」即可在软件内一键下载解锁，或先用暗底去黑 / 2× 快速锐化','AI runtime (ONNX Runtime ~16 MB) is not installed yet. Click Components to download it inside the app, or use Auto-Dark / 2× Fast Sharpen.','AI エンジン（ONNX Runtime 約 16 MB）が未導入です。「コンポーネント」からアプリ内で直接ダウンロードするか、暗底除去／2× 高速シャープをご利用ください。','ИИ-движок (ONNX Runtime ~16 МБ) ещё не установлен. Скачайте его во вкладке «Компоненты» внутри приложения или используйте Auto-Dark / 2× быстрый апскейл.'],
  lite_badge:['需下载引擎','Download runtime','要エンジン導入','Нужен движок'],
  btn_components:['组件','Components','コンポーネント','Компоненты'],
  comp_title:['组件下载中心','Component Manager','コンポーネント管理','Менеджер компонентов'],
  comp_hint:['轻量版按需下载所需引擎与模型，支持国内镜像加速与 SHA256 校验，下载后本地持久缓存','Download required engines and AI models on demand inside the app with mirror acceleration & SHA256 verification.','必要なエンジンや AI モデルをアプリ内でオンデマンド取得（ミラー高速化・SHA256 検証・ローカル保存）。','Скачивайте нужные движки и ИИ-модели прямо внутри приложения с проверкой SHA256 и локальным кэшем.'],
  comp_mirror:['下载源','Mirror','ミラー','Зеркало'],
  mirror_auto:['自动加速（阿里云 → 清华 → 官方）','Auto (Aliyun → Tsinghua → PyPI)','自動（Aliyun → Tsinghua → PyPI）','Авто (Aliyun → Tsinghua → PyPI)'],
  mirror_aliyun:['阿里云镜像（国内推荐）','Aliyun Mirror','Aliyun ミラー','Зеркало Aliyun'],
  mirror_tsinghua:['清华 TUNA 镜像','Tsinghua TUNA','Tsinghua TUNA','Tsinghua TUNA'],
  mirror_pypi:['官方 PyPI','Official PyPI','公式 PyPI','Официальный PyPI'],
  comp_refresh:['刷新状态','Refresh','再読込','Обновить'],
  comp_ffmpeg_name:['FFmpeg 视频与 GIF 引擎','FFmpeg Video & GIF Engine','FFmpeg 動画・GIF エンジン','FFmpeg (видео и GIF)'],
  comp_ffmpeg_desc:['用于解码 MP4/WebM 视频与高画质压缩输出 GIF（检测到系统已有 FFmpeg 时自动复用）','Decodes videos and encodes optimized Steam GIFs (reuses system FFmpeg automatically if present).','動画デコードと高画質 GIF 生成に必須（システム導入済みなら自動利用）。','Декодирование видео и сжатие GIF для Steam (если FFmpeg есть в системе, загрузка не нужна).'],
  comp_playwright_name:['Steam 自动上传与装柜驱动','Steam Auto-Upload Driver (Playwright)','Steam 自動アップロード駆動','Драйвер автозагрузки Steam'],
  comp_playwright_desc:['驱动本机 Edge 实现 Steam 扫码登录后自动免 F12 上传与装进主页槽位（仅本地生成无需下载）','Drives local Edge for Steam QR login, zero-F12 upload, and auto-equip (optional for local-only export).','ローカル Edge 経由での Steam ログイン・自動アップロード・自動配置に必要。','Управление Edge для входа по QR, автозагрузки без F12 и установки в витрину.'],
  comp_onnxruntime_name:['AI 推理引擎（ONNX Runtime）','AI Runtime (ONNX Runtime)','AI 推論エンジン (ONNX Runtime)','ИИ-движок (ONNX Runtime)'],
  comp_onnxruntime_desc:['下载后即可在轻量版中直接解锁「AI 动漫抠图」与「2× AI 动漫超分」，无需重装完整版','Unlocks AI Anime Cutout and 2× AI Super-Resolution directly inside the Lite build without restarting.','軽量版でも AI アニメ切り抜き・2× AI 超解像をその場で有効化できます。','Открывает ИИ-вырезку и 2× ИИ-апскейл прямо в Lite-версии без перезапуска.'],
  comp_ai_cutout_name:['AI 动漫抠图模型（isnet-anime）','AI Anime Cutout Model (isnet-anime)','AI アニメ切り抜きモデル','Модель ИИ-вырезки (isnet-anime)'],
  comp_ai_cutout_desc:['高精度识别二次元角色与发丝轮廓并去除背景（如未装 AI 引擎会自动一并安装）','High-precision anime character matting model (auto-installs ONNX Runtime if missing).','アニメキャラ・髪を高精度に背景透過（未導入時は AI エンジンも自動導入）。','Точная вырезка аниме-персонажей и волос (при необходимости установит ONNX Runtime).'],
  comp_ai_upscale_name:['2× AI 动漫超分模型（RealESR-AnimeVideo-v3）','2× AI Super-Res Model (RealESR-AnimeVideo-v3)','2× AI アニメ超解像モデル','Модель 2× ИИ-апскейла'],
  comp_ai_upscale_desc:['仅 2.4 MB，低清素材一键 2× 锐利放大去锯齿（如未装 AI 引擎会自动一并安装）','Only 2.4 MB — rescues blurry/low-res clips with crisp 2× anime lines.','わずか 2.4 MB で低解像度素材をクッキリ 2× 高画質化。','Всего 2.4 МБ — чёткое 2× увеличение размытых клипов и артов.'],
  comp_src_bundled:['已内置','Bundled','内蔵済','Встроено'],
  comp_src_system:['系统已有','System PATH','システム利用','Из системы'],
  comp_src_downloaded:['已下载','Installed','導入済','Установлено'],
  comp_src_missing:['未安装','Not installed','未導入','Не установлено'],
  comp_btn_download:['一键下载','Download','ダウンロード','Скачать'],
  comp_btn_downloading:['下载中…','Downloading…','取得中…','Загрузка…'],
  comp_btn_ready:['已就绪','Ready','準備完了','Готово'],
  comp_need_prefix:['当前操作需要先下载组件：','This action requires downloading: ','この操作にはコンポーネントが必要です：','Для этого действия нужно скачать: '],
  comp_done_toast:['组件安装完成，功能已立即解锁','Component installed and ready to use','コンポーネントの導入が完了しました','Компонент установлен и готов к работе'],
  upd_title:['软件更新中心','Software Update','ソフトウェア更新','Центр обновлений'],
  upd_hint:['可在轻量版与完整版之间自由选择并在线更新，校验 SHA256 后一键重启替换','Choose Lite or Full edition to update online with SHA256 verification and one-click restart.','軽量版・完全版を自由に選んでオンライン更新（SHA256 検証・ワンクリック再起動）。','Выберите Lite или Full для онлайн-обновления с проверкой SHA256 и перезапуском.'],
  upd_recheck:['重新检查','Check again','再確認','Проверить'],
  upd_checking:['正在检查 GitHub 最新版本…','Checking GitHub for the latest release…','最新リリースを確認中…','Проверка новой версии на GitHub…'],
  upd_check_fail:['检查更新失败，请检查网络或代理设置','Failed to check for updates. Check your network or proxy.','更新の確認に失敗しました。通信環境をご確認ください。','Не удалось проверить обновления. Проверьте сеть или прокси.'],
  upd_latest_ok:['已是最新版本','Up to date','最新バージョンです','Установлена последняя версия'],
  upd_has_new:['发现新版本','New version available','新バージョンあり','Доступно обновление'],
  upd_cur_tag:['当前','Current','現在','Текущая'],
  upd_pick_edition:['选择要更新 / 切换的版本','Choose edition to download / switch','更新・切替するエディションを選択','Выберите редакцию для загрузки / перехода'],
  upd_ed_lite_name:['按需轻量版 (Lite)','Lite On-Demand','軽量版 (Lite)','Лёгкая (Lite)'],
  upd_ed_lite_desc:['体积超小（远小于 100 MB），FFmpeg / 自动上传 / AI 引擎在软件内按需下载','Ultra-slim (< 40 MB); downloads FFmpeg, Playwright, and AI runtime on demand inside the app.','超軽量（40 MB 未満）。必要コンポーネントはアプリ内で随時取得。','Сверхлёгкая (< 40 МБ); FFmpeg, Playwright и ИИ загружаются по мере надобности.'],
  upd_ed_full_name:['离线完整版 (Full)','Full Offline','完全版 (Full)','Полная (Full)'],
  upd_ed_full_desc:['已内置 FFmpeg + Steam 自动上传驱动 + ONNX Runtime，离线开箱即用','Pre-bundles FFmpeg, Playwright, and ONNX Runtime out of the box.','FFmpeg・Playwright・ONNX Runtime をすべて同梱。','Включает FFmpeg, Playwright и ONNX Runtime из коробки.'],
  upd_mirror_auto:['自动加速（gh-proxy → ghfast → GitHub）','Auto (gh-proxy → ghfast → GitHub)','自動（gh-proxy → ghfast → GitHub）','Авто (gh-proxy → ghfast → GitHub)'],
  upd_mirror_gh:['GitHub 直连','GitHub Direct','GitHub 直接','Прямо с GitHub'],
  upd_skip:['暂不更新','Skip this version','この版をスキップ','Пропустить версию'],
  upd_skipped_toast:['已忽略该版本提醒，随时可在左下角版本号处手动更新','Update reminder dismissed. You can update anytime from the version button.','通知を非表示にしました。左下のバージョン表示からいつでも更新できます。','Уведомление скрыто. Обновиться можно в любое время через кнопку версии.'],
  upd_open_gh:['GitHub ↗','GitHub ↗','GitHub ↗','GitHub ↗'],
  upd_download_btn:['下载并更新','Download Update','ダウンロードして更新','Скачать обновление'],
  upd_switch_btn:['下载并切换版本','Download & Switch','ダウンロードして切替','Скачать и перейти'],
  upd_redownload_btn:['重新下载此版本','Re-download','再ダウンロード','Скачать снова'],
  upd_downloading:['正在下载并校验…','Downloading & verifying…','ダウンロード・検証中…','Загрузка и проверка…'],
  upd_apply_btn:['立即重启并应用','Restart & Apply','再起動して適用','Перезапустить и применить'],
  upd_ready_replace:['SHA256 校验通过！点击「立即重启并应用」即可自动替换并启动新版本。','SHA256 verified! Click Restart & Apply to swap and relaunch automatically.','SHA256 検証完了！「再起動して適用」で自動更新・再起動します。','SHA256 проверен! Нажмите «Перезапустить и применить» для замены и запуска.'],
  upd_ready_manual:['SHA256 校验通过！新版本 .exe 已下载完毕，可点击「打开文件夹」直接运行或替换。','SHA256 verified! The new .exe is ready — click Open Folder to run or copy it.','SHA256 検証完了！フォルダを開いて新版 .exe を実行・置換できます。','SHA256 проверен! Новый .exe скачан — откройте папку для запуска или замены.'],
  upd_restarting:['正在应用新版本并重启，完成后将自动刷新页面…','Applying update and restarting… This page will reload automatically.','更新を適用して再起動中…完了後に自動で再読み込みします。','Применение обновления и перезапуск… Страница обновится автоматически.'],
  upd_restart_timeout:['等待新版本重启超时，请手动双击新版 .exe 启动（或点击「打开文件夹」查看缓存与日志 last_update.log）。','Timed out waiting for restart. Please launch the updated .exe manually (or click Open Folder to inspect last_update.log).','再起動の待機がタイムアウトしました。新版 .exe を手動で起動するか、フォルダを開いて last_update.log をご確認ください。','Истекло время ожидания перезапуска. Запустите обновлённый .exe вручную или откройте папку (last_update.log).'],
  upd_source_hint:['源码模式：可下载新版 Windows .exe，或执行 pip install -U steam-showcase-studio','Source mode: download the Windows .exe or run pip install -U steam-showcase-studio','ソース実行中：Windows .exe 取得または pip install -U steam-showcase-studio','Режим исходников: скачайте .exe или выполните pip install -U steam-showcase-studio'],
  anim_hint_guide:['指南展柜走 Steam 官方指南接口（editguide），动态单格上限 ≤2MB；静态输出无损 PNG','Guide Showcase uses Steam official editguide (file_type=9, ≤2MB per panel).','ガイドショーケースは公式 editguide（上限 2MB／枚）を使用します。','Витрина руководств использует официальный editguide (≤2 МБ на панель).'],
  warn_workshop_web:['Steam 已在服务端封堵网页创意工坊（480/0）上传，强传会误存为艺术作品；本模式仅支持「仅本地生成」导出 5 格切片。','Valve patched web Workshop (480/0) uploads via wg_hmac (they default to Artwork). Workshop mode is local-export only.','Steam の仕様変更により Web からのワークショップ偽装アップロード（480/0）は無効です。ローカル出力のみ対応します。','Steam закрыл веб-загрузку мастерской (480/0) через wg_hmac. Доступен только локальный экспорт.'],
  warn_screenshot_gif:['Steam 已在服务端封堵网页动图截图（file_type=5），强传会误入艺术作品/精选；双联动图请改选「艺术作品展柜」，真截图展柜请切「静态展柜」。','Valve patched web animated screenshot (file_type=5) uploads via wg_hmac. Use Artwork Showcase for 506+100 animated GIFs, or Static mode for real Steam Screenshots.','Steam の仕様変更により動画 GIF のスクリーンショット偽装はアートワーク扱いになります。動画はアートワーク、真のスクリーンショットは静止画をご利用ください。','Steam заблокировал веб-загрузку GIF как скриншотов (file_type=5). Для GIF выберите «Иллюстрации», для скриншотов — статический режим.'],
  info_screenshot_static:['静态图将自动导入本机 Steam 截图库（userdata/760），随后在 Steam 客户端「查看 → 截图」点击上传即可 100% 装进截图展柜。','Static images will be imported directly into your local Steam Screenshot Library — click Upload in Steam (View → Screenshots) to equip cleanly.','静止画はローカル Steam スクリーンショット庫へ自動登録されます。Steam「表示 → スクリーンショット」からアップロードして配置してください。','Статичные изображения будут добавлены в локальную библиотеку Steam — откройте «Вид → Скриншоты» в Steam и нажмите «Загрузить».'],
  info_guide_official:['指南展柜已切换为 Steam 官方指南创建页（editguide，≤2MB），自动创建 4 篇公开指南并装配到「我的指南」。','Guide Showcase uploads 4 real Steam Guides via official editguide (≤2MB) and auto-equips My Guides Showcase.','公式 editguide（≤2MB）で 4 件の公開ガイドを作成し、「マイガイド」へ自動配置します。','Создаёт 4 настоящих руководства через официальный editguide (≤2 МБ) и устанавливает в «Мои руководства».'],
  btn_switch_artwork:['改用艺术作品展柜','Use Artwork Showcase','アートワークへ切替','Перейти в Иллюстрации'],
  btn_switch_static:['切到静态展柜','Switch to Static','静止画へ切替','Статический режим'],
  ss_import_done:['已导入本机 Steam 截图库（请在 Steam 客户端点击上传）','Imported to Local Steam Screenshots (Upload in Steam Client)','Steam ライブラリへ登録済（Steam でアップロード）','Добавлено в скриншоты Steam (загрузите в клиенте)'],
  btn_open_ss_dir:['打开 Steam 截图目录','Open Steam Screenshots','Steam フォルダを開く','Папка скриншотов Steam'],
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
  queueAhead:['前方任务','Jobs ahead','先行タスク','Задач впереди'],
  queueDrafts:['其中预览','Previews','うちプレビュー','Из них предпросмотров'],
  cancelPreview:['取消预览','Cancel preview','プレビューを中止','Отменить просмотр'],
  previousPreview:['等待上次预览结束','Waiting for previous preview','前のプレビューの終了を待機中','Ожидание предыдущего просмотра'],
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
const VINYL_PROGRESS_BAR = '━━●━━━━━━━━━━━━━━━━━━━━━━━';
function formatVinylGuideTitle(title, artist) {
  const t = (title || '').trim();
  const a = (artist || '').trim();
  if (t && a) return `${t} - ${a}`;
  return t || a || '♫';
}
function formatVinylDescription(lyrics, length) {
  const dur = (length || '').trim() || '03:30';
  const sp = '\u2800';
  const lines = String(lyrics || '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  lines.push(VINYL_PROGRESS_BAR);
  lines.push(`◄◄${sp}❚❚${sp}►►${sp.repeat(3)}00:00 / ${dur}${sp.repeat(2)}♪`);
  return lines.join('\n');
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
  const titleEl = byId('player-title');
  const authorEl = byId('player-author');
  const descEl = byId('player-desc');
  const guideTitle = formatVinylGuideTitle(v.title, v.artist);
  const descText = formatVinylDescription(v.lyrics, v.length);
  const nick = (state.steam && (state.steam.persona_name || state.steam.account_name)) || 'Steam';
  if (titleEl) titleEl.textContent = guideTitle;
  if (authorEl) authorEl.textContent = `${t('vinyl_sg_creator')} - ${nick}`;
  if (descEl) descEl.textContent = descText;
}

async function openGuidesModal() {
  openModal('guides-scrim');
  await loadSteamGuides(false);
}

async function loadSteamGuides(remote = false) {
  const statusEl = byId('guides-status');
  const listEl = byId('guides-list');
  const syncBtn = byId('btn-guides-sync');
  if (statusEl) statusEl.textContent = t('guides_loading');
  if (syncBtn) syncBtn.disabled = true;
  try {
    const res = await fetch('/api/steam/guides' + (remote ? '?remote=1' : ''));
    const data = await res.json();
    const items = Array.isArray(data.items) ? data.items : [];
    renderSteamGuides(items);
    if (!res.ok && data.error) {
      if (statusEl) statusEl.textContent = data.error;
      showToast(data.error);
    } else if (statusEl) {
      statusEl.textContent = items.length ? t('guides_count').replace('{n}', String(items.length)) : '';
    }
  } catch (e) {
    if (statusEl) statusEl.textContent = e.message;
    if (listEl && !listEl.children.length) listEl.textContent = t('guides_empty');
  } finally {
    if (syncBtn) syncBtn.disabled = false;
  }
}

function renderSteamGuides(items) {
  const listEl = byId('guides-list');
  if (!listEl) return;
  listEl.textContent = '';
  if (!items.length) {
    const empty = document.createElement('div');
    empty.className = 'block-hint';
    empty.style.padding = '16px 4px';
    empty.textContent = t('guides_empty');
    listEl.appendChild(empty);
    return;
  }
  for (const item of items) {
    const row = document.createElement('div');
    row.className = 'guide-item';

    if (item.thumb_url && item.thumb_url.startsWith('/api/')) {
      const img = document.createElement('img');
      img.className = 'guide-thumb';
      img.src = item.thumb_url;
      img.alt = '';
      row.appendChild(img);
    } else {
      const ph = document.createElement('div');
      ph.className = 'guide-thumb';
      ph.textContent = item.mode === 'vinyl' ? '♫' : '▤';
      row.appendChild(ph);
    }

    const meta = document.createElement('div');
    meta.className = 'guide-meta';
    const ttl = document.createElement('div');
    ttl.className = 'guide-title';
    ttl.textContent = item.title || ('Guide #' + item.id);
    const sub = document.createElement('div');
    sub.className = 'guide-sub';
    sub.textContent = `#${item.id} · ${item.mode === 'vinyl' ? t('mode_vinyl') : 'Steam Guide'}`;
    meta.append(ttl, sub);
    row.appendChild(meta);

    const acts = document.createElement('div');
    acts.className = 'guide-actions';
    const openLink = document.createElement('a');
    openLink.className = 'btn btn-ghost btn-compact';
    openLink.href = item.url || ('https://steamcommunity.com/sharedfiles/filedetails/?id=' + item.id);
    openLink.target = '_blank';
    openLink.rel = 'noopener noreferrer';
    openLink.textContent = t('guides_open_item');

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn btn-compact btn-danger-ghost';
    delBtn.textContent = t('guides_delete');
    delBtn.onclick = () => deleteSteamGuideItem(item, row, delBtn);

    acts.append(openLink, delBtn);
    row.appendChild(acts);
    listEl.appendChild(row);
  }
}

async function deleteSteamGuideItem(item, rowEl, btnEl) {
  const msg = t('guides_confirm')
    .replace('{title}', item.title || ('Guide #' + item.id))
    .replace('{id}', String(item.id));
  if (!window.confirm(msg)) return;
  btnEl.disabled = true;
  btnEl.textContent = t('guides_deleting');
  try {
    await studioRequest('/api/steam/guides/delete', { id: String(item.id), appid: String(item.appid || '753') });
    rowEl.remove();
    const listEl = byId('guides-list');
    const remain = listEl ? listEl.querySelectorAll('.guide-item').length : 0;
    const statusEl = byId('guides-status');
    if (statusEl) statusEl.textContent = remain ? t('guides_count').replace('{n}', String(remain)) : '';
    if (!remain) renderSteamGuides([]);
    showToast(t('guides_deleted'));
  } catch (e) {
    btnEl.disabled = false;
    btnEl.textContent = t('guides_delete');
    showToast(e.message);
  }
}

function jobStatusText(job) {
  if(job.status!=='queued') return job.stage || t(job.status);
  let label=t('queued');
  if(job.ahead) label+=' · '+t('queueAhead')+' '+job.ahead;
  if(job.previews_ahead) label+=' · '+t('queueDrafts')+' '+job.previews_ahead;
  return label;
}

let previewVersion=0, previewTimer, renderingVersion=null, nextPreview=null, previewJob=null;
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
  clearTimeout(previewTimer);
  if(renderingVersion!==null) {
    if(renderingVersion!==previewVersion) nextPreview=trigger==='auto'?'auto':'manual';
    return;
  }
  const needFfmpeg = state.anim!=='static' || (state.mediaInfo && state.mediaInfo.kind==='video');
  if(needFfmpeg && state.ffmpeg===false) {
    byId('preview-status').textContent=t('comp_need_prefix')+t('comp_ffmpeg_name');
    if(trigger !== 'auto') ensureComponentReady('ffmpeg');
    return;
  }
  if(state.cutout==='ai' && state.aiRuntime===false) {
    byId('preview-status').textContent=t('lite_no_ai');
    if(trigger !== 'auto') ensureComponentReady('onnxruntime');
    return;
  }
  if(state.cutout==='ai' && !state.aiModelReady) {
    byId('preview-status').textContent=t('needsModel');
    if(trigger !== 'auto') {
      if(!await askDownloadConfirm()) return;
    } else return;
  }
  const version=previewVersion;
  renderingVersion=version;
  const status=byId('preview-status');
  status.textContent=t('running')+'…';
  try {
    const p={...collectPayload(state.cutout==='ai' && !state.aiModelReady),deploy:'local',
      media_duration:state.mediaInfo.duration,media_fps:state.mediaInfo.fps};
    if(p.media_duration) p.media_duration=Math.max(.1,p.media_duration-Number(p.start||0));
    const {job_id}=await studioRequest('/api/draft',p);
    previewJob=job_id;
    const cancel=byId('cancel-preview');
    cancel.hidden=false;
    cancel.disabled=false;
    let job;
    // Keep tracking an obsolete render until it stops occupying the shared worker.
    // A changed setting only replaces the pending request, never the running one.
    do {
      await new Promise(resolve=>setTimeout(resolve,400));
      job=await studioRequest('/api/job/'+job_id);
      const label=jobStatusText(job)+' · '+(job.progress ?? 0)+'%';
      status.textContent=version===previewVersion ? label : t('previousPreview')+' · '+label;
    } while(['queued','running'].includes(job.status));
    if(version!==previewVersion) { status.textContent=''; return; }
    if(job.status==='cancelled') { status.textContent=t('cancelled'); return; }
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
  } catch(e) { status.textContent=version===previewVersion ? e.message : ''; }
  finally {
    renderingVersion=null;
    previewJob=null;
    byId('cancel-preview').hidden=true;
    const pending=nextPreview;
    nextPreview=null;
    if(pending==='manual' || (pending==='auto' && byId('auto-preview').checked)) preview(pending);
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
  nextPreview=null;
  byId('compare').hidden=true;
  byId('preview-status').textContent=renderingVersion===null ? '' : t('previousPreview');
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
    if(job.status==='error' && job.over_limit) detail.textContent+=' · '+t((job.manifest?.mode==='vinyl'||job.manifest?.mode==='guide')?'reduce2mb':'reduce');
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
  if((state.mode==='vinyl' || state.anim!=='static') && state.ffmpeg===false) {
    ensureComponentReady('ffmpeg');
    return;
  }
  if(state.mode!=='vinyl' && state.aiRuntime===false && (state.cutout==='ai' || options.upscale==='ai')) {
    ensureComponentReady('onnxruntime');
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
const compTasks = {};
let compFocusId = null;

function updateCompBadge() {
  const dot = byId('comp-dot');
  if (dot) dot.hidden = state.ffmpeg !== false;
}

function applyCompStatePayload(data) {
  if (Array.isArray(data.components)) state.components = data.components;
  if (typeof data.ai_runtime === 'boolean') state.aiRuntime = data.ai_runtime;
  if (typeof data.playwright === 'boolean') state.playwright = data.playwright;
  if (typeof data.ffmpeg === 'boolean') state.ffmpeg = data.ffmpeg;
  if (typeof data.ai_model === 'boolean') state.aiModelReady = data.ai_model;
  if (typeof data.sr_model === 'boolean') state.srModelReady = data.sr_model;
  if (Array.isArray(data.components)) {
    for (const c of data.components) {
      if (c.id === 'ffmpeg') state.ffmpeg = Boolean(c.installed);
      if (c.id === 'playwright') state.playwright = Boolean(c.installed);
      if (c.id === 'onnxruntime') state.aiRuntime = Boolean(c.installed);
      if (c.id === 'ai_cutout') state.aiModelReady = Boolean(c.installed);
      if (c.id === 'ai_upscale') state.srModelReady = Boolean(c.installed);
    }
  }
  updateCompBadge();
  applyEditionUI();
}

function renderComponentsList(focusId = compFocusId) {
  const box = byId('comp-list');
  if (!box) return;
  box.textContent = '';
  const items = state.components && state.components.length ? state.components : [];
  for (const item of items) {
    const cid = item.id;
    const task = compTasks[cid];
    const running = Boolean(task && task.status === 'running');
    const card = document.createElement('div');
    card.className = 'comp-card';
    card.dataset.comp = cid;
    if (focusId && focusId === cid && !item.installed) card.dataset.focus = '1';

    const row = document.createElement('div');
    row.className = 'comp-row';

    const info = document.createElement('div');
    info.className = 'comp-info';
    const nameEl = document.createElement('div');
    nameEl.className = 'comp-name';
    const nameTxt = document.createElement('span');
    nameTxt.textContent = t(`comp_${cid}_name`);
    const szEl = document.createElement('span');
    szEl.className = 'comp-size';
    szEl.textContent = `~${item.download_mb} MB`;
    const pill = document.createElement('span');
    pill.className = 'comp-pill ' + (item.installed ? 'ok' : 'miss');
    pill.textContent = t(`comp_src_${item.source || (item.installed ? 'downloaded' : 'missing')}`);
    nameEl.append(nameTxt, szEl, pill);

    const descEl = document.createElement('div');
    descEl.className = 'comp-desc';
    descEl.textContent = t(`comp_${cid}_desc`);
    info.append(nameEl, descEl);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = item.installed ? 'btn btn-secondary btn-compact' : 'btn btn-primary btn-compact';
    btn.disabled = item.installed || running;
    btn.textContent = item.installed ? t('comp_btn_ready') : (running ? t('comp_btn_downloading') : t('comp_btn_download'));
    btn.onclick = () => installComponentUI(cid);

    row.append(info, btn);
    card.append(row);

    if (task && (running || task.status === 'error')) {
      const prog = document.createElement('div');
      prog.className = 'comp-prog';
      const bar = document.createElement('div');
      bar.className = 'comp-bar';
      const fill = document.createElement('i');
      fill.style.width = `${Math.max(2, Math.min(100, Number(task.progress || 0)))}%`;
      bar.append(fill);
      const msg = document.createElement('div');
      msg.className = 'comp-msg';
      msg.textContent = task.error || task.message || '';
      prog.append(bar, msg);
      card.append(prog);
    }
    box.append(card);
  }
}

async function refreshComponents(focusId = compFocusId) {
  compFocusId = focusId || null;
  try {
    const data = await studioRequest('/api/components');
    applyCompStatePayload(data);
    for (const active of (data.active_tasks || [])) {
      compTasks[active.component] = active;
      pollComponentTask(active.component, active.id);
    }
    renderComponentsList(compFocusId);
  } catch (e) {
    showToast(e.message);
  }
}

async function openComponentsModal(focusId = null) {
  compFocusId = focusId;
  openModal('comp-scrim');
  renderComponentsList(focusId);
  await refreshComponents(focusId);
}

function ensureComponentReady(compId) {
  showToast(`${t('comp_need_prefix')}${t(`comp_${compId}_name`)}`);
  openComponentsModal(compId);
  return false;
}

async function pollComponentTask(compId, taskId) {
  try {
    const data = await studioRequest(`/api/components/task?id=${encodeURIComponent(taskId)}`);
    const task = data.task;
    compTasks[compId] = task;
    if (task.status === 'running') {
      renderComponentsList(compFocusId);
      setTimeout(() => pollComponentTask(compId, taskId), 450);
      return;
    }
    applyCompStatePayload(data);
    if (task.status === 'done') {
      delete compTasks[compId];
      showToast(`${t(`comp_${compId}_name`)} · ${t('comp_done_toast')}`);
    } else if (task.status === 'error') {
      showToast(task.error || t('error'));
    }
    renderComponentsList(compFocusId);
  } catch (e) {
    if (compTasks[compId]) compTasks[compId].status = 'error';
    renderComponentsList(compFocusId);
  }
}

async function installComponentUI(compId) {
  const mirror = (byId('comp-mirror') || {}).value || 'auto';
  compTasks[compId] = { component: compId, status: 'running', progress: 2, message: t('comp_btn_downloading') };
  renderComponentsList(compFocusId);
  try {
    const res = await studioRequest('/api/components/install', { component: compId, mirror });
    compTasks[compId] = res.task || compTasks[compId];
    renderComponentsList(compFocusId);
    pollComponentTask(compId, res.task_id);
  } catch (e) {
    compTasks[compId] = { component: compId, status: 'error', progress: 0, error: e.message };
    renderComponentsList(compFocusId);
    showToast(e.message);
  }
}

function applyEditionUI() {
  const aiCutBtn = document.querySelector('#cutout-seg .seg-btn[data-val="ai"]');
  const srOpt = document.querySelector('#opt-upscale option[value="ai"]');
  if (state.aiRuntime === false) {
    if (aiCutBtn) {
      aiCutBtn.title = t('lite_no_ai');
      aiCutBtn.style.opacity = '0.58';
      if (!aiCutBtn.dataset.liteBound) {
        aiCutBtn.dataset.liteBound = '1';
        aiCutBtn.addEventListener('click', e => {
          if (state.aiRuntime === false) {
            e.stopImmediatePropagation();
            showToast(t('lite_no_ai'));
            const darkBtn = document.querySelector('#cutout-seg .seg-btn[data-val="auto-dark"]');
            if (darkBtn) darkBtn.click();
            openComponentsModal('onnxruntime');
          }
        }, true);
      }
    }
    if (srOpt) {
      srOpt.disabled = true;
      srOpt.textContent = `${t('up_ai')} · ${t('lite_badge')}`;
    }
  } else {
    if (aiCutBtn) {
      aiCutBtn.title = '';
      aiCutBtn.style.opacity = '';
    }
    if (srOpt) {
      srOpt.disabled = false;
      srOpt.textContent = t('up_ai');
    }
  }
  if (byId('comp-scrim')?.classList.contains('open')) renderComponentsList(compFocusId);
  if (byId('update-scrim')?.classList.contains('open')) renderUpdateModal();
  if (typeof syncDeployAvailability === 'function') syncDeployAvailability();
}

function syncDeployAvailability() {
  const notice = byId('deploy-mode-notice');
  const nText = byId('deploy-mode-notice-text');
  const nActs = byId('deploy-mode-notice-acts');
  const animHint = byId('anim-hint');
  if (animHint && state.mode !== 'vinyl') {
    animHint.textContent = state.anim === 'static'
      ? t('anim_hint_st')
      : (state.mode === 'guide' ? t('anim_hint_guide') : t('anim_hint_dyn'));
  }

  const blockUpload = state.mode === 'workshop' || (state.mode === 'screenshot' && state.anim !== 'static');
  document.querySelectorAll('#deploy-seg .seg-btn').forEach(btn => {
    const isUp = btn.dataset.val !== 'local';
    btn.disabled = blockUpload && isUp;
    btn.style.opacity = (blockUpload && isUp) ? '0.45' : '';
  });
  if (blockUpload && state.deploy !== 'local') {
    const localBtn = document.querySelector('#deploy-seg .seg-btn[data-val="local"]');
    if (localBtn) localBtn.click();
  }

  if (!notice || !nText || !nActs) return;
  nActs.textContent = '';
  notice.classList.remove('info');

  if (state.mode === 'workshop') {
    notice.hidden = false;
    nText.textContent = t('warn_workshop_web');
  } else if (state.mode === 'screenshot' && state.anim !== 'static') {
    notice.hidden = false;
    nText.textContent = t('warn_screenshot_gif');
    const bArt = document.createElement('button');
    bArt.type = 'button';
    bArt.className = 'btn btn-secondary btn-compact';
    bArt.textContent = t('btn_switch_artwork');
    bArt.onclick = () => selectMode('artwork');
    const bSt = document.createElement('button');
    bSt.type = 'button';
    bSt.className = 'btn btn-secondary btn-compact';
    bSt.textContent = t('btn_switch_static');
    bSt.onclick = () => document.querySelector('#anim-seg .seg-btn[data-val="static"]')?.click();
    nActs.append(bArt, bSt);
  } else if (state.mode === 'screenshot' && state.anim === 'static') {
    notice.hidden = false;
    notice.classList.add('info');
    nText.textContent = t('info_screenshot_static');
  } else if (state.mode === 'guide') {
    notice.hidden = false;
    notice.classList.add('info');
    nText.textContent = t('info_guide_official');
  } else {
    notice.hidden = true;
  }
}

let updSelectedEdition = null;
let updTask = null;
let updChecking = false;

function selectUpdateEdition(ed) {
  updSelectedEdition = ed === 'full' ? 'full' : 'lite';
  if (updTask && updTask.status !== 'running' && updTask.edition !== updSelectedEdition) {
    updTask = null;
  }
  renderUpdateModal();
}

function renderUpdateModal() {
  const curEd = state.bundledEdition || (state.aiRuntime === false ? 'lite' : 'full');
  if (!updSelectedEdition) updSelectedEdition = curEd;

  const u = state.updateInfo || {};
  const assets = u.assets || {};
  const sumEl = byId('upd-ver-summary');
  if (sumEl) {
    sumEl.textContent = '';
    const curBadge = document.createElement('span');
    curBadge.textContent = `v${state.version || u.current_version || '?'} (${curEd === 'lite' ? 'Lite' : 'Full'})`;
    const pill = document.createElement('span');
    if (updChecking) {
      pill.className = 'comp-pill';
      pill.textContent = t('upd_checking');
    } else if (u.checked && u.available) {
      pill.className = 'comp-pill miss';
      pill.textContent = `${t('upd_has_new')} ${u.latest_tag || ('v' + u.latest_version)}`;
    } else if (u.checked) {
      pill.className = 'comp-pill ok';
      pill.textContent = `${t('upd_latest_ok')} (${u.latest_tag || ('v' + u.latest_version)})`;
    } else {
      pill.className = 'comp-pill';
      pill.textContent = t('upd_check_fail');
    }
    sumEl.append(curBadge, pill);
  }

  const notesEl = byId('upd-notes');
  if (notesEl) {
    const rawNotes = (u.notes || '').trim();
    notesEl.hidden = !rawNotes;
    notesEl.textContent = rawNotes;
  }

  for (const ed of ['lite', 'full']) {
    const card = byId(`upd-ed-${ed}`);
    if (card) card.classList.toggle('active', updSelectedEdition === ed);
    const szEl = byId(`upd-ed-${ed}-size`);
    if (szEl) {
      const mb = assets[ed] && assets[ed].size_mb;
      const curTag = ed === curEd ? ` · ${t('upd_cur_tag')}` : '';
      szEl.textContent = (mb ? `${mb} MB` : (ed === 'lite' ? '~27 MB' : '~122 MB')) + curTag;
    }
  }

  const modeNote = byId('upd-mode-note');
  if (modeNote) {
    modeNote.textContent = state.canSelfUpdate ? '' : t('upd_source_hint');
  }

  const ghLink = byId('upd-gh-link');
  if (ghLink && u.release_url) ghLink.href = u.release_url;

  const skipBtn = byId('btn-upd-skip');
  if (skipBtn) skipBtn.hidden = !(u.checked && u.available);

  const running = Boolean(updTask && updTask.status === 'running');
  const doneRes = updTask && updTask.status === 'done' && updTask.edition === updSelectedEdition ? updTask.result : null;
  const progWrap = byId('upd-prog-wrap');
  const progBar = byId('upd-prog-bar');
  const progMsg = byId('upd-prog-msg');
  if (progWrap && progBar && progMsg) {
    if (updTask) {
      progWrap.hidden = false;
      progBar.style.width = `${Math.max(2, Math.min(100, Number(updTask.progress || 0)))}%`;
      if (doneRes) {
        progMsg.textContent = doneRes.can_replace ? t('upd_ready_replace') : t('upd_ready_manual');
      } else {
        progMsg.textContent = updTask.error || updTask.message || '';
      }
    } else {
      progWrap.hidden = true;
    }
  }

  const dlBtn = byId('btn-upd-download');
  const applyBtn = byId('btn-upd-apply');
  const dirBtn = byId('btn-upd-open-dir');
  if (dlBtn) {
    dlBtn.disabled = running || updChecking || !u.checked || !assets[updSelectedEdition];
    dlBtn.hidden = Boolean(doneRes && doneRes.can_replace);
    if (running) dlBtn.textContent = t('upd_downloading');
    else if (u.available) dlBtn.textContent = t('upd_download_btn');
    else if (updSelectedEdition !== curEd) dlBtn.textContent = t('upd_switch_btn');
    else dlBtn.textContent = t('upd_redownload_btn');
  }
  if (applyBtn) {
    applyBtn.hidden = !(doneRes && doneRes.can_replace);
    applyBtn.disabled = running;
  }
  if (dirBtn) {
    dirBtn.hidden = !(doneRes && doneRes.dir);
  }
}

async function refreshUpdateModal(force = true) {
  updChecking = true;
  renderUpdateModal();
  try {
    const data = await studioRequest(`/api/update-check?force=${force ? '1' : '0'}`);
    state.updateInfo = data;
    if (data.bundled_edition) state.bundledEdition = data.bundled_edition;
    if (typeof data.can_self_update === 'boolean') state.canSelfUpdate = data.can_self_update;
    renderUpdatePill();
  } catch (e) {
    showToast(e.message);
  } finally {
    updChecking = false;
    renderUpdateModal();
  }
}

async function openUpdateModal(forceCheck = false) {
  updSelectedEdition = state.bundledEdition || (state.aiRuntime === false ? 'lite' : 'full');
  openModal('update-scrim');
  renderUpdateModal();
  if (forceCheck || !state.updateInfo || !state.updateInfo.checked) {
    await refreshUpdateModal(true);
  }
}

function skipCurrentUpdate() {
  const u = state.updateInfo || {};
  const ver = u.latest_tag || (u.latest_version ? 'v' + u.latest_version : '');
  if (ver) {
    try { localStorage.setItem('studio_skipped_version', ver); } catch (_) {}
  }
  renderUpdatePill();
  closeModal('update-scrim');
  showToast(t('upd_skipped_toast'));
}

async function pollUpdateTask(taskId) {
  try {
    const data = await studioRequest(`/api/update/task?id=${encodeURIComponent(taskId)}`);
    updTask = data.task;
    renderUpdateModal();
    if (updTask.status === 'running') {
      setTimeout(() => pollUpdateTask(taskId), 450);
    } else if (updTask.status === 'error') {
      showToast(updTask.error || t('error'));
    }
  } catch (e) {
    if (updTask) updTask.status = 'error';
    renderUpdateModal();
  }
}

async function startUpdateDownload() {
  const ed = updSelectedEdition || state.bundledEdition || 'lite';
  const mirror = (byId('upd-mirror') || {}).value || 'auto';
  updTask = { edition: ed, status: 'running', progress: 2, message: t('upd_downloading') };
  renderUpdateModal();
  try {
    const res = await studioRequest('/api/update/download', { edition: ed, mirror });
    updTask = res.task || updTask;
    renderUpdateModal();
    pollUpdateTask(res.task_id);
  } catch (e) {
    updTask = { edition: ed, status: 'error', progress: 0, error: e.message };
    renderUpdateModal();
    showToast(e.message);
  }
}

async function openUpdateDir() {
  const dir = updTask && updTask.result && updTask.result.dir;
  if (!dir) return;
  try {
    await studioRequest('/api/open-path', { path: dir });
  } catch (e) {
    showToast(e.message);
  }
}

function waitForRestartReload(expectedVersion) {
  const prevBoot = state.bootId || '';
  const startedAt = Date.now();
  let attempts = 0;
  const maxAttempts = 45;
  const tick = async () => {
    attempts++;
    const elapsed = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
    const msgEl = byId('upd-prog-msg');
    if (msgEl) msgEl.textContent = `${t('upd_restarting')} (${elapsed}s)`;
    try {
      const r = await fetch('/api/init', { cache: 'no-store' });
      if (r.ok) {
        const d = await r.json();
        const bootChanged = Boolean(d.boot_id && prevBoot && d.boot_id !== prevBoot);
        const verMatched = Boolean(expectedVersion && d.version === expectedVersion && d.version !== state.version);
        if (bootChanged || verMatched || (!prevBoot && attempts >= 3)) {
          location.reload();
          return;
        }
      }
    } catch (_) {}
    if (attempts < maxAttempts) {
      setTimeout(tick, 1000);
    } else {
      if (msgEl) msgEl.textContent = t('upd_restart_timeout');
      const applyBtn = byId('btn-upd-apply');
      if (applyBtn) applyBtn.disabled = false;
      const dirBtn = byId('btn-upd-open-dir');
      if (dirBtn) dirBtn.hidden = false;
    }
  };
  setTimeout(tick, 1500);
}

async function applyDownloadedUpdate() {
  if (!updTask || updTask.status !== 'done' || !updTask.id) return;
  const applyBtn = byId('btn-upd-apply');
  if (applyBtn) applyBtn.disabled = true;
  try {
    const targetVer = updTask.result && updTask.result.version;
    await studioRequest('/api/update/apply', { task_id: updTask.id });
    if (byId('upd-prog-msg')) byId('upd-prog-msg').textContent = t('upd_restarting');
    showToast(t('upd_restarting'));
    waitForRestartReload(targetVer);
  } catch (e) {
    if (applyBtn) applyBtn.disabled = false;
    showToast(e.message);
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
  action('copy-player',()=>{ const v = vinylPayload(); return copyText(formatVinylDescription(v.lyrics, v.length)); });
  action('btn-manage-guides',openGuidesModal);
  action('btn-guides-sync',()=>loadSteamGuides(true));
  action('preview-btn',preview);
  action('cancel-preview',async()=>{
    const id=previewJob;
    if(!id) return;
    clearTimeout(previewTimer);
    nextPreview=null;
    byId('cancel-preview').disabled=true;
    try {
      await studioRequest('/api/job/'+id+'/cancel',{});
    } catch(e) {
      if(previewJob===id) {
        byId('cancel-preview').disabled=false;
        throw e;
      }
    }
  });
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
  byId('auto-preview').onchange=()=>{
    if(byId('auto-preview').checked) changed();
    else {
      clearTimeout(previewTimer);
      if(nextPreview==='auto') nextPreview=null;
    }
  };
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
