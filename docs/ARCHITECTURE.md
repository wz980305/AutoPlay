# 架构

本文描述 1.3.0 的实际形态（1.0.0 起在车上跑通）和已经定下来的目标形态；两者不同的地方标出来。2026-10-26 写成，之后按各版修订：DNSPod 路线（1.0.0）、声音默认全走蓝牙（1.1.0）、页内选项表与确认屏（1.2.0）、声音只剩蓝牙一种、画布不持有焦点、uci 11 键（1.3.0）。依据：《F50 车机浏览器 CarPlay 技术路径》§三、《硬件视角审查》§2.3、§四、《界面审查》§五、审计笔记 `viewer_ui_audit.md` §12。

## 1. 拓扑

```
 iPhone
  ├─① 蓝牙 iAP2：配对、MFi 认证、交出热点名/密码/信道 ─────────▶ F50 (hci0, 私有 BlueZ)
  ├─② 5 GHz Wi-Fi (ch149, WPA2)：AirPlay RTSP:7000、H.264 / H.265 视频流（无音频流） ─▶ F50 (wlan0, 100.96.0.1)
  │     ◀──────────────── HID 触摸、iAP2 控制隧道 ──────────────────── F50
  └─④ 特斯拉蓝牙：音乐、导航播报、通话、Siri、方向盘按键（原生） ──────▶ 车机

 F50（OpenWrt 25.12 / mu300-linux，5.4 内核；热点 100.96.0.1/24；5G SIM 给车机上网和证书续期）
  └─③ HTTPS/WSS :18443：H.264 / H.265 原样转发（二进制帧）、状态 ─────────────▶ 车机浏览器（WebCodecs → canvas）
        ◀──────────── WSS 文本帧：触摸、按键、显示设置 ───────────────── 车机浏览器
```

拓扑是硬件定死的（技术路径 §一第 2 条）：SC2355 同一时间只能开一个 Wi-Fi 接口，所以 F50 只能当热点，车机和 iPhone 都连它；F50 不能同时连别的热点。F50 没有 USB 主机，有线 CarPlay 不可能。

地址：局域网 100.96.0.1/24（CGNAT 段；特斯拉浏览器拒绝 192.168/10/172.16，用域名也不行）。车机打开的地址是 `https://<自己的域名>/`（DuckDNS 或 DNSPod 托管的域名；1.6.8 起不带端口；1.6.9 起域名指向 AutoPlay 自己的地址 100.96.0.2，盒子的 nft 把它的 443 转给投屏页的 18443，`tesla_openwrt.page_rules`，ADR-24），由盒子上的 dnsmasq 以 `address=/<名>/100.96.0.2` 本地应答（443 转发没装上时仍是 100.96.0.1，地址带端口）（OpenWrt 的 DNS 重绑定保护会丢弃上游返回的 100.64/10 地址，所以必须本地应答）。

## 2. 进程与端口（1.3.0）

```
procd
 └─ /etc/init.d/autoplay (S99)  →  python3 /opt/autoplay/supervisor_openwrt.py     守护（supervision.py：分组件重启、退避、降级态）；
      │                                                                             设置页 :18080（含 /status.json）；诊断；升级检查；特斯拉常驻应答；DuckDNS / DNSPod 证书；状态模型
      ├─ BluetoothManager → python3 board_zte_f50.py                                 F50 蓝牙：dbus-daemon(私有总线) + btattach(/dev/ttyBT0) + bluetoothd(/opt/autoplay-bluez)
      │                                                                             芯片一出现就上电（启动后 30 秒内每 0.25 秒看一次，2026-12-22），失败按 10/20/40 秒重试，之后每 60 秒；原因词进 status.json 的 bluetooth 域
      ├─ ReceiverManager → python3 run-receiver.py → java (Temurin 21, -Xmx384m, AppCDS, ExitOnOOM)   接收端（PlayPort 分叉）
      │     ├─ mDNS _airplay._tcp                                                   iPhone 发现
      │     ├─ :7000  AirPlay RTSP（配对、/info、SETUP）+ 视频 TCP 流 + 音频 UDP     ← iPhone
      │     ├─ :18443 HTTPS 静态页 + WSS /ws + JSON API（/api/display 也是存活探测）  ← 车机浏览器；连接打 DSCP AF41
      │     ├─ bt-bridge（python3, dbus-next）                                        每次邀请 iPhone 时起一个，走 iAP2 RFCOMM；失败时打印 reason=<词>
      │     └─ phone-presence.py                                                    无会话时每 2 秒 fork 一次做 ARP 探测，在线文件只在变化时写（硬件审查 H5 要改常驻）
      └─ logread -f                                                                  看 dnsmasq 查询，常驻应答车机的联网检测（tesla 域）
 mu300 底座：hostapd、dnsmasq(:53/:67)、netifd、uhttpd(LuCI :80)、mobile-data、thermal-guard、mu300-cpu、mu300-power…
 AutoPlay 工具：/etc/init.d/autoplay-tune (S98)、/etc/init.d/autoplay-measure (S99)   见 tools/f50/
```

| 端口 | 协议 | 谁用 | 备注 |
|---|---|---|---|
| 7000/tcp | AirPlay RTSP + 事件 | iPhone → F50 | 视频流和 HID 事件在 RTSP 协商出的连接上 |
| 动态 udp | RTP 音频、RTCP | iPhone → F50 | |
| 5353/udp | mDNS | iPhone ↔ F50 | 热点必须放行组播，不开客户端隔离 |
| 18443/tcp | HTTPS + WSS | 车机 → F50 | 投屏页、`/ws`、`/api/display`、`receiver-access.json`（仅本页令牌，仍写在 `web/dist/`，挪进 tmpfs 是待办）；端口可配（uci `viewer_port`） |
| 443/tcp（100.96.0.2） | → 18443 | 车机 → F50 | 1.6.9：只对 AutoPlay 自己的地址 100.96.0.2（AutoPlay 运行时加上、停止时去掉，80 端口一直用来应答特斯拉的联网检测）、只对从 LAN 进来的连接，nft 转到投屏页的端口；域名在盒子上解析到这个地址，车机打开 `https://<域名>/`、地址栏不显示端口。路由器的 100.96.0.1 保持 OpenWrt 原样：uhttpd（LuCI）的 80 和 443 都没动。1.6.8 转的是 100.96.0.1 的 443，一个地址两种意思，1.6.9 改掉。这个地址和转发规则只有 AutoPlay 知道：LAN 接口被重新拉起（重启网络、改 LAN 设置）会连同网桥一起清掉地址，守护每 10 秒看一次并补回（`OfflineChecks.keep`，2026-11-22 审查）。 |
| 18080/tcp | HTTP | 手机 → F50 | 设置页（iPhone、蓝牙、证书、更新、出厂重置）和 `/status.json`；明文、无认证，有 Host 白名单和 `X-Frame-Options: DENY`（见 SECURITY） |
| 80/tcp | HTTP | 车机、手机 → F50 | LuCI（概览 + 网络 / iPhone / 自有地址 / 更新四个标签）；`100.96.0.2` 别名上的 80 转到设置页，并应答车机的联网检测 |
| 53/67 | DNS/DHCP | 车机、iPhone | dnsmasq；`address=` 把域名指到 100.96.0.1 |

目标形态（硬件审查 §四路线 B，WP2）：一个静态链接的守护进程 `autoplayd` 接管全部 Python 的职责（守护、蓝牙拉起、iAP2 桥、在线探测、状态通道、设置 API、升级、特斯拉/DuckDNS），JVM 保留为协议引擎；再以协议对等验证为门槛评估 Rust 原生引擎（`engine=jvm|native`）。端口收敛为 18443（投屏页 + API）、一个常驻状态页、LuCI 80。0.1.0 已经把 Python 侧的职责切成了 `supervision.py` 里的几个类和 `status_model.py` 的一份状态，这就是 `autoplayd` 要冻结的接口。

## 3. 数据流（一帧视频）

```
iPhone 编码 H.264 ─TCP─▶ JVM airplay-screen 线程：读 128B 头 + 包体 → ChaCha20-Poly1305 解密 → 长度前缀改 Annex B
   → Wire.videoFrame（11B 头，含盒子发出的时刻 + NALU）→ 每个页面一个队列（LagGate：落后 >~300ms 就丢帧，等关键帧）
   → Ktor WebSocket 二进制帧 → Netty TLS → wlan0 ─▶ 浏览器 ws.ts → protocol.ts 解包 → video.ts：VideoDecoder.decode
   → VideoFrame → canvas 2d（alpha:false, desynchronized，和窗口的设备像素一样大，2026-12-15）→ 车机屏幕
触摸：pointer 事件 → 按画面归一化坐标 → WSS 文本 JSON → JVM → HID 报文 → ChaCha 加密 → iPhone 事件连接
音频：接收端不声明任何音频格式（1.3.0 起固定，ADR-16），iPhone 不建立音频流，音乐、导航播报、通话、Siri
   全部直接走特斯拉蓝牙，WSS 上没有音频，页面没有 Web Audio（1.1.0–1.2.0 的 carplay 备选模式已删除）
车辆定位（1.4.0，可选，默认关，docs/LOCATION.md）：navigator.geolocation 每秒一次 → WSS 文本 JSON → CarLocation
   （判新鲜、去跳点、可选 GCJ-02→WGS-84）→ Iap2LocationReporter → Wi-Fi iAP2 隧道 0xFFFB $GPGGA/$GPRMC → iPhone
```

F50 不解码、不转码，只解密、重封装、再加密。每帧在 JVM 里约 8 次内存拷贝、2 次加解密（硬件审查 H4）；所有网络中断落在 CPU0（H3）。这两条决定了 `tools/f50/harden.sh` 里 RPS、CPU0 空闲状态和 A76 限频的取舍。

## 4. 页面与设置页共用的状态模型

上游原状（0.1.0 之前）：投屏页只有 waiting / starting / live / reconnecting / error 五种显示状态，设置页靠横幅拼凑；蓝牙、认证、过热、升级中、被占用、重协商这些状态要么没有、要么显示成别的东西（界面审查 §一）。这是两套界面问题的共同根因，所以先定状态模型，再改界面。

### 4.1 投屏页状态（`viewer_ui_audit.md` §12）

| 状态 | 触发 | 显示 | 驾驶者能做什么 |
|---|---|---|---|
| `checking` | 页面启动 | 黑底 + 小字眉标 | — |
| `unsupported` | 浏览器检测失败 | 大字标题 + 白话说缺什么（"缺少 H.264 视频解码"）+ 按车型建议 + 折叠的技术详情 | 看详情 |
| `needs-access` | 没有令牌（页面打开时没能从盒子取到 `receiver-access.json`） | 「无法连接盒子」+ 检查盒子电源与热点。每隔几秒自己再取一次，取到就继续（2026-12-27） | 重新载入 |
| `connecting-box` | 首次 `connecting` | 「正在连接盒子」 | — |
| `box-unreachable` | `closed` 且无画面 >3 秒 | 第一分钟写盒子正在启动或者车机尚未连上热点，之后写要检查的事和已等待几分钟（2026-12-27 以前从第 3 秒起就叫人检查） | — |
| `waiting-iphone` | `hello/session sessionActive:false` | 「等待 iPhone」，下面一行是盒子知道的原因（§4.1 乙），没有可说的就不写 | 连接 iPhone、添加 iPhone、设置 |
| `starting` | `sessionActive:true`、首帧前 | "iPhone 已连接，正在接收画面…" | — |
| `renegotiating` | 显示设置变更 / 自动适配 | 上一帧调暗 + "正在按新窗口重新连接 CarPlay（约 5 秒）" | — |
| `live` | 首帧解码 | 画面；非全屏时一条细状态栏（状态点、夜间标记） | CarPlay |
| `recovering` | 链路断开（`reset(hold)` / `wake`），前提是断开时屏幕上有画面 | 保留画面 + 40% 遮罩 + 居中常驻「正在重新连接，触控已暂停」，最多 8 秒（只算页面醒着的时间），之后换成「正在重新连接」和要检查的事。2026-12-22 以前每次重试失败都把 8 秒重新算起，盒子不回来就一直压着最后一帧 | 等待 |
| `paused-by-box` | LagGate 关闸 | 状态栏小标签"画面暂停（车机变慢）" | — |
| `busy` | 另一个页面在用（需服务端新消息） | "另一块屏幕正在显示 CarPlay" + 接管 | 接管 |
| `box-restarting` | 盒子断开前说了再见（`bye`） | 「正在升级 AutoPlay」或者「AutoPlay 正在重新启动」，升级 5 分钟、重启 1 分钟后仍没有回来就当作 `box-unreachable`（2026-12-27） | — |
| `overheating` | 状态文件的 `slowed` | 一条胶囊，说盒子过热、正在降速，10 分钟内只说一次（2026-12-27） | — |
| `error` | `{title, action, detail}` | 标题 + 动作 ≥22px，64px 按钮，详情折叠 | 重试 / 关闭 |
| `night`（修饰） | 「夜间模式」此刻的结果（日落到日出 / 跟随系统 / 始终白天 / 始终夜间；1.6.4 以前第一项是定时 18:30–06:30，见 ADR-23） | CarPlay 的深浅色随之切换（`docs/TESLA.md` §5）；1.5.0 起等待画面、设置面板和盒子设置页也分日间、夜间两套颜色（§4.3），画面四周和画面上的提示始终深色 | 设置里切换 |

链路是否还在，看盒子有没有说话：盒子在每条链路上每 0.2 秒发一个 `mark`，有没有 CarPlay 都发。页面在前台、链路开着而 8 秒什么都没收到，就换一条新的（2026-12-22 以前只有显示着 CarPlay 的页面检查，停在 `waiting-iphone` 的页面要等浏览器自己的 TCP 检查，45 秒以上）。`scripts/check-link.mjs` 在真实浏览器里让一台假盒子断电、不回来、又回来，核对这几种情况。

0.1.0 已实现的：`recovering`（保留画面 + 遮罩 + 常驻提示）、`renegotiating`、`live-muted`（整宽底部解锁条，只在 AudioContext 挂起且确实收到页面要播的流时显示）、`connecting-box`/`box-unreachable`/`waiting-iphone`/`starting` 的提示语由 `src/status.ts` 按状态派生（含已等待秒数、盒子失联时隐藏"添加 iPhone"）、`unsupported` 的驾驶者可读双语检测页。2026-12-27 起有 `box-restarting`、`overheating` 和 `waiting-iphone` 的原因。还没有的：`busy`、`paused-by-box` 的显示。`mic-blocked` 在特斯拉专属形态下不存在（不提供麦克风）。

### 4.1 甲 开着的页面和盒子的版本（1.6.7）

车机会把一个标签页留好几天，盒子升级后它还是旧页面（2026-11-15 的行车记录：1.6.5 的盒子，页面是 1.4.x 或更早的）。每次和盒子的连接打开（第一次、断开后重连、冻结后换新连接），页面用 `fetch('./index.html', {cache: 'no-store'})` 重新读一次自己的入口：

- 里面没有本页入口脚本的名字（发布构建的脚本名带哈希，每个版本不同；`boot.ts` 把自己的文件名记在 `window.playportEntry`），或者内容和本页第一次读到的不同 → 重新载入一次（`fresh.ts` 的 `PageWatch`）。
- 同一份 `index.html` 只为它载入一次（`sessionStorage` 里记下它的指纹），所以一直对不上的页面不会循环；设置面板开着时等它关上；读不到（盒子没应答）就什么也不做，下次连接打开时再问。
- 接收端给 `assets/` 以外的页面文件加 `Cache-Control: no-cache`，重新载入拿到的一定是盒子上现在的文件。
- 日志里是 `ev=12 newer=1`。CarPlay 会话不受影响：新页面要的是同样的画面尺寸。

### 4.1 乙 没有 CarPlay 的时候（2026-12-27，ADR-30）

- 请谁：页面打开、切回、从冻结中醒来或者有人点「连接 iPhone」时发 `{"type":"invite"}`（点的带 `tapped`）。接收端的 `CallRound` 据此开始或者延长一轮，轮流邀请每一部已添加的 iPhone，上次用的先请两次，最后一次触发之后 3 分钟结束。没有页面时只在开机后请上次用的那部。会话因为没有页面被放开以后，离开热点满 2 分钟又回来的 iPhone 被请一次（`ReturnWatch`，1.8.6，ADR-31 第 1 点），页面打开时 CarPlay 已经连着。
- 说什么：接收端每 2 秒看一次 `status.json`（蓝牙、认证文件、过热、升级）和找手机的脚本写的 `phone-presence.json`（已添加的 iPhone 和名字），合成 `BoxNote`，变化时作为 `box` 消息发给每个页面，`hello` 里带着当时的那一份。字段有 `phones`、`step`（`calling`、`joining`）、`phone`（名字）、`why`（`absent`、`refused`、`wifi`、`unpaired`）、`lacks`（`identity`、`identity-unusable`、`bluetooth`、`bluetooth-failed`）、`ended`、`hot`、`update`，没有内容的不写。旧版本的盒子不发，页面和以前一样。页面怎样把它变成标题、一行说明和三行按钮在 `src/waiting.ts`。
- 断开：盒子设置页写 `/var/run/autoplay/release-request.json`（`release.py`），接收端结束会话，请求有效期间不邀请也不接受。车主断开的没有期限，配对时的有 180 秒。`pairing-request.json` 里给了某部 iPhone 就结束这个请求。
- 页面先于盒子：`src/keep.ts` 在页面开着 12 秒后登记 `public/sw.js` 并交给它这一页用到的文件。以后打开时先问盒子，2.5 秒没有回答就用留着的那一份。只在有效证书的地址上可用。令牌另外存在 `localStorage`，盒子恢复出厂设置后旧令牌被拒绝（1008），页面自己取新的。
- 记录：`viewer stats` 里 `ev=11 first=1` 的 `downMs` 是从打开页面到连上盒子的时间，`kept=1` 表示页面由浏览器留着的那一份管着。`ev=18` 是等到了 CarPlay，`ev=19` 是没有等到就离开，两者都带 `waitMs`、`phones` 和 `why`（0 无，1 不在，2 没有接受，3 没有加入热点，4 不再配对，5 缺认证文件，6 认证文件不能用，7 蓝牙正在启动，8 蓝牙没有起来，9 已断开）。

`scripts/check-wait.mjs` 在真实浏览器里对着一台假盒子核对这些，`InvitationsTest` 用真的接收端核对邀请的顺序和页面收到的话。

### 4.2 盒子状态通道（STATUS-MODEL，已实现）

设置页、LuCI 概览和（下一步）投屏页读同一份状态，而不是各自拼。实现：`box/scripts/onecloud/status_model.py`（`Status`），由 `supervisor_openwrt.py` 填充，只在变化时写到 `/var/run/autoplay/status.json`（tmpfs），设置页在 `/status.json` 转发；`phone` 域的原因词来自 `/var/run/autoplay/receiver.log` 里 bt-bridge 的 `reason=<词>` 行。完整的域、状态、原因词和页面文案见 `box/docs/STATUS-MODEL.md`，这里只给形状：

```
{ "updated": <epoch>, "mode": "openwrt", "ssid": …, "home": "http://100.96.0.1:18080/", "entries": [...], "name": …,
  "bluetooth":   {"state": "starting|on|failed",                       "reason": "powering|adapter-not-powered|controller-timeout|hci-lost|…", "since": …},
  "wifi":        {"state": "up|waiting",                               "reason": …, "since": …, "ssid": …, "channel": 149, "address": "100.96.0.1"},
  "uplink":      {"state": "online|offline|unknown",                   "reason": …, "since": …},
  "identity":    {"state": "provided|missing|unusable",                "reason": "files-missing|files-unusable|null", "since": …},
  "phone":       {"state": "live|idle|declined|pairing-lost",          "reason": "page-timeout|busy|aborted|timeout|refused|not-paired|auth-failed|…", "since": …, "active": bool},
  "certificate": {"state": "self_signed|issuing|ok|renewing|expiring_soon|expired|failed", "reason": …, "since": …, "not_after": …},
  "update":      {"state": "current|available|installing|failed|check-failed|check-off", "reason": "版本|阶段|信息", "since": …},
  "system":      {"state": "starting|ok|restarting|degraded",          "reason": "receiver-exit-<code>|receiver-liveness|hot", "since": …, "temp_c": …},
  "tesla":       {"state": "on|off|failed",                            "reason": …, "since": …} }
```

规则：每个域是 `{state, reason, since, ...extra}`；`since` 是状态**或原因**最后一次变化的墙钟时间，轮询的页面可以把 `since` 远落后于 `updated` 的条目置灰（界面审查 S8 的"陈旧状态"）；`reason` 是短的机器词或 `null`，页面把词映射成句子（`settings_page.BLUETOOTH_TEXT`、`own_domain.message`），LuCI 原样显示；状态色只做辅助，永远配文字；不出现端口、uci 键、文件路径、API 名称，这些收进"详细信息"。温度在 `system.temp_c` 里（SoC ≥95°C 时 reason 为 `hot`），没有单独的 `thermal` 域；投屏页的 `overheating` 以后从它派生。升级的健康检查 `update.healthy()` 也读这份状态：`system` 为 `ok` 且 `bluetooth` 为 `on` 才算升级成功，断电后的 `recover()` 用同一个判断决定补完还是回滚。

`tools/f50/harden.sh` 装的 `autoplay-tune` 按同一个目录约定使用 `/var/run/autoplay/session` 作为会话标志；谁来写这个文件（`phone.state == live` 时）是 WP2 剩下的一小项。

### 4.3 两张页面的日间/夜间与往返（1.5.0，ADR-20）

投屏页按「夜间模式」算出此刻是日间还是夜间（`receiver/web/src/night.ts` 的 `isNight`），用在三处：告诉 CarPlay（`{type:'night'}`）；给自己的界面换色（`<html data-theme>`；等待画面在脚本运行之前就画出来，所以 `index.html` 头部有几行按同一规则先定好，`check-car.mjs` 把它和 `isNight` 逐种情况对照）；写进去盒子设置页的链接。

- **去**：`http://<盒子>:18080/?night=1|0&from=panel|page[&turn=<秒>]`（`boxPageUrl`）。盒子设置页头部的脚本把这几项记进 `sessionStorage`（一小时内有效；1.6.5 起「日落到日出」带 `turn`，即下一次日落或日出，有它时结果到那一刻为止、之后反过来再管 8 小时，开着的页面到那一刻自己换色）并从地址里去掉，据此设 `data-theme` 和 `data-from`；服务器不读这两个参数。2026-12-27 起还有 `lang=zh|en`，服务器读它，记进 cookie，按它给中文或者英文的页面（`settings_en.py`）。没有它们时（手机直接打开、书签）跟随浏览器的 `prefers-color-scheme`。
- **回**：有 `data-from` 时标题栏的按钮是「返回」。从设置面板来的回到 `<投屏页地址>#settings=connection`，投屏页见到这个片段就打开面板的「连接」并把片段去掉（`panelFromHash`），再点「完成」回到 CarPlay；从等待画面来的回到等待画面；直接打开的没有可退回的地方，按钮是「CarPlay 画面」。投屏页地址取这台浏览器来时用的那一个（按请求的 `Host` 在 `entries` 里选）。
- **颜色**：两边的日间、夜间配色是同一组值，各写在自己的样式表里（`receiver/web/src/style.css`、`box/scripts/onecloud/settings_ui.py`），盒子侧有一个测试逐项比较。

盒子设置页的分类用地址里的 `#…` 和 CSS `:target` 切换，不依赖脚本。界面上的取舍见 `docs/UI-1.5.0.md`。

## 5. 存储布局

| 路径 | 内容 | 介质 |
|---|---|---|
| `/opt/autoplay/` | 程序（`supervisor_openwrt.py` 等、`playport/lib`、`playport/web/dist`）、`autoplay` 包解开的程序包；postinst 把 `/opt/dashplay/{state,identity}` 搬过来 | SD 卡根分区（只读根是长期目标） |
| `/opt/autoplay-bluez/` | 私有 BlueZ 根（装机脚本的 `autoplay` 阶段安装；postinst 从旧路径迁移） | SD 卡 |
| `/opt/autoplay/identity/offline-mfi/` | **用户自备**的 `identity.pk8` + `certificate.p7b`，不进仓库、不进镜像；出厂重置时要二次确认才删 | SD 卡，root 可读 |
| `/opt/autoplay/state/` | 配对（`pairings.properties` + `.bak`）、蓝牙密钥、TLS 证书库、`config.json`（接收端保存、启动脚本每次启动重写。`display` 里只放 1.8.0 认识的键，新的设置放顶层，ADR-26 第 4 点）、`phone-ios.properties`、AppCDS、升级日志和包缓存、时钟下限、`diag/`（诊断记录，采样和事件各两个文件，ADR-31 第 3 点）、日志镜像（5MB 尾部，每 60 秒）、`measure/`（测量服务） | SD 卡；每个写入都 fsync + rename |
| `/var/run/autoplay/` | `status.json`、`network-status.json`（给 LuCI）、`release-request.json`、`receiver.log`、日志环、`measure.csv`、`session` | tmpfs（`harden.sh` 单独挂 64MB） |
| `/etc/config/autoplay` | 11 个 uci 键：`enabled, viewer_port, idle_release, dns_provider, duckdns_domain, duckdns_token, own_domain, dnspod_id, dnspod_token, update_check, update_mirror`（1.1.0–1.2.0 的 `audio_route_navigation` 升级时删除） | SD 卡 |
| `/etc/autoplay/` | `harden.sh` 的配置、回退记录和戳记；`measure.conf` | SD 卡 |

常量（不是配置）：LAN 100.96.0.1/24（uci-defaults `90-autoplay-tesla` 安装时写一次）、设置页 18080、联网检测常驻应答、音乐/导航播报/通话/Siri 全部走车载蓝牙（1.3.0 起没有开关）、第一个 5 GHz 热点交给 iPhone、名字 = 自己的域名（DuckDNS 或 DNSPod）或 `autoplay.lan`。

## 6. 这份架构里还没有验证的假设（截至 1.5.0）

已验证（2026-11-02，1.0.0）：WebCodecs → canvas 的画面、触摸回传、蓝牙 iAP2 引导、Let's Encrypt 证书在特斯拉浏览器里无警告、热点只在 149–165 信道可见。仍未验证：

- 特斯拉**行驶中** canvas 不受 `<video>` 限制的波及（停车状态已看到画面；多个项目报告行车可用，无官方说明）。
- 特斯拉浏览器的真实 Chromium 版本、UA、DPR、两种窗口形状的精确尺寸（探测页还没在车上跑，`docs/TESLA.md` §7）。
- 画布不再持有焦点之后，浏览器被拉回时车机键盘是否还会出现（1.3.0，台架上无法复现）。
- 车辆定位（1.4.0）：行驶中浏览器多久给一个新位置、导航时会不会冻住（冻住时盒子停发，iPhone 用自己的）。坐标系有了一次实测（2026-11-10，国行 2022 款 Model 3、AMD 车机：GCJ-02），1.5.0 起默认「自动」（ADR-19）；别的车型、固件是否相同未知，不同时手动选。
- 1.5.0 的日间/夜间配色和两张页面之间的往返（§4.3）在特斯拉浏览器里的表现：只在台式机的 Chromium 里按车机的窗口尺寸核对过；用到的 `sessionStorage`、`history.replaceState`、CSS `:target` 都是常规特性。
- mu300-linux 系统更新后经 `mu300-user-packages keep` 装回 AutoPlay（1.5.0）：只对真实的发布用替身工具跑通，没有在真机上跑过（`docs/RELEASE.md`）。
- HTTP 页面下主线程 `MediaStreamTrackProcessor` 是否可用（决定 C′ 档是否值得做，进而决定证书方案能否省掉）。
- 方向盘按键是否交给网页（车载蓝牙模式下不需要）。
- CPU0 深度睡眠、RPS、限频对延迟和温度的实际影响——全部是别的板子或推算的数字。

探测页（`tools/probe/`）和测量服务（`tools/f50/measure.sh`）就是为了把这些变成数据。
