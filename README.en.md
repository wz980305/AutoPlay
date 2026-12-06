# AutoPlay

[中文](README.md)

**Wireless CarPlay in a Tesla, using a ZTE F50 pocket Wi-Fi that costs about ¥400 ($55).**

With OpenWrt and AutoPlay installed, the F50 is what the iPhone connects to, just as it would connect to a CarPlay head unit. The CarPlay picture appears in the Tesla's own browser, touches on the screen go straight back to the iPhone, and music, navigation prompts, calls and Siri play through the Tesla's own Bluetooth. It needs no changes to the car and no app, and there is no Android box to hide in the cup holder.

<p align="center"><img src="docs/images/tesla-model3-carplay-2026-11-02.jpg" width="640" alt="CarPlay home screen inside the Model 3's browser"> <img src="docs/images/f50-in-hand-2026-11-02.jpg" width="240" alt="The ZTE F50 in hand, CarPlay on the car screen"></p>

The current release is **1.7.2** (2026-12-06), and every release's changes are in the [changelog](CHANGELOG.md). The install steps are in the [install and usage guide](交付资料/AutoPlay-1.7.2-安装使用说明.md) (Chinese), or an AI assistant can walk you through them with the [AI install guide](交付资料/AI安装说明.md). Two short videos are on [YouTube](https://www.youtube.com/playlist?list=PLQb9kHwAViBk) and [Bilibili](https://www.bilibili.com/video/BV1GSCTzNEje/).

## What it does

| Feature | What it means |
| --- | --- |
| Wireless connection | Open the car's browser and the iPhone gets the box's hotspot name and password over Bluetooth, joins the hotspot by itself, and CarPlay appears on the big screen. |
| CarPlay on the big screen | The picture is drawn at the real size of the car browser's window, and the home screen, maps and widgets take taps and swipes. When the window changes shape because the car's bottom bar is hidden or shown, the iPhone redraws at the new size, so nothing is stretched. |
| Sound and steering wheel | Music, navigation prompts, calls and Siri come out of the car's speakers, and the car's media card and steering-wheel controls keep working. |
| Settings panel | The 「AutoPlay」 icon on the CarPlay home screen opens a settings panel with night mode, language, CarPlay content size, frame rate, codec and compatibility options. The box's 「AutoPlay 设置」 page has the same look. Both follow sunrise and sunset between day and night colours by default, and something that has just happened is shown in a small floating capsule that disappears after a few seconds, never in a dialog. |
| Online updates | Every release is built, tested, signed and published by GitHub Actions. The box shows a new version on its settings page, 「立即升级」 (upgrade now) installs it, and a version that doesn't start is rolled back automatically. |
| Car location (optional) | The car's position can go to CarPlay navigation. It is off by default, and in mainland China the GCJ-02 datum is applied automatically. |

<p align="center"><img src="docs/images/autoplay-panel-model3-1.7.0.jpg" width="640" alt="The AutoPlay settings panel, display page, open in the Model 3's browser"><br><sub>The settings panel opened from 「AutoPlay」 on the CarPlay home screen (1.7.0, filmed while parked)</sub></p>

## Videos

<p align="center"><a href="https://www.youtube.com/playlist?list=PLQb9kHwAViBk"><img src="docs/images/promo-video-en.jpg" width="640" alt="Video thumbnail: wireless CarPlay in a Tesla"></a></p>

There are two short videos, both with English subtitles. [The first](https://youtu.be/nCpgjD9yv-A) shows AutoPlay in a parked Model 3, and [the second](https://youtu.be/qAXuH_3i29s) explains how it works and how it gets around the Tesla browser's limits. The picture opens the [playlist](https://www.youtube.com/playlist?list=PLQb9kHwAViBk). The same two videos are on [Bilibili](https://www.bilibili.com/video/BV1GSCTzNEje/) with Chinese titles.

## What you need

| What | For | Notes |
| --- | --- | --- |
| A ZTE F50 (model MU300), about ¥400 ($55) | Running AutoPlay, which handles Bluetooth, the 5 GHz hotspot and forwarding the picture | Flashed to [mu300-linux](https://github.com/dikeckaan/mu300-linux)'s OpenWrt 25.12 image (vendor 5.4 kernel) |
| A SIM with data | Getting and renewing the certificate. A Tesla also won't stay on a Wi-Fi network without internet. | In the F50. It is required. |
| A domain of your own | Opening `https://<your domain>/` in the car without a certificate warning | A DuckDNS subdomain, or a domain hosted at Tencent DNSPod. Without one, the viewer uses `autoplay.lan` with a certificate the box signs itself, so the car shows a certificate warning, and whether its browser lets you continue past it hasn't been checked in a car yet. |
| A CarPlay accessory identity | CarPlay requires accessories to pass Apple's MFi authentication | `identity.pk8` and `certificate.p7b`. You bring your own, and the project includes none. |
| An iPhone and a Tesla | | Tested in a 2022 Model 3 (AMD MCU) with an iPhone 15 Pro |

Our F50 came with stock firmware B13. For flashing, rooting and going back to Android, follow mu300-linux's own documentation only. This repository gives no such steps and doesn't say which firmware versions can be flashed. Upstream DashPlay's flashing scripts for stock B16 were never used here and have been removed. Whether DuckDNS's update API is reachable over a Chinese SIM hasn't been verified, which is why the DNSPod route exists.

AutoPlay is not an Apple-certified product. Nothing in this repository, its packages, docs or tests contains identity material, and the software doesn't download any. It only reads the files you place in `/opt/autoplay/identity/offline-mfi/`. Shared identities circulating publicly can be revoked at any time, and how to obtain a legitimate one is outside this project's scope (`docs/SECURITY.md`, `NOTICE.md`).

## Installing

If the command line isn't your thing, give the [AI install guide](交付资料/AI安装说明.md) to an AI assistant. It walks you through the install one step at a time, in your language, without flashing anything and without ever seeing your passwords or identity files. It is also the guide the box's settings page means when it says the CarPlay identity files are missing. The full steps and commands are in the [install guide](交付资料/AutoPlay-1.7.2-安装使用说明.md) (Chinese). In outline, there are five steps.

1. Flash the F50 to mu300-linux's OpenWrt image, following that project's documentation. This repository doesn't cover this step.
2. Download four packages from the [latest release](https://github.com/wz980305/AutoPlay/releases/latest) and check them against `SHA256SUMS`. They are `autoplay` (the program, installed under `/opt/autoplay`), the `autoplay-jre` that matches the box's architecture (a jlink-trimmed Temurin 21, usually `aarch64_generic` on the F50), `luci-app-autoplay` and its Chinese translation. You can also build them yourself as `docs/BUILD.md` describes. Copy them to the box, `apk add` them, and run `board_zte_f50.py --setup` once so the F50's Bluetooth uses the private BlueZ. Don't `apk add bluez-daemon`, because it pulls in mismatched kernel modules. The install script moves the LAN to 100.96.0.1 and sets the 5 GHz hotspot to country code CN, channel 149, keeping any channel between 149 and 165 that you chose in LuCI.
3. Put `identity.pk8` and `certificate.p7b` in `/opt/autoplay/identity/offline-mfi/` and restart the service.
4. In LuCI, open AutoPlay under Services and enter your DuckDNS or DNSPod credentials on the Custom domain tab. The box then gets a Let's Encrypt certificate and renews it on time.
5. Fit the F50 in the car. Power it from a USB port that gives 5 V at 3 A or more and stays on through ignition, with a short, thick cable. Add a heatsink and keep it out of the sun, because heat and power are the two biggest risks of an F50 in a car.

## The first time in the car

1. Pair the iPhone with the Tesla over Bluetooth and make it the media source.
2. Join the AutoPlay hotspot from the car's Wi-Fi settings and turn on "Remain Connected in Drive" for it. Otherwise Wi-Fi drops as soon as you shift out of Park.
3. In the car's browser, open the AutoPlay settings page at `http://100.96.0.1:18080/` and tap 「添加 iPhone」 (add iPhone). On the iPhone, open Bluetooth in Settings and stay on that screen. Tap the iPhone's name under 「附近的 iPhone」 (nearby iPhones) on the web page, and when both show the same six digits, tap 「配对」 (pair) on both.
4. Open `https://<your domain>/` and bookmark it. Once the picture is up you're done. From then on, open the bookmark when you get in, and the iPhone connects by itself as it comes near the box.

## Everyday use

There are three pages you'll use.

- `https://<your domain>/` is the **viewer**, the page the car opens. Waiting, connecting and reconnecting are written on the page. Once the picture is up, the 「AutoPlay」 icon on the CarPlay home screen opens the settings panel, and so does the 「AutoPlay」 row on the waiting screen.
- `http://100.96.0.1:18080/` is the **AutoPlay settings** page (「AutoPlay 设置」), which you can also reach from the panel's 「连接」 (connection) page. It has four categories on the left. *iPhone* shows how the hotspot, the box and the iPhone are connected, and it is where you add or remove iPhones. *网络* (network) has the AutoPlay hotspot, the addresses the car opens and the certificate's expiry. *更新* (update) checks for and installs new versions. *高级* (advanced) shows the box's temperature and has the diagnostics download and a factory reset. Opened from the panel, the ‹ at the top left takes you back. The page works without JavaScript.
- `http://100.96.0.1/` is **LuCI**. AutoPlay under Services has four tabs, which are Network, iPhone, Custom domain and Program update.

The box checks GitHub once a day for a new signed release (`docs/RELEASE.md`). Before upgrading, it downloads the current version's packages as a way back and backs up pairings, certificate and settings, and it rolls back by itself if the new version doesn't start. CarPlay is off for about a minute during an upgrade. A box still on a version before 1.3.1 needs one update by hand, because only the newer versions carry the project's own public key, and after that no computer is needed. Pairings, certificates and identity files stay under `/opt/autoplay/`.

## How it works

### Why this route

A Tesla has no CarPlay and can't install third-party apps, but its browser is usable. So every existing approach shows, in that browser, a CarPlay picture produced somewhere else, such as a Raspberry Pi or an Android box in the car, or an old phone acting as a relay. Each of them puts another sizeable device and another long cable in the car, and each has to deal with heat and power.

AutoPlay makes that extra device as small as it can be. With CarPlay, the iPhone sends an H.264 or H.265 video stream over AirPlay to the head unit, which only decodes and displays it. If the receiver neither decodes nor transcodes, and simply forwards the iPhone's stream to the Tesla's browser to decode with WebCodecs, the receiver is left with three jobs. It handles the Bluetooth and AirPlay connections, runs a Wi-Fi hotspot and forwards the data. A pocket Wi-Fi can do all three. The Unisoc T760 in the ZTE F50 is a phone chip with 5 GHz Wi-Fi and Bluetooth, it gets online with a SIM, and the car's USB port powers it.

So the project supports exactly one combination, which is one F50, one Tesla and one iPhone. The other cars, other boxes, wired CarPlay and the macOS receiver that the upstream projects support were removed here.

### How a frame reaches the screen

```mermaid
flowchart LR
    P["iPhone"]
    B["ZTE F50<br>AutoPlay receiver"]
    C["Tesla's browser<br>WebCodecs decode"]
    S["Tesla's Bluetooth"]
    P -->|"Bluetooth iAP2: hotspot name and password"| B
    P -->|"5 GHz Wi-Fi: H.264 or H.265 picture"| B
    B -->|"WSS: every frame forwarded as is"| C
    C -.->|"touch"| B
    B -.->|"touch"| P
    P -->|"music, prompts, calls, Siri"| S
```

In the car the F50 runs a 5 GHz hotspot. When the iPhone comes near, the box gives it the hotspot's name and password over Bluetooth iAP2. The iPhone joins the hotspot, goes through the usual CarPlay handshake with the JVM receiver on the box (accessory authentication, then resolution negotiation) and starts sending the picture.

Every H.264 or H.265 frame the receiver gets is pushed unchanged over one WSS connection to the viewer open in the car's browser. The viewer decodes it with WebCodecs and draws it on a canvas, and every press, move and release of a finger on that canvas goes back to the iPhone the same way.

Sound doesn't take this path. The receiver offers the iPhone no audio formats at all, so the iPhone follows its rule for when it isn't in CarPlay and sends music, navigation prompts, calls and Siri to the Bluetooth device it is connected to, which is the Tesla. That's why the viewer is silent and there is no "tap to enable sound" step (`docs/AUDIO.md`). The viewer can't play music either, because a moving Tesla shows a "video is audio-only" banner over any page that plays music, the banner resizes the page, and CarPlay then renegotiates every few seconds.

The car opens `https://<your domain>/`, and its address bar shows the name alone. The box answers that name with AutoPlay's own address 100.96.0.2, whose port 443 leads to the viewer (the viewer's own port is still 18443, and the old address with the port still opens), and it leaves the router's 100.96.0.1 as OpenWrt set it up. The certificate comes from Let's Encrypt through acme.sh on the box using DNS-01, so no ports need to be opened.

The fuller architecture is in `docs/ARCHITECTURE.md`, the reasons behind each design decision are in `docs/DECISIONS.md`, and the Tesla browser's limits, with what we confirmed in the car, are in `docs/TESLA.md` (all in Chinese).

### The Tesla browser's limits, and what AutoPlay does

| Limit | What AutoPlay does |
| --- | --- |
| The browser won't open private addresses such as 192.168.x.x | The LAN is fixed at 100.96.0.1/24, and addresses in 100.64.0.0/10 do open |
| The car won't stay on a Wi-Fi network without internet | The F50 gets online with its SIM and answers the car's connectivity check |
| The car only finds 5 GHz channels 149 to 165, which the image's country code (TR) doesn't have | The install sets the hotspot to country code CN, channel 149 |
| A self-signed certificate brings a warning, and the address shows a port | A domain of your own with a Let's Encrypt certificate, so the address bar shows the name alone |
| The car's window changes shape when the bottom bar is hidden or shown | The iPhone redraws at the new size, so the picture isn't stretched |
| An iPhone that drops off the hotspot doesn't come back by itself | The box gets it to reconnect over Bluetooth within about 6 seconds |

The car's position can also go to CarPlay navigation, and this is off by default. The iPhone uses a bad position as readily as a good one, so the box sends only fresh, continuous fixes and otherwise sends nothing. The datum defaults to automatic, which means GCJ-02 in mainland China (`docs/LOCATION.md`).

## Where things stand

The combination tested in a car is a 2022 Model 3 (AMD MCU), an iPhone 15 Pro on iOS 27.2 and an F50 running OpenWrt 25.12. Version 1.0.0 first ran in that car on 2026-11-02, with its certificate issued over a Chinese SIM through the DNSPod route. The most recent drive was about two hours on 2026-12-05 with 1.7.1. CarPlay was ready about 42 seconds after the box powered on, the picture came up 5 seconds after the iPhone was invited, all three connections worked, and there were no errors or crashes.

These still need checking in the car:

- The fix for the on-screen keyboard. The conditions that bring up the car's keyboard couldn't be reproduced on a bench.
- How often the browser reports a new position while driving. The datum was checked by an owner against the iPhone's Compass in a China-market Model 3 and has defaulted to automatic since 1.5.0. If another model or firmware differs, pick it by hand.
- How the day and night colours, and the ‹ at the top left of the box's settings page, look in the car's browser. So far they have only been checked in a desktop browser at the car's window sizes.
- Reinstalling AutoPlay after a mu300-linux system update, which hasn't been run on a real device yet.

Other known issues that haven't been dealt with are listed at the end of each release in [CHANGELOG.md](CHANGELOG.md), and what comes next, along with what won't be done, is in `docs/ROADMAP.md`. There is no long-term soak data yet.

## What is in the repository

| Directory | What it holds | Where it comes from |
| --- | --- | --- |
| `receiver/` | The Kotlin/JVM receiver, which handles Bluetooth iAP2, AirPlay and CarPlay, the MFi signer interface and the WSS server, and the TypeScript viewer in `receiver/web/` | A hard fork of PlayPort, with DashPlay's 63 patches to PlayPort replayed in order as git history, then trimmed to Tesla only by removing wired mode, macOS, microphone uplink, now-playing and artwork, and the XPeng fullscreen family (`receiver/docs/TRIM-LOG.md`) |
| `box/` | The Python that runs on the box, covering the procd supervisor with per-component restarts, F50 Bluetooth bring-up, the status model in `/var/run/autoplay/status.json`, the settings page, certificate upkeep, the update journal with rollback and factory reset | DashPlay, with Debian, N1, Onecloud, STA mode, external routers, IPv6, the local CA and wired CarPlay removed, renamed autoplay (`box/docs/TRIM-LOG.md`, `box/docs/STATUS-MODEL.md`) |
| `openwrt/` | The package definitions for `autoplay`, `autoplay-jre` and `luci-app-autoplay`, and the LuCI app with its Chinese translation | openwrt-dashplay |
| `tools/` | `probe/`, a web page that measures the car browser's capabilities when opened in it, `f50/`, hardening and measurement scripts, and `car/`, a method for measuring touch latency | New in this project |
| `docs/` | Architecture, decisions, build, test, release, the Tesla specifics, audio, location, security, the roadmap and each interface iteration | This project |
| `交付资料/` | The install and usage guide and the AI install guide | This project |

`docs/BUILD.md` explains how to build and `docs/TEST.md` how to test. The box-side unit tests, the viewer's check scripts, and the tests for the install script and the tools all run on a desktop.

## Taking part

Stars, issues and pull requests are all welcome.

- If something goes wrong, open an [issue](https://github.com/wz980305/AutoPlay/issues) with your car and its MCU, your iPhone model and iOS version, and the AutoPlay version, and attach the diagnostic record from the 高级 (advanced) category of 「AutoPlay 设置」. Since 1.7.2 it leaves out Bluetooth addresses and the hotspot's name, but please read it through before posting anyway, and never post domain credentials or identity files.
- If you want to change the code, read the reasons behind each decision in `docs/DECISIONS.md` first, run the tests as `docs/TEST.md` describes, and then open a pull request.
- If you find it useful, a star helps other Tesla owners find it.

## Origins and license

AutoPlay is a GPL-3.0 hard fork of [PlayPort](https://github.com/youcci/playport), [DashPlay](https://github.com/yizhixiaoheigou/DashPlay) and [openwrt-dashplay](https://github.com/yizhixiaoheigou/openwrt-dashplay), which in turn build on [DiPlay](https://github.com/shihabal3amri/DiPlay), [xcertplay](https://github.com/shilapi/xcertplay) and WheelPlay. The F50 Bluetooth bring-up, the Tesla mode, the browser compatibility fixes and much hard-won reliability experience come from the DashPlay author's work in a real car. The full attribution chain is in `NOTICE.md`.

The license is GPL-3.0 (`LICENSE`). CarPlay, iPhone, AirPlay and MFi are trademarks of Apple Inc., and Tesla is a trademark of Tesla, Inc. This project is not affiliated with or endorsed by Apple, Tesla, or the authors of the upstream projects.
