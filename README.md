# AutoPlay

**让特斯拉用上无线 CarPlay，整套硬件只是一台四百块的中兴 F50 随身 WiFi。** 它刷成 OpenWrt 后装上本项目，iPhone 像连普通 CarPlay 车机一样连上它；CarPlay 的画面出现在特斯拉车机自带的浏览器里，手指点在屏幕上直接传回 iPhone；音乐、导航播报、通话和 Siri 都走特斯拉自己的蓝牙。不改车，不装 App，不需要在车里再塞一台安卓盒子。

<p align="center"><img src="docs/images/tesla-model3-carplay-2026-11-02.jpg" width="640" alt="Model 3 车机浏览器里的 CarPlay 主屏"> <img src="docs/images/f50-in-hand-2026-11-02.jpg" width="240" alt="手里的中兴 F50，车机上是 CarPlay"></p>

[English](README.en.md)&emsp;当前版本 **1.7.2**（2026-12-06），改动见[变更记录](CHANGELOG.md)。安装看[安装使用说明](交付资料/AutoPlay-1.7.2-安装使用说明.md)，也可以把 [AI 安装说明](交付资料/AI安装说明.md)交给一个 AI 助手。宣传视频在 [B站](https://www.bilibili.com/video/BV1GSCTzNEje/)和 [YouTube](https://www.youtube.com/playlist?list=PLQb9kHwAViBk)。

## 能做到什么

- **不用插线。** 上车打开车机浏览器，iPhone 经蓝牙拿到盒子热点的名字和密码，自己连上来，CarPlay 就出现在大屏上。
- **手指直接点。** 画面按车机浏览器窗口的真实尺寸出图，主屏、地图和小组件都能点、能划；窗口形状变了（底栏收起或展开），iPhone 按新尺寸重新出图，画面不拉伸。
- **声音走特斯拉自己的蓝牙。** 音乐、导航播报、通话和 Siri 都从车上的音响出来，车机的媒体卡片和方向盘切歌照常可用。
- **设置照着 iPhone 做。** 点 CarPlay 主屏上的「AutoPlay」打开设置面板：夜间模式、语言、CarPlay 内容大小、帧率、编码和兼容选项。盒子的「AutoPlay 设置」页是同一个样子，日间、夜间两套颜色默认跟着日落日出切换；提示都是会自己消失的小胶囊，不弹对话框。
- **点一下就能升级。** 每个版本由 GitHub Actions 编译、测试、签名发布；盒子发现新版本后在设置页提示，点「立即升级」即可，新版本起不来就自动退回。
- **可选：把车的位置交给 CarPlay 导航。** 默认关闭；在中国大陆自动按 GCJ-02 坐标处理。

<p align="center"><img src="docs/images/autoplay-panel-model3-1.7.0.jpg" width="640" alt="Model 3 车机浏览器里打开的「AutoPlay」设置面板，「显示」页"><br><sub>CarPlay 主屏上的「AutoPlay」打开的设置面板（1.7.0，停车时拍摄）</sub></p>

## 宣传视频

<p align="center"><a href="https://www.bilibili.com/video/BV1GSCTzNEje/"><img src="docs/images/promo-video-zh.jpg" width="640" alt="宣传视频封面：特斯拉也能用 CarPlay"></a></p>

视频在 [B站](https://www.bilibili.com/video/BV1GSCTzNEje/)，一共两集，点上面的封面就能打开。P1「它能做什么？」是停车时拍的实车演示，P2「它是怎么做到的？」讲工作原理和特斯拉浏览器的限制。同样的两集也放在了 [YouTube 播放列表](https://www.youtube.com/playlist?list=PLQb9kHwAViBk)里，标题是英文的，画面带中英双语字幕。

## 你需要准备什么

| 准备什么 | 做什么用 | 说明 |
| --- | --- | --- |
| 中兴 F50（型号 MU300），约 ¥400 | 跑 AutoPlay：蓝牙、5 GHz 热点、转发画面 | 刷成 [mu300-linux](https://github.com/dikeckaan/mu300-linux) 的 OpenWrt 25.12 镜像（厂商 5.4 内核） |
| 能上网的 SIM 卡 | 签发和续期证书；特斯拉也不会停留在没有互联网的 Wi-Fi 上 | 插在 F50 里 |
| 一个自己的域名 | 车机打开 `https://<你的域名>/`，没有证书警告 | DuckDNS 的子域名，或托管在腾讯云 DNSPod 的域名 |
| CarPlay 配件认证身份 | CarPlay 要求配件通过 Apple 的 MFi 认证 | `identity.pk8` 和 `certificate.p7b`，需自备，项目不附带 |
| 一部 iPhone、一辆特斯拉 | | 实车跑通的是 2022 款 Model 3（AMD 车机）和 iPhone 15 Pro |

我们这台 F50 的原厂固件是 **B13**。刷机、root、回安卓，请只看 mu300-linux 自己的文档；本仓库不写这些步骤，也不替它判断哪个固件版本能刷；上游 DashPlay 面向 B16 原厂固件的刷机脚本没有用过，已经删掉。车上要给它 5 V、3 A 以上、打火时不断电的 USB 供电，线短而粗，加散热片，别放在太阳晒到的地方——发热和供电是 F50 在车里最大的两个风险。国内 SIM 访问 DuckDNS 的接口是否通畅还没有验证，这正是加 DNSPod 路线的原因。

AutoPlay 本身不是 Apple 认证产品，仓库、安装包、文档、测试里都不含任何身份材料，程序也不会去下载；它只会读取你放进 `/opt/autoplay/identity/offline-mfi/` 的文件。公开流传的共享身份随时可能被撤销，怎样取得合法的身份不在本项目讨论范围内（`docs/SECURITY.md`、`NOTICE.md`）。

**车上**要做的设置只有三项：Wi-Fi 连盒子的热点并打开"行驶中保持连接"（否则一挂 D 挡 Wi-Fi 就断）；蓝牙连 iPhone 并选为媒体来源；浏览器收藏 `https://<你的域名>/`。

## 安装与日常使用

不熟悉命令行的话，把[「AI 安装说明」](交付资料/AI安装说明.md)交给一个 AI 助手，它会一步一步带你装好，不碰刷机，也不经手你的密码和认证文件；盒子设置页提示「缺少 CarPlay 认证文件」时说的就是这份说明。完整步骤在[安装使用说明](交付资料/AutoPlay-1.7.2-安装使用说明.md)，这里只说轮廓：从[最新的 Release](https://github.com/wz980305/AutoPlay/releases/latest) 下载四个 apk，`autoplay`（程序本体，装到 `/opt/autoplay`）、`autoplay-jre`（jlink 裁剪的 Temurin 21）、`luci-app-autoplay` 和它的中文翻译，按 `SHA256SUMS` 核对（也可以按 `docs/BUILD.md` 自己编译）。把它们推到盒子上 `apk add`，跑一次 `board_zte_f50.py --setup` 让 F50 的蓝牙用上私有的 BlueZ（不要 `apk add bluez-daemon`，它会带进不匹配的内核模块），放好身份文件，重启服务。安装脚本会把局域网改到 100.96.0.1、把 5 GHz 设成 CN / 149，并保留你在 LuCI 里改过的 149–165 内的信道。

之后有三个地方可以看和改：

- `https://<你的域名>/` 是**投屏页**，车机浏览器打开的就是它。等待、连接中、重连中的状态都写在页面上；画面出来以后，点 CarPlay 主屏上的「AutoPlay」图标打开设置面板，等待画面里的「AutoPlay」一行打开的也是它。
- `http://100.96.0.1:18080/` 是 **AutoPlay 设置**页（也能从设置面板的「连接 → AutoPlay 设置」进来），左侧四个分类：「iPhone」里看热点、盒子、iPhone 三者的连接状态，添加或删除 iPhone（配对码在这里核对）；「网络」里是 AutoPlay 热点、车机要打开的地址和证书有效期；「更新」里检查和安装新版本；「高级」里看盒子温度、下载诊断记录、恢复出厂设置。从面板进来时，左上角的 ‹ 回到面板；没有 JavaScript 也能用。
- `http://100.96.0.1/` 是 **LuCI 后台**，"服务 → AutoPlay"下有四页：网络、iPhone、自定义域名（DuckDNS / DNSPod 凭证）、程序更新。

盒子每天看一次 GitHub 上有没有新的签名版本（`docs/RELEASE.md`），升级前先备份配对、证书和设置并下载好退路，新版本起不来就自动退回。还装着 1.3.1 以前版本的盒子要手动装一次新版本（新版本带着项目自己的公钥），之后就不用再碰电脑；配对、证书、身份文件都保留在 `/opt/autoplay/` 下。

## 为什么是这条路

特斯拉的车机不支持 CarPlay，也不允许装第三方应用，但它有一个能用的浏览器。于是现有的办法都是"在浏览器里显示一个别处渲染的 CarPlay"：有人在车里放树莓派或安卓盒子，有人用一台旧手机做中转。它们都要一台不小的设备、一根不短的线，还得处理发热和供电。

AutoPlay 想做的是把这台"别处"缩到最小。CarPlay 的本质是 iPhone 通过 AirPlay 协议把 H.264 / H.265 视频流发给车机，车机只负责解码和显示。如果接收端不解码、不转码，只是把 iPhone 发来的视频原样转给特斯拉的浏览器，让浏览器用 WebCodecs 解码，那么接收端的工作就只剩下三件事：和 iPhone 讲蓝牙 iAP2 与 AirPlay、开一个 Wi-Fi 热点、转发字节。这三件事一颗随身 WiFi 的 SoC 完全够用——中兴 F50 用的紫光展锐 T760 本来就是给手机设计的，带 5 GHz Wi-Fi 和蓝牙，插 SIM 能上网，插车上的 USB 口就有电。

所以项目只做这一个目标：一台 F50，一辆特斯拉，一部 iPhone。其他车、其他盒子、有线 CarPlay、macOS 接收端，上游有，这里都删掉了。

## 一帧画面是怎么到屏幕上的

```mermaid
flowchart LR
    P["iPhone"]
    B["中兴 F50<br>AutoPlay 接收端"]
    C["特斯拉车机浏览器<br>WebCodecs 解码"]
    S["特斯拉的蓝牙"]
    P -->|"蓝牙 iAP2：热点名和密码"| B
    P -->|"5 GHz Wi-Fi：H.264 / H.265 画面"| B
    B -->|"WSS：每一帧原样转发"| C
    C -.->|"触摸"| B
    B -.->|"触摸"| P
    P -->|"音乐、导航播报、通话、Siri"| S
```

上车后，F50 开着一个 5 GHz 热点。iPhone 靠近时，盒子通过蓝牙 iAP2 告诉它热点的名字和密码，iPhone 自己连上来，然后按 CarPlay 的规矩和盒子上的 JVM 接收端握手：配件认证、协商分辨率、开始发视频。

接收端收到的每一帧 H.264 或 H.265，不拆不改，经一条 WSS 连接推给车机浏览器里打开的页面。页面用 WebCodecs 解码，画到一块 canvas 上；手指在 canvas 上的每一次按下、移动、抬起，原路送回 iPhone。

声音不走这条路。接收端不向 iPhone 提供任何音频格式，iPhone 就按它不在 CarPlay 时的规则，把音乐、导航播报、通话和 Siri 全部交给已连接的蓝牙设备——也就是特斯拉本身。页面不出声，上车不需要"轻点一下开启声音"（`docs/AUDIO.md`）。页面也不能播音乐：行驶中的特斯拉会对播音乐的网页弹出"视频只有声音"的横幅，横幅改变页面尺寸，CarPlay 就会每隔几秒重新协商一次。

车机打开的是 `https://<你的域名>/`，地址栏里只有域名。这个名字在盒子上解析到 AutoPlay 自己的地址 100.96.0.2，它的 443 端口转给投屏页（投屏页本身的端口仍是 18443，带端口的旧地址照样能打开），路由器的 100.96.0.1 保持 OpenWrt 原样。证书由盒子上的 acme.sh 向 Let's Encrypt 申请，走 DNS-01，不开任何端口。

更完整的架构在 `docs/ARCHITECTURE.md`，每一个"为什么这样做"在 `docs/DECISIONS.md`，特斯拉浏览器的各种硬约束和我们在实车上确认的事实在 `docs/TESLA.md`。

## 特斯拉浏览器的限制，以及 AutoPlay 的做法

| 限制 | AutoPlay 的做法 |
| --- | --- |
| 浏览器打不开 192.168 这类私网地址 | 局域网固定在 100.96.0.1/24，100.64/10 这段可以打开 |
| 车不会停留在没有互联网的 Wi-Fi 上 | F50 插 SIM 卡真上网，并应答车的联网检测 |
| 车只搜得到 5 GHz 的 149–165 信道，镜像自带的国家码 TR 没有这些信道 | 安装时把热点设成 CN / 149 |
| 自签证书会报证书警告，地址栏还带着端口 | 用自己的域名和 Let's Encrypt 证书，地址栏只显示域名 |
| 车机窗口的形状会变（底栏收起、展开） | 让 iPhone 按新尺寸重新出图，画面不拉伸 |
| iPhone 掉出热点后不会自己回来 | 盒子约 6 秒内通过蓝牙请它回来 |

另外可以把车的位置交给 CarPlay 导航（默认关闭）：iPhone 会照用车机给的坏位置，所以只发新鲜、连续的点，否则什么都不发；坐标系默认「自动」，在中国大陆按 GCJ-02 处理（`docs/LOCATION.md`）。

## 现在到了哪一步

**1.0.0（2026-11-02）在一辆 2022 款 Model 3（AMD 车机）上跑通了**：iPhone 15 Pro（iOS 27.2）的无线 CarPlay 画面、触摸、导航播报经 F50 显示在车机浏览器里，HTTPS 证书来自 Let's Encrypt（DNSPod 路线，国内 SIM 签发成功），车机浏览器打开自有域名的页面没有证书警告。

之后的版本把声音默认交给特斯拉蓝牙（1.1.0）；按车机浏览器真实的窗口形状逐屏重做两张页面（1.2.0 起；1.3.0 设置面板照着 iOS「设置」收口，1.6.0 对照苹果的 HIG，1.6.2 起提示都是自己消失的胶囊）；每个版本由 GitHub Actions 签名发布，盒子上一键升级（1.3.1 起）；可以把车的位置交给 CarPlay 导航（1.4.0）；页面有了日间和夜间两套颜色（1.5.0）；iPhone 意外断开或掉出热点后由盒子请回（1.4.1、1.7.1）；诊断记录逐版补全（1.4.3、1.6.10、1.7.2）。当前版本 **1.7.2** 在线升级没装上时会说清原因，诊断记录不再写入蓝牙地址和热点名。每一版的改动见 [CHANGELOG.md](CHANGELOG.md)。

还要上车确认的：屏幕键盘的修复（台架上无法复现车机的触发条件）；车辆定位在行驶中浏览器给新位置的频率（坐标系已由车主在一辆国行 Model 3 上对照 iPhone 指南针核对过，1.5.0 起默认「自动」；别的车型或固件若不同，手动选即可）；1.5.0 的日间/夜间配色和盒子设置页的「返回」在车机浏览器里的样子（只在电脑的浏览器里按车机的窗口尺寸核对过）；mu300-linux 系统更新后装回 AutoPlay 的流程（没有在真机上跑过）。其他已知但未动的事项，每一版的 `CHANGELOG.md` 末尾都列了。没有长期浸泡数据。

## 仓库里有什么

`receiver/` 是 Kotlin/JVM 接收端：蓝牙 iAP2、AirPlay/CarPlay、MFi 签名接口、WSS 服务，以及 `receiver/web/` 里的 TypeScript 投屏页。它从 PlayPort 硬分叉而来，DashPlay 对 PlayPort 的 63 个补丁按原顺序落成了 git 历史，之后再按"只给特斯拉"裁剪：有线、macOS、麦克风上行、正在播放和封面、小鹏的全屏家族都去掉了（`receiver/docs/TRIM-LOG.md`）。

`box/` 是盒子上的 Python：procd 守护和分组件重启、F50 蓝牙拉起、`/var/run/autoplay/status.json` 里的状态模型（蓝牙、Wi-Fi、上游网络、身份、手机、证书、更新、系统、特斯拉九个域，每项都是 `{state, reason, since}`）、设置页、证书维护、升级日志与回滚、出厂重置。它来自 DashPlay，删掉了 Debian、N1、玩客云、STA 模式、外接路由、IPv6、本地 CA 和有线之后改名为 autoplay（`box/docs/TRIM-LOG.md`、`box/docs/STATUS-MODEL.md`）。

`openwrt/` 是上面三个 apk 的包定义和 LuCI 插件，来自 openwrt-dashplay。`tools/` 是本项目新增的：`probe/` 一个在车机里打开就能把浏览器能力测一遍的 HTML，`f50/` 的配置加固和测量脚本，`car/` 的触摸延迟测法。`docs/` 是架构、决策记录、构建、测试、特斯拉专项、声音、安全和两轮界面迭代的说明。

怎么编译看 `docs/BUILD.md`，怎么跑测试看 `docs/TEST.md`（盒子侧 238 个单元测试、投屏页四个检查脚本、安装脚本和工具各自的测试，都在台式机上就能跑）。

## 参与

欢迎点 Star、提 Issue、发 PR。

- **遇到问题**：提 [Issue](https://github.com/wz980305/AutoPlay/issues) 时写清车型和车机、iPhone 型号和 iOS 版本、AutoPlay 版本，并附上「AutoPlay 设置 → 高级」里下载的诊断记录。1.7.2 起诊断记录不写蓝牙地址和热点名，公开之前还是请先看一遍；域名凭证和认证身份文件不要贴出来。
- **想改代码**：先看 `docs/DECISIONS.md` 里每个决定的来由，改完按 `docs/TEST.md` 把测试跑一遍，再发 PR。
- **觉得有用**：点个 Star，让更多特斯拉车主看到它。

## 来历、致谢与许可

AutoPlay 是 [PlayPort](https://github.com/youcci/playport)、[DashPlay](https://github.com/yizhixiaoheigou/DashPlay) 和 [openwrt-dashplay](https://github.com/yizhixiaoheigou/openwrt-dashplay) 的 GPL-3.0 硬分叉，它们又建立在 [DiPlay](https://github.com/shihabal3amri/DiPlay)、[xcertplay](https://github.com/shilapi/xcertplay) 和 WheelPlay 之上；F50 的蓝牙初始化、特斯拉模式、浏览器兼容修复和一批可靠性经验都来自 DashPlay 作者的实车工作。完整的署名链在 `NOTICE.md`。

许可证 GPL-3.0（`LICENSE`）。CarPlay、iPhone、AirPlay、MFi 是 Apple Inc. 的商标，Tesla 是 Tesla, Inc. 的商标；本项目与 Apple、Tesla 以及上述上游项目的作者没有隶属或背书关系。
