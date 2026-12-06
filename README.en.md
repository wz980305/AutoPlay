# AutoPlay

**Wireless CarPlay in a Tesla, with nothing in the car but a ¥400 (about $55) ZTE F50 pocket router.** Flashed to OpenWrt and running this project, the F50 is what the iPhone connects to, exactly as it would connect to a CarPlay head unit; the CarPlay picture appears in the Tesla's own browser, a finger on the screen goes straight back to the iPhone, and music, navigation prompts, calls and Siri all play through the Tesla's own Bluetooth. No modification to the car, no app, no Android box in the cup holder.

<p align="center"><img src="docs/images/tesla-model3-carplay-2026-11-02.jpg" width="640" alt="CarPlay home screen inside the Model 3's browser"> <img src="docs/images/f50-in-hand-2026-11-02.jpg" width="240" alt="The ZTE F50 in hand, CarPlay on the car screen"></p>

[中文](README.md)&emsp;Current release **1.7.2** (2026-12-06), with the changes in the [changelog](CHANGELOG.md). To install, follow the [install and usage guide (Chinese)](交付资料/AutoPlay-1.7.2-安装使用说明.md), or let an AI assistant walk you through it with [this guide](交付资料/AI安装说明.md). The promo videos are on [YouTube](https://www.youtube.com/playlist?list=PLQb9kHwAViBk) and [Bilibili](https://www.bilibili.com/video/BV1GSCTzNEje/).

## What it does

- **No cable.** Open the car's browser: the iPhone gets the box's hotspot name and password over Bluetooth, joins by itself, and CarPlay appears on the big screen.
- **Touch, straight on the screen.** The picture is drawn at the real size of the car browser's window, and the home screen, maps and widgets take taps and swipes; when the window changes shape (the car's bottom bar hidden or shown), the iPhone draws at the new size instead of the picture being stretched.
- **Sound through the Tesla's own Bluetooth.** Music, navigation prompts, calls and Siri come out of the car's speakers, and the car's media card and wheel controls keep working.
- **Settings modelled on the iPhone's.** The 「AutoPlay」 icon on the CarPlay home screen opens a settings panel: night mode, language, CarPlay content size, frame rate, codec and compatibility options. The box's 「AutoPlay 设置」 page looks the same; by default both switch between day and night colours at sunset and sunrise, and every notice is a capsule that goes by itself, never a dialog.
- **One-tap updates.** Every release is built, tested, signed and published by GitHub Actions; the box announces a new version on its settings page, 「立即升级」 (upgrade now) installs it, and a version that does not come up is rolled back by itself.
- **Optional: the car's position for CarPlay navigation.** Off by default; in mainland China the GCJ-02 datum is applied automatically.

<p align="center"><img src="docs/images/autoplay-panel-model3-1.7.0.jpg" width="640" alt="The AutoPlay settings panel, display page, open in the Model 3's browser"><br><sub>The settings panel opened from 「AutoPlay」 on the CarPlay home screen (1.7.0, filmed while parked)</sub></p>

## Videos

<p align="center"><a href="https://www.youtube.com/playlist?list=PLQb9kHwAViBk"><img src="docs/images/promo-video-en.jpg" width="640" alt="Video thumbnail: wireless CarPlay in a Tesla"></a></p>

There are two short videos, both with English subtitles. [The first](https://youtu.be/nCpgjD9yv-A) shows AutoPlay in a parked Model 3, and [the second](https://youtu.be/qAXuH_3i29s) explains how it works and how it gets around the Tesla browser's limits. The picture opens the [playlist](https://www.youtube.com/playlist?list=PLQb9kHwAViBk). The same two videos are on [Bilibili](https://www.bilibili.com/video/BV1GSCTzNEje/) with Chinese titles.

## What you need

| What | For | Notes |
| --- | --- | --- |
| A ZTE F50 (model MU300), about ¥400 ($55) | Running AutoPlay: Bluetooth, the 5 GHz hotspot, forwarding the picture | Flashed to [mu300-linux](https://github.com/dikeckaan/mu300-linux)'s OpenWrt 25.12 image (vendor 5.4 kernel) |
| A SIM with data | Issuing and renewing the certificate; a Tesla will not stay on a Wi-Fi network without internet either | In the F50 |
| A domain of your own | The car opens `https://<your domain>/` without a certificate warning | A DuckDNS subdomain, or a domain hosted at Tencent DNSPod |
| A CarPlay accessory identity | CarPlay requires accessories to pass Apple's MFi authentication | `identity.pk8` and `certificate.p7b`; bring your own, the project includes none |
| An iPhone and a Tesla | | Run in the car: a 2022 Model 3 (AMD MCU) with an iPhone 15 Pro |

Our F50 shipped with stock firmware **B13**. For flashing, rooting and going back to Android, use mu300-linux's own documentation only; this repository gives no such steps and makes no claim about which firmware versions can be flashed; upstream DashPlay's flashing scripts for stock B16 were never used here and have been removed. In the car, give it 5 V at 3 A or more from a port that stays powered through ignition, a short thick cable, a heatsink, and a spot out of the sun: heat and power are the two biggest risks of an F50 in a car. Whether DuckDNS's update API is reachable over a Chinese SIM is unverified, which is why the DNSPod route exists.

AutoPlay is not an Apple-certified product, and nothing in this repository, its packages, docs or tests contains identity material, nor does the software download any. It only reads the files you place in `/opt/autoplay/identity/offline-mfi/`. Shared identities circulating publicly may be revoked at any time; how to obtain a legitimate one is outside this project's scope (`docs/SECURITY.md`, `NOTICE.md`).

**In the car** there are three settings: join the box's Wi-Fi and turn on "Remain connected in Drive" (otherwise Wi-Fi drops as soon as you leave Park); pair the iPhone over Bluetooth and make it the media source; bookmark `https://<your domain>/`.

## Installing and using it

If the command line is not your thing, hand the [AI install guide](交付资料/AI安装说明.md) to an AI assistant: it walks you through the install one step at a time, in your language, without flashing anything and without ever seeing your passwords or identity files. It is the guide the box's settings page means when it says the CarPlay identity files are missing. The full procedure is in the [install guide](交付资料/AutoPlay-1.7.2-安装使用说明.md) (Chinese); here is the outline. Download the four apk packages from the [latest release](https://github.com/wz980305/AutoPlay/releases/latest), `autoplay` (the program, installed under `/opt/autoplay`), `autoplay-jre` (a jlink-trimmed Temurin 21), `luci-app-autoplay` and its Chinese translation, and check them against `SHA256SUMS` (or build them yourself as `docs/BUILD.md` describes). Copy them to the box, `apk add` them, run `board_zte_f50.py --setup` once so the F50's Bluetooth uses the private BlueZ (do not `apk add bluez-daemon`; it pulls in mismatched kernel modules), place the identity files, restart the service. The install script moves the LAN to 100.96.0.1, sets the 5 GHz radio to CN / 149, and keeps any channel in 149–165 you chose in LuCI.

After that there are three places to look and change things:

- `https://<your domain>/` is the **viewer**, the page the car opens. Waiting, connecting and reconnecting states are written on the page; once the picture is up, the 「AutoPlay」 icon on the CarPlay home screen opens the settings panel, as does the 「AutoPlay」 row on the waiting screen.
- `http://100.96.0.1:18080/` is the **AutoPlay settings** page (「AutoPlay 设置」, also reached from the panel's 「连接 → AutoPlay 设置」), with four categories on the left: *iPhone* (the hotspot–box–iPhone chain at a glance, adding and removing iPhones; the pairing code is confirmed here), *网络* (the AutoPlay hotspot, the addresses the car opens, certificate expiry), *更新* (checking for and installing a new version) and *高级* (the box's temperature, a diagnostics download, a factory reset). Opened from the panel, the ‹ back button at the top left returns there; it works without JavaScript.
- `http://100.96.0.1/` is **LuCI**; under Services → AutoPlay there are four tabs: Network, iPhone, Custom domain (DuckDNS / DNSPod credentials), Program update.

The box checks GitHub once a day for a new signed release (`docs/RELEASE.md`); before upgrading it backs up pairings, certificate and settings and downloads the way back, and it rolls back by itself if the new version does not come up. A box still on a version before 1.3.1 is updated by hand once (the newer versions carry the project's own public key); after that no computer is needed. Pairings, certificates and identity stay under `/opt/autoplay/`.

## Why this route

A Tesla has no CarPlay and takes no third-party apps, but it does have a usable browser. So every existing approach is "show, in the browser, a CarPlay rendered somewhere else": a Raspberry Pi or an Android box in the car, or an old phone as a relay. Each needs a device of some size, a cable of some length, and an answer to heat and power.

AutoPlay shrinks the "somewhere else" as far as it goes. CarPlay is, at bottom, the iPhone sending an H.264 / H.265 video stream over AirPlay to a head unit that only decodes and displays it. If the receiver neither decodes nor transcodes but forwards the iPhone's stream untouched to the Tesla's browser, which decodes it with WebCodecs, the receiver has three jobs left: speak Bluetooth iAP2 and AirPlay to the iPhone, run a Wi-Fi hotspot, and move bytes. A pocket router's SoC does that comfortably; the Unisoc T760 in the ZTE F50 was designed for phones, has 5 GHz Wi-Fi and Bluetooth, gets online with a SIM, and is powered by the car's USB port.

So the project has exactly one target: one F50, one Tesla, one iPhone. Other cars, other boxes, wired CarPlay and a macOS receiver exist upstream and were removed here.

## How a frame reaches the screen

```mermaid
flowchart LR
    P["iPhone"]
    B["ZTE F50<br>AutoPlay receiver"]
    C["Tesla's browser<br>WebCodecs decode"]
    S["Tesla's Bluetooth"]
    P -->|"Bluetooth iAP2: hotspot name and password"| B
    P -->|"5 GHz Wi-Fi: H.264 / H.265 picture"| B
    B -->|"WSS: every frame forwarded as is"| C
    C -.->|"touch"| B
    B -.->|"touch"| P
    P -->|"music, prompts, calls, Siri"| S
```

In the car the F50 runs a 5 GHz hotspot. When the iPhone comes near, the box hands it the hotspot's name and password over Bluetooth iAP2; the iPhone joins and then does what it does with any CarPlay head unit: accessory authentication, resolution negotiation, video.

Every H.264 or H.265 frame the JVM receiver gets is pushed, unchanged, over one WSS connection to the page open in the car's browser. The page decodes it with WebCodecs onto a canvas; every touch on that canvas travels back to the iPhone.

Sound does not take this path. The receiver offers the iPhone no audio formats at all, so the iPhone falls back to its non-CarPlay rule and sends music, navigation prompts, calls and Siri to the Bluetooth device it is connected to, which is the Tesla. The page is silent, and there is no "tap to enable sound" step (`docs/AUDIO.md`). Nor can the page play music: a moving Tesla answers a music-playing page with a "video is audio-only" banner that resizes the page, and CarPlay renegotiates every few seconds.

The car opens `https://<your domain>/`, and its address bar shows the name alone. The box answers that name with AutoPlay's own address 100.96.0.2, whose port 443 leads to the viewer (the viewer's own port is still 18443, and the old address with the port opens as before), and leaves the router's 100.96.0.1 as OpenWrt has it. The certificate comes from Let's Encrypt via acme.sh on the box, DNS-01, no open ports.

The fuller architecture is in `docs/ARCHITECTURE.md`, every "why" in `docs/DECISIONS.md`, and the Tesla browser's constraints together with what we confirmed in the car in `docs/TESLA.md` (all in Chinese).

## The Tesla browser's limits, and what AutoPlay does

| Limit | What AutoPlay does |
| --- | --- |
| The browser refuses private addresses such as 192.168.x.x | The LAN is fixed at 100.96.0.1/24; the 100.64/10 range opens |
| The car will not stay on a Wi-Fi network without internet | The F50 gets online with its SIM and answers the car's connectivity check |
| The car finds the hotspot only on 5 GHz channels 149–165, which the image's country code (TR) does not have | The install sets the hotspot to CN / 149 |
| A self-signed certificate brings a warning, and the address shows a port | A domain of your own with a Let's Encrypt certificate; the address bar shows the name alone |
| The car's window changes shape (the bottom bar hidden or shown) | The iPhone draws at the new size; the picture is not stretched |
| An iPhone that drops off the hotspot does not come back by itself | The box invites it back over Bluetooth within about 6 s |

The car's position can also go to CarPlay navigation (off by default): the iPhone uses bad car positions as readily as good ones, so only fresh, continuous fixes are sent and otherwise nothing; the datum defaults to "automatic", GCJ-02 in mainland China (`docs/LOCATION.md`).

## Where things stand

**1.0.0 (2026-11-02) ran in a 2022 Model 3 (AMD MCU):** wireless CarPlay from an iPhone 15 Pro on iOS 27.2, picture, touch and navigation prompts, shown in the car's browser through the F50, with an HTTPS certificate from Let's Encrypt issued over a Chinese SIM via the DNSPod route; the car's browser opened the own-domain page without a certificate warning.

Since then: sound goes to the Tesla's Bluetooth by default (1.1.0); both pages were rebuilt screen by screen at the car browser's real window shapes (from 1.2.0; the settings panel brought in line with iOS Settings in 1.3.0, with Apple's Human Interface Guidelines in 1.6.0, and every notice a capsule that goes by itself since 1.6.2); every release is signed by GitHub Actions and the box updates itself with one tap (since 1.3.1); the car's position can go to CarPlay navigation (1.4.0); the pages have day and night colours (1.5.0); the box invites the iPhone back after an unexpected drop or when it leaves the hotspot (1.4.1, 1.7.1); and the diagnostic record has grown release by release (1.4.3, 1.6.10, 1.7.2). The current release, **1.7.2**, says why an online update failed, and its diagnostic record no longer contains Bluetooth addresses or the hotspot's name. Every release's changes are in [CHANGELOG.md](CHANGELOG.md).

Still to confirm in the car: the keyboard fix (its trigger could not be reproduced on a bench); for car location, how often the browser reports a new position while driving (the datum was checked by an owner against the iPhone's Compass on one China-market Model 3 and defaults to "automatic" since 1.5.0; pick it by hand if another model or firmware differs); how 1.5.0's day and night colours and the box page's back button behave in the car's browser (checked only in a desktop browser at the car's window sizes); and the reinstall of AutoPlay after a mu300-linux system update (not yet run on a real device). Other known, untouched items are listed at the end of each release in `CHANGELOG.md`. There is no long-term soak data yet.

## What is in the repository

`receiver/` is the Kotlin/JVM receiver: Bluetooth iAP2, AirPlay/CarPlay, the MFi signer interface, the WSS server, and the TypeScript viewer in `receiver/web/`. It is a hard fork of PlayPort with DashPlay's 63 patches replayed as git history, then trimmed to "Tesla only": wired mode, macOS, microphone uplink, now-playing and artwork, and the XPeng fullscreen family are gone (`receiver/docs/TRIM-LOG.md`).

`box/` is the Python that runs on the box: the procd supervisor with per-component restarts, F50 Bluetooth bring-up, the status model in `/var/run/autoplay/status.json` (nine domains: bluetooth, wifi, uplink, identity, phone, certificate, update, system, tesla, each `{state, reason, since}`), the settings page, certificate maintenance, the update journal with rollback, factory reset. It comes from DashPlay with Debian, N1, Onecloud, STA mode, external routers, IPv6, the local CA and wired CarPlay removed, renamed autoplay (`box/docs/TRIM-LOG.md`, `box/docs/STATUS-MODEL.md`).

`openwrt/` holds the package definitions for the apks above and the LuCI app, from openwrt-dashplay. `tools/` is new here: `probe/`, a single HTML file that measures the car browser's capabilities when opened in it; `f50/`, hardening and measurement scripts; `car/`, a method for measuring touch latency. `docs/` covers architecture, decisions, build, test, the Tesla specifics, audio, security and the two interface iterations.

`docs/BUILD.md` says how to build and `docs/TEST.md` how to test (238 box-side unit tests, four viewer check scripts, the install script's and tools' own tests, all runnable on a desktop).

## Taking part

Stars, issues and pull requests are all welcome.

- **Something wrong?** Open an [issue](https://github.com/wz980305/AutoPlay/issues) with your car and its MCU, your iPhone model and iOS version, and the AutoPlay version, and attach the diagnostic record from 「AutoPlay 设置 → 高级」. Since 1.7.2 it leaves out Bluetooth addresses and the hotspot's name; read it through before posting anyway, and never post domain credentials or identity files.
- **Want to change the code?** Read the reasons behind each decision in `docs/DECISIONS.md` first, run the tests as `docs/TEST.md` describes, then open a pull request.
- **Find it useful?** A star helps other Tesla owners find it.

## Origins and license

AutoPlay is a GPL-3.0 hard fork of [PlayPort](https://github.com/youcci/playport), [DashPlay](https://github.com/yizhixiaoheigou/DashPlay) and [openwrt-dashplay](https://github.com/yizhixiaoheigou/openwrt-dashplay), which in turn build on [DiPlay](https://github.com/shihabal3amri/DiPlay), [xcertplay](https://github.com/shilapi/xcertplay) and WheelPlay; the F50 Bluetooth bring-up, the Tesla mode, the browser compatibility fixes and much hard-won reliability experience come from the DashPlay author's work in a real car. The full attribution chain is in `NOTICE.md`.

License: GPL-3.0 (`LICENSE`). CarPlay, iPhone, AirPlay and MFi are trademarks of Apple Inc.; Tesla is a trademark of Tesla, Inc. This project is not affiliated with or endorsed by Apple, Tesla, or the authors of the upstream projects.
