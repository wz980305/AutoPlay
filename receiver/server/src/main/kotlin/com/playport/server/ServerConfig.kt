package com.playport.server

import com.shilapi.xcertplay.transport.Iap2WirelessSecurity
import java.nio.file.Path
import java.security.SecureRandom

/** Static server configuration, assembled from CLI flags, environment and defaults. */
data class ServerConfig(
    val deviceName: String = "PlayPort",
    val model: String = "playport",
    val manufacturer: String = "playport",
    val sourceVersion: String = "366.0",
    val airPlayPort: Int = 7000,
    val httpPort: Int = 8080,
    val displayWidth: Int = 1280,
    val displayHeight: Int = 720,
    val displayFps: Int = 60,
    /** CarPlay's size as the physical width told to the phone (DisplayState.SIZE_MM): 85 = 300 mm, the Tesla default.
     *  A Model 3/Y panel is 332 mm wide; a full-width 1920 px stream at 300 mm (the borderless page, gone in 1.6.6) draws controls ~11 % larger than
     *  true, which read better from the driver's seat than the 250 mm "standard" (tesla_only_web_delta item 9). */
    val uiScale: Int = DEFAULT_UI_SCALE,
    val hevc: Boolean = false,
    /** View areas of the display (the page's window shapes) and the one CarPlay starts in. */
    val displayAreas: List<ViewArea> = emptyList(),
    val displayArea: Int = 0,
    /** The page's window as wide as it is on the screen, in mm, as config.json kept it (DisplayState.realWidthMm). */
    val displayRealWidthMm: Int? = null,
    val rightHandDrive: Boolean = false,
    val bindAddress: String? = null,
    val identityDir: Path,
    val stateDir: Path,
    val wireless: Boolean = false,
    val wifiSsid: String? = null,
    val wifiPassphrase: String? = null,
    val wifiChannel: Int = 0,
    val wifiSecurity: Iap2WirelessSecurity = Iap2WirelessSecurity.WPA_WPA2,
    val bluetoothDeviceAddress: String? = null,
    val bluetoothBridge: Path? = null,
    /** "jmdns" (the default; "auto" from an older config.json means the same) or "off". */
    val mdns: String = "jmdns",
    val insecureHttp: Boolean = false,
    val accessToken: String = generateToken(),
    /** Pass the car browser's position to the iPhone (CarLocation, docs/LOCATION.md); switched in the page, kept in config.json. */
    val carLocation: Boolean = false,
    /** What the browser's coordinates are in: "auto" (default since 1.5.0), "wgs84" or "gcj02" (CarLocation.Datum). */
    val carLocationDatum: String = "auto",
    /** The owner chose the datum in the page; run-receiver.py moves an unchosen "wgs84" of 1.4.x to "auto". */
    val carLocationDatumPicked: Boolean = false,
) {
    val mfiDirectory: Path get() = identityDir.resolve("offline-mfi")

    companion object {
        private const val TOKEN_BYTES = 16
        const val DEFAULT_UI_SCALE = 85

        fun generateToken(): String {
            val bytes = ByteArray(TOKEN_BYTES).also(SecureRandom()::nextBytes)
            return bytes.joinToString("") { "%02x".format(it) }
        }

        /** Parses `--flag value` / `--flag=value` CLI arguments over the given defaults. */
        fun fromArgs(args: Array<String>, defaults: ServerConfig): ServerConfig {
            var config = defaults
            var index = 0
            fun nextValue(flag: String): String {
                val inline = args[index].substringAfter('=', "")
                if (inline.isNotEmpty()) return inline
                index++
                require(index < args.size) { "$flag requires a value" }
                return args[index]
            }
            while (index < args.size) {
                val arg = args[index]
                if (!arg.startsWith("--")) {
                    index++
                    continue
                }
                val flag = arg.substringBefore('=')
                when (flag) {
                    "--device-name" -> config = config.copy(deviceName = nextValue(flag))
                    "--model" -> config = config.copy(model = nextValue(flag))
                    "--manufacturer" -> config = config.copy(manufacturer = nextValue(flag))
                    "--airplay-port" -> config = config.copy(airPlayPort = nextValue(flag).toInt())
                    "--http-port" -> config = config.copy(httpPort = nextValue(flag).toInt())
                    "--width" -> config = config.copy(displayWidth = nextValue(flag).toInt())
                    "--height" -> config = config.copy(displayHeight = nextValue(flag).toInt())
                    "--fps" -> config = config.copy(displayFps = nextValue(flag).toInt())
                    "--ui-scale" -> config = config.copy(uiScale = com.shilapi.xcertplay.airplay.CarPlayUiScale.sanitize(nextValue(flag).toInt()))
                    "--hevc" -> config = config.copy(hevc = true)
                    // Every sound is on the car's own Bluetooth since 1.3.0 (AirPlayInfoPlist offers the iPhone no
                    // audio at all): the two flags the box's launcher passes for older receiver builds (1.0.0's
                    // --car-voice, 1.1.0-1.2.0's --audio-route-navigation <carplay|bluetooth>) are accepted and ignored.
                    "--car-voice" -> {}
                    "--audio-route-navigation" -> nextValue(flag)
                    "--rhd" -> config = config.copy(rightHandDrive = true)
                    "--bind" -> config = config.copy(bindAddress = nextValue(flag))
                    "--identity-dir" -> config = config.copy(identityDir = Path.of(nextValue(flag)))
                    "--state-dir" -> config = config.copy(stateDir = Path.of(nextValue(flag)))
                    "--wireless" -> config = config.copy(wireless = true)
                    "--wifi-ssid" -> config = config.copy(wifiSsid = nextValue(flag))
                    "--wifi-passphrase" -> config = config.copy(wifiPassphrase = nextValue(flag))
                    "--wifi-channel" -> config = config.copy(wifiChannel = nextValue(flag).toInt())
                    "--wifi-security" -> config = config.copy(
                        wifiSecurity = when (nextValue(flag).lowercase()) {
                            "open" -> Iap2WirelessSecurity.NONE
                            "wpa" -> Iap2WirelessSecurity.WPA_WPA2
                            "wpa2" -> Iap2WirelessSecurity.WPA_WPA2
                            "wpa3" -> Iap2WirelessSecurity.WPA3_ONLY
                            else -> Iap2WirelessSecurity.WPA_WPA2
                        },
                    )
                    "--bt-address" -> config = config.copy(bluetoothDeviceAddress = nextValue(flag))
                    "--bt-bridge" -> config = config.copy(bluetoothBridge = Path.of(nextValue(flag)))
                    "--mdns" -> config = config.copy(mdns = nextValue(flag).lowercase())
                    "--http" -> config = config.copy(insecureHttp = true)
                    "--token" -> config = config.copy(accessToken = nextValue(flag))
                    "--help" -> {
                        printUsage()
                        kotlin.system.exitProcess(0)
                    }
                }
                index++
            }
            return config
        }

        fun printUsage() {
            println(
                """
                playport server

                Usage: ./gradlew :server:run --args="[options]"

                Options:
                  --device-name <name>      AirPlay device name shown on the iPhone (default: PlayPort)
                  --model <model>           AirPlay model string (default: playport)
                  --manufacturer <name>     Manufacturer string (default: playport)
                  --airplay-port <port>     AirPlay RTSP port (default: 7000)
                  --http-port <port>        Web UI / WebSocket port (default: 8080)
                  --width <px>              Display width negotiated with the phone (default: 1280)
                  --height <px>             Display height negotiated with the phone (default: 720)
                  --fps <n>                 Display refresh rate (default: 60)
                  --ui-scale <75|85|100|115>  CarPlay size as physical width 350|300|250|200 mm (default: 85 = 300 mm)
                  --hevc                    Offer H.265/HEVC video (sharper at the same bitrate; browser must support it)
                  --rhd                     Right-hand-drive layout
                  --bind <address>          Bind address (default: auto-detect LAN address)
                  --identity-dir <path>     Directory containing offline-mfi/ (default: ./identity)
                  --state-dir <path>        AirPlay identity + pairing state (default: ~/.playport)
                  --wireless                Enable the Bluetooth wireless bootstrap
                  --wifi-ssid <ssid>        Wi-Fi network the phone should join (the box's own access point)
                  --wifi-passphrase <pass>  Wi-Fi passphrase handed to the phone
                  --wifi-channel <n>        Wi-Fi channel (default: 0 = unknown)
                  --wifi-security <mode>    open | wpa | wpa2 | wpa3 (default: wpa2)
                  --bt-address <mac>        iPhone Bluetooth address for the wireless bootstrap
                  --bt-bridge <path>        Path to the bt-bridge helper (the box's Bluetooth RFCOMM relay)
                  --mdns <backend>          jmdns | off (default: jmdns)
                  --http                    Serve the UI over plain HTTP (WebCodecs then only works on localhost)
                  --token <token>           Browser access token (default: generated per start)
                """.trimIndent(),
            )
        }
    }
}
