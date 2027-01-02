# 测试

分四层：台式机上能跑的单元测试和检查脚本；盒子上的台架测试；车上的验收清单；长期的浸泡。0.1.1 本轮完成的测试范围、计数和未通过项目详见 `AUDIT-0.1.1.md`；以下保留原台架/实车验收方案。

## 1. 台式机

### Python（标准库 unittest）

```sh
# 本仓库的工具
python3 -m unittest discover -s tools/f50
python3 -m unittest discover -s openwrt/tests      # 安装脚本 90-autoplay-tesla 对着假 uci（1.0.1）
# 接收端：1.3.1 起 GitHub Actions 对每次推送跑 ./gradlew build（编译两个模块并跑全部测试），见下文「接收端」

# 盒子侧：设置页、状态模型、守护（supervision）、升级日志与回滚、证书退避、时钟下限、出厂重置、平台、诊断、装机脚本
cd box && python3 -m unittest discover -s tests/onecloud        # 305 个（2026-11-22 审查：+12，日志在子进程重启前抄完、联网检测的地址和规则补回、升级前量对存储、对时网址不在联网检测名单里、成功连接后不再提示重新添加、每 10 秒少做的三件事；1.6.9 时 293 个）。1.6.0 时 286 个（1.6.0：+10，提示条是标题加一行、做不成的操作是提示框、恢复出厂设置的错误回到那一页、网络警告的写法、邀请中的手机写在自己那一行、检查失败一句话、403/404、没有填色按钮、对照 HIG 的进度条和自动检查、下载报告进度；1.5.3：+6，检查更新在 GitHub 卡住时接上镜像、整次 60 秒内放弃、刷新的页面带脚本重新载入；1.5.1：+1，两份样式表里决定标题栏位置的数值逐项相同；1.5.0：+13，盒子温度与过热提醒、处理器占用、系统更新保留、坐标系迁移、盒子网页的分类/日夜间/无小字、与设置面板的颜色逐项相同；Python 3.11–3.13 下都通过），通过

# 蓝牙桥：test_reason、test_relay 等 7 个可直接跑；test_bluez、test_recovery、test_power（盒子经 D-Bus 上电，1.6.3 起）需要 dbus-daemon 和 dbus-next 0.2.3
cd box && python3 -m unittest discover -s tests/bluetooth       # 45 个，1 个跳过（JVM 联调，可选）。没有 dbus-next 时那三个模块报 import 错误，是环境问题。2026-11-22 起 CI 也跑（此前不跑，其中 5 个从 1.4.1 起一直失败而没人看到）

# 100.96.0.2 的 443 到投屏页的转发（1.6.9）：两个网络命名空间当盒子和车，装盒子装的那两条 nft 规则，看每个地址到了谁那里；100.96.0.1 的 80 和 443 必须仍是 LuCI
cd box && python3 -m unittest discover -s tests/net             # 需要 root、nft、ip、unshare、pyroute2；缺一样就跳过。2026-11-22 起 CI 也跑，在那里跳过算失败
# 同一目录的 test_keep_plumbing.py：一个命名空间里用真的 ip 和 nft，把 100.96.0.2 和规则表清掉，看 OfflineChecks.keep() 补不补得回来、会不会装两遍
# 同样的两个命名空间，盒子一侧换成接收端真正的网页服务（Ktor/Netty、TLS，`LabServeTest`），车一侧用 curl 和 WebSocket 握手
# 经 https://<域名>/ 和 :18443 各问一遍，再从别的网站、http 来源、别的端口、错令牌问一遍（必须被拒绝）。
(cd receiver && ./gradlew :server:test) && sudo python3 box/tests/net/receiver_lab.py   # 17 行，全 ok 时退出码 0；2026-12-22 起 CI 也跑
```

### 整台盒子（2026-12-22，ADR-28）

```sh
cd receiver && ./gradlew :server:installDist :server:testClasses && (cd web && npm run build) && cd ..
sudo python3 box/tests/lab/box_lab.py                  # 这棵树的文件，约 2 分钟
sudo python3 box/tests/lab/box_lab.py BUNDLE.tar       # 构建好的程序包，发布流程对每次构建这样跑
```

两个网络命名空间当盒子和车。盒子一侧是盒子自己的程序：守护程序、接收端（启动参数和 AppCDS 档案与盒子相同，Java 按 `openwrt/autoplay-jre` 的模块清单裁剪，缺模块在这里就会失败）、蓝牙桥、找手机的脚本、设置页、内核里的规则、诊断记录。替身有蓝牙芯片和 BlueZ（`board_stand_in.py`）、`uci`、`ubus`、`iw`、`logread` 和一份临时生成的配件身份。车一侧是模拟的 iPhone 和投屏页（`LabDrive.kt`）：接受邀请、连上热点、建立 CarPlay、收到画面、触摸一次、换一次大小，再在盒子设置页断开 CarPlay，从投屏页请回来（2026-12-27）。盒子断电再启动一遍，第三遍一开始没有认证文件，页面说出来，文件放好以后盒子自己开始工作。

打印一条时间线，全部发生且没有超时的退出码是 0。核对的时间：蓝牙芯片出现后 1.5 秒内上电、10 秒内 CarPlay 就绪，换大小后 6 秒内重新就绪。还核对断开以后 4 秒内没有再邀请、点「连接 iPhone」后 6 秒内回来、热点还没有起来时 LuCI 读得到原因、接收端没有重启过、三次启动用同一张证书、诊断记录里有各步的时刻而没有热点名、密码、令牌和蓝牙地址。

这不是在 F50、iPhone 或者特斯拉上的测试。真的芯片、手机和 Wi-Fi 要用多久，在这里是假定的数。需要 root、`unshare`、`ip`、`nft`、`dbus-daemon`、`openssl` 和 JDK 21（`jlink`），跑这棵树的文件时还要 `dbus-next`。

测试身份全是合成数据。裁剪前后的基线在 `box/docs/TEST-BASELINE.md`（375 → 225 是删掉的 Debian/N1/有线/STA 测试减去新模块的测试；1.2.0 为 263，删除上游刷机脚本及其 4 个测试文件后为 238，1.3.0 起仍为 238，1.4.0 为 239，1.4.1 为 243，1.4.2 为 249，1.4.3 为 256，1.5.0 为 269，1.5.1 为 270，1.5.3 为 276）。

### 投屏页（无浏览器）

```sh
cd receiver/web
mkdir -p node_modules && ln -sfn /opt/npm-tools/node_modules/typescript node_modules/typescript   # 没有 npm install 时
tsc --noEmit -p tsconfig.offline.json
npm test
node scripts/build-esbuild.mjs                                   # 或 npm run build
```

### 两张页面的截图（1.2.0 起，`docs/UI-1.2.0.md`、`docs/UI-1.3.0.md`、`docs/UI-1.5.0.md`）

```sh
cd receiver/web && npm run build:offline
python3 ../../box/tools/render_settings_states.py out/box-states              # 盒子设置页 13 个状态 → 静态 HTML（加 #net / #update / #more 看其他分类，加 ?night=1|0 看夜间/日间）
CHROME=/path/to/chromium node scripts/ui-shots.mjs out/ui-shots [viewer|box|twins]  # 特斯拉 773×601、1256×560、1920×1200、手机；twins（1.5.1）量设置面板和盒子设置页的标题栏、分类、第一组是否在同一位置，差半个像素以上即失败
```

需要 `playwright-core` 和一个 Chromium；全部本地 mock，不碰盒子和手机。每个形状打印标签/说明字号、行高和有无横向溢出。1.8.1 起 773×601 和 1256×560 下标签是 20 px、行高 60 px（此前 24 px、72 px），1920×1200 下仍是 28.8 px、86 px。1.8.2 起另有「小」「大」两档（`sizes`，车机窗口里「小」16.7 px、50 px，「大」25 px、75 px），`twins` 在这两档下也比对面板和盒子网页。

### 画面一个像素对一个像素（2026-12-15，`docs/TESLA.md` 第 8、9 节）

```sh
cd receiver/web && npm run build:offline
CHROME=/path/to/chromium node scripts/check-pixels.mjs [out-dir]              # 约 1 分钟，给了 out-dir 就留下每个窗口的截图
```

构建出来的页面在真的 Chromium 里跑，窗口按 `--force-device-scale-factor` 缩放（Playwright 自己的 `deviceScaleFactor` 给不出真实的设备像素数）。盒子的 HTTP 和 WebSocket 是假的，解码器换成画一个像素宽黑白竖线的假解码器，截图按设备像素读回来数有多少列和画的一样。核对的内容：特斯拉的窗口（773×601，1.53 倍，1183×920 个设备像素）里 1.8.0 的流被拉伸，页面要 1184×920 和 205 毫米并且只要一次，换流后 1183 列都和画的一样。触摸落在手指下面的那个流像素。iPhone 停 330 毫秒和链路扣住 330 毫秒各记在自己一边。第一次连接（解码还没证明够快）出 774×602 并缩放。另外 6 个窗口（1 倍到 2 倍）能对上的都对上，全宽窗口仍缩放。2026-12-25 起还核对两秒稳定的画面里浏览器重新计算样式的次数，不超过 6 次（1.8.3 的页面每一帧一次，74 帧 74 次，ADR-29 第 4 点）。

### 长时间运行（2026-12-25，ADR-29 第 6 点）

```sh
cd receiver && ./gradlew :server:test --tests '*EndToEndTest.sessionsAndPagesLeaveNothingBehind'   # 约 3 秒，每次构建都跑
cd receiver/web && npm run build:offline
CHROME=/path/to/chromium node scripts/soak.mjs                                  # 约 4 分钟，不在每次构建里跑
```

接收端的一项：模拟的 iPhone 和页面连上、出画面、触摸、断开，做 60 次，三次里有一次页面先走。第 60 次之后的线程数不超过第 20 次之后的加 6，打开的文件数不超过加 12。每次会话留下一条线程时这一项会失败（试过）。2026-12-25 手动做 600 次的结果是 22 条线程、121 个打开的文件、21 MB 的堆，和 10 次之后相同。

页面的一项：构建出来的页面在特斯拉大小的窗口里（773×601，1.53 倍）对着一台假盒子，盒子经真的 WebSocket 每秒发 60 帧，每帧 7 kB。先稳定跑 60 秒，再断线 40 次、结束并重建会话 40 次、打开设置面板 40 次，打开「显示调试信息」后再稳定跑 60 秒。用浏览器自己的计数核对：每一帧都到了解码器，稳定时没有样式计算和布局，最后一分钟堆的增加不到 1 MB，节点和监听器不随面板打开的次数增加。解码器是替身，所以量到的是页面自己的部分：2026-12-25 是每帧 0.33 毫秒的主线程时间，1.8.3 的页面是 0.63 到 0.66 毫秒。改了画面、重连或者面板之后跑一遍。

### 盒子断电时的投屏页（2026-12-22）

```sh
cd receiver/web && npm run build:offline
CHROME=/path/to/chromium node scripts/check-link.mjs                          # 约 1 分钟，发布流程对每次构建也跑
```

构建出来的页面在真的 Chromium 里对着一台假盒子。盒子断电时原有的连接不再说话，新的连接打不开，网页服务不应答。核对三件事。停在「等待 iPhone」时断电 6 秒，页面约 8 秒后换新连接，CarPlay 出现。显示着 CarPlay 时断电，约 9 秒后压暗画面并提示，再过约 9 秒换成「正在重新连接」和要检查的事，盒子回来后画面回来，页面没有多载入一次。CarPlay 已经结束后连接断开，直接是「正在重新连接」，没有黑屏。

### 等待时的投屏页和盒子设置页（2026-12-27，ADR-30）

```sh
cd receiver/web && npm run build:offline
CHROME=/path/to/chromium node scripts/check-wait.mjs                          # 约 1 分钟，投屏页
CHROME=/path/to/chromium node scripts/check-box.mjs                           # 约 40 秒，盒子设置页，另需 python3
CHROME=/path/to/chromium node scripts/ui-shots.mjs out/ui-shots waits         # 等待画面的每一句话，中英文、日间夜间
```

两个检查在发布流程里对每次构建都跑。`check-wait` 对着一台假盒子：打开、切回和点按钮时各请一次 iPhone，停着不动时不请。升级时写正在升级。盒子不在时页面从浏览器里打开，盒子来了自己接上。盒子换了版本时显示的是新的那一页。盒子恢复出厂设置后页面自己取新令牌。记录里有等了多久和为什么。`check-box` 开的是真的 `SettingsPage`：盒子起来、iPhone 连上时开着的页面自己跟着变，温度变了不重新载入，展开着一行时不动，按下的按钮显示活动指示器，连按两次只发一次，语言跟着投屏页的链接并且留到下一次，车机上的「下载诊断记录」给二维码。

五个检查脚本（`check`、`check-car`、`check-browser`、`check-runtime`，0.1.1 起；`check-location`，1.4.0；`check-audio` 随页面音频于 1.3.0 删除）用 `typescript` 即时编译被测模块，在 Node 里模拟 DOM 表面：输入控制器（含 30ms 最短按压、补发抬起、抬起前补发最后位置（1.4.1）、绝不聚焦画布）、向盒子请求的期限（1.4.1，`ask-box.ts`）、车载模式和特斯拉默认值、状态提示（`status.ts`）、页内选项表、浏览器检测、车辆定位（特斯拉浏览器的占位精度与常数时间戳、GCJ-02 与特斯拉自己的换算对照、一次只读一个位置、页面隐藏时不读）。`check-flac.mjs` 随有线代码删除。这三步在 0.1.0 合并时都通过。

### 接收端

```sh
cd receiver && ./gradlew build          # 编译两个模块并跑测试；1.3.1 起每次推送都在 GitHub Actions 上跑
```

1.1.0 到 1.3.0 在没有 Gradle 网络的环境里写的 Kotlin 改动，1.3.1 的第一次 Actions 运行就编译并通过了测试（`receiver/docs/UNVERIFIED-KOTLIN.md` 留作记录）。1.4.0 新增 `CarLocationTest`（16 个）和 `Iap2LocationReporterTest`（7 个）；1.5.0 的 `CarLocationTest` 加 3 个（坐标系「自动」只在大陆时区换算、手选的不看时区、时区名单）；1.4.1 新增 `ScreenStreamReadDeadlineTest`（4 个，回环套接字上的半截消息）和 `WirelessSessionRecoveryTest`（6 个）；本地没有 Gradle 网络时，推到分支后在 Actions 里 Run workflow 即可得到同样的编译和测试。

### 探测页渲染

`tools/probe/index.html` 用 Playwright 的无头 Chromium 渲染过一次（1920×1200，点过所有需要轻点的按钮、触控区、动画和可达性测试，无控制台错误，截图 `docs/images/probe.png`）。重跑的做法：起一个本地 http 服务提供该文件，用 `playwright-core` 打开，监听 `pageerror` 和 `console`，依次点 `#btnAudio #btnWakeLock #btnFullscreen`、在 `#touchpad` 上 `touchscreen.tap`、填 `#fetchUrls` 后点 `#btnFetch`、点 `#btnAnim10`，最后读 `#outText`。脚本不在仓库里（它依赖本机的 Chromium 路径），步骤如上。

### 脚本语法

```sh
sh -n tools/f50/harden.sh && sh -n tools/f50/measure.sh && sh -n tools/f50/measure.init
sh -n openwrt/autoplay/files/autoplay.init && sh -n box/scripts/build-bundle.sh
```

`harden.sh` 支持 `AUTOPLAY_SYSROOT=<目录>`，可以在一个假根目录里跑 apply / 再次 apply / `--revert`，检查幂等和回退（对真实的 mu300 `extra-modules` 文件做过）。`measure.sh --once --out /tmp/m.csv --persist /tmp/p` 采一行，看表头和数据列数是否一致。

## 2. 盒子台架（装好系统、不上车）

| 测试 | 做法 | 看什么 | 依据 |
|---|---|---|---|
| 点火循环 | 可编程继电器或 USB 电源开关反复通断电，**≥100 次冷启动**，每次完成蓝牙配对和一次 CarPlay 会话（用手机当"车机"开页面）；其中混入 **20 次在 1 分钟内断电**的短途 | 零次退回安卓；上电到出画面 P95 ≤35 秒；`mu300-next-boot status` 的 boot-tries 正常清零 | WP0、WP1、PA#1 |
| 随机断电 | 投屏中随机断电 **200 次**（包括 JVM 启动时、升级过程中） | 零配对丢失、零文件系统错误（`e2fsck -fn`）；先测单次通勤的写盘量（`/proc/diskstats`）做基线 | WP3、H7 |
| 高温浸泡 | 环境 ≥35°C（吹风机或夏天午后），两跳各 15 Mbit/s，持续 2 小时，`measure.sh` 全程记录 | 不复位；装风扇后 SoC 稳定在降频点以下；`thermal-guard` 日志是 "watching only" 还是 "capping"（5.4 是否绑定了 soc-thmzone） | WP4、H1、PA#2 |
| Wi-Fi 压测 | 双向 iperf ≥1 小时，同时跑带载 ping（mu300 项目自己的检查清单） | 不断流；`push link fail`、`loopcheck` 计数 | PA#4 |
| 功耗 | USB 在线电流表：空闲热点、投屏中、5G 工作、高温、开机峰值；模拟打火压降（5V→3.5V 持续 50–300ms） | 填《硬件视角审查》的功耗表；哪种适配器能扛过压降 | H2 |
| 故障注入 | 会话中 `kill` bluetoothd / JVM；卡住 ubus；断 WAN；JVM 启动时断电；升级中断电 | 与当前会话无关的组件故障不中断 CarPlay；相关组件 10 秒内恢复；车机上能看到原因 | WP2 |
| 音频空洞 | 把页面统计的 400ms 空洞时间戳和内核 `loopcheck(N)` 行对齐 | 是否每 5 秒一次（H8 的假设） | H8 |
| harden.sh | `--dry-run` → apply → `--status` → 重启 → `--status` → `--revert` | 每项都按预期；`extra-modules` 去掉模块后重启内存多出约 45MB | tools/f50 |

## 3. 车上验收（《加固路线图》§五"可以天天用"）

先用 `tools/probe/` 得到能力表，再用 `tools/car/touch-latency.md` 测延迟，`measure.sh` 全程开着。

- [ ] 连续 2 周通勤（≥40 次点火），全程不需要人工干预
- [ ] 零次退回安卓
- [ ] 上电到出画面 P95 ≤40 秒
- [ ] 触摸到画面 P95 ≤200ms（240 fps 相机法）
- [ ] 夏天暴晒停车后上车，5 分钟内恢复正常，或者明确提示过热
- [ ] 随机断电 200 次，零配对丢失、零文件系统错误（台架完成即可）
- [ ] 进隧道 SIM 掉线时 CarPlay 不受影响（上游 10.25 已修，作为回归项）
- [ ] 声音全走蓝牙：导航播报从车机扬声器出来、第一个字没被吃、播报时 iPhone 自己压低音乐；通话无回声（走车载蓝牙）
- [ ] 从后台拉回浏览器十次，屏幕键盘不再出现（1.3.0，`docs/UI-1.3.0.md` §六）

阶段 1 的基线复现标准（技术路径 §六）：上电到出画面 ≤45 秒；触摸到画面 ≤200ms；≥30fps；连续 30 分钟音频不断；暴晒下 SoC <85°C；连续 10 次点火都能自动重连。

界面的验收（界面审查 §七）：驾驶者要读的文字 ≥25px（按设备像素核对）、主要触控目标 ≥70px；链路断开 1 秒内画面变灰并出现常驻提示；每个状态的文案与实际状态一致（20 种状态逐一核对，WheelPlay 式的无头浏览器测试）；竖屏和 16:10 不变形；F50 设置页无"数据线"字样；配对码在手机首屏可见。

## 4. 车上还要回答的问题

接收端这次改动里要在盒子或车上才能看出对错的（`receiver/docs/UNVERIFIED-KOTLIN.md`"需要一台盒子或一辆车"）：

1. 封面排空：音乐走车载蓝牙时 iPhone 仍发起封面文件传输，排空线程必须让隧道活过 256 次传输；长途多次切歌后看日志里有没有 `iAP2 received-file queue limit exceeded`。
2. iOS 27 深浅色：iOS 27 手机上夜间模式能切换（日志 `appearance updates=true`），iOS 26 仍靠 `setNightMode`；2,2 / 1,1 的取值来自 dashplay-tesla 的实车观察，Apple 没有文档。
3. duck/unduck：页面不再有可压低的声音（1.3.0），`grep 'audio duckAudio'` 只用来确认 iPhone 仍把压低音乐的事交给了蓝牙那边。
4. 配对存储：第一次新配对后 `state/receiver/pairings.properties.bak` 出现；故意清空主文件后下次启动要回退到 `.bak`。
5. DSCP：盒子上 `tcpdump -v` 看 18443 的流量 TOS 是否 0x88。
6. 触摸释放：手指按着时挂倒挡冻结页面，日志应出现 `viewer client=N paused with a finger down: lifting it`，iPhone 上不能留下按住的按钮。
7. 页面跟上盒子的版本（1.6.7）：车机里开着 CarPlay 页面，在别处把盒子升级；回到车里，页面应在连上盒子后自己重新载入一次，诊断记录里有 `ev=12 newer=1`，其后的 `build=` 是新版本的；CarPlay 不应重新连接。
8. 不带端口的地址（1.6.8、1.6.9，都还没有在车上试过）：车机浏览器打开 `https://<域名>/`，应出现投屏页、没有证书警告、地址栏里只有域名，画面、触摸、「AutoPlay」面板里改设置（会发 POST）都正常；`https://<域名>:18443/`（旧书签）照样能打开；`http://100.96.0.1/` 和 `https://100.96.0.1/` 都是 LuCI；「AutoPlay 设置 → 网络 → 在车机浏览器打开」给的是 `https://<域名>/` 和 `https://100.96.0.2/`。`supervisor.log` 里有 `CarPlay page on https://<name>/ (100.96.0.2:443 leads to 18443)`；盒子上 `nft list table ip autoplay_tesla_checks` 应有 `ip daddr 100.96.0.2 tcp dport 443 redirect to :18443` 一条，`uci show dhcp | grep <域名>` 是 `/<域名>/100.96.0.2`；车机连上热点后不应掉线（联网检测照旧）。

9. 挂断电话后的声音（1.6.10）：打着电话连上 CarPlay、把声音切到车上、挂断，再在 CarPlay 里放 Apple Music。车机自带的 Apple Music 退出登录前后各试一次；每次下载诊断记录，看 `CarPlay app states` 里 `call=` 何时变成 `none`、其后 `CarPlay resource ownership` 里 iPhone 有没有拿走音频（resourceID=2,entity=1），再对照车机媒体栏当时的来源（`docs/AUDIO.md` 第七节）。

10. 提示不让页面自己移动（1.7.0）：「AutoPlay」面板「常用」里在车机浏览器未允许位置时打开「车辆定位」，胶囊应浮在面板下方，面板里的分类和各行不动，6 秒后胶囊消失时也不动；「显示」里改帧率点「应用」，出现「已保存，正在重新连接 CarPlay」胶囊，「画质与兼容」一行之后不再自己上移；打开面板后马上选一个帧率，「应用」那一行应一直留着。等待画面在盒子断开时「AutoPlay 设置」一行变灰、不消失，下面「AutoPlay」一行不动。在升级的下载阶段拔掉盒子的电，开机后「AutoPlay 设置 → 更新」应马上显示「上次升级未完成」，「立即升级」可以再点（从 1.6.10 升 1.7.0 那一次还是旧做法，要等 20 分钟）。

11. iPhone 离开热点（1.7.1）：开着 CarPlay 时让 iPhone 离开 F50 的热点（在 iPhone 的「设置 → 无线局域网」里关掉 Wi-Fi；带着它走远不一定试得到：2026-12-05 那次走开，iPhone 先不再应答，视频 10 秒超时先结束了会话，热点 27 秒后才把它去掉），约 6 秒内接收端日志应出现 `left the access point 3 checks ago: ending its session`，随后是 `wireless session dropped; inviting its iPhone once`，CarPlay 应比以前早约 10 秒回来；诊断记录里有 `"event":"wifi","change":"leave"` 一行，`"is":"phone"` 的那行带着 `syslog`。开着 CarPlay 正常开车半小时，日志里不应出现这一行（出现了就是列表漏掉了还连着的 iPhone，ADR-25 的代价）。

12. 升级和诊断记录（1.7.2）：在「AutoPlay 设置 → 更新」升级后下载诊断记录，应有一串 `"event":"update"`，从 `checking` 到 `done`（下载进度不逐秒记）；`state/update-apk.log` 里是这次每一步 apk 的完整输出。没装上时页面写「安装软件包时出错，已退回 …」或「新版本未能正常启动，已退回 …」，最后一行 `update` 带 `detail`（apk 的退出码和 ERROR 行，或运行检查最后看到缺什么）。开机后时钟被校正时有一行 `"event":"clock"`，`moved` 是拨动的秒数；`wireless bootstrap` 那行的地址只留末两字节、`wifi=-`；每次接收端启动不再多出一行 `CarPlay session ended`；`tcp` 一栏是 `{"n": …}` 而不是 `"no ss"`。

13. 界面（1.8.0）：按 `docs/UI-1.8.0.md` 第七节在车上看。辐条式活动指示器的样子，日间的灰字、绿字和尖角在阳光下是否清楚，面板从下往上出现、兼容性检测从右边推入是否顺，实心字形和等待画面的应用图标是否清楚，「画质与兼容」「连接与兼容性」的分组标题是否一看就知道能点开，连不上盒子时「重新载入」能否把页面带回来。再打开探测页，把「已装的西文字体」「已装的中文字体」和 `prefers-contrast` 三行记进 `docs/TESLA.md` 第 7 节。

14. 大小和清晰度（2026-12-15，ADR-26，`docs/TESLA.md` 第 8 节）：更新后第一次打开投屏页，CarPlay 应重新连接一次，诊断记录里有 `display changed to 1184x920`，同一行 `widthMm=205 (window 205 mm)`，之后 `viewer stats` 里是 `width=1184`，同一行 `boxW=1183 boxH=920 exact=1`（`boxW` 是别的数时以它为准，流应是它向上取的偶数）。打开「显示调试信息」，头三行应是「1184×920 H.265」「点对点」「屏宽 205 mm」。浮层一行一项，正常的行是白色，解码、队列、往返、一分钟内卡顿一般时是黄色、差时是红色，停着车画面不动时应全是白色。用尺子量主屏幕上一个 App 图标的宽度，「CarPlay 内容大小」三档各量一次，大、小应约是标准的 1.25、0.83 倍。列表里的小字和地图上的路名应比 1.8.0 清楚，屏幕中间和两边一样清楚。点窗口右边缘和下边缘的按钮，位置要对。

15. 卡顿记在哪一边（2026-12-15，`docs/TESLA.md` 第 9 节）：开 1 小时以上再下载诊断记录。`viewer stats` 里有卡顿的行应带 `stallsPhone` 或 `stallsLink`，每行都有 `linkMaxMs`。画面一直在动时，`Receive: video` 行的 `ptsMaxMs` 应和同一行的 `readMaxMs` 差不多大（几十到一两百毫秒），总是差得很远，说明包头第 8 到 15 字节不是 iPhone 的时间，这一项作废。`Receive: video` 行有卡顿时带 `stalls`、`srcStalls`、`upStalls`。采样里应有 `ping.car`、`tcp_car`、`wifi`，`peers` 里车机带 `"is":"car"`。

16. 退回（2026-12-15，ADR-26 第 4 点）：没有在盒子上试过。升级到这一版、在车里打开过投屏页之后，若要退回 1.8.0（在线升级自己退回，或者手动装回），退回后 CarPlay 应照常连接，`state/receiver/config.json` 的 `display` 里没有 `realWidthMm`，顶层没有 `windowWidthMm`。

17. 面板的大小（2026-12-15，ADR-26 第 5 点）：CarPlay 开着「设置」或者音乐的列表时点开「AutoPlay」面板，面板里行的字应和 CarPlay 列表的字一样高。用尺子量，面板的标签约 4.4 毫米高，一行约 16 毫米高，左上角的圆按钮约 14 毫米。行、左边的分类和圆按钮在车上是否都好点，坐在驾驶座看字是否够大。「AutoPlay 设置」页面应和面板一样大。「显示调试信息」的字应和 1.8.0 一样大。

18. 面板随大小缩放（2026-12-20，ADR-27 第 1 点）：「CarPlay 内容大小」分别选「小」「标准」「大」，每次应用后面板的字应和 CarPlay 列表的字一样高，「小」时一行约 13 毫米。从面板打开「AutoPlay 设置」，页面应和面板一样大。关掉车机浏览器再打开投屏页，面板一出来就是这一档的大小，不先大后小。

19. 卡顿只记看得见的（2026-12-20，ADR-27 第 2、3 点）：打开「显示调试信息」，停在主屏或音乐播放页不动 1 分钟，「一分钟内卡顿」应保持 0，是白色。下载诊断记录，`viewer stats` 里应有 `pauses`，采样里 `tcp_car` 的 `n` 应大于 0，并有 `ping.car`。

20. 开机的快慢（2026-12-22，ADR-28）：隔夜之后上车，或者给盒子断电再通电，连上 CarPlay 后下载诊断记录。每次启动应有一串 `supervisor`：`boot … supervisor start (process …s, netifd …s)`、`receiver launched early`、`Bluetooth powered (controller there at …s, …)`、`Wi-Fi up on channel …`。第一次邀请（`wireless bootstrap:`）应在蓝牙上电之后 1 秒以内。`accepted by the iPhone` 一行括号里是蓝牙、识别、登录各用了几秒，`CarPlay session active` 一行是 iPhone 连上热点和建立会话各用了几秒。12 月 20 日的两次启动从上电到出画面是 40.8 和 49.2 秒。

21. 断电又来电（2026-12-22）：车机停在「等待 iPhone」时拔掉盒子的电，约 8 秒后页面应写「正在重新连接」和要检查的事，插回去之后页面自己连上，不用刷新。CarPlay 开着时再试一次：画面约 8 秒后压暗，再过约 8 秒换成同一句话。

22. 重新连接的快慢（2026-12-22）：在「显示」里换一次「CarPlay 内容大小」点「应用」，看画面多久回来，以前约 5 秒。换三次，iPhone 每次都应自己回来。盒子现在同时收尾和邀请，若有一次没有回来，把诊断记录留下。

23. 证书的续签（2026-12-25，ADR-29 第 1 到 3 点）：「AutoPlay 设置 → 网络」的「证书」一行写着到期的日子。到期前 30 天以内的第一次行驶，盒子联网几分钟后续签，这个日子随即往后推（现在约 60 天，2027 年 2 月以后约 43 天），新证书从下一次开机起使用。这段时间「网络」里不应出现「证书将于 … 到期」。它只应在续签晚了时出现，90 天的证书是到期前 22.5 天还没有续上。

24. 每一帧的开销（2026-12-25，ADR-29 第 4 点）：车上看不出来，诊断记录里页面每 10 秒的 `touchMs` 和 `decodeMs` 不应比 12 月 20 日的差（那次 `touchMs` 的中位数 99 毫秒，`decodeMs` 1.2 毫秒）。

25. 等待时请每一部 iPhone（2026-12-27，ADR-30 第 1 点）：两部 iPhone 都添加好，只带上次没有用的那一部上车，打开投屏页。页面应先写正在连接上次的那部，约 20 秒后轮到这一部，CarPlay 出来。再让盒子先通电 5 分钟以上，人后上车，打开页面后 CarPlay 应自己出来。诊断记录里有 `a page waits for CarPlay: inviting the paired iPhones in turn`，页面的 `ev=18` 带着 `waitMs`。

26. 等待画面的话（2026-12-27）：分别关掉 iPhone 的蓝牙、关掉它的无线局域网、在 iPhone 上忽略 AutoPlay，看页面写的是不是那一件事，点「连接 iPhone」有没有反应。

27. 断开和换人（2026-12-27，ADR-30 第 3 点）：CarPlay 开着时在「AutoPlay 设置」里点正在使用的那部、再点「断开 CarPlay」，约 2 秒内断开，投屏页写「CarPlay 已断开」，点「连接 iPhone」回来。两部都在车里时点另一部的「接入 CarPlay」，应直接换过去。

28. 开着 CarPlay 升级（2026-12-27）：点「立即升级」，确认后下载，安装时投屏页写「正在升级 AutoPlay」，完成后 CarPlay 自己回来，不用拔盒子的电，也不用动 iPhone 的 Wi-Fi。

29. 盒子还没有起来就打开投屏页（2026-12-27，ADR-30 第 4 点）：先正常打开过一次、停留 15 秒以上。下次上车一通电就打开收藏的地址，应是我们的页面写着盒子正在启动，不是浏览器的错误页，盒子好了自己接上。诊断记录里 `ev=11 first=1` 的 `kept=1` 说明车机浏览器支持这样做，`kept=0` 说明不支持。

30. 车机上的诊断记录（2026-12-27）：在车机的「AutoPlay 设置 → 高级」点「下载诊断记录」，应出现二维码，iPhone 扫了以后在 Safari 里下载。再点一次「下载到此设备」，看车机浏览器有没有反应，把结果记到 `docs/TESLA.md` 第 7 节。

31. 收藏里的图标（2026-12-27）：重新收藏一次投屏页，看车机的收藏里有没有 AutoPlay 的图标。

32. 回到车上（2027-01-02，ADR-31 第 1 点）：要停车期间盒子一直通着电。CarPlay 连着时离开投屏页，等 5 分钟以上让会话放开。带着 iPhone 离开车 2 分钟以上再回来，上车后先不打开页面，等 10 秒再打开，画面应在 1 秒内出来。诊断记录里应有 `an iPhone is back on the box's Wi-Fi after N min away: inviting it ahead of the page`，其后是 `CarPlay is live`，都在页面的 `ev=11` 之前。回来以后一直不打开页面的，5 分钟后应有 `no viewer for 300 s`，此后没有邀请。iPhone 一直留在车里时不应有那一行。

33. 没有页面时的声音（ADR-31）：上一条里 CarPlay 连着而页面没有打开的那几分钟，接一通电话、叫一次 Siri、放一段音乐，听声音从哪里出，和平时有没有不同。2026-12-28 早上 7 点 49 分的那通电话是同样的状态。有不同就把诊断记录留下。回到热点时先请 iPhone 的做法留不留，看这一条。

34. 第一次邀请（ADR-31 第 2 点）：会话放开以后打开页面的那一次，记录里 `a page waits for CarPlay` 到 `wireless bootstrap:` 应不到 0.1 秒，12 月 28 日是 0.76 秒。在「显示」里换「CarPlay 内容大小」的重新连接照旧停 0.75 秒，应照常回来。

35. 每 10.5 秒一次的短停（`docs/TESLA.md` 第 10 节）：开着导航或者别的一直在动的画面，iPhone 放在盒子旁边开 10 分钟，再放回平时的位置开 10 分钟，记下两段的起止时间。下载记录，比两段里页面的 `holes` 和 `holeMaxMs`。放在盒子旁边时没有、放回去又有，是 iPhone 因为信号弱而定时扫描，办法在盒子放的位置上。两段一样多，就不是信号的事。

36. 每秒多少帧和触摸（ADR-31 第 5 点）：在地图上拖动或者滚动列表 1 分钟，数着在静止的画面上按 10 下。下载记录，那段时间 `Receive: video` 的 `frames` 除以 5 应和页面的 `fps` 相近，`at60`、`at30`、`at20`、`slower` 说明 iPhone 是怎样出帧的。页面的 `taps` 加起来应是按的次数，`touches` 不多于 `taps`。

37. 记录留住开机（ADR-31 第 3、4 点）：用过 3 小时以上再下载。第一行的 `earlier` 应大于 0，其后先是更早的 `"event":"start"` 和 `"event":"lines"`，升级到这一版以后的每一次开机都在。没有人连着的时间里采样每 5 分钟一条，有人连上后的第一条带 `skipped`。

38. 深浅色（2027-01-02）：傍晚开一段，经过车机屏幕自己变暗的时刻。记录里 `dark` 由 0 变 1 的时间应和屏幕变暗一致，`night` 是页面按「夜间模式」的设置向 CarPlay 要的。`dark` 一直是 0，说明车机浏览器不报告深色偏好，「跟随系统」在车上没有用处。

技术路径 §八的问题：

- iPhone 加入 F50 热点后，会不会走 F50 的 SIM 卡上网（流量费 + 挤占带宽）。
- 车载蓝牙模式下来电、Siri、导航语音分别从哪里出声，能否稳定切换；iOS 26 和 27 是否不同。
- F50 自带热点上的真实触摸延迟和帧率。
- 特斯拉：方向盘按键是否交给网页；证书警告页有没有"继续"；行车时网页麦克风是否可用；Let's Encrypt 从国内 SIM 可达已在 1.0.0 验证（DNSPod 路线）；DuckDNS 的接口从这张 SIM 卡是否可达仍未验证。
- iPhone 走开再回来，是否真的不会自己连回 F50 的热点（dashplay-tesla 作者在 N1 上的观察）。2026-12-28 的记录里 iPhone 两次离开后都自己回到了热点，一次隔了 16.7 分钟，一次隔了 2 小时 12 分钟。

## 5. 持续

每次推送和每个拉取请求，GitHub Actions 先跑 `box/scripts/scan-sensitive.py --blocking`（2026-12-15 起）：被跟踪的文件里出现 MAC 地址、电子邮件地址、手机号、设备序列号、个人目录或者私钥，或者有一个文件按名字看是身份材料（`.pk8`、`.p7b`、`offline-mfi/` 下的文件，只看名字，不读内容），这一步就失败，后面的构建和发布不会进行。输出只有类别、文件和行号，匹配到的内容是打了码的。测试里要用的地址取脚本放行的示例段（`02:00:00:00:00:xx`）。局域网地址、身份文件的名字这一类只列出来供人看，不算失败。本地跑同一个脚本时还会读 `box/artifacts/private-terms.txt` 里车主自己的词表（不进仓库）。

每次改动都要有前后对比：`measure-report.py` 的 CPU0 软中断%、SoC 最高温、降频分钟数，加上相机法的 P50/P95。没有基线的优化不合并。
