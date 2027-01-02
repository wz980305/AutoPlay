# AutoPlay 安装使用说明

适用于刷成 mu300-linux OpenWrt 25.12 的中兴 F50（型号 MU300，内核 5.4）。这份说明写的是 1.8.6，每一版改了什么见[变更记录](../CHANGELOG.md)。

不熟悉命令行时，把同一目录里的 [AI 安装说明](AI安装说明.md)交给一个 AI 助手，它会按下面的步骤一步一步带你装。已经装好 1.3.1 或更新版本的盒子，升级不用看这份说明，在「AutoPlay 设置」的「更新」里点「立即升级」即可。

| 想做的事 | 看哪一节 |
|---|---|
| 装一台新盒子 | [一、安装](#一安装)，[二、域名和证书](#二域名和证书)，[三、第一次上车](#三第一次上车) |
| 平时使用，换另一部 iPhone | [四、日常使用](#四日常使用) |
| 车里没有声音 | [五、声音](#五声音) |
| 升级 AutoPlay 或者盒子的系统 | [六、升级](#六升级) |
| 哪里不对，画面上的一句话是什么意思 | [七、出问题时](#七出问题时) |
| 送人，或者不用了 | [八、恢复出厂设置和卸载](#八恢复出厂设置和卸载) |

## 一、安装

### 1. 准备

- F50 已按 [mu300-linux](https://github.com/dikeckaan/mu300-linux) 的文档刷成它的 OpenWrt 镜像，电脑能打开 `http://192.168.77.1` 并用 root 登录。刷机步骤本项目不写，实测的那台原厂固件是 B13。
- 盒子里有能上网的 SIM 卡。安装时要下载依赖，以后续期证书和特斯拉的联网检测也靠它。
- 一台电脑，连着盒子的 Wi-Fi 或者用 USB 线连着盒子。macOS 和 Linux 用终端，Windows 用 PowerShell。
- CarPlay 配件认证文件 `identity.pk8` 和 `certificate.p7b`。项目不附带，也不说明从哪里取得。没有它们时其余部分照样能装好，车里不会有 CarPlay 画面。

### 2. 下载安装包

打开 [Releases 页](https://github.com/wz980305/AutoPlay/releases/latest)，在一个空文件夹里放好这 5 个文件。

- `autoplay-1.8.6-r1.apk`
- `autoplay-jre-*_<架构>.apk`，F50 一般是 `aarch64_generic`，在盒子上运行 `cat /etc/apk/arch` 可以看到
- `luci-app-autoplay-*.apk`
- `luci-i18n-autoplay-zh-cn-*.apk`
- `SHA256SUMS`

浏览器下载返回 502 时，在 macOS 或 Linux 的终端里进入这个文件夹，改走 GitHub 的 API。

```sh
TAG=v1.8.6
curl -s https://api.github.com/repos/wz980305/AutoPlay/releases/tags/$TAG \
  | python3 -c 'import json,sys; [print(a["url"], a["name"]) for a in json.load(sys.stdin)["assets"]]' \
  | grep -E ' (autoplay-[0-9].*|luci-.*|autoplay-jre-.*_aarch64_generic\.apk|SHA256SUMS)$' \
  | while read url name; do curl -fL -H 'Accept: application/octet-stream' -o "$name" "$url"; done
```

核对文件没有下坏。应该有 4 行，每行以 `OK` 结尾。Linux 把 `shasum -a 256` 换成 `sha256sum`，Windows 的写法在 AI 安装说明第 3 步。

```sh
grep -E 'autoplay-[0-9]|luci-|aarch64_generic' SHA256SUMS | shasum -a 256 -c -
```

### 3. 传到盒子并安装

安装会改两处网络设置，SSH 会断开一次，这是正常的。盒子的局域网地址从 `192.168.77.1` 换成 `100.96.0.1`，因为特斯拉的浏览器打不开私网地址。5 GHz 热点设成国家码 CN、信道 149，因为镜像自带的国家码 TR 没有特斯拉能搜到的信道。你在 LuCI 里改过的 149 到 165 之间的信道会保留。

在电脑上把 4 个安装包传过去，再登录盒子。

```sh
scp -O autoplay-*.apk luci-*.apk root@192.168.77.1:/tmp/
ssh root@192.168.77.1
```

在盒子上开始安装。它在后台运行，SSH 断开也不会打断。

```sh
cd /tmp && nohup sh -c 'apk update && apk add --allow-untrusted ./autoplay-jre-*.apk ./autoplay-[0-9]*.apk ./luci-app-autoplay-*.apk ./luci-i18n-autoplay-zh-cn-*.apk; echo "EXIT=$?"' > /tmp/autoplay-install.log 2>&1 &
```

两三分钟后，电脑重新连一次盒子的 Wi-Fi，名字和密码不变，用新地址登录并看结果。最后一行应该是 `EXIT=0`。

```sh
ssh root@100.96.0.1
tail -n 5 /tmp/autoplay-install.log
```

### 4. 准备蓝牙

F50 的蓝牙要用 AutoPlay 自带的一套 BlueZ。在盒子上运行下面这行，成功时能看到 `BlueZ runtime ready`。

```sh
python3 /opt/autoplay/board_zte_f50.py --setup && /etc/init.d/autoplay restart
```

不要执行 `apk add bluez-daemon`，它会带进和内核不匹配的模块。

### 5. 放认证文件

在电脑上进入放着这两个文件的文件夹，传到盒子。盒子几秒内会发现它们，自己开始工作，不用重启。

```sh
scp -O identity.pk8 certificate.p7b root@100.96.0.1:/opt/autoplay/identity/offline-mfi/
```

装好以后，电脑浏览器打开 `http://100.96.0.1:18080/`，这是「AutoPlay 设置」页。顶部「盒子」和热点两个圆点是绿色，页面上没有红色提示，就可以往下做。

## 二、域名和证书

车机打开自己的域名时没有安全警告，地址栏里只有域名。不设域名时，车机打开的是 `https://autoplay.lan/`，会有警告，警告页能不能点过去还没有在车上验证过，所以建议做这一步。

电脑浏览器打开 `http://100.96.0.1/`，这是 OpenWrt 的后台 LuCI。用 root 登录，进「服务 → AutoPlay」的「自定义域名」，选一家 DNS 服务商。

- DuckDNS 是免费的。在 duckdns.org 注册并添加一个子域名，把子域名和页面上的 token 填进来。国内 SIM 卡访问它是否顺畅还没有验证过。
- 腾讯云（DNSPod）用于你自己的域名。填完整域名（例如 `car.example.com`），再填 DNSPod 控制台里创建的 API Token 的 ID 和 Token。还要在 DNSPod 控制台给这个域名加一条 A 记录，指向 `100.96.0.2`。

点「保存并应用」，CarPlay 会短暂中断。几分钟后，「AutoPlay 设置」的「网络」里「证书」一行出现有效期，就可以用了。没有申请到时，这一行写着原因和该做什么。换上新证书时如果有人正在看 CarPlay 画面，盒子会等到画面关闭。

证书由 Let's Encrypt 签发，盒子在有效期剩最后三分之一时自动续期，所以 SIM 卡要一直能上网。DNSPod 的 API Token 能改整个账号的解析记录，只填在自己的盒子上，它存在盒子的 `/etc/config/autoplay` 里，只有 root 能读，恢复出厂设置会清除。

用命令行设置时，在盒子上运行其中一组，再执行 `uci commit autoplay && /etc/init.d/autoplay restart`。

```sh
uci set autoplay.main.dns_provider=duckdns
uci set autoplay.main.duckdns_domain=<子域名>
uci set autoplay.main.duckdns_token=<token>
```

```sh
uci set autoplay.main.dns_provider=dnspod
uci set autoplay.main.own_domain=<完整域名>
uci set autoplay.main.dnspod_id=<DNSPod API ID>
uci set autoplay.main.dnspod_token=<DNSPod API Token>
```

## 三、第一次上车

停着车做。

1. 把 F50 插到车上的 USB 口。要用 5 V、3 A 以上、打火时不断电的口，线短而粗，加一块散热片，别放在太阳晒得到的地方。
2. iPhone 连上特斯拉的蓝牙，并在车上把它选为媒体来源。所有声音都从这里出来。
3. 车机的 Wi-Fi 连上 AutoPlay 热点，也就是 F50 的 Wi-Fi，并打开「行驶中保持连接」，否则一挂挡 Wi-Fi 就断。
4. 车机浏览器打开 `https://<你的域名>/`，把它加进收藏。这一页现在写着「尚未添加 iPhone」，点「添加 iPhone」就到了「AutoPlay 设置」页，在那里再点一次「添加 iPhone」。
5. iPhone 打开「设置 → 蓝牙」，停在这一页。车机的「附近的 iPhone」里出现它的名字后点一下，两边显示的六位数字相同时，两边都点「配对」。
6. iPhone 会自己连上 AutoPlay 热点。点车机左上角的 ‹ 回到 CarPlay 页面，画面出来就配好了。

配对时要添加的那部 iPhone 要停在自己的蓝牙页面，不能同时用它打开网页，所以「添加 iPhone」在车机、电脑或者另一部手机上点。

## 四、日常使用

上车打开收藏的地址，或者浏览器里还开着的那一页。盒子通电后大约 40 秒 CarPlay 就能用。收藏的是自己的域名、并且打开过一次以后，在这之前打开也没关系，盒子好了页面会自己接上。

| 页面 | 地址 | 怎么进 |
|---|---|---|
| CarPlay 画面 | `https://<你的域名>/`，没有域名时是 `https://autoplay.lan/` | 车机浏览器的收藏 |
| 「AutoPlay」面板 | 同一页 | 点 CarPlay 主屏上的「AutoPlay」图标，它可能在主屏的第二页 |
| AutoPlay 设置 | `http://100.96.0.1:18080/` | 面板的「连接」，或者连着热点的手机和电脑直接打开 |
| LuCI 后台 | `http://100.96.0.1/` | 「服务 → AutoPlay」 |

### 几部 iPhone

每部 iPhone 都按第三节添加一次。车机打开 CarPlay 页面后，盒子先请上次用的那部，没有回应就轮流请其他的，最长 3 分钟。请的是谁、没连上的原因都写在页面上，点「连接 iPhone」会再请一轮。

两部都在车里而想换一部时，在「AutoPlay 设置」的「iPhone」里点要用的那部，再点「接入 CarPlay」。想结束 CarPlay 时，点写着「正在使用」的那部，再点「断开 CarPlay」。断开以后盒子不会马上把它请回来，要用时在 CarPlay 页面点「连接 iPhone」。

### 画面和颜色

「AutoPlay」面板的「显示」里，「CarPlay 内容大小」有大、标准、小三档，「小」最接近 iPhone 打开 Smart Display Zoom 之后的样子。「常用」里的「夜间模式」默认是「日落到日出」，和 iPhone 的自动外观同时切换。没有页面在看画面 5 分钟后，盒子会结束 CarPlay，iPhone 不再发送画面，再打开页面就会回来。停车时盒子一直通着电的车上，带着 iPhone 离开两分钟以上再回来，盒子会先请它一次，打开页面时画面已经在了。

### 使用车辆定位

默认关闭，CarPlay 导航用 iPhone 自己的定位。iPhone 放在中控下方、包里或者开在高楼之间定位差时，可以把车的位置交给它。

1. 停着车，打开「AutoPlay」面板「常用」里的「使用车辆定位」。浏览器问是否允许使用位置时点允许。CarPlay 会重新连接一次，约 5 秒。
2. 在中国大陆，下面会出现「坐标系」，默认「自动」，一般不用动。想核对时打开 iPhone 的「指南针」看底部的经纬度，再点「坐标系」，「自动」下面那一行应该和它一致。
3. 浏览器关掉或者切到后台时，盒子收不到位置，iPhone 用回自己的定位。位置只在盒子的内存里经过，不写日志，不保存。

有报告说部分特斯拉固件在允许位置后浏览器会崩溃，多为 Intel 的 MCU2。遇到时关掉这个开关，或者在浏览器里撤销本站的位置权限。更多说明在 [LOCATION](../docs/LOCATION.md)。

## 五、声音

音乐、导航播报、通话和 Siri 都由 iPhone 经特斯拉的蓝牙播出，CarPlay 页面本身没有声音，也没有声音设置。iPhone 没有连着特斯拉的蓝牙时，声音从 iPhone 自己出来。

CarPlay 里在播放而车里没有声音，多半是车机的媒体来源不在手机上。用过车机自带的 Apple Music、QQ 音乐或者收音机以后，车有时不会自己切回来，在车机的媒体播放器里把来源选回手机即可。不想再遇到时，退出车机自带 Apple Music 的登录，CarPlay 里是同一个资料库。来源已经是手机仍然没有声音时，按第七节反馈。原理在 [AUDIO](../docs/AUDIO.md)。

## 六、升级

### AutoPlay

盒子每天检查一次有没有新版本。有的时候，CarPlay 页面和面板里的「AutoPlay 设置」一行有红色角标，「更新」里写着版本号和这一版改了什么。停车后点「立即升级」，下载时有进度条，安装时 CarPlay 断开大约一分钟，完成后自动恢复。

盒子先下载当前版本作退路，再备份配对、证书和设置，新版本起不来就自动退回。所有文件都核对签名，下载不到 GitHub 时换用镜像，镜像改不了内容。不想让它检查时，在 LuCI「服务 → AutoPlay → 程序更新」里关掉。

1.3.0 和更早的版本没有项目自己的公钥，要按第一节手动装一次新版本，配对、证书和设置都会保留。那时盒子的地址已经是 `100.96.0.1`。

### 盒子的系统

盒子的系统由 mu300-linux 提供，用它自己的命令 `mu300-update` 更新。AutoPlay 的软件包是从文件装的，要先登记，更新后才会被装回来。配对、证书、设置和认证文件不受影响。下面的步骤按 mu300-linux 的脚本写成，还没有在真机上完整跑过，请在不急着用车时做，不要加 `--no-rollback`。停车并断开 CarPlay，SIM 卡能上网，经 SSH 在盒子上操作。

1. 在「AutoPlay 设置」把 AutoPlay 升到最新版。
2. 登记并确认，第二条应列出 `autoplay`、`autoplay-jre`、`luci-app-autoplay` 和 `luci-i18n-autoplay-zh-cn`。首次登记会下载约 45 MB。

   ```sh
   python3 /opt/autoplay/update.py keep
   mu300-user-packages keep
   ```
3. 看一眼现状。内核要保持 5.4，不要执行 `mu300-update kernel 6.18` 之类的命令。

   ```sh
   mu300-update check
   mu300-update kernel
   ```
4. 备份 AutoPlay 的数据，再从 `/tmp` 拷到电脑上。里面有配对密钥，自己保管。

   ```sh
   tar czf /tmp/autoplay-state.tgz -C / opt/autoplay/state etc/config/autoplay
   ```
5. 更新系统，等它重启。

   ```sh
   mu300-update apply
   ```
6. 重启后盒子要能上网。查看装回的情况，四个包没有全回来时运行 `mu300-user-packages retry`，必要时两次。

   ```sh
   mu300-user-packages status
   ```
7. 打开「AutoPlay 设置」，「iPhone」分类顶部的圆点应该是绿色，再连一次 iPhone。
8. 不行就退回原来的系统，命令是 `mu300-update rollback`。

较新的 mu300-linux 默认打开没有密码的 USB 调试，插上盒子 USB 口的电脑能直接拿到管理员权限。不需要时运行 `mu300-usb adb off` 关掉，更新系统后仍然保持关闭。

## 七、出问题时

安装过程中的报错见 [AI 安装说明](AI安装说明.md)末尾的表。

| 看到的 | 多半是 | 怎么办 |
|---|---|---|
| 车机搜不到 AutoPlay 热点 | 信道不在 149 到 165 之间 | 在 LuCI「网络 → 无线」把国家设为 CN，信道设为 149 |
| 一挂挡 Wi-Fi 就断 | 车机没有打开「行驶中保持连接」 | 在车机的 Wi-Fi 设置里打开 |
| 浏览器说连接不安全 | 没有设域名，或者证书过期 | 按第二节设域名。「AutoPlay 设置」的「网络」里写着有效期或者没有申请到的原因 |
| 「盒子正在启动，或车机尚未连上 AutoPlay 热点」 | 盒子刚通电 | 等到通电后约 40 秒，页面会自己接上 |
| 「无法连接盒子，请检查盒子电源和 AutoPlay 热点」 | 盒子没有电，或者车机连着别的 Wi-Fi | 看 USB 口和线，再看车机的 Wi-Fi |
| 「没有找到「你的 iPhone」，请确认它的蓝牙已打开」 | iPhone 不在车里，或者蓝牙关着 | 打开 iPhone 的蓝牙，点「连接 iPhone」 |
| 「没有接受连接，请解锁后再试」 | iPhone 锁着，或者刚重启过 | 解锁后点「连接 iPhone」 |
| 「没有加入 AutoPlay 热点，请打开它的无线局域网」 | iPhone 的无线局域网关着 | 在 iPhone 的「设置」里打开，控制中心里的开关只管到第二天 |
| 「已不再与盒子配对，请重新添加」 | 在 iPhone 的蓝牙里忽略过 AutoPlay，或者还原过网络设置 | 在「AutoPlay 设置」点「添加 iPhone」，点写着「重新配对」的那部 |
| 「CarPlay 已断开」 | 在「AutoPlay 设置」里断开过 | 点「连接 iPhone」 |
| 「没有找到 iPhone」 | 要添加的 iPhone 没有停在「设置 → 蓝牙」 | 停在那一页，点「重新搜索」 |
| 「缺少 CarPlay 认证文件」 | 文件没放，或者名字、位置不对 | 按第一节第 5 步放好，名字要正好是 `identity.pk8` 和 `certificate.p7b` |
| 「CarPlay 认证文件无法使用」 | 文件传坏了，或者两个文件不是一对 | 重新传一次 |
| 「盒子的蓝牙未启动」 | 蓝牙芯片没有起来 | 等一分钟，不行就重启盒子，再不行就按下面反馈 |
| 有画面，没有声音 | 车机的媒体来源不在手机上 | 见第五节 |
| 画面卡 | 盒子过热，正在降速 | 在「AutoPlay 设置」的「高级」里看盒子温度，移到晒不到的地方。温度正常时把面板「显示」里的帧率改成 30 |
| 「上次升级未完成」 | 下载中断，或者新版本没有起来 | 原来的版本还在用，下面写着原因，再点一次「立即升级」 |
| 有画面，找不到设置 | 入口在 CarPlay 主屏上 | 点「AutoPlay」图标，它可能在主屏的第二页 |

还是不行时，在「AutoPlay 设置」的「高级」里点「下载诊断记录」。在车机上点会出现一个二维码，用连着 AutoPlay 热点的 iPhone 扫码下载，在手机或电脑上点就直接下载。把它附在 GitHub 的 [Issue](https://github.com/wz980305/AutoPlay/issues/new/choose) 里，写上当时画面上的话和大约几点。诊断记录里没有热点名、密码和完整的设备地址，贴出来之前还是请先看一遍。

## 八、恢复出厂设置和卸载

「AutoPlay 设置」的「高级」里有「恢复出厂设置」，它删除已添加的 iPhone、证书、密钥和设置，认证文件要另外输入一行字才会删除。盒子重新启动后像刚装好一样。

卸载时在盒子上运行下面这行。`/opt/autoplay/` 里的配对、证书和认证文件会留下，局域网地址也不会自动改回 `192.168.77.1`。

```sh
apk del luci-i18n-autoplay-zh-cn luci-app-autoplay autoplay autoplay-jre
```

## 九、自己编译

需要 JDK 21、Node 22 和 Docker。`sh box/scripts/release.sh 1.8.6` 和 GitHub Actions 里跑的是同一条，产物在 `out/release-1.8.6/`。分步的做法和每一步的产物见 [BUILD](../docs/BUILD.md)。
