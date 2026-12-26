// English (2026-12-13): no semicolons; a sentence and what follows from it are joined by a comma, a fix starts a second
// sentence (Apple's own one-line messages read that way; the owner's rule for English copy).
const messages = {
  settings: ['AutoPlay', 'AutoPlay'], close: ['关闭', 'Close'], done: ['完成', 'Done'],
  commonTab: ['常用', 'General'], displayTab: ['显示', 'Display'], supportTab: ['连接', 'Connection'], settingsNav: ['设置分类', 'Settings categories'],
  appearance: ['外观', 'Appearance'], frameSettings: ['画质', 'Picture'],
  navigation: ['导航', 'Navigation'], carLocation: ['使用车辆定位', 'Use car location'], datum: ['坐标系', 'Coordinate system'], datumAuto: ['自动', 'Automatic'],
  locationOnDenied: ['车机浏览器未允许使用位置，车辆定位未开启', 'The car browser didn’t allow location, so car location is off'], locationDenied: ['车机浏览器未允许本页使用位置', 'The car browser did not allow this page to use location'],
  locationOnUnavailable: ['暂时无法获取车辆位置，车辆定位未开启', 'No position from the car right now, so car location is off'],
  locationReconnecting: ['车辆定位已开启，正在重新连接 CarPlay', 'Car location is on, reconnecting CarPlay'],
  locationFail: ['无法连接盒子，车辆定位未更改', 'Couldn’t reach the box, so car location is unchanged'],
  boxLink: ['AutoPlay 设置', 'AutoPlay settings'],
  playerSettings: ['AutoPlay', 'AutoPlay'], language: ['语言', 'Language'],
  waiting: ['等待 iPhone', 'Waiting for iPhone'],
  connecting: ['正在连接盒子', 'Connecting to box'], reconnecting: ['正在重新连接', 'Reconnecting'],
  // 2026-12-27: the first minute of every start is the box starting and the car joining its Wi-Fi (status.ts).
  startingHint: ['盒子正在启动，或车机尚未连上 AutoPlay 热点。', 'The box is starting, or the car isn’t on the AutoPlay hotspot yet.'],
  reconnectingHint: ['无法连接盒子，请检查盒子电源和 AutoPlay 热点。', 'Can’t reach the box. Check its power and the AutoPlay hotspot.'],
  waited: ['已等待 ', 'Waited '], minutesUnit: [' 分钟', ' min'],
  // What the box says about the wait (waiting.ts, 2026-12-27). {name}: the iPhone's.
  call: ['连接 iPhone', 'Connect iPhone'], addPhone: ['添加 iPhone', 'Add iPhone'],
  callingHint: ['正在连接「{name}」。', 'Connecting to “{name}”.'],
  joiningHint: ['「{name}」正在加入 AutoPlay 热点。', '“{name}” is joining the AutoPlay hotspot.'],
  absentHint: ['没有找到「{name}」，请确认它的蓝牙已打开。', '“{name}” isn’t answering. Check that its Bluetooth is on.'],
  absentAllHint: ['没有找到已添加的 iPhone，请确认蓝牙已打开。', 'None of the added iPhones is answering. Check that Bluetooth is on.'],
  refusedHint: ['「{name}」没有接受连接，请解锁后再试。', '“{name}” didn’t accept the connection. Unlock it and try again.'],
  wifiHint: ['「{name}」没有加入 AutoPlay 热点，请打开它的无线局域网。', '“{name}” didn’t join the AutoPlay hotspot. Turn on its Wi-Fi.'],
  unpairedHint: ['「{name}」已不再与盒子配对，请重新添加。', '“{name}” is no longer paired with the box. Add it again.'],
  ended: ['CarPlay 已断开', 'CarPlay is disconnected'],
  noPhone: ['尚未添加 iPhone', 'No iPhone added yet'],
  bluetoothHint: ['盒子的蓝牙正在启动。', 'Bluetooth on the box is starting.'],
  noBluetooth: ['盒子的蓝牙未启动', 'Bluetooth on the box isn’t working'],
  noBluetoothHint: ['盒子正在重试，也可以重启盒子。', 'The box keeps trying. You can also restart it.'],
  noIdentity: ['缺少 CarPlay 认证文件', 'CarPlay identity files are missing'],
  noIdentityHint: ['按「AI 安装说明」放置后将自动开始工作。', 'Add them as the AI install guide describes. The box then starts by itself.'],
  badIdentity: ['CarPlay 认证文件无法使用', 'The CarPlay identity files can’t be used'],
  badIdentityHint: ['请按「AI 安装说明」重新放置。', 'Add them again as the AI install guide describes.'],
  updating: ['正在升级 AutoPlay', 'Updating AutoPlay'], updatingHint: ['升级完成后，CarPlay 会自动恢复。', 'CarPlay comes back when the update is done.'],
  restarting: ['AutoPlay 正在重新启动', 'AutoPlay is restarting'],
  updateAvailable: ['有新版本', 'Update available'],
  hot: ['盒子过热，正在降速，画面可能卡顿，请移至阴凉处', 'The box is hot and running slower, so the picture may stutter. Move it out of the sun'],
  // Said once in a browser, after its first CarPlay picture: nothing else on the page leads there.
  tipPanel: ['点 CarPlay 主屏幕上的「AutoPlay」图标，可以打开设置', 'Tap the AutoPlay icon on the CarPlay home screen to open settings'],
  starting: ['正在准备画面', 'Preparing picture'],
  renegotiating: ['正在调整画面', 'Adjusting picture'],
  // No token: the page asks the box for it when it opens (boot.ts, receiver-access.json) and did not get it. Until
  // 1.4.3 this told the driver to tap a button the box page does not have (1.5.0).
  // 2026-12-13: the title says what the owner can understand (it was 「未取得盒子的访问许可」, the page's own term)
  access: ['无法连接盒子', 'Can’t reach the box'], accessHint: ['请检查盒子电源和 AutoPlay 热点，然后重新载入。', 'Check the box’s power and the AutoPlay hotspot, then reload.'],
  // 2026-12-13: the hint said to reload the page and gave no way to (HIG Writing: give a button, not a description).
  reload: ['重新载入', 'Reload'],
  apply: ['应用并重连', 'Apply and reconnect'], applyNow: ['应用', 'Apply'],
  advanced: ['画质与兼容', 'Quality and compatibility'],
  nightMode: ['夜间模式', 'Night mode'], nightSchedule: ['日落到日出', 'Sunset to sunrise'], nightSystem: ['跟随系统', 'System'], nightDay: ['始终白天', 'Always day'], nightNight: ['始终夜间', 'Always night'],
  latency: ['解码延迟', 'Decode delay'],
  debugHud: ['显示调试信息', 'Show debug info'],
  compatDisplay: ['兼容显示', 'Compatible display'],
  ui: ['CarPlay 内容大小', 'Content size'],
  fps: ['帧率', 'Frame rate'], codec: ['视频编码', 'Video codec'], codecAuto: ['自动', 'Automatic'], standard: ['标准', 'Standard'], large: ['大', 'Large'], small: ['小', 'Small'],
  loading: ['正在读取…', 'Loading…'], applying: ['正在应用…', 'Applying…'], applied: ['已保存，正在重新连接 CarPlay', 'Saved, reconnecting CarPlay'],
  deferred: ['下次连接 iPhone 时生效。', 'Takes effect at the next connection.'],
  nextSession: ['新画质下次连接 iPhone 时生效。', 'The new quality takes effect on the next iPhone connection.'],
  fpsLowered: ['车机无法流畅解码 60 帧，已改为 30 帧', 'This car can’t decode 60 fps smoothly, switched to 30 fps'],
  adjusting: ['正在调整画面', 'Adjusting picture'],
  recoveringNotice: ['正在重新连接，触控已暂停', 'Reconnecting, touch is paused'],
  loadFail: ['无法载入设置，请检查与盒子的连接。', 'Couldn’t load settings. Check the connection to the box.'],
  applyFail: ['无法连接盒子，设置未应用', 'Couldn’t reach the box, settings not applied'],
  autoFail: ['无法自动调整画面尺寸', 'Couldn’t adjust the picture size'],
  diagnostics: ['连接与兼容性', 'Connection and compatibility'], browserCheck: ['兼容性检测', 'Compatibility check'],
  decoding: ['解码能力', 'Decoding'], decodingOk: ['可用', 'Available'], decodingInsecure: ['需要 HTTPS', 'Needs HTTPS'],
  decodingMissing: ['不支持', 'Not supported'], picture: ['当前画面', 'Picture'], unsupported: ['此浏览器不支持视频解码，请更新车辆软件', 'This browser can’t decode video. Update the car software'],
  insecure: ['不是安全连接，请用盒子的 https:// 地址打开本页', 'Not a secure connection. Open this page at the box’s https:// address'],
  // A value that is not there yet (2026-12-13): one word for every row; 「当前画面」 said 「尚无画面」, 「解码延迟」 a dash.
  none: ['无', 'None'],
  hevcAuto: ['此车机不支持 H.265 解码，已改用 H.264', 'This car doesn’t support H.265 decoding, switched to H.264'],
  hevcManual: ['此车机不支持 H.265 解码，请将视频编码改为「自动」', 'This car can’t decode H.265. Set the video codec to Automatic'],
  decodeFail: ['画面解码出错，正在重新获取', 'Decoding failed, asking for a new picture'],
  cancel: ['取消', 'Cancel'],
} as const;
export type Key = keyof typeof messages;
/** The language chosen in 「语言」; until one is chosen, the car browser's own (1.6.0, Apple's settings guidance: detect
 *  what can be detected - it was 简体中文 for every car). Chinese for a zh browser or one that names none, else English.
 *  Storage can be blocked or throw in a car browser (private mode, cleared site data): then the browser's, for the page. */
export function defaultLanguage(asked: string): 'zh' | 'en' { return !asked || asked.toLowerCase().startsWith('zh') ? 'zh' : 'en'; }
function savedLanguage(): 'zh' | 'en' {
  try { const saved = localStorage.getItem('f50-language'); if (saved === 'en' || saved === 'zh') return saved; } catch { /* the browser's */ }
  try { return defaultLanguage(navigator.languages?.[0] ?? navigator.language ?? ''); } catch { return 'zh'; }
}
export let language: 'zh' | 'en' = savedLanguage();
export function t(key: Key, name?: string): string {
  const text = messages[key][language === 'zh' ? 0 : 1];
  return name === undefined ? text : text.replace('{name}', () => name);
}
export function setLanguage(value: string): void {
  language = value === 'en' ? 'en' : 'zh';
  try { localStorage.setItem('f50-language', language); } catch { /* Kept for this page only. */ }
  document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en';
  document.querySelectorAll<HTMLElement>('[data-i18n]').forEach(e => { e.textContent = t(e.dataset.i18n as Key); });
  // Buttons that are a symbol alone (1.6.0: the panel's close) carry their name for a screen reader.
  document.querySelectorAll<HTMLElement>('[data-i18n-label]').forEach(e => { e.setAttribute('aria-label', t(e.dataset.i18nLabel as Key)); });
}
