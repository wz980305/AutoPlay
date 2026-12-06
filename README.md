# AutoPlay

[English](README.en.md)

**用一台四百块左右的中兴 F50 随身 Wi-Fi，让特斯拉用上无线 CarPlay。**

F50 刷成 OpenWrt 并装上 AutoPlay 以后，iPhone 会像连普通 CarPlay 车机一样无线连上它。CarPlay 的画面显示在特斯拉车机自带的浏览器里，手指在屏幕上的操作直接传回 iPhone；音乐、导航播报、通话和 Siri 都走特斯拉自己的蓝牙。不用改车，也不用装 App，车里也不用再放一台安卓盒子。

<p align="center"><img src="docs/images/tesla-model3-carplay-2026-11-02.jpg" width="640" alt="Model 3 车机浏览器里的 CarPlay 主屏"> <img src="docs/images/f50-in-hand-2026-11-02.jpg" width="240" alt="手里的中兴 F50，车机上是 CarPlay"></p>

当前版本是 **1.7.2**（2026-12-06），每一版的改动见[变更记录](CHANGELOG.md)。安装步骤见[安装使用说明](交付资料/AutoPlay-1.7.2-安装使用说明.md)，也可以让 AI 助手照着 [AI 安装说明](交付资料/AI安装说明.md)带你装。两集宣传视频在 [B站](https://www.bilibili.com/video/BV1GSCTzNEje/)和 [YouTube](https://www.youtube.com/playlist?list=PLQb9kHwAViBk)。

## 能做到什么

| 功能 | 说明 |
| --- | --- |
| 无线连接 | 上车打开车机浏览器，iPhone 通过蓝牙拿到盒子热点的名字和密码，自己连上热点，CarPlay 就出现在大屏上。 |
| 大屏 CarPlay | 画面按车机浏览器窗口的实际尺寸生成，主屏、地图和小组件都能用手指点、划。底栏收起或展开时窗口形状会变，iPhone 会按新尺寸重新生成画面，不会拉伸。 |
| 声音与方向盘 | 音乐、导航播报、通话和 Siri 都从车上的音响出来，车机的媒体卡片和方向盘切歌照常能用。 |
| 设置面板 | 点 CarPlay 主屏上的「AutoPlay」打开设置面板，能调夜间模式、语言、CarPlay 内容大小、帧率、编码和兼容选项。盒子的「AutoPlay 设置」页也是同样的样式。两者的日间、夜间配色默认跟着日出日落切换；刚发生的事用浮在页面上的小胶囊提示，几秒后自己消失，不弹对话框。 |
| 在线升级 | 每个版本都由 GitHub Actions 编译、测试并签名发布。盒子发现新版本会在设置页提示，点「立即升级」就能装，新版本起不来会自动退回。 |
| 车辆定位（可选） | 可以把车的位置交给 CarPlay 导航，默认关闭；在中国大陆自动按 GCJ-02 坐标处理。 |

<p align="center"><img src="docs/images/autoplay-panel-model3-1.7.0.jpg" width="640" alt="Model 3 车机浏览器里打开的「AutoPlay」设置面板，「显示」页"><br><sub>CarPlay 主屏上的「AutoPlay」打开的设置面板（1.7.0，停车时拍摄）</sub></p>

## 宣传视频

<p align="center"><a href="https://www.bilibili.com/video/BV1GSCTzNEje/"><img src="docs/images/promo-video-zh.jpg" width="640" alt="宣传视频封面：特斯拉也能用 CarPlay"></a></p>

视频在 [B站](https://www.bilibili.com/video/BV1GSCTzNEje/)，一共两集，点上面的封面就能打开。P1「它能做什么？」是停车时拍的实车演示，P2「它是怎么做到的？」讲工作原理和特斯拉浏览器的限制。同样的两集也放在了 [YouTube 播放列表](https://www.youtube.com/playlist?list=PLQb9kHwAViBk)里，标题是英文的，画面带中英双语字幕。

## 你需要准备什么

| 准备什么 | 做什么用 | 说明 |
| --- | --- | --- |
| 中兴 F50（型号 MU300），四百块左右 | 运行 AutoPlay，负责蓝牙、5 GHz 热点和转发画面 | 刷成 [mu300-linux](https://github.com/dikeckaan/mu300-linux) 的 OpenWrt 25.12 镜像（厂商的 5.4 内核） |
| 能上网的 SIM 卡 | 签发和续期证书；特斯拉也不会停留在没有互联网的 Wi-Fi 上 | 插在 F50 里，必须有 |
| 一个自己的域名 | 车机打开 `https://<你的域名>/` 时没有证书警告 | DuckDNS 的子域名，或者托管在腾讯云 DNSPod 的域名。不配域名时，投屏页用 `autoplay.lan` 和盒子自签的证书，车机会报证书警告，能不能点过去还没有在实车上验证 |
| CarPlay 配件认证身份 | CarPlay 要求配件通过 Apple 的 MFi 认证 | `identity.pk8` 和 `certificate.p7b`，需要自己准备，项目不附带 |
| 一部 iPhone 和一辆特斯拉 | | 实车跑通的是 2022 款 Model 3（AMD 车机）和 iPhone 15 Pro |

我们这台 F50 的原厂固件是 B13。刷机、root 和刷回安卓，请只看 mu300-linux 自己的文档，本仓库不写这些步骤，也不判断哪个固件版本能刷。上游 DashPlay 针对 B16 原厂固件的刷机脚本我们没有用过，已经删掉。国内 SIM 能不能顺畅访问 DuckDNS 的接口还没有验证，所以另外加了 DNSPod 这条路。

AutoPlay 本身不是 Apple 认证的产品。仓库、安装包、文档和测试里都不含任何身份材料，程序也不会去下载，只读取你放进 `/opt/autoplay/identity/offline-mfi/` 的文件。公开流传的共享身份随时可能被撤销；怎样取得合法的身份，不在本项目讨论的范围内（`docs/SECURITY.md`、`NOTICE.md`）。

## 安装

不熟悉命令行的话，把 [AI 安装说明](交付资料/AI安装说明.md)交给一个 AI 助手，它会一步一步带你装好，不碰刷机，也不经手你的密码和认证文件。盒子设置页提示「缺少 CarPlay 认证文件」时，指的也是这份说明。完整的步骤和命令见[安装使用说明](交付资料/AutoPlay-1.7.2-安装使用说明.md)，大致分五步：

1. 按 mu300-linux 的文档把 F50 刷成它的 OpenWrt 镜像。本仓库不写这一步。
2. 从[最新的 Release](https://github.com/wz980305/AutoPlay/releases/latest) 下载四个软件包，按 `SHA256SUMS` 核对：`autoplay`（程序本体，装到 `/opt/autoplay`）、和盒子架构对应的 `autoplay-jre`（jlink 裁剪过的 Temurin 21，F50 一般用 `aarch64_generic`）、`luci-app-autoplay` 和它的中文翻译。也可以按 `docs/BUILD.md` 自己编译。把它们推到盒子上 `apk add`，再运行一次 `board_zte_f50.py --setup`，让 F50 的蓝牙用上私有的 BlueZ。不要 `apk add bluez-daemon`，它会带进不匹配的内核模块。安装脚本会把局域网改到 100.96.0.1，把 5 GHz 热点设成国家码 CN、信道 149；你在 LuCI 里改过的 149 到 165 之间的信道会保留。
3. 把 `identity.pk8` 和 `certificate.p7b` 放进 `/opt/autoplay/identity/offline-mfi/`，重启服务。
4. 在 LuCI「服务」菜单下的「AutoPlay」里打开「自定义域名」，填 DuckDNS 或 DNSPod 的凭证。盒子会自己向 Let's Encrypt 申请证书，并按时续期。
5. 把 F50 装到车上。用 5 V、3 A 以上、打火时不断电的 USB 口供电，线要短而粗，再加一块散热片，别放在太阳晒得到的地方。发热和供电是 F50 在车里最大的两个风险。

## 第一次上车

1. iPhone 连上特斯拉的蓝牙，并把它设为媒体来源。
2. 车机的 Wi-Fi 连上 AutoPlay 热点，并打开「行驶中保持连接」，否则一挂挡 Wi-Fi 就会断开。
3. 在车机浏览器里打开「AutoPlay 设置」页 `http://100.96.0.1:18080/`，点「添加 iPhone」。iPhone 打开「设置」里的「蓝牙」并停在那一页，在网页的「附近的 iPhone」里点它的名字，两边显示的六位数字相同时，两边都点「配对」。
4. 打开 `https://<你的域名>/`，把它加进收藏。画面出来就算配好了，以后上车打开这个收藏就行，iPhone 靠近盒子会自己连上。

## 日常使用

平时会用到三个页面：

- `https://<你的域名>/` 是**投屏页**，车机浏览器打开的就是它。等待、连接中、重连中这些状态都会写在页面上。画面出来以后，点 CarPlay 主屏上的「AutoPlay」图标会打开设置面板，等待画面里的「AutoPlay」一行打开的也是它。
- `http://100.96.0.1:18080/` 是 **AutoPlay 设置**页，也能从设置面板的「连接」里进来。左侧有四个分类：「iPhone」里看热点、盒子和 iPhone 之间的连接状态，添加或删除 iPhone；「网络」里是 AutoPlay 热点、车机要打开的地址和证书的有效期；「更新」里检查和安装新版本；「高级」里能看盒子温度、下载诊断记录、恢复出厂设置。从面板进来时，点左上角的 ‹ 回到面板。这个页面不需要 JavaScript 也能用。
- `http://100.96.0.1/` 是 **LuCI 后台**，「服务」菜单下的「AutoPlay」有四页：网络、iPhone、自定义域名和程序更新。

盒子每天会去 GitHub 查一次有没有新的签名版本（`docs/RELEASE.md`）。升级前，盒子先下载当前版本的安装包留作退路，再备份配对、证书和设置；新版本起不来就自动退回。升级时 CarPlay 会断开一分钟左右。还装着 1.3.1 以前版本的盒子，需要手动装一次新版本，因为新版本里才带着项目自己的公钥，之后就不用再碰电脑。配对、证书和身份文件都保存在 `/opt/autoplay/` 下。

## 原理

### 为什么是这条路

特斯拉的车机不支持 CarPlay，也不能装第三方应用，但自带的浏览器能用。所以现有的做法都是在浏览器里显示一个在别处生成的 CarPlay 画面，比如在车里放一台树莓派或安卓盒子，或者用一部旧手机中转。这些做法都要在车里多放一台不小的设备，接一根不短的线，还要解决发热和供电。

AutoPlay 想把这台额外的设备缩到最小。CarPlay 的工作方式是 iPhone 通过 AirPlay 把 H.264 或 H.265 视频流发给车机，车机只负责解码和显示。如果接收端既不解码也不转码，只把 iPhone 发来的视频原样转给特斯拉的浏览器，由浏览器用 WebCodecs 解码，那接收端剩下的就只有三件事：处理蓝牙和 AirPlay 连接、开 Wi-Fi 热点、转发数据。一台随身 Wi-Fi 足够做这三件事。中兴 F50 用的紫光展锐 T760 本来是手机芯片，带 5 GHz Wi-Fi 和蓝牙，插上 SIM 卡就能上网，接车上的 USB 口就有电。

所以项目只支持一种组合，就是一台 F50、一辆特斯拉加一部 iPhone。上游项目支持的其他车型、其他盒子、有线 CarPlay 和 macOS 接收端，在这里都删掉了。

### 一帧画面是怎么到屏幕上的

```mermaid
flowchart LR
    P["iPhone"]
    B["中兴 F50<br>AutoPlay 接收端"]
    C["特斯拉车机浏览器<br>WebCodecs 解码"]
    S["特斯拉的蓝牙"]
    P -->|"蓝牙 iAP2：热点名和密码"| B
    P -->|"5 GHz Wi-Fi：H.264 或 H.265 画面"| B
    B -->|"WSS：每一帧原样转发"| C
    C -.->|"触摸"| B
    B -.->|"触摸"| P
    P -->|"音乐、导航播报、通话、Siri"| S
```

上车后，F50 开着一个 5 GHz 热点。iPhone 靠近时，盒子通过蓝牙 iAP2 把热点的名字和密码告诉它，iPhone 自己连上热点，再按 CarPlay 的流程和盒子上的 JVM 接收端握手，完成配件认证、协商分辨率，然后开始发送画面。

接收端收到的每一帧 H.264 或 H.265 都原样经一条 WSS 连接推给车机浏览器里的投屏页。投屏页用 WebCodecs 解码，画到一块 canvas 上；手指在 canvas 上的按下、移动和抬起，都沿原路传回 iPhone。

声音不走这条路。接收端不向 iPhone 提供任何音频格式，iPhone 就按不在 CarPlay 时的规则，把音乐、导航播报、通话和 Siri 交给已连接的蓝牙设备，也就是特斯拉本身。所以投屏页不出声，上车也不需要先点一下开启声音（`docs/AUDIO.md`）。投屏页也不能播放音乐，因为行驶中的特斯拉会给播放音乐的网页弹出「视频只有声音」的横幅，横幅改变页面尺寸，CarPlay 就会每隔几秒重新协商一次。

车机打开的是 `https://<你的域名>/`，地址栏里只显示域名。盒子把这个域名解析到 AutoPlay 自己的地址 100.96.0.2，它的 443 端口转给投屏页（投屏页自己的端口仍是 18443，带端口的旧地址照样能打开），路由器的 100.96.0.1 保持 OpenWrt 原样。证书由盒子上的 acme.sh 通过 DNS-01 向 Let's Encrypt 申请，不需要开放任何端口。

更完整的架构见 `docs/ARCHITECTURE.md`，每个设计决定的理由见 `docs/DECISIONS.md`，特斯拉浏览器的限制和我们在实车上确认过的情况见 `docs/TESLA.md`。

### 特斯拉浏览器的限制，以及 AutoPlay 的做法

| 限制 | AutoPlay 的做法 |
| --- | --- |
| 浏览器打不开 192.168 这类私网地址 | 局域网固定在 100.96.0.1/24，100.64.0.0/10 这一段能打开 |
| 车不会停留在没有互联网的 Wi-Fi 上 | F50 插 SIM 卡真正上网，并应答车的联网检测 |
| 车只搜得到 5 GHz 的 149 到 165 信道，镜像自带的国家码 TR 没有这些信道 | 安装时把热点设成国家码 CN、信道 149 |
| 自签证书会报证书警告，地址栏还带着端口 | 用自己的域名和 Let's Encrypt 证书，地址栏只显示域名 |
| 车机窗口的形状会变（底栏收起或展开） | iPhone 按新尺寸重新生成画面，不拉伸 |
| iPhone 掉出热点后不会自己回来 | 盒子约 6 秒内通过蓝牙让它重新连上 |

车的位置也可以交给 CarPlay 导航，默认关闭。iPhone 收到不准的位置也会照用，所以盒子只发新鲜、连续的定位，不满足时就什么都不发。坐标系默认「自动」，在中国大陆按 GCJ-02 处理（`docs/LOCATION.md`）。

## 现在到了哪一步

实车跑通的组合是 2022 款 Model 3（AMD 车机）、iPhone 15 Pro（iOS 27.2）和刷了 OpenWrt 25.12 的 F50。1.0.0（2026-11-02）第一次在这台车上跑通，证书走的是 DNSPod 这条路，用国内 SIM 签发成功。最近一次是 2026-12-05 约两小时的实车使用（1.7.1），开机后约 42 秒 CarPlay 就能用，从邀请 iPhone 到画面出来 5 秒，三次连接都成功，没有出现错误或崩溃。

还没在车上确认的有这些：

- 屏幕键盘的修复。台架上复现不了车机弹出键盘的条件。
- 行驶中浏览器给新位置的频率。坐标系已由车主在一辆国行 Model 3 上对照 iPhone 的指南针核对过，1.5.0 起默认「自动」；别的车型或固件如果不一样，可以手动选。
- 日间和夜间配色，以及盒子设置页左上角的 ‹ 在车机浏览器里的样子。目前只在电脑的浏览器里按车机的窗口尺寸核对过。
- mu300-linux 系统更新以后重新装回 AutoPlay 的流程，还没有在真机上跑过。

其他已知但还没处理的事项列在 [CHANGELOG.md](CHANGELOG.md) 每一版的末尾，下一步要做什么、明确不做什么见 `docs/ROADMAP.md`。目前还没有长时间连续运行的数据。

## 仓库里有什么

| 目录 | 内容 | 来源 |
| --- | --- | --- |
| `receiver/` | Kotlin/JVM 接收端，负责蓝牙 iAP2、AirPlay 和 CarPlay、MFi 签名接口、WSS 服务；`receiver/web/` 里是用 TypeScript 写的投屏页 | 从 PlayPort 硬分叉而来，DashPlay 对 PlayPort 的 63 个补丁按原顺序落成了 git 历史，之后按只支持特斯拉的目标裁剪，去掉了有线、macOS、麦克风上行、正在播放和封面，以及小鹏的全屏家族（`receiver/docs/TRIM-LOG.md`） |
| `box/` | 盒子上的 Python，负责 procd 守护和分组件重启、F50 蓝牙启动、`/var/run/autoplay/status.json` 里的状态模型、设置页、证书维护、升级记录与回滚、恢复出厂设置 | 来自 DashPlay，删掉 Debian、N1、玩客云、STA 模式、外接路由、IPv6、本地 CA 和有线以后改名为 autoplay（`box/docs/TRIM-LOG.md`、`box/docs/STATUS-MODEL.md`） |
| `openwrt/` | `autoplay`、`autoplay-jre`、`luci-app-autoplay` 三个软件包的定义，LuCI 插件和它的中文翻译 | 来自 openwrt-dashplay |
| `tools/` | `probe/` 是在车机里打开就能把浏览器能力测一遍的网页，`f50/` 是配置加固和测量脚本，`car/` 是触摸延迟的测法 | 本项目新增 |
| `docs/` | 架构、决策记录、构建、测试、发布、特斯拉专项、声音、定位、安全、路线图和历次界面迭代的说明 | 本项目 |
| `交付资料/` | 安装使用说明和 AI 安装说明 | 本项目 |

怎么编译见 `docs/BUILD.md`，怎么跑测试见 `docs/TEST.md`。盒子侧的单元测试、投屏页的检查脚本、安装脚本和工具各自的测试，都能在台式机上跑。

## 参与

欢迎点 Star、提 Issue、发 PR。

- 遇到问题时，请在 [Issue](https://github.com/wz980305/AutoPlay/issues) 里写清车型和车机、iPhone 型号和 iOS 版本、AutoPlay 版本，并附上「AutoPlay 设置」页「高级」里下载的诊断记录。1.7.2 起诊断记录不写蓝牙地址和热点名，公开之前还是请先看一遍；域名凭证和认证身份文件不要贴出来。
- 想改代码的话，先看 `docs/DECISIONS.md` 里每个决定的来由，改完按 `docs/TEST.md` 把测试跑一遍，再发 PR。
- 觉得有用的话，点个 Star，能让更多特斯拉车主看到它。

## 来历、致谢与许可

AutoPlay 是 [PlayPort](https://github.com/youcci/playport)、[DashPlay](https://github.com/yizhixiaoheigou/DashPlay) 和 [openwrt-dashplay](https://github.com/yizhixiaoheigou/openwrt-dashplay) 的 GPL-3.0 硬分叉，它们又建立在 [DiPlay](https://github.com/shihabal3amri/DiPlay)、[xcertplay](https://github.com/shilapi/xcertplay) 和 WheelPlay 之上。F50 的蓝牙初始化、特斯拉模式、浏览器兼容修复和一批可靠性经验，都来自 DashPlay 作者的实车工作。完整的署名链在 `NOTICE.md`。

许可证是 GPL-3.0（`LICENSE`）。CarPlay、iPhone、AirPlay 和 MFi 是 Apple Inc. 的商标，Tesla 是 Tesla, Inc. 的商标。本项目与 Apple、Tesla 以及上述上游项目的作者没有隶属或背书关系。
