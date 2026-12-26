"""The box page in English (review 2026-12-27).

The CarPlay page speaks Chinese and English, LuCI does, the README and one of the two videos are in English, and the page
in between, on which an iPhone has to be added, was in Chinese only: whoever does not read it got no further than the
list of iPhones.

The page is written in Chinese as before and turned into English as a whole, on its way out (english()): every piece of
text by the table below, or by a pattern where something is filled in. What is not in either is left as it is, so a name
or a Wi-Fi's stays what it was. test_settings_en.py takes every Chinese string out of the programs the page speaks for
and fails for one that has no English here.

Which language: the one the CarPlay page is in, which hands it over with its link (lang=, kept in a cookie); for a
browser that came by itself, its own (language()). The rules for English copy are the owner's: no colons, no semicolons,
no fragments where a sentence is meant.
"""
from html import escape, unescape
import re

HAN = re.compile("[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")
COOKIE = "autoplay-lang"
# What the factory reset asks to have typed; the Chinese words stand in factory_reset.py and do as well.
RESET_CONFIRMATION, IDENTITY_CONFIRMATION = "reset", "delete files"

TEXT = {
    # The bar, the categories, the way out
    "AutoPlay 设置": "AutoPlay settings", "返回": "Back", "取消": "Cancel", "CarPlay 画面": "CarPlay", "分类": "Categories",
    "网络": "Network", "更新": "Updates", "高级": "Advanced",
    # The chain and the iPhones
    "盒子": "Box", "运行中": "Running", "正在启动": "Starting", "程序反复重启": "Keeps restarting", "蓝牙未启动": "No Bluetooth",
    "AutoPlay 热点": "AutoPlay hotspot", "正在开启": "Starting", "正在使用": "In use", "正在接入": "Connecting", "正在接入…": "Connecting…",
    "正在添加": "Adding", "未添加": "None added", "上次使用": "Last used", "未连接": "Not connected", "尚未添加 iPhone": "No iPhone added yet",
    "接入 CarPlay": "Connect CarPlay", "断开 CarPlay": "Disconnect CarPlay", "删除此 iPhone…": "Remove this iPhone…",
    "删除此 iPhone": "Remove this iPhone", "删除 iPhone": "Remove iPhone", "添加 iPhone": "Add iPhone",
    "蓝牙就绪后才能添加或接入 iPhone。": "An iPhone can be added or connected once Bluetooth is ready.",
    "已拒绝此次配对。": "This pairing was declined.",
    # Adding one
    "附近的 iPhone": "iPhones nearby", "正在寻找附近的 iPhone…": "Looking for iPhones nearby…", "没有找到 iPhone": "No iPhone found",
    "重新搜索": "Search again", "重新配对": "Pair again", "配对": "Pair", "正在打开配对…": "Getting ready to pair…", "正在完成配对…": "Finishing pairing…",
    "请在要添加的 iPhone 上打开「设置 → 蓝牙」，并停留在该页面。": "On the iPhone you want to add, open Settings, then Bluetooth, and stay on that screen.",
    "断开并添加": "Disconnect and add", "添加时会断开 CarPlay。": "CarPlay disconnects while you add an iPhone.",
    "配对已取消或超时": "Pairing was cancelled or timed out", "请再点一次 iPhone 的名称。": "Tap the iPhone’s name again.",
    "iPhone 未确认配对": "The iPhone didn’t confirm", "请让 iPhone 停留在「设置 → 蓝牙」，再点一次它的名称。":
        "Keep the iPhone on Settings, Bluetooth, and tap its name again.",
    # What an action could not do
    "暂时无法断开 CarPlay，请稍后再试。": "CarPlay couldn’t be disconnected just now. Try again in a moment.",
    "CarPlay 正在使用中，请先断开再添加 iPhone。": "CarPlay is in use. Disconnect it before you add an iPhone.",
    "配对请求已变化，请重新核对配对码。": "The pairing request has changed. Check the code again.",
    "此 iPhone 已不在附近，请让它停留在「设置 → 蓝牙」。": "This iPhone is no longer nearby. Keep it on Settings, Bluetooth.",
    "此 iPhone 尚未配对，请先添加。": "This iPhone isn’t paired yet. Add it first.", "此 iPhone 已不在列表中。": "This iPhone is no longer in the list.",
    "页面已过期，请再试一次。": "This page was out of date. Try again.", "无法完成此操作，请再试一次。": "That didn’t work. Try again.",
    "网络请在 OpenWrt 后台设置。": "Networks are set up in OpenWrt.",
    # Network
    "名称": "Name", "在 OpenWrt 后台设置": "Set up in OpenWrt", "在车机浏览器打开": "Open in the car’s browser", "自定义域名": "Custom domain",
    "尚未设置": "Not set up", "车机打开 CarPlay 画面时会提示不安全，设置自定义域名后不再提示。":
        "The car warns that the CarPlay page isn’t secure. With a custom domain it no longer does.",
    "证书": "Certificate", "正在申请证书，通常需要几分钟": "The certificate is being requested. This usually takes a few minutes",
    "正在续签证书": "The certificate is being renewed", "等待申请证书：盒子联网后自动开始": "The certificate is requested once the box is online",
    "已保留原域名记录": "The domain’s old record was kept", "特斯拉无法打开当前地址，已保留原域名记录": "A Tesla can’t open this address, so the domain’s old record was kept",
    "DuckDNS 未接受子域名或 Token，请在 OpenWrt 后台核对": "DuckDNS didn’t accept the sub-domain or the token. Check both in OpenWrt",
    "SIM 卡尚未联网": "The SIM card isn’t online yet", "域名解析不到": "The domain couldn’t be looked up", "申请超时": "The request timed out",
    "网络中断": "The connection was lost", "证书内容不对": "The certificate wasn’t the right one", "申请未成功": "The request didn’t succeed",
    "DNS 服务商未接受域名或 Token": "The DNS provider didn’t accept the domain or the token", "此域名近期申请的证书过多": "Too many certificates were requested for this domain recently",
    "请在 OpenWrt 后台核对": "Check both in OpenWrt", "请过几天再看，盒子会自动重试": "The box tries again by itself. Look again in a few days",
    "请检查网络，盒子每小时重试": "Check the connection. The box tries again every hour",
    # Updates
    "程序更新": "Software update", "检查更新": "Check for updates", "正在检查更新…": "Checking for updates…", "当前版本": "Installed version",
    "正在升级": "Updating", "立即升级": "Update now", "已是最新": "Up to date", "上次升级": "Last update", "上次升级未完成": "The last update wasn’t finished",
    "检查更新失败": "Couldn’t check for updates", "完整更新说明": "Release notes", "请停车后再升级。": "Park before you update.",
    "安装时会断开 CarPlay，完成后自动恢复。": "CarPlay disconnects during installation and comes back by itself.",
    "更新清单未通过签名验证，已忽略。": "The update list wasn’t signed correctly and was ignored.",
    "更新清单未通过签名验证，已停止。": "The update list wasn’t signed correctly, so the update was stopped.",
    "无法连接 GitHub 和下载镜像，请稍后再试。": "GitHub and the download mirrors couldn’t be reached. Try again later.",
    "当前版本无法识别新的更新清单，请按安装说明手动升级。": "This version can’t read the new update list. Update by hand as the install guide describes.",
    "检查未完成，请稍后再试。": "The check wasn’t finished. Try again later.", "无法启动升级，请稍后再试。": "The update couldn’t be started. Try again later.",
    "正在升级，请稍候": "The update is running", "已开始升级": "The update has started", "正在开始升级": "Starting the update", "正在检查最新版本": "Checking for the latest version",
    "正在备份配对、证书和设置": "Backing up pairings, certificates and settings", "正在核对升级计划": "Checking the update plan", "正在安装": "Installing",
    "正在确认新版本运行正常": "Making sure the new version runs", "升级因断电或重启中断": "The update was cut off by a power loss or a restart",
    "CarPlay 正在使用中，请停车并断开后再升级。": "CarPlay is in use. Park and disconnect it before you update.",
    "下载的文件比预期大，已停止": "A download was larger than expected, so the update was stopped", "下载的文件与签名清单不符": "A download didn’t match the signed list",
    "系统缺少 openssl，无法核对签名": "openssl is missing, so the signature couldn’t be checked", "签名不对": "The signature is wrong",
    "更新清单格式不认识：请先手动升级到较新的版本": "The update list is of a kind this version can’t read. Update by hand to a newer version first",
    "此版本改动了系统": "This version changes the system", "未找到已安装的 autoplay 软件包": "The installed autoplay package wasn’t found",
    "回滚包校验清单的签名不对，无法信任回滚包，已停止升级": "The packages to go back to weren’t signed correctly, so the update was stopped",
    "当前版本的安装包校验不符，无法保证能退回，已停止": "The installed version’s packages didn’t check out, so there would be no way back and the update was stopped",
    "发布文件校验清单的签名不对": "The release’s checksums weren’t signed correctly", "新版本未能正常启动": "The new version didn’t start properly",
    "安装软件包时出错": "Installing the packages failed", "未通过运行检查": "The check of the running version failed", "设置页没有应答": "The settings page didn’t answer",
    # Advanced and the reset
    "盒子温度": "Box temperature", "过热，正在降速": "Hot, running slower", "下载诊断记录": "Download diagnostics", "用手机扫码下载": "Scan with a phone to download", "二维码": "QR code",
    "手机需连接 AutoPlay 热点。": "The phone has to be on the AutoPlay hotspot.", "下载到此设备": "Download to this device", "恢复出厂设置": "Factory reset",
    "会被删除": "This will be deleted", "已添加的 iPhone": "Added iPhones", "证书与密钥": "Certificates and keys", "设置与记录": "Settings and records",
    "确认": "Confirm", "同时删除认证文件": "Delete identity files too",
    "输入「重置」": f"Type “{RESET_CONFIRMATION}”", "输入「删除认证文件」": f"Type “{IDENTITY_CONFIRMATION}”",
    "确认词不正确，请输入「重置」。": f"That wasn’t the word. Type “{RESET_CONFIRMATION}”.",
    "已恢复出厂设置": "The box was reset to factory settings", "已恢复出厂设置并删除认证文件": "The box was reset to factory settings and the identity files were deleted",
    "盒子正在重新启动，之后请重新添加 iPhone。": "It is restarting. Add your iPhone again afterwards.",
    # Notices: Bluetooth
    "蓝牙正在上电": "Bluetooth is powering up", "蓝牙正在启动": "Bluetooth is starting", "蓝牙未上电": "Bluetooth has no power", "请重启盒子。": "Restart the box.",
    "蓝牙芯片初始化失败": "The Bluetooth chip didn’t start", "蓝牙芯片无响应": "The Bluetooth chip doesn’t respond", "安装未完成": "The installation isn’t finished",
    "请在盒子上运行 python3 /opt/autoplay/board_zte_f50.py --setup": "Run python3 /opt/autoplay/board_zte_f50.py --setup on the box.",
    "蓝牙被系统关闭": "Bluetooth was turned off by the system", "蓝牙被硬件开关关闭": "Bluetooth was turned off by a hardware switch",
    "蓝牙被另一个程序占用": "Another program is using Bluetooth", "蓝牙芯片已复位": "The Bluetooth chip was reset", "正在重新启动蓝牙，也可以重启盒子。": "Bluetooth is restarting. You can also restart the box.",
    "蓝牙数据被另一个程序占用": "Another program is using the Bluetooth data", "蓝牙程序已退出": "The Bluetooth program stopped",
    "蓝牙未能启动": "Bluetooth didn’t start", "正在重试，也可以重启盒子。": "The box keeps trying. You can also restart it.",
    # Notices: the rest
    "有一部 iPhone 已不再与此盒子配对": "One iPhone is no longer paired with this box",
    "请在这部 iPhone 上打开「设置 → 蓝牙」，再点「添加 iPhone」。": "On that iPhone, open Settings, then Bluetooth. Then tap Add iPhone.",
    "证书尚未申请成功": "There is no certificate yet", "盒子未联网，无法续签，请插入可上网的 SIM 卡。": "The box is offline and can’t renew the certificate. Insert a SIM card with data.",
    "联网后会自动续签。": "The box renews the certificate by itself once it is online.", "车机会提示不安全。": "The car warns that the page isn’t secure.",
    "缺少 CarPlay 认证文件": "CarPlay identity files are missing", "按「AI 安装说明」放置后将自动开始工作。": "Add them as the AI install guide describes. The box then starts by itself.",
    "CarPlay 认证文件无法使用": "The CarPlay identity files can’t be used", "请按「AI 安装说明」重新放置。": "Add them again as the AI install guide describes.",
    "CarPlay 不受影响": "CarPlay isn’t affected", "盒子无 4G 网络": "The box has no mobile data", "CarPlay 不受影响，车机自带的音乐、地图无法联网。": "CarPlay isn’t affected. The car’s own music and maps are offline.",
    "车机网络设置失败": "The car’s network setup failed", "正在降速，CarPlay 可能卡顿，请移至阴凉处。": "It is running slower and CarPlay may stutter. Move it out of the sun.",
    "联网检查需要一个明确的 LAN DHCP 和 dnsmasq 实例": "The connectivity checks need one LAN with DHCP and one dnsmasq",
    "联网检查别名地址已被 LAN 使用": "The address for the connectivity checks is already used in the LAN",
    "路由器的 Wi-Fi 均已关闭": "All of the router’s Wi-Fi networks are off", "AutoPlay 热点使用 2.4 GHz": "The AutoPlay hotspot uses 2.4 GHz",
    "iPhone 不支持当前加密方式，请选 WPA2 或 WPA3 个人，或不加密": "An iPhone can’t use this encryption. Choose WPA2 or WPA3 Personal, or none",
    "5 GHz 更稳定，国内请改用信道 149。": "5 GHz is steadier. Use channel 149 in China.", "AutoPlay 热点尚未就绪": "The AutoPlay hotspot isn’t ready yet",
    "请将 AutoPlay 热点改为信道 149 或 36，国家代码选 CN。": "Set the AutoPlay hotspot to channel 149 or 36, with country code CN.",
    "Tailscale 的防火墙会拦截特斯拉": "Tailscale’s firewall blocks the Tesla",
    "它丢弃来自其他网口的 100.64.0.0/10 地址，请在路由器上运行 tailscale set --netfilter-mode=off，并在 OpenWrt 防火墙中放行 tailscale0 的区域。":
        "It drops 100.64.0.0/10 addresses from other interfaces. Run tailscale set --netfilter-mode=off on the router and allow tailscale0’s zone in OpenWrt’s firewall.",
    "暂时无法检查特斯拉网段冲突": "The Tesla’s address range couldn’t be checked", "稍后会自动重试。": "The box tries again by itself.",
    "无法通过此地址打开 AutoPlay 设置": "AutoPlay settings can’t be opened at this address",
    "请连接 AutoPlay 热点后，从「AutoPlay → 连接 → AutoPlay 设置」打开。": "Join the AutoPlay hotspot, then open AutoPlay, Connection, AutoPlay settings.",
    "找不到此页面。": "This page doesn’t exist.", "找不到此页面": "This page doesn’t exist",
}

# Texts with something filled in: the parts in brackets are turned into English themselves where they are words.
PATTERNS = [(re.compile(pattern), words) for pattern, words in (
    (r"已添加 (\S+) 部", r"\1 added"),
    (r"有新版本 (.+)", r"Version \1 is available"),
    (r"已下载 (\S+)%", r"\1% downloaded"),
    (r"蓝牙 …(.+)", r"Bluetooth …\1"),
    (r"正在连接「(.+)」", r"Connecting to “\1”"),
    (r"「(.+)」已不再与此盒子配对", r"“\1” is no longer paired with this box"),
    (r"至 (.+)", r"to \1"),
    (r"证书有效期至 ([^。，]+)", r"The certificate is valid until \1"),
    (r"证书有效期至 ([^。，]+)，新证书下次开机时启用", r"The certificate is valid until \1. The new one is used after the next start"),
    (r"证书有效期至 ([^。，]+)，新证书在关闭 CarPlay 画面后启用", r"The certificate is valid until \1. The new one is used once the CarPlay page is closed"),
    (r"等待申请证书：([^。]+)", r"The certificate is still to be requested. {1}"),
    (r"证书暂未申请到：(.+?)。(.+)", r"There is no certificate yet. {1}. {2}"),
    (r"连接失败，curl 错误 ([^\s。]+)", r"The connection failed with curl error \1"),
    (r"([^\s。]+) 的解析更新失败，盒子会继续重试", r"The record of \1 couldn’t be updated. The box keeps trying"),
    (r"证书将于 (.+) 到期", r"The certificate runs out on \1"),
    (r"证书已于 (.+) 过期", r"The certificate ran out on \1"),
    (r"(DNS 服务商未接受域名或 Token|此域名近期申请的证书过多)，([^。]+)", r"{1}. {2}"),
    (r"盒子温度已达 (\S+) °C", r"The box has reached \1 °C"),
    (r"(\w+): (.+)", r"\1: {2}"),
    (r"(.+)，需要按发布说明手动升级", r"{1} and has to be installed by hand, as the release notes describe"),
    (r"特斯拉无法访问局域网地址 ([^：]+)", r"A Tesla can’t reach the LAN address \1"),
    (r"它不在 100\.64\.0\.0/10 内，请在 OpenWrt 后台「网络 → 接口 → LAN」改回 (.+)，或重新安装 AutoPlay",
     r"It isn’t in 100.64.0.0/10. Change it back to \1 in OpenWrt under Network, Interfaces, LAN, or install AutoPlay again"),
    (r"特斯拉不支持信道 ([^：]+)", r"A Tesla can’t use channel \1"),
    (r"「(.+)」所在的网络 (.+) 尚无地址", r"“\1” is in the network \2, which has no address yet"),
    (r"「(.+)」尚未开启", r"“\1” isn’t on yet"),
    (r"「(.+)」尚无信道", r"“\1” has no channel yet"),
    (r"([^\s：]+) 与特斯拉的网段冲突", r"\1 is in the Tesla’s address range"),
    (r"(\S+) 已在用 (\S+)，与 (\S+) 重叠，请检查运营商或上游网络", r"\1 already uses \2, which overlaps \3. Check the mobile operator or the network in front"),
    # The update's own steps and failures (update.py); what a check or a download ran into, for LuCI: this page says it
    # in one sentence (settings_page.check_failure)
    (r"下载失败（(.+)）。网络恢复后再试，或在设置里换一个镜像", r"The download failed (\1). Try again when the box is online, or set another mirror"),
    (r"下载失败：(\S+) 秒内没有拿到更新清单（(.+)）。网络恢复后再试，或在设置里换一个镜像",
     r"The update list didn’t arrive within \1 seconds (\2). Try again when the box is online, or set another mirror"),
    (r"更新清单的签名不对，已忽略（可能是镜像或网络被篡改；(.+)）", r"The update list wasn’t signed correctly and was ignored. The mirror or the network may have changed it (\1)"),
    (r"检查更新失败：(.+)", r"The check failed (\1)"),
    (r"无法启动升级：(.+)", r"The update couldn’t be started ({1})"),
    (r"正在下载退回用的 (.+)", r"Downloading \1 to be able to go back"),
    (r"正在下载 (.+)，共 (\S+) MB", r"Downloading \1, \2 MB in all"),
    (r"正在下载 (.+)", r"Downloading \1"),
    (r"已升级到 (.+)", r"Updated to \1"),
    (r"已是最新版本 (.+)", r"\1 is the latest version"),
    (r"此版本没有 (.+) 的 Java 运行环境", r"This version has no Java for \1"),
    (r"升级计划不成立：(.+)", r"The update can’t be installed (\1)"),
    (r"此次升级会改动内核或系统蓝牙，已停止，请按安装说明手动升级。涉及：(.+)", r"This update would change the kernel or the system’s Bluetooth and was stopped. Update by hand as the install guide describes ({1})"),
    (r"上次升级到 (.+) 时断电，已退回 (.+)", r"The power was cut during the update to \1. The box is back on \2"),
    (r"(.+?)，正在退回原来的版本", r"{1}. Going back to the version before"),
    (r"(.+?)，已退回 (.+)", r"{1}. The box is back on \2"),
    (r"(.+?)，退回也未成功：请按安装说明用电脑恢复，数据备份在 (.+)", r"{1}, and going back failed as well. Restore the box from a computer as the install guide describes. Your data is in \2"),
    (r"(.+?)，无法在线升级 (.+?)：请按安装说明手动升级", r"{1}, so \2 can’t be installed from here. Update by hand as the install guide describes"),
    (r"存储空间不足 (\S+) MB，无法升级", r"The update needs \1 MB of free space"),
    (r"当前版本 (.+) 不是正式发布版本，没有可用于退回的安装包，已停止。请按安装说明手动升级", r"\1 isn’t a released version, so there would be no way back and the update was stopped. Update by hand as the install guide describes"),
    (r"找不到当前版本 (.+) 的安装包，升级失败时无法退回，已停止", r"The packages of \1 weren’t found, so there would be no way back and the update was stopped"),
    (r"(.+) 不是正式发布的版本，找不到它的发布文件", r"\1 isn’t a released version and has no release files"),
    (r"(\S+) 的发布文件里没有 (.+)", r"The release \1 has no {2}"),
    (r"([\w.-]+) 的 ([\w.-]+)", r"\2 for \1"),
    (r"(.+) 校验不符", r"\1 didn’t match its checksum"),
    (r"升级出错：(.+)", r"The update failed (\1)"),
    (r"退出码 (.+)", r"exit code \1"),
    (r"apk 退出码 (.+)", r"apk ended with \1"),
)]


def say(text):
    """One piece of the page's text in English; what has no English here comes back as it is."""
    text = text.strip()
    if not HAN.search(text):
        return text
    if text in TEXT:
        return TEXT[text]
    for pattern, words in PATTERNS:
        found = pattern.fullmatch(text)
        if found:
            return re.sub(r"\{(\d)\}|\\(\d)", lambda m: say(found.group(int(m[1]))) if m[1] else found.group(int(m[2])), words)
    # One sentence, with the full stop the table has not, or without the one it has.
    if text.endswith("。") and "。" not in text[:-1]:
        return say(text[:-1]).rstrip(".") + "."
    if text + "。" in TEXT:
        return TEXT[text + "。"].rstrip(".")
    # Several facts in one line, and what happened with what to do about it (「A：B」): each a sentence of its own.
    for mark in "。：":
        if mark in text[:-1]:
            return ". ".join(say(part).rstrip(".") for part in text.split(mark) if part) + ("." if text.endswith("。") else "")
    return text if re.search("[\u3400-\u9fff]", text) else text.replace("、", ", ")   # a list of packages


def told(**texts):
    """The same texts in English, under "en", for the files LuCI reads: LuCI is in whichever language its reader chose.
    Several notices come joined by 「；」 and leave as sentences."""
    return {"en": {key: " ".join(say(part) for part in text.split("；") if part.strip()) for key, text in texts.items()
                   if isinstance(text, str) and HAN.search(text)}}


_BLOCKS = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>)", re.S)
_NODE = re.compile(r"(<[^<>]*>)([^<]+)(?=<)")
_ATTRIBUTE = re.compile(r'(aria-label|placeholder)="([^"]*)"')
_NOTES = re.compile(r"<span class=clamp>.*?</span>", re.S)


def english(html):
    """The page as settings_ui wrote it, in English. Names stay as they are (translate=no, settings_ui.own). A release's
    notes exist in Chinese alone: the row under them leads to the whole text."""
    def node(match):
        text = unescape(match[2])
        if not HAN.search(text) or "translate=no" in match[1]:
            return match[0]
        lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        words = say(text.replace("\u2011", "-"))
        return match[1] + lead + escape(words, quote=False).replace("Wi-Fi", "Wi\u2011Fi") + tail

    def attribute(match):
        # The chain's description joins its stations: 「name：state；name：state」.
        parts = [": ".join(say(word) for word in part.split("：")) for part in unescape(match[2]).split("；")]
        return f'{match[1]}="{escape(", ".join(parts))}"'
    pieces = _BLOCKS.split(_NOTES.sub(lambda m: "" if HAN.search(m[0]) else m[0], html))
    for i in range(0, len(pieces), 2):   # the odd ones are scripts and styles
        # A piece begins and ends at a tag, so no text is cut in two.
        pieces[i] = _ATTRIBUTE.sub(attribute, _NODE.sub(node, pieces[i]))
    return "".join(pieces).replace("<html lang=zh-CN>", "<html lang=en>", 1)


def language(query="", cookie="", accept=""):
    """'zh' or 'en': what the CarPlay page handed over, what it handed over last, else the browser's own (Chinese for one
    that names none, as on the CarPlay page)."""
    for text, pattern in ((query, r"(?:^|&)lang=(zh|en)(?=&|$)"), (cookie, rf"(?:^|;\s*){COOKIE}=(zh|en)(?=;|$)")):
        found = re.search(pattern, text or "")
        if found:
            return found[1]
    first = (accept or "").split(",")[0].strip().lower()
    return "zh" if not first or first.startswith("zh") else "en"


def keep(query):
    """The Set-Cookie value for a language handed over in the address, or None."""
    found = re.search(r"(?:^|&)lang=(zh|en)(?=&|$)", query or "")
    return f"{COOKIE}={found[1]}; Path=/; Max-Age=31536000; SameSite=Lax" if found else None
