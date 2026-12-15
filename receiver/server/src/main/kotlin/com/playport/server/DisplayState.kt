package com.playport.server

import com.shilapi.xcertplay.airplay.CarPlayUiScale

/**
 * Live display configuration advertised to the phone in AirPlay /info.
 *
 * Portrait orientation is simply `height > width`. [uiScale] is CarPlay's size: the physical width told to the
 * phone ([physicalWidthMm]); a wider one gives smaller controls.
 */
/** One view area: a width x height rectangle at the stream's top left (a browser window's shape). */
@kotlinx.serialization.Serializable
data class ViewArea(val width: Int, val height: Int)

class DisplayState(width: Int, height: Int, fps: Int, uiScale: Int, hevc: Boolean = false,
                   areas: List<ViewArea> = emptyList(), area: Int = 0, realWidthMm: Int? = null) {
    @Volatile var width: Int = width
        private set
    @Volatile var height: Int = height
        private set
    @Volatile var fps: Int = fps
        private set
    @Volatile var uiScale: Int = sizeOf(uiScale)
        private set
    @Volatile var hevc: Boolean = hevc
        private set
    /** The view areas declared to the phone (none: the whole stream), and the one in use. */
    @Volatile var areas: List<ViewArea> = areas
        private set
    @Volatile var area: Int = area.coerceIn(0, maxOf(0, areas.lastIndex))
        private set
    /** The page's window as wide as it is on the screen, in mm (2026-12-15; null from an older page): CarPlay
     *  is told this width, times the size setting ([SIZE_FACTOR]), so it draws at its own size in any window. */
    @Volatile var realWidthMm: Int? = realMm(realWidthMm)
        private set

    fun update(width: Int, height: Int, fps: Int, uiScale: Int, hevc: Boolean, areas: List<ViewArea> = emptyList(), area: Int = 0,
               realWidthMm: Int? = null) {
        pending = null
        this.width = width
        this.height = height
        this.fps = fps
        this.uiScale = sizeOf(uiScale)
        this.hevc = hevc
        this.areas = areas
        this.area = area.coerceIn(0, maxOf(0, areas.lastIndex))
        this.realWidthMm = realMm(realWidthMm)
    }

    /** Whether [width]..[realWidthMm] are what the phone was told: then only the area in use may differ. */
    fun sameStream(width: Int, height: Int, fps: Int, uiScale: Int, hevc: Boolean, areas: List<ViewArea>,
                   realWidthMm: Int? = this.realWidthMm): Boolean =
        width == this.width && height == this.height && fps == this.fps && sizeOf(uiScale) == this.uiScale &&
            hevc == this.hevc && areas == this.areas && realMm(realWidthMm) == this.realWidthMm

    fun useArea(index: Int) { area = index.coerceIn(0, maxOf(0, areas.lastIndex)) }

    /**
     * A change that can wait ([DisplayRequest.defer]: a sharper picture or another codec for the same window shapes),
     * kept while a session runs: renegotiating cut the picture for 5-10 s, so it is taken up when the session ends by
     * itself (2026-10-21; a Tesla's page asked for four such restarts within ten minutes, 2026-10-16). A change that
     * cannot wait replaces it.
     */
    @Volatile var pending: DisplayRequest? = null
        private set

    fun defer(request: DisplayRequest) { pending = request }

    /**
     * What config.json keeps for the next start: the waiting change when there is one. A car that cuts the box's power
     * at once never ends the session by itself; kept only in memory, the change was lost at every stop and the page
     * deferred it again on the next drive (F50, 2026-10-22).
     */
    fun forNextStart(): DisplayPrefs = pending?.let {
        DisplayPrefs(it.width, it.height, it.fps, sizeOf(it.uiScale), it.hevc,
            it.areas.takeIf { areas -> areas.size > 1 } ?: emptyList(), it.area)
    } ?: DisplayPrefs(width, height, fps, uiScale, hevc, areas, area)

    /** The window's real width that goes with [forNextStart] (kept beside it in config.json, PersistentConfig). */
    fun widthForNextStart(): Int? = pending?.let { realMm(it.realWidthMm) } ?: realWidthMm

    /** Takes up the pending change, if any; true when the display changed. */
    fun applyPending(): Boolean {
        val next = pending ?: return false
        pending = null
        val areas = next.areas.takeIf { it.size > 1 } ?: emptyList()
        if (validate(next.width, next.height, next.fps) != null || validateAreas(next.width, next.height, areas, next.area) != null) return false
        update(next.width, next.height, next.fps, next.uiScale, next.hevc, areas, next.area, next.realWidthMm)
        return true
    }

    /**
     * CarPlay lays out by the physical size it is told, not by pixels: at 200 mm, 1280x720 and 2560x1440 at every
     * old UI-scale canvas (75-115 %) showed the same two rows of five icons (F50, 2026-10-22); DiPlay and WheelPlay
     * dropped the canvas scale for millimetre presets too. [uiScale] picks the length of the stream's long side (its
     * width in landscape; a portrait screen is the same screen turned, so its icons keep their size): the areas get
     * their share at the same density, so a larger window shows more. (Before, the narrowest area had a fixed 200 mm:
     * the icons changed with the shapes remembered, and the largest window showed less once a change dropped them.)
     */
    fun physicalWidthMm(): Int {
        // The window's real width when the page gives it (2026-12-15): the sizes are then a factor on CarPlay's own size,
        // which was 250 mm whatever the window, and the Model 3's window is about 200 mm wide. CarPlay drew at about 80 % of
        // its own size there (review 2026-12-15, from the demo footage of 2026-11-29), and at about 133 % in the
        // full-width page. With view areas the stream is not the window: those keep the millimetre presets.
        realWidthMm?.takeIf { areas.isEmpty() }?.let { return Math.round(it * (SIZE_FACTOR[uiScale] ?: 1.0)).toInt() }
        return (SIZE_MM[uiScale] ?: SIZE_MM.getValue(CarPlayUiScale.DEFAULT)) * width / maxOf(width, height, 1)
    }

    val orientation: String get() = if (height > width) "portrait" else "landscape"

    data class Preset(val label: String, val width: Int, val height: Int, val orientation: String)

    companion object {
        const val MIN_EDGE = 480
        const val MAX_EDGE = 3840

        /** As many as the page declares (display-fit.ts MAX_AREAS; 4 until 2026-10-21). */
        const val MAX_AREAS = 8

        /** The size setting as the stream's physical width: large, standard, small. It keeps the old UI-scale
         *  values (115/100/85), so saved settings carry over; standard is 250 mm (the plain 200 before, but the
         *  windows with areas were already shown at about 230-270 mm). */
        val SIZE_MM = mapOf(115 to 200, 100 to 250, 85 to 300)

        /** The size setting against the window's real width (2026-12-15): standard is CarPlay's own size, the others keep the
         *  steps of [SIZE_MM] (200 and 300 against 250 mm). A narrower width told gives larger controls. */
        val SIZE_FACTOR = mapOf(115 to 0.8, 100 to 1.0, 85 to 1.2)

        /** The content size as 1.8.1 offers it: 大 115, 标准 100, 小 85. 「更小」 (75; 350 mm, then 1.4 times the window)
         *  went at the owner's word on 2026-12-15, with CarPlay drawn at its own size: a box that still holds it, or a
         *  page from before that sends it, gets 「小」, the nearest that is left. Any other unknown value is 标准. */
        const val SMALLER_UNTIL_1_8_0 = 75
        fun sizeOf(uiScale: Int): Int = if (uiScale == SMALLER_UNTIL_1_8_0) 85 else CarPlayUiScale.sanitize(uiScale)

        /** A window's real width as the page gives it, or null when there is none or it cannot be a screen's. */
        fun realMm(value: Int?): Int? = value?.takeIf { it in 40..2000 }

        fun validateAreas(width: Int, height: Int, areas: List<ViewArea>, area: Int): String? = when {
            areas.size > MAX_AREAS -> "at most $MAX_AREAS view areas"
            areas.any { it.width !in 2..width || it.height !in 2..height || it.width % 2 != 0 || it.height % 2 != 0 } ->
                "each view area must be even and fit the stream"
            areas.isNotEmpty() && area !in areas.indices -> "no such view area"
            else -> null
        }

        fun validate(width: Int, height: Int, fps: Int): String? = when {
            width !in MIN_EDGE..MAX_EDGE || height !in MIN_EDGE..MAX_EDGE ->
                "width and height must be between $MIN_EDGE and $MAX_EDGE"
            width % 2 != 0 || height % 2 != 0 -> "width and height must be even"
            fps !in 24..60 -> "fps must be between 24 and 60"
            else -> null
        }

        /** Landscape and portrait presets offered in the web UI. */
        val PRESETS = listOf(
            Preset("1280 x 720", 1280, 720, "landscape"),
            Preset("1920 x 720", 1920, 720, "landscape"),
            Preset("1920 x 1080", 1920, 1080, "landscape"),
            Preset("2560 x 1440", 2560, 1440, "landscape"),
            Preset("3840 x 2160", 3840, 2160, "landscape"),
            Preset("800 x 480", 800, 480, "landscape"),
            Preset("720 x 1280", 720, 1280, "portrait"),
            Preset("1080 x 1920", 1080, 1920, "portrait"),
        )
    }
}
