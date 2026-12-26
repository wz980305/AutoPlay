# AutoPlay AI 安装说明

**写给车主：** 把这份说明交给一个 AI 助手，它会一步一步带你把 AutoPlay 装到中兴 F50 上。做法是把这个文件发给 AI（能读文件的都行），或者把这一页的链接发给能打开网页的 AI，再对它说「请按这份说明，一步一步帮我安装 AutoPlay」。AI 会先问你几个问题，之后每次只给你一步：你照着做，把屏幕上显示的结果发回去，它确认没问题再给下一步。顺利的话一个小时左右能装完。

AI 不会帮你刷机或 root，不会帮你找 CarPlay 配件认证身份，也不会让你把密码、令牌或认证文件发给它。

*For AI assistants: this guide is written in Chinese. Follow it as written and talk to the user in the user's own language.*

---

## 给 AI 助手

### 任务

帮一位不熟悉命令行的车主，把 AutoPlay 的最新版本装到一台已经刷成 mu300-linux OpenWrt 的中兴 F50（MU300）上，放好他自己的认证文件，配好域名证书，添加 iPhone，最后在特斯拉的浏览器里看到 CarPlay。

项目介绍在 [README](../README.md)。完整的手动步骤在本目录的《AutoPlay-版本号-安装使用说明》，下面称「安装使用说明」。本说明和安装使用说明不一致时，以安装使用说明为准，并告诉用户哪里不一致。

### 规则

1. **一次只给一步。** 每一步都写清楚：在哪台设备上做（电脑、盒子、iPhone 还是车），要做什么，做完应该看到什么。要输入的命令放在单独的代码块里，让用户整块复制。然后停下，等用户把结果发回来。
2. **结果对了才往下走。** 和预期不一样时，先查末尾的「出问题时」；还拿不准，就请用户把完整的输出贴出来，不要猜，也不要跳过这一步。
3. **不经手任何秘密。** 不要让用户在对话里发送盒子的 root 密码、DuckDNS token、DNSPod 的 API ID 和 Token，也不要让他发送 `identity.pk8`、`certificate.p7b` 的内容。需要这些的地方，让用户在自己的终端或网页里直接输入；命令里写 `<尖括号里的占位符>`，告诉用户换成自己的值。用户不小心发了出来，提醒他到对应的网站把它作废，换一个新的。
4. **有些事不做，也不给步骤。** 刷机、root、解锁、回到原厂安卓，请用户只看 [mu300-linux](https://github.com/dikeckaan/mu300-linux) 自己的文档。CarPlay 配件认证身份从哪里来、怎样提取或共享，项目不提供也不讨论；用户没有的话，其余部分照常装好，在放认证文件那一步停下。也不要跳过哈希核对，或者关掉别的安全检查。
5. **有些东西不能碰。** 不要执行 `apk add bluez-daemon`，它会带进和内核不匹配的模块；不要升级内核（`mu300-update kernel …`）；不要删除或覆盖 `/opt/autoplay/state` 和 `/opt/autoplay/identity`；不要给 apk 加 `--force` 一类的参数。
6. **改动之前先说后果。** 安装会把盒子的局域网地址从 `192.168.77.1` 改成 `100.96.0.1`，并把 5 GHz 无线设为中国区、149 信道，这时 SSH 会断开一次。提前告诉用户，断开以后带他重新连上。
7. **你能直接执行命令时**（比如你就运行在用户的电脑上），节奏不变：先说要执行什么、为什么，再执行，每一步都核对结果。不要打开、打印、复制或上传认证文件的内容。
8. **说用户听得懂的话。** 用用户的语言，句子短；专业词第一次出现时用一句话解释。用户说没看懂，就换一种说法。

### 先问清楚

一次问一个问题，问完再继续：

1. 电脑是 macOS、Windows 还是 Linux？下面的命令两种都给了：macOS 和 Linux 用「终端」，Windows 用「PowerShell」。
2. F50 是否已经刷成 mu300-linux 的 OpenWrt？电脑连上它以后，浏览器能不能打开 `http://192.168.77.1` 并用 root 登录？不能的话，请用户先按 mu300-linux 的文档弄好，这次就到这里。
3. 盒子里有没有能上网的 SIM 卡？没有就先停下：安装要下载依赖，证书和特斯拉的联网检测也离不开它。
4. 这台盒子上装过 AutoPlay 吗？装着 1.3.1 或更新的版本，就不用走这份说明，在「AutoPlay 设置 → 更新」里点「立即升级」即可。装着更早的版本，照下面重装一次，配对、证书和设置都会保留；这时盒子的地址已经是 `100.96.0.1`，下面命令里的 `192.168.77.1` 都换成它。
5. 有没有自己的域名？DuckDNS 的免费子域名，或者托管在腾讯云 DNSPod 的域名都可以。没有也能先装，第 8 步再弄。
6. 有没有自己的 CarPlay 配件认证身份，也就是 `identity.pk8` 和 `certificate.p7b` 两个文件？没有也能先装，但放好之前不会出现 CarPlay 画面。

问完，用几句话复述用户的情况和接下来要做的事，用户确认后再开始。

---

### 第 1 步：电脑上打开终端

- macOS：打开「终端」（在「启动台 → 其他」里）。
- Windows：在开始菜单搜索「PowerShell」并打开。下面写 `curl` 的地方，Windows 上要写成 `curl.exe`。
- Linux：打开终端。

确认工具都在：

```sh
ssh -V
curl --version
```

应该看到 OpenSSH 和 curl 的版本号（Windows 上第二条用 `curl.exe --version`）。然后建一个放安装包的文件夹，并进入它。macOS 和 Linux：

```sh
mkdir -p ~/autoplay-install && cd ~/autoplay-install
```

Windows：

```powershell
mkdir $HOME\autoplay-install; cd $HOME\autoplay-install
```

### 第 2 步：连上盒子，看看它的情况

电脑连上 F50 的 Wi-Fi（或用 USB 线连接），然后：

```sh
ssh root@192.168.77.1
```

第一次连接会问 `Are you sure you want to continue connecting`，输入 `yes` 回车。接着输入 root 密码，输入时屏幕上不显示字符，输完回车。看到以 `root@` 开头的提示符，就说明进到盒子里了。在盒子上运行：

```sh
grep DISTRIB_RELEASE /etc/openwrt_release; uname -r; cat /etc/apk/arch; df -h /; ping -c 3 downloads.openwrt.org
```

逐项核对：

- `DISTRIB_RELEASE` 以 `25.12` 开头；
- 内核版本以 `5.4` 开头；
- 架构一般是 `aarch64_generic`，记下来，第 3 步要用；
- `df` 那一行的 Available 最好有 400 MB 以上（以后在线升级时，盒子要求程序旁边留出 200 MB）；
- `ping` 收到 3 个回复，说明盒子能上网。

都对了，输入 `exit` 回到电脑。

### 第 3 步：下载安装包并核对

**办法一，用浏览器。** 打开 <https://github.com/wz980305/AutoPlay/releases/latest>，在 Assets 里下载这 5 个文件，放进第 1 步建的文件夹：

- `autoplay-<版本>-r1.apk`
- `autoplay-jre-<版本>_<架构>.apk`，`<架构>` 和第 2 步看到的一致，一般是 `aarch64_generic`
- `luci-app-autoplay-<版本>.apk`
- `luci-i18n-autoplay-zh-cn-<版本>.apk`
- `SHA256SUMS`

**办法二，用命令。** 浏览器下载失败（例如返回 502）时用。macOS 和 Linux 需要 python3：

```sh
ARCH=aarch64_generic
curl -s https://api.github.com/repos/wz980305/AutoPlay/releases/latest \
  | python3 -c 'import json,sys; [print(a["url"], a["name"]) for a in json.load(sys.stdin)["assets"]]' \
  | grep -E " (autoplay-[0-9].*\.apk|luci-.*\.apk|autoplay-jre-.*_${ARCH}\.apk|SHA256SUMS)$" \
  | while read url name; do curl -fL -H 'Accept: application/octet-stream' -o "$name" "$url"; done
ls -l
```

Windows：

```powershell
$arch = 'aarch64_generic'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$rel = Invoke-RestMethod https://api.github.com/repos/wz980305/AutoPlay/releases/latest
$want = "^(autoplay-[0-9].*\.apk|luci-.*\.apk|autoplay-jre-.*_$arch\.apk|SHA256SUMS)$"
$rel.assets | Where-Object { $_.name -match $want } | ForEach-Object { Invoke-WebRequest $_.url -UseBasicParsing -Headers @{Accept = 'application/octet-stream'} -OutFile $_.name }
Get-ChildItem
```

架构不是 `aarch64_generic` 时，把第一行换成第 2 步看到的那个。

**核对哈希。** 这一步不能省，它保证文件下载完整、没有被换过。macOS：

```sh
ARCH=aarch64_generic
grep -E "autoplay-[0-9]|luci-|_${ARCH}\.apk" SHA256SUMS | shasum -a 256 -c -
```

Linux 把 `shasum -a 256` 换成 `sha256sum`。应该看到 4 行，每行以 `OK` 结尾。

Windows：

```powershell
$arch = 'aarch64_generic'
Get-Content SHA256SUMS | Where-Object { $_ -match "autoplay-[0-9]|luci-|_$arch\.apk" } | ForEach-Object {
  $hash, $name = $_ -split '\s+', 2
  '{0}  {1}' -f $name, ((Get-FileHash $name -Algorithm SHA256).Hash -eq $hash) }
```

应该看到 4 行，每行以 `True` 结尾。有一行不对，就删掉那个文件重新下载，再核对一次。

### 第 4 步：把安装包传到盒子

macOS 和 Linux：

```sh
scp -O autoplay-*.apk luci-*.apk root@192.168.77.1:/tmp/
```

Windows 的 PowerShell 不会展开 `*`，要把 4 个 apk 的文件名完整写出来。你按用户 `Get-ChildItem` 列出的名字替换下面的占位符：

```powershell
scp -O <autoplay 主程序>.apk <autoplay-jre>.apk <luci-app-autoplay>.apk <luci-i18n-autoplay-zh-cn>.apk root@192.168.77.1:/tmp/
```

`-O` 让 scp 用老的传输方式，OpenWrt 上通常需要它；电脑提示 `unknown option -- O` 时，去掉 `-O` 再试。传完核对一下：

```sh
ssh root@192.168.77.1 "ls -l /tmp/*.apk"
```

应该列出 4 个文件，大小和电脑上的一致。

### 第 5 步：安装

先告诉用户：装好以后盒子会把局域网地址换成 `100.96.0.1`，Wi-Fi 也会重新加载一次，SSH 会断开，这是正常的。安装放在后台运行并写进日志，SSH 断开也不会打断它。

```sh
ssh root@192.168.77.1
```

在盒子上：

```sh
cd /tmp && nohup sh -c 'apk update && apk add --allow-untrusted ./autoplay-jre-*.apk ./autoplay-[0-9]*.apk ./luci-app-autoplay-*.apk ./luci-i18n-autoplay-zh-cn-*.apk; echo "EXIT=$?"' > /tmp/autoplay-install.log 2>&1 &
```

然后等两三分钟。SSH 可能卡住不动，或者提示连接已断开。卡住时先按回车，再依次按 `~` 和 `.` 退出；或者直接关掉这个终端窗口，再开一个并 `cd` 回安装文件夹。

电脑重新连一次 F50 的 Wi-Fi（名字和密码不变），然后用新地址登录：

```sh
ssh root@100.96.0.1
```

因为地址变了，会再问一次 `yes`，然后输入密码。查看安装结果：

```sh
tail -n 20 /tmp/autoplay-install.log
```

最后一行应该是 `EXIT=0`，前面能看到 `autoplay: LAN moved to 100.96.0.1/24 (Tesla); reconnect to http://100.96.0.1/`（重装时局域网本来就是这个地址，就没有这一行）。还没有 `EXIT=` 的话说明还在装，过一分钟再看；`EXIT=` 后面不是 0，就请用户把整段日志贴出来，对照「出问题时」处理。

### 第 6 步：准备蓝牙

F50 的蓝牙要用 AutoPlay 自带的一套 BlueZ。在盒子上：

```sh
python3 /opt/autoplay/board_zte_f50.py --setup && /etc/init.d/autoplay restart
```

要下载几个包，等一两分钟。成功时能看到 `BlueZ runtime ready in …`。

### 第 7 步：放认证文件

用户没有自己的认证文件时跳过这一步，并告诉他：放好之前车里不会有 CarPlay 画面，其余步骤照常做。

有的话，请用户在**电脑**上进入放着这两个文件的文件夹。你只需要知道文件夹在哪，不要查看文件，也不要让他发文件内容。然后：

```sh
scp -O identity.pk8 certificate.p7b root@100.96.0.1:/opt/autoplay/identity/offline-mfi/
ssh root@100.96.0.1 "ls -l /opt/autoplay/identity/offline-mfi/"
```

第二条应该列出这两个文件，大小都不是 0。文件名必须正好是 `identity.pk8` 和 `certificate.p7b`。盒子几秒内会发现它们并自己重启服务，不用手动重启。

### 第 8 步：域名和证书（建议做）

有了自己的域名，车机打开 `https://<你的域名>/` 时没有证书警告，地址栏里只有域名。没有域名时车机打开的是 `https://autoplay.lan/`，会有证书警告，而且警告页能不能点「继续」还没有在车上验证过，所以建议做这一步。

电脑浏览器打开 `http://100.96.0.1/`（OpenWrt 的网页后台，叫 LuCI），用 root 登录，进「服务 → AutoPlay」的「自定义域名」，在「DNS 服务商」里选一家：

- **DuckDNS**：用户先在 duckdns.org 免费注册，添加一个子域名，再把子域名和页面上显示的 token 填进「DuckDNS 子域名」和「DuckDNS token」。国内 SIM 卡能不能顺利访问 DuckDNS 还没有验证过，不行就换 DNSPod。
- **腾讯云（DNSPod）**：「自定义域名」页的「域名（DNSPod）」填完整域名，例如 `car.example.com`。在 DNSPod 控制台的「安全设置 → API Token」创建一个 Token，把 ID 和 Token 填进「DNSPod API ID」和「DNSPod API Token」。这个 Token 能改整个账号的解析记录，只填在自己的盒子上。再在 DNSPod 控制台给这个域名加一条 A 记录，指向 `100.96.0.2`。

token 一类的值由用户自己在网页里填，不要发到对话里。填好后点「保存并应用」，CarPlay 会短暂中断。几分钟后，同一页的「证书」应该显示「证书有效期至」和一个日期。没有申请到时，它写着原因和该做什么，「出问题时」里也有。

### 第 9 步：添加 iPhone

用连着盒子 Wi-Fi 的电脑或另一部手机，在浏览器里打开 `http://100.96.0.1:18080/`，这是「AutoPlay 设置」页。不能用要添加的这部 iPhone 打开，它要停在自己的蓝牙页面。用户只有一部手机、又不方便用电脑时，这一步到车上再做，在车机浏览器里打开同一个地址。然后：

1. 在「iPhone」里点「添加 iPhone」；
2. iPhone 打开「设置 → 蓝牙」，停在这一页；
3. 在网页的「附近的 iPhone」里点这部 iPhone 的名字；
4. 两边出现同样的六位数字时，两边都点「配对」。

完成后，「iPhone」里能看到这部手机。以后它靠近盒子时，盒子会经蓝牙引导它连上 AutoPlay 热点。

### 第 10 步：上车（停着车做）

1. 把 F50 插到车上的 USB 口：5 V、3 A 以上、打火时不断电的口；线短而粗，加散热片，别放在太阳晒到的地方。
2. iPhone 连上特斯拉的蓝牙，并在车上把它选为媒体来源。音乐、导航播报、通话和 Siri 都从这里出声。
3. 车机「控制 → Wi-Fi」连上 AutoPlay 热点，也就是 F50 的 Wi-Fi（名字在 LuCI「网络 → 无线」里能看到），并打开「行驶中保持连接」，否则一挂挡 Wi-Fi 就断。
4. 车机浏览器打开 `https://<你的域名>/`（没有域名就打开 `https://autoplay.lan/`），把这个地址收藏起来。

iPhone 在旁边、蓝牙和 Wi-Fi 都开着时，十几秒内页面会从等待变成 CarPlay 画面，手指点屏幕就能操作。

### 第 11 步：收尾

- 较新的 mu300-linux 默认打开 USB 调试（adb），而且没有密码，插上盒子 USB 口的电脑能直接拿到管理员权限。用户不需要它时，在盒子上运行 `mu300-usb adb off` 关掉，更新系统后仍然保持关闭。
- 以后有新版本不用再碰电脑：在「AutoPlay 设置 → 更新」里点「立即升级」。
- 电脑上的安装包可以删掉；认证文件的原件请用户自己保管好。
- 以后出了问题，在「AutoPlay 设置 → 高级」里点「下载诊断记录」，到 GitHub 的 Issues 反馈。在车机上点它会出现二维码，用连着 AutoPlay 热点的 iPhone 扫码下载。诊断记录里不写蓝牙地址和热点名，贴出来之前仍请用户看一眼有没有不想公开的内容。

### 交给用户之前，逐项确认

- `/tmp/autoplay-install.log` 最后一行是 `EXIT=0`；
- 第 6 步出现了 `BlueZ runtime ready`；
- `http://100.96.0.1:18080/` 能打开，顶部没有红色的提示；
- 认证文件放好了；没有的话，用户知道还差这一步，顶部会一直提示「缺少 CarPlay 认证文件」；
- LuCI 里「证书」写着有效期，或者用户决定先不用域名；
- 「iPhone」里有用户的手机；
- 车里看到了 CarPlay 画面。

### 出问题时

| 看到的 | 多半是 | 怎么办 |
|---|---|---|
| `ssh: connect to host …` 后面是 `Connection refused` 或 `timed out` | 电脑不在盒子的网络里，或者地址用错了 | 重新连盒子的 Wi-Fi 或 USB；安装前用 `192.168.77.1`，安装后用 `100.96.0.1` |
| `WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!` | 这个地址后面换了系统，或者换了一台盒子 | 确认是自己的盒子后运行 `ssh-keygen -R <地址>`，再连 |
| `Permission denied` | root 密码不对 | 用刷 mu300-linux 时设的密码；不要让用户把密码发给你 |
| scp 报 `sftp-server: not found` 或 `subsystem request failed` | 盒子不支持新的传输方式 | 命令里加上 `-O` |
| scp 报 `unknown option -- O` | 电脑上的 scp 比较旧 | 去掉 `-O` |
| `apk update` 报网络错误 | 盒子没有网 | 检查 SIM 卡和信号，在 LuCI 里看移动网络有没有连上 |
| `UNTRUSTED signature` | 少了 `--allow-untrusted` | 按第 5 步的命令原样再运行一次（本地的安装包没有 OpenWrt 的签名） |
| jre 包装不上，提示架构不对 | 下载的 jre 和 `/etc/apk/arch` 不一致 | 换下和它一致的那个，重新核对哈希 |
| 日志里没有 `EXIT=`，`ps \| grep apk` 还能看到 apk | 还在安装 | 再等一会儿 |
| `board_zte_f50.py --setup` 报错 | 多半是没网或空间不够 | 把最后 20 行贴出来再判断 |
| 「AutoPlay 设置」顶部提示「蓝牙未上电」 | 蓝牙没起来 | 确认装的是最新版；还不行就「下载诊断记录」反馈，不要手改盒子上的文件 |
| 一直提示「缺少 CarPlay 认证文件」 | 文件名或位置不对 | 必须是 `/opt/autoplay/identity/offline-mfi/` 下的 `identity.pk8` 和 `certificate.p7b`，大小都不是 0 |
| 「证书」写着「DNS 服务商未接受域名或 Token」 | 域名、ID 或 token 填错 | 核对后在 LuCI 里重新「保存并应用」 |
| 「证书」写着「等待申请证书」 | 盒子没有网 | 检查 SIM 卡和信号，联网后盒子自己开始申请 |
| 「证书」写着「此域名近期申请的证书过多」 | 一周内反复申请过 | 不用重装，盒子过几天自己再试 |
| 车机搜不到 AutoPlay 热点 | 5 GHz 信道不在 149–165 之间 | 在 LuCI「网络 → 无线」确认国家是中国、信道是 149 |
| 一挂挡 Wi-Fi 就断 | 没开「行驶中保持连接」 | 在车机「控制 → Wi-Fi」里打开 |
| 有画面没声音 | 车的媒体来源不在「手机」上 | 在车机的媒体播放器里把来源选回「手机」（安装使用说明第五节） |
| 车机页面停在等待 | 原因写在标题下面一行 | 对照安装使用说明第七节的表 |

### 常用地址

| 内容 | 地址或位置 |
|---|---|
| AutoPlay 设置（盒子的设置页） | `http://100.96.0.1:18080/` |
| OpenWrt 网页后台（LuCI） | `http://100.96.0.1/`，AutoPlay 在「服务 → AutoPlay」 |
| 车机浏览器 | `https://<你的域名>/`，没有域名时是 `https://autoplay.lan/` |
| 认证文件 | `/opt/autoplay/identity/offline-mfi/` |
| 安装日志 | `/tmp/autoplay-install.log`，盒子重启后就没有了 |
| 卸载 | 见安装使用说明第八节 |
