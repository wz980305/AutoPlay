"""HTML for the box page (「AutoPlay 设置」), laid out and drawn as the CarPlay page's "AutoPlay" panel (1.5.0).

People arrive from that panel (连接 → AutoPlay 设置) in the Tesla's browser (773x601 or 1256x706 CSS px at DPR 1.53), or
from a phone. So the page is the panel's twin: a title bar with one button (返回, back to where the visit began - the
panel or the waiting screen - where the panel itself has 完成; "CarPlay 画面" for a browser that came by itself), the
categories on the left with the chosen one filled in the tint, one column of grouped rows on
the right; under 760 px the categories become a row of buttons above it, as the panel does. Rows are the panel's
(receiver/web/src/style.css): a white glyph on a coloured tile, the label, the value in grey, a chevron; no line of
explanation under a row or a group unless it says what is happening right now. Sizes are the panel's too: one rem is
clamp(16.667px, 2.3vmin, 24px) (1.8.1: the size of CarPlay's own text in a Tesla's window; clamp(20px, 2.78vmin, 24px)
before), times the 「CarPlay 内容大小」 the panel is at (1.8.2, --content-scale: 1.25, 1 or 1/1.2, handed over with the
link as size=, see VISIT), rows 3.6rem, tiles 2rem; phones keep iOS's 17 px.

Panel and page have the same two sets of colours and show the one CarPlay shows: the CarPlay page links here with
?night=1 or 0 (the day/night it asks the iPhone for, which also colours its panel), a browser that came another way
follows its own dark/light setting. The one element of its own is the connection chain (Wi-Fi - box - iPhone). Self-contained: no
web fonts or external files (the car may be offline).
"""
import hashlib
import re
from html import escape

# The two sets of colours. Dark is the CarPlay page's (style.css :root); light is iOS's light set of the same roles.
# 2026-12-13, contrast by day (HIG Accessibility; the numbers are in style.css): grey .7 -> .74, chevron .45 -> .55, and
# --green-text for green words (正在使用), Apple's increased-contrast green by day (systemGreen on white is 2.2:1). The
# capsule takes the page's colours (--cap*): by day it was the night's dark pill on a light page.
DARK = ("--bg:#000;--cell:#1C1C1E;--press:#3A3A3C;--sep:rgba(84,84,88,.6);--label:#FFF;--secondary:rgba(235,235,245,.72);"
        "--tint:#0091FF;--btn:#0066D6;--green:#30D158;--green-text:#30D158;--orange:#FF9230;--red:#FF4245;--fill:rgba(120,120,128,.24);"
        "--chev:rgba(235,235,245,.55);--seg:#636366;--tile-blue:#0091FF;--tile-green:#30D158;--tile-orange:#FF9230;--tile-red:#FF4245;--cap:rgba(20,20,22,.88);--cap-fg:#fff;--cap-edge:rgba(255,255,255,.28);color-scheme:dark")
LIGHT = ("--bg:#F2F2F7;--cell:#FFF;--press:#D1D1D6;--sep:rgba(60,60,67,.24);--label:#000;--secondary:rgba(60,60,67,.74);"
         "--tint:#0088FF;--btn:#007AFF;--green:#34C759;--green-text:#008932;--orange:#FF8D28;--red:#FF383C;--fill:rgba(120,120,128,.14);"
         "--chev:rgba(60,60,67,.55);--seg:#FFF;--tile-blue:#0088FF;--tile-green:#34C759;--tile-orange:#FF8D28;--tile-red:#FF383C;--cap:rgba(255,255,255,.94);--cap-fg:#000;--cap-edge:rgba(0,0,0,.08);color-scheme:light")
# The activity indicator (2026-12-13): eight spokes fading round the circle, turned a spoke at a time - the indicator of
# Apple's platforms, drawn here; a mask over the text colour. The CarPlay page's .spinner is the same drawing.
SPOKES = ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' stroke='%23000' "
          "stroke-width='2.4' stroke-linecap='round'%3E%3Cpath d='M12 2.5v5'/%3E%3Cpath d='M18.7 5.3l-3.5 3.5' opacity='.3'/%3E"
          "%3Cpath d='M21.5 12h-5' opacity='.3'/%3E%3Cpath d='M18.7 18.7l-3.5-3.5' opacity='.3'/%3E%3Cpath d='M12 21.5v-5' "
          "opacity='.35'/%3E%3Cpath d='M5.3 18.7l3.5-3.5' opacity='.45'/%3E%3Cpath d='M2.5 12h5' opacity='.6'/%3E"
          "%3Cpath d='M5.3 5.3l3.5 3.5' opacity='.8'/%3E%3C/svg%3E\") center/contain no-repeat")

STYLE = """
/* Which colours: the theme the CarPlay page handed over (data-theme, set by THEME below) wins; without one the
   browser's own preference decides. */
:root{@LIGHT@;--on-tint:#fff;--radius:.75rem;--hit:3.6rem;--hit2:3.2rem;--s1:.5rem;--s2:.75rem;--s3:1rem;--s4:1.5rem;--s5:2rem;--bar:4.75rem;
font-size:calc(clamp(16.667px,2.3vmin,24px)*var(--content-scale,1))}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){@DARK@}}
:root[data-theme=dark]{@DARK@}
@media (max-width:480px){:root{font-size:17px;--hit:3rem;--hit2:2.7rem;--bar:4.2rem}}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{background:var(--bg)}
body{margin:0;background:var(--bg);color:var(--label);
font:1.2rem/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif;
-webkit-text-size-adjust:100%}
[hidden]{display:none!important}
:focus-visible{outline:3px solid var(--tint);outline-offset:2px}

/* Title bar: the panel's header. It stays while the page scrolls. As iOS lays one out (1.6.0, Apple's guidelines on
   toolbars and sheets): the way back or 取消 on the leading edge, the title in the middle, an action on the trailing
   edge. Until then the title sat on the left and the one button on the right. */
header{position:-webkit-sticky;position:sticky;top:0;z-index:3;background:var(--bg);border-bottom:1px solid var(--sep)}
/* The line under the bar shows once the page scrolls under it (2026-12-13, SCRIPT sets .top; Apple's bars have no line
   at rest). Without a script it stays, as before. */
header{transition:border-color .2s ease-out} header.top{border-bottom-color:transparent}
header>div{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:var(--s3);max-width:1440px;margin:0 auto;min-height:var(--bar);
padding:max(var(--s2),env(safe-area-inset-top)) max(var(--s4),env(safe-area-inset-right)) var(--s2) max(var(--s4),env(safe-area-inset-left))}
h1{grid-column:2;grid-row:1;font-size:1.6rem;line-height:1.3;font-weight:600;letter-spacing:normal;margin:0;min-width:0;text-align:center;
overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.done{grid-column:1;grid-row:1;justify-self:start;display:inline-flex;align-items:center;justify-content:center;min-height:var(--hit2);min-width:var(--hit);padding:var(--s1) var(--s3);
border-radius:2rem;background:var(--cell);color:var(--label);font-weight:600;text-decoration:none;white-space:nowrap}
/* A worded bar button is a capsule, the round button's sibling (2026-12-13, iOS 26's bar buttons): 「取消」 was a
   rounded square beside the circles of ‹ and ✕. */
.done:active{opacity:.5}
header form{display:contents}
button.done{border:0;font:inherit;font-weight:600;cursor:pointer}
.done.icon{width:var(--hit2);min-width:0;padding:0;border-radius:50%}
.done.icon svg{width:1.45rem;height:1.45rem}
.done.fwd{grid-column:3;justify-self:end}
/* A worded button is never narrower than its words: its least width was the round button's (--hit), so on a phone
   「CarPlay 画面」 outgrew its column and covered 「设置」 in the title (390 pt, 2026-12-13). Now the title gives way,
   off the centre and then cut short, as a navigation bar's title does. */
.done:not(.icon){min-width:max-content}
/* The way out says where it leads: Apple's Back button (the chevron alone) when the visit came from the CarPlay page
   (data-from, set by VISIT below), 「CarPlay 画面」 on the trailing edge for a browser that came by itself. */
.done.back,:root[data-from] .done.fwd{display:none} :root[data-from] .done.back{display:inline-flex}

/* Alerts: only states the owner can act on, and errors, under the title bar on every category (STATUS-MODEL.md). */
.alerts{max-width:1440px;margin:0 auto;padding:var(--s3) max(var(--s4),env(safe-area-inset-right)) 0 max(var(--s4),env(safe-area-inset-left))}
.banner{display:flex;align-items:flex-start;gap:var(--s2);border-radius:var(--radius);padding:var(--s2) var(--s3);margin:0;background:var(--cell);line-height:1.4}
.banner+.banner{margin-top:var(--s1)}
.banner::before{content:"!";flex:none;width:1.5rem;height:1.5rem;margin-top:.1rem;border-radius:50%;display:grid;place-items:center;
background:var(--orange);color:var(--on-tint);font-size:1rem;font-weight:700;line-height:1}
.banner.bad::before{background:var(--red)} .banner.ok::before{content:"\\2713";background:var(--green)}

/* Categories and their pages. The pages are all in the document; the address's fragment picks one (:target), so a
   page that reloads itself (a check for updates) and a redirect after a button stay where they were, without a
   script. The first category's page comes last in the document so that "no fragment" can show it: a page that is the
   target hides it. The list of categories follows the pages for the same reason and is placed by the grid. */
.layout{display:grid;grid-template-columns:11rem minmax(0,1fr);column-gap:var(--s4);align-items:start;max-width:1440px;margin:0 auto;
padding:var(--s3) max(var(--s4),env(safe-area-inset-right)) max(var(--s4),env(safe-area-inset-bottom)) max(var(--s4),env(safe-area-inset-left))}
.nav{grid-column:1;grid-row:1;display:flex;flex-direction:column;gap:var(--s2);padding-top:.25rem;position:-webkit-sticky;position:sticky;top:calc(var(--bar) + var(--s3))}
.nav a{display:flex;align-items:center;justify-content:space-between;gap:var(--s1);min-height:var(--hit);border-radius:var(--radius);padding:var(--s2) var(--s3);
font-weight:500;background:var(--cell);color:var(--label);text-decoration:none}
.nav a:active{background:var(--press)}
.nav a>span{display:contents} .nav i{flex:none;min-width:1.5rem;height:1.5rem;padding:0 .4rem;border-radius:.75rem;background:var(--red);color:#fff;font:600 .85rem/1.5rem system-ui,sans-serif;font-style:normal;text-align:center}
.pane{grid-column:2;grid-row:1;min-width:0;display:none;scroll-margin-top:100vh}
.pane.first,.pane:target{display:block}
.pane:target~.pane.first{display:none}
.nav a.first{background:var(--tint);color:var(--on-tint)}
.pane:target~.nav a.first{background:var(--cell);color:var(--label)}
#iphone:target~.nav a.first,#net:target~.nav a[href="#net"],#update:target~.nav a[href="#update"],#more:target~.nav a[href="#more"]{background:var(--tint);color:var(--on-tint)}
.pane>.group-title:first-child{margin-top:.25rem}
/* A group without a title (1.6.0: none repeats its category's name) keeps the distance a title gave it. */
section>.group:first-child{margin-top:var(--s4)}
.pane>.chain:first-child,.pane>section:first-child>.group:first-child{margin-top:.25rem}
.flow>section:first-child>.group:first-child{margin-top:var(--s2)}

/* Inset grouped list, as the panel's. Separators 1 px: .5 px vanished on the light page at DPR 1.53. */
.group{background:var(--cell);border-radius:var(--radius);overflow:hidden}
.group-title{color:var(--secondary);font-size:1rem;font-weight:500;margin:var(--s4) var(--s3) var(--s1)}
.foot{color:var(--secondary);font-size:1rem;line-height:1.45;margin:var(--s1) var(--s3) 0}
.cell{display:flex;align-items:center;gap:var(--s2);width:100%;min-height:var(--hit);padding:var(--s2) var(--s3);position:relative;
background:none;border:0;border-radius:0;color:inherit;font:inherit;text-align:left;text-decoration:none}
/* After .cell, whose border:0 has the same weight: one line between a group's rows, whatever they are (a row, a form
   around a button, a row that unfolds). */
.group>*+*,details>.inner,details>.inner>*+*{border-top:1px solid var(--sep)}
.cell .main{flex:1;min-width:0}
/* A label wraps instead of losing its end (an address has to be read whole); the value beside it is what gives way. */
.cell .main b{font-weight:500;display:block;overflow-wrap:anywhere}
.cell .main span{display:block;color:var(--secondary);font-size:1rem;line-height:1.45;margin-top:.25rem;white-space:normal}
.cell .main span.clamp{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.cell .main a.more{display:inline-block;padding:.2rem 0;font-size:1rem}
.cell.empty .main b{color:var(--secondary);font-weight:400}
/* A row that carries a paragraph (an update's notes): its tile stays with the first line. */
.cell.tall{align-items:flex-start} .cell.tall .tile{margin-top:.1rem}
.cell .value{color:var(--secondary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;max-width:55%;font-variant-numeric:tabular-nums}
.cell.on .value{color:var(--green-text)}
button.cell,a.cell,label.cell,summary.cell{cursor:pointer}
button.cell:active,a.cell:active,label.cell:active,summary.cell:active{background:var(--press)}
.cell.action{color:var(--tint);justify-content:center;font-weight:500}
.cell.destructive{color:var(--red);justify-content:center;font-weight:500}
/* Pressed and on its way (PRESS): the activity indicator before the button's words, which keep their place. */
button.busy{color:var(--secondary)!important;pointer-events:none}
button.cell.busy::before{content:"";width:1.4rem;height:1.4rem;margin-left:-1.4rem;margin-right:calc(-1*var(--s2) + .5rem);transform:translateX(-.5rem);flex:none;background:currentColor;-webkit-mask:@SPOKES@;mask:@SPOKES@;animation:spin .8s steps(8) infinite}
/* A row that does something rather than open a page (「下载诊断记录」, 2026-12-13): its name in the tint and no
   chevron, which means "a page under this one" (HIG Lists and tables: the disclosure indicator is for drilling in). */
a.cell.act .main b{color:var(--tint)}
/* A phone's own actions, unfolded under it, start where its name does, as rows under it (2026-12-13): centred across
   the card they looked like 「添加 iPhone」, which belongs to the whole list. */
details>.inner{margin-left:3.75rem}
details>.inner .cell.action,details>.inner .cell.destructive{justify-content:flex-start;padding-left:0}
.cell a{color:var(--tint);text-decoration:none}
.cell a:active,.banner a:active{opacity:.5}   /* a link needs a press state too (2026-12-13, HIG Buttons) */
.chev{flex:none;display:block}
.chev::after{content:"";display:block;width:.5rem;height:.5rem;margin-right:.25rem;border:solid var(--chev);border-width:0 2px 2px 0;transform:rotate(-45deg);
transition:transform .2s ease-out}   /* a row that unfolds turns its chevron (2026-12-13), as the panel's */
details[open]>summary .chev::after{transform:rotate(45deg)}
summary{list-style:none} summary::-webkit-details-marker{display:none}
.tile{width:2rem;height:2rem;flex:none;border-radius:.45rem;display:grid;place-items:center;color:#fff;--tile:#8E8E93;background:var(--tile)}
.tile svg{width:1.25rem;height:1.25rem}
.tile.blue{--tile:var(--tile-blue)} .tile.green{--tile:var(--tile-green)} .tile.orange{--tile:var(--tile-orange)}
.tile.red{--tile:var(--tile-red)} .tile.gray{--tile:#8E8E93} .tile.indigo{--tile:#6155F5}
/* The filled glyphs (TILES, ICONS; 2026-12-13): shapes in the glyph's colour, lines (s) as wide as the text's strokes,
   wider (w) where a line is the whole glyph, a line through a shape (cut) in the tile's colour, corners rounded (r). */
.tile svg,.glyph svg{fill:currentColor;stroke:none}
svg .s{fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round} svg .s.w{stroke-width:2.6}
svg .cut{fill:none;stroke:var(--tile);stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round} svg .cut.w{stroke-width:2.2}
svg .r{stroke:currentColor;stroke-width:1.2;stroke-linejoin:round}
.spin{width:1.4rem;height:1.4rem;margin:0 .3rem;flex:none;background:currentColor;-webkit-mask:@SPOKES@;mask:@SPOKES@;animation:spin .8s steps(8) infinite}
/* Still looking while some are listed (2026-12-13): the indicator beside the group's title, as iOS's Bluetooth list. */
.group-title .spin{display:inline-block;vertical-align:-.15em;width:1rem;height:1rem;margin:0 0 0 .5rem}
@keyframes spin{to{transform:rotate(360deg)}}
.cell[aria-busy=true] .main b{color:var(--secondary)}
/* A field in a row keeps to the right and leaves the line to its label. */
input[type=text],input[type=password]{flex:0 1 8rem;min-width:5rem;border:0;background:none;color:var(--label);font:inherit;padding:0;outline:none;min-height:2rem;text-align:right}
input::placeholder{color:var(--secondary)}
@media (min-width:481px){.flow input[type=text]{flex-basis:13rem}}   /* the reset's placeholder says what to type (1.6.0) */

/* The connection chain: three stations on one track. A station's colour is its state; a stretch of track is green
   when what it joins is up, moving dashes while it is being set up. */
.chain{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));position:relative;background:var(--cell);border-radius:var(--radius);padding:var(--s3) 0 var(--s2)}
.node{min-width:0;padding:0 .25rem;text-align:center}
.node .glyph{width:2.8rem;height:2.8rem;margin:0 auto .4rem;border-radius:50%;display:grid;place-items:center;background:var(--fill);color:var(--secondary)}
.node .glyph svg{width:1.6rem;height:1.6rem}
.node.on .glyph{background:var(--green);color:var(--on-tint)}
.node.wait .glyph{background:var(--orange);color:var(--on-tint)}
.node.bad .glyph{background:var(--red);color:var(--on-tint)}
.node .name{font-size:1.1rem;font-weight:500;line-height:1.3;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow-wrap:anywhere}
.node .state{font-size:1rem;color:var(--secondary)}
.link{position:absolute;top:calc(var(--s3) + 1.3rem);height:.2rem;border-radius:.1rem;background:var(--fill)}
.link.a{left:calc(16.667% + 1.9rem);right:calc(50% + 1.9rem)} .link.b{left:calc(50% + 1.9rem);right:calc(16.667% + 1.9rem)}
.link.on{background:var(--green)}
.link.wait{background:repeating-linear-gradient(90deg,var(--orange) 0 .4rem,transparent .4rem .8rem);background-size:.8rem .2rem;animation:flow .9s linear infinite}
@keyframes flow{to{background-position:.8rem 0}}

/* A screen that is one question or one task (adding an iPhone, a confirmation, the reset): a single column. */
.flow{max-width:44rem;margin:0 auto;padding:var(--s3) max(var(--s4),env(safe-area-inset-right)) max(var(--s5),env(safe-area-inset-bottom)) max(var(--s4),env(safe-area-inset-left))}
.flow>.group-title:first-child,.flow>section:first-child>.group-title{margin-top:var(--s2)}
.flow>.banner{margin-bottom:var(--s2)}
progress{display:block;width:100%;height:.4rem;margin-top:.55rem;-webkit-appearance:none;appearance:none;border:0;border-radius:.2rem;background:var(--fill);overflow:hidden;color:var(--tint)}
progress::-webkit-progress-bar{background:var(--fill)} progress::-webkit-progress-value{background:var(--tint);border-radius:.2rem} progress::-moz-progress-bar{background:var(--tint)}
.value.busy{display:inline-flex;align-items:center}
.value.busy .spin{width:1.1rem;height:1.1rem;margin:0 .45rem 0 0}
/* A notice: what happened in bold, what to do under it in the secondary colour (1.6.0). */
.banner>span{display:flex;flex-direction:column;gap:.1rem;min-width:0}
.banner b{font-weight:600;text-wrap:balance} .banner span span{color:var(--secondary);text-wrap:pretty}
/* The notices sit at the top of each category's page, in the right-hand column (2026-12-13): across the whole width
   they pushed the categories down, by a notice's height each, and with two of them 「高级」 left the car's window.
   Every category still shows them (layout(), before each page's own content). */
.pane>.alerts{max-width:none;margin:.25rem 0 var(--s4);padding:0}
/* The link is as tall as a finger needs, 44 px at least, without a taller notice: the room it adds above and below its
   words reaches into the line over it and the notice's own edge (2026-12-22; it was 30 px high at 「小」). */
.banner a{--h:max(44px,2.4rem);display:flex;align-items:center;min-height:var(--h);margin:calc(.35rem - (var(--h) - 1.68rem) / 2) 0 calc(.1rem - (var(--h) - 1.68rem) / 2);color:var(--tint);font-weight:600;text-decoration:none}
/* What an action could not do (capsule(), 1.6.2): one sentence in a capsule at the page's foot, as the CarPlay page's
   notices, gone by itself after 6 s - by CSS alone, so without JS too. 1.6.0-1.6.1: Apple's alert in the middle.
   Two lines of one are about as long as each other (text-wrap, 2026-12-25): on a phone 「CarPlay 正在使用中，请先断开
   再添加 iPhone」 broke after 「添」. */
.capsule{position:fixed;left:50%;bottom:max(var(--s4),env(safe-area-inset-bottom));z-index:10;transform:translateX(-50%);
width:max-content;max-width:calc(100% - 2 * var(--s4));margin:0;padding:var(--s2) var(--s4);border-radius:1.4rem;
background:var(--cap);border:1px solid var(--cap-edge);color:var(--cap-fg);font-size:1.05rem;line-height:1.4;text-align:center;text-wrap:balance;
box-shadow:0 8px 30px rgba(0,0,0,.2);animation:rise .3s cubic-bezier(.2,.8,.2,1),fade .3s 6s forwards}
@keyframes rise{from{opacity:0;transform:translate(-50%,10px)}}
@keyframes fade{to{opacity:0;visibility:hidden}}





 
 
.code{font:600 3.2rem/1.1 -apple-system,"SF Pro Display",system-ui,sans-serif;letter-spacing:.15em;text-align:center;
font-variant-numeric:tabular-nums;padding:var(--s3) var(--s3) var(--s2);margin:0}
/* A code to scan (qr.py): dark on white in day and night, as a camera wants it. */
.qr-cell{display:flex;justify-content:center;padding:var(--s3)} .qr{width:12rem;height:12rem;border-radius:.5rem}

/* Under 760 px, as the panel: the categories in a row above the page, one segmented control (2026-12-13, iOS's: a
   capsule track, the chosen segment raised in it; four separate buttons until then). Phone sizes come last, after
   the rules they override (same specificity, later in the sheet). */
@media (max-width:760px){header>div{padding-left:var(--s3);padding-right:var(--s3)} h1{font-size:1.4rem}
.alerts{padding:var(--s2) var(--s3) 0}
.layout{grid-template-columns:minmax(0,1fr);row-gap:var(--s2);padding:var(--s2) var(--s3) var(--s5)}
.nav{position:static;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0;padding:.2rem;border-radius:calc(var(--hit2) / 2);background:var(--fill)}
.nav a{position:relative;min-width:0;min-height:calc(var(--hit2) - .4rem);padding:var(--s1);justify-content:center;font-size:1rem;text-align:center;
border-radius:calc(var(--hit2) / 2 - .2rem);background:transparent}
.nav a.first,#iphone:target~.nav a.first,#net:target~.nav a[href="#net"],#update:target~.nav a[href="#update"],#more:target~.nav a[href="#more"]{background:var(--seg);color:var(--label);font-weight:600;box-shadow:0 1px 4px rgba(0,0,0,.18)}
.pane:target~.nav a.first{background:transparent;font-weight:500;box-shadow:none}
/* The count beside its category's name, outside the flow: in the flow it broke 「更新」 in two on a phone (review
   2026-11-29); on the segment's corner (until 2026-12-13) it stood on the control's edge, between two segments. */
.nav a>span{display:block;position:relative}
.nav i{position:absolute;top:50%;left:100%;margin-left:.3rem;transform:translateY(-50%);min-width:1.25rem;height:1.25rem;padding:0 .3rem;border-radius:.625rem;font-size:.75rem;line-height:1.25rem}
.pane{grid-column:1;grid-row:2} .pane>.group-title:first-child{margin-top:var(--s2)} .pane>.chain:first-child{margin-top:0}
.flow{padding:var(--s2) var(--s3) var(--s5)}}
@media (max-width:480px){h1{font-size:1.3rem} :root[lang=en] .nav a{font-size:.82rem;padding-left:0;padding-right:0} :root[lang=en] .nav i{margin-left:.15rem} .tile{width:1.75rem;height:1.75rem} .tile svg{width:1.1rem;height:1.1rem} details>.inner{margin-left:3.5rem}
.node{padding:0 .15rem} .node .glyph{width:2.6rem;height:2.6rem} .node .glyph svg{width:1.5rem;height:1.5rem} .node .name{font-size:1rem} .node .state{font-size:.85rem;line-height:1.35}
.link{top:calc(var(--s3) + 1.2rem)} .link.a{left:calc(16.667% + 1.7rem);right:calc(50% + 1.7rem)} .link.b{left:calc(50% + 1.7rem);right:calc(16.667% + 1.7rem)}
.code{font-size:2.6rem}
label.cell{flex-direction:column;align-items:stretch;gap:.5rem} label.cell input{flex:none;text-align:left;padding:.5rem .75rem;border-radius:.5rem;background:var(--fill)}}
/* Increase Contrast (2026-12-13, HIG Color: every colour in light, dark and increased contrast): Apple's
   increased-contrast system colours and stronger greys and lines. The tiles keep their colours, having tokens of
   their own (iOS's Settings icons do not change); by night, words and glyphs on a colour fill turn black (--on-tint),
   the colours being lighter.
   The CarPlay page's panel has the same values. */
@media (prefers-contrast:more){
:root{--secondary:rgba(60,60,67,.88);--chev:rgba(60,60,67,.75);--sep:rgba(60,60,67,.5);--tint:#1E6EF4;--green:#008932;--green-text:#008932;--red:#E9152D;--orange:#C55300}
:root[data-theme=dark]{--secondary:rgba(235,235,245,.86);--chev:rgba(235,235,245,.75);--sep:rgba(84,84,88,.95);--tint:#5CB8FF;--green:#4AD968;--green-text:#4AD968;--red:#FF6165;--orange:#FFA056;--on-tint:#000}
.nav i{background:#E9152D;color:#fff}}
@media (prefers-contrast:more) and (prefers-color-scheme:dark){:root:not([data-theme=light]){--secondary:rgba(235,235,245,.86);--chev:rgba(235,235,245,.75);--sep:rgba(84,84,88,.95);--tint:#5CB8FF;--green:#4AD968;--green-text:#4AD968;--red:#FF6165;--orange:#FFA056;--on-tint:#000}}
/* A window too low to hold the bar and the four categories at once (a phone on its side): nothing stays put, the
   page scrolls as a whole. The Tesla's lowest window is 560 px. */
@media (max-height:479px){header,.nav{position:static}}
@media (prefers-reduced-motion:reduce){.link.wait{animation:none}.spin{animation:spin .8s steps(8) infinite}
.capsule{animation:fade 0s 6s forwards}.chev::after,header{transition:none}}
"""
# What a page carries: the sheet without its comments, which are for whoever reads this file (they were a seventh of
# every page, and a test could "find" a sentence that only a comment said).
CSS = re.sub(r"\n\s*\n+", "\n", re.sub(r"/\*.*?\*/", "", STYLE.replace("@LIGHT@", LIGHT).replace("@DARK@", DARK).replace("@SPOKES@", SPOKES),
                                       flags=re.S))

# What the CarPlay page hands over with its link (1.5.0): ?night=1 or 0, what its 夜间模式 asks the iPhone for at that
# moment, and from=panel or page, where the link was tapped (the settings panel or the waiting screen). This page
# takes the colours, remembers both for the visit (the tab's session storage: a button's redirect and a page that
# reloads itself carry no query) and drops them from the address, so a bookmark or a reload does not pin yesterday's
# answer. After an hour without a new one, or with none at all (a phone that opened the page itself), the browser's
# own dark/light setting decides, as the style sheet has it, and the title bar's button leads forward to the CarPlay
# picture instead of back. In the head, before anything is drawn.
# 1.6.5: with 「日落到日出」 the link also says when that changes (turn=, epoch seconds: the next sunset or sunrise). The
# answer then holds until that moment and the other one for 8 hours after it, and an open page turns at that moment
# by itself, as the CarPlay picture does; without turn= the hour's rule stands.
# 1.8.2: and size=85, 100 or 115, the 「CarPlay 内容大小」 in use: the page takes the panel's factor (1/1.2, 1, 1.25, as
# display-fit.ts contentScale), for the whole visit whatever the hour, so the two stay alike at every size.
# 2026-12-27: and lang=zh or en, the language that page is in. The server reads it (settings_en.language) and keeps it in a
# cookie; here it only leaves the address with the others.
VISIT = ('(function(){var d=document.documentElement,q=location.search,n=Date.now(),'
         'a=/[?&]night=([01])(?=&|$)/.exec(q),f=/[?&]from=(panel|page)(?=&|$)/.exec(q),u=/[?&]turn=(\\d{9,11})(?=&|$)/.exec(q),'
         'z=/[?&]size=(85|100|115)(?=&|$)/.exec(q),'
         'v=a?a[1]+"|"+(f?f[1]:"")+"|"+n+"|"+(u?u[1]:"")+"|"+(z?z[1]:""):null;'
         'try{if(a){sessionStorage.setItem("autoplay-visit",v);history.replaceState(null,"",location.pathname+'
         'q.replace(/([?&])(night=[01]|from=(panel|page)|turn=\\d+|size=(85|100|115)|lang=(zh|en))(?=&|$)/g,function(m,s){return s==="?"?"?":""})'
         '.replace(/^\\?&+/,"?").replace(/&&+/g,"&").replace(/[?&]$/,"")+location.hash)}'
         'v=sessionStorage.getItem("autoplay-visit")}catch(e){}'
         'v=v&&v.split("|");if(!v)return;var k=v[4]==="85"?1/1.2:v[4]==="115"?1.25:0;if(k)d.style.setProperty("--content-scale",String(k));'
         'var night=v[0]==="1",turn=(+v[3]||0)*1e3,ok=turn?n<turn+288e5:n-v[2]<36e5;'
         'if(turn&&n>=turn)night=!night;if(!ok)return;d.setAttribute("data-theme",night?"dark":"light");'
         'if(v[1])d.setAttribute("data-from",v[1]);'
         'if(turn>n&&turn-n<864e5)setTimeout(function(){d.setAttribute("data-theme",night?"light":"dark")},turn-n)})()')

# Three conveniences; the page works without them. The way back is aimed (below). A row unfolded (details) near the
# bottom of a short window would open below the fold: scroll it into view, whole when it fits, else from its title
# (toggle does not bubble, hence the capture). And a category is chosen without adding to the browser's history, so
# "back" leaves the page instead of walking through the categories looked at; the chosen one is also marked for a
# screen reader.
SCRIPT = ('<script>(function(){var out=document.querySelector("a.done.back");'
          # A capsule (capsule()) has said its piece once: the message leaves the address, so a reload does not say it
          # again (the page's own reload after it, see page(), and the owner's).
          'if(document.querySelector(".capsule")){var q=location.search.replace(/([?&])(m|at)=[^&]*&?/g,"$1").replace(/[?&]$/,"");'
          'history.replaceState(null,"",location.pathname+q+location.hash)}'
          # A visit that began in the settings panel goes back to it (the CarPlay page opens the panel at 连接 for this
          # fragment); one that began on the waiting screen, to the page as it is.
          'var from=document.documentElement.getAttribute("data-from");if(out&&from==="panel")out.href=out.href.split("#")[0]+"#settings=connection";'
          # Something that is of no use in a car's browser has another page there (data-car). A phone that came through
          # the CarPlay page is no car.
          'if(from&&innerWidth>480)document.querySelectorAll("[data-car]").forEach(function(a){a.href=a.getAttribute("data-car")});'
          'document.addEventListener("toggle",function(e){var d=e.target;if(!d.open||d.tagName!=="DETAILS")return;'
          'var r=d.getBoundingClientRect();if(r.bottom<=innerHeight)return;'
          'd.scrollIntoView({block:r.height>innerHeight?"start":"end",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"})},true);'
          # The line under the title bar only once the page scrolls under it (2026-12-13; CSS header.top).
          'var bar=document.querySelector("header");function edge(){if(bar)bar.classList.toggle("top",(window.scrollY||window.pageYOffset||0)<=0)}'
          'addEventListener("scroll",edge,{passive:true});edge();'
          'var nav=document.querySelector(".nav");if(!nav)return;var links=nav.querySelectorAll("a");'
          # A page opened at a category (after an action: /?m=…#update) starts at the top, as a tap on a category does:
          # the browser's jump to the fragment hid the notices above the categories. A reload keeps its place.
          'addEventListener("load",function(){var n=performance.getEntriesByType?performance.getEntriesByType("navigation")[0]:null;'
          'if(location.hash&&(!n||n.type==="navigate"))setTimeout(function(){scrollTo(0,0)},0)});'
          'function mark(){var h=location.hash,on=nav.querySelector(\'a[href="\'+h+\'"]\')||links[0];'
          'for(var i=0;i<links.length;i++)links[i].setAttribute("aria-current",links[i]===on?"page":"false")}'
          'nav.addEventListener("click",function(e){var a=e.target.closest?e.target.closest("a"):null;if(!a)return;'
          'e.preventDefault();location.replace(a.getAttribute("href"));scrollTo(0,0);mark();auto()});'
          # 更新 opened with an old check: check now (the form carries data-auto); once a minute at most, so a check
          # that fails at once does not loop.
          'function auto(){if(location.hash!=="#update")return;var f=document.querySelector("form[data-auto]");if(!f)return;'
          'try{var k="autoplay-auto-check",n=Date.now();if(n-(+sessionStorage.getItem(k)||0)<6e4)return;sessionStorage.setItem(k,n)}catch(e){}'
          # the button, not form.submit(): only a pressed button sends its name=action value=check
          'var b=f.querySelector("button[name=action]");if(b)b.click()}addEventListener("hashchange",auto);auto();'
          'addEventListener("hashchange",mark);mark()})()</script>')

# Every button of the page posts and waits for the page that follows, which ending CarPlay takes some seconds for: the
# pressed one shows the activity indicator from .3 s on, and a second press sends nothing (2026-12-27).
PRESS = ('<script>(function(){var sent=0;addEventListener("submit",function(e){if(sent){e.preventDefault();return}sent=1;'
         'var b=e.submitter||document.activeElement;if(b&&b.classList)setTimeout(function(){if(sent)b.classList.add("busy")},300)});'
         'addEventListener("pageshow",function(){sent=0;var b=document.querySelector("button.busy");if(b)b.classList.remove("busy")})})()</script>')

# The page follows what happens (2026-12-27): every 5 s, while somebody looks at it, it asks the box whether it still
# shows what is, and loads itself again when not. Until 1.8.4 it did so only while a pairing, a check or an upgrade ran:
# opened while the box started, it said 「盒子 正在启动」 for as long as it stayed open, a notice stood there after its cause
# was gone, and an iPhone that had connected was still 「未连接」. Not under a finger: not with a row unfolded, a word being
# typed or a capsule up. The answer is a mark of the page (mark()), without the numbers that change by themselves.
FOLLOW = ('<script>(function(){var b=document.body,now=b.getAttribute("data-now"),at=Date.now();if(!now||!window.fetch)return;'
          'function still(){return !document.hidden&&!document.querySelector("details[open]")&&!/^(INPUT|TEXTAREA)$/.test((document.activeElement||b).tagName)'
          '&&!(document.querySelector(".capsule")&&Date.now()-at<7e3)&&!document.querySelector("button.busy")}'
          # Never in a circle, should the two ever differ for another reason: five times a minute at the most.
          'function often(){try{var k="autoplay-follow",n=Date.now(),l=(sessionStorage.getItem(k)||"").split(",").filter(function(t){return n-t<6e4});'
          'if(l.length>=5)return true;l.push(n);sessionStorage.setItem(k,l.join(","))}catch(e){return true}}'
          'setInterval(function(){if(!still())return;fetch("/now"+location.search,{cache:"no-store"}).then(function(r){return r.ok?r.text():now})'
          '.then(function(t){if(t&&t!==now&&still()&&!often())location.reload()},function(){})},5e3)})()</script>')
_MOVING = re.compile(r"\d+ °C|name=nonce value=\"[^\"]*\"|<p class=capsule.*?</p>")


def mark(html):
    """A mark of what a page shows, for FOLLOW: the same as long as nothing on it changes that somebody would read. The
    box's temperature moves all the time and is left out."""
    found = re.search(r"<body[^>]*>(.*)</body>", html, re.S)
    return hashlib.sha256(_MOVING.sub("", _SCRIPTS.sub("", found.group(1))).encode()).hexdigest()[:16] if found else ""


_SCRIPTS = re.compile(r"<script>.*?</script>", re.S)

# The chain's glyphs, filled (2026-12-13, 「图标格改用实心字形」): solid shapes, lines as wide as the text's strokes. A
# hole is an even-odd subpath, never a line in a background colour: a station's circle can be translucent.
ICONS = {
    "box": '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill-rule="evenodd" d="M5.6 11h12.8a2.2 2.2 0 0 1 2.2 2.2v4.6'
           'a2.2 2.2 0 0 1-2.2 2.2H5.6a2.2 2.2 0 0 1-2.2-2.2v-4.6A2.2 2.2 0 0 1 5.6 11zM7.6 14.1a1.4 1.4 0 1 0 0 2.8a1.4 1.4 0 0 0 0-2.8z"/>'
           '<path class="s" d="M8.3 7.4a5.2 5.2 0 0 1 7.4 0M10.4 9.3a2.2 2.2 0 0 1 3.2 0"/></svg>',
    "hotspot": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12.6" r="2.1"/><path class="s" d="M8.6 16a4.8 4.8 0 0 1 0-6.8'
               'M15.4 9.2a4.8 4.8 0 0 1 0 6.8M5.8 18.8a8.8 8.8 0 0 1 0-12.4M18.2 6.4a8.8 8.8 0 0 1 0 12.4"/></svg>',
    "phone": '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill-rule="evenodd" d="M9.3 2.5h5.4a2.8 2.8 0 0 1 2.8 2.8v13.4'
             'a2.8 2.8 0 0 1-2.8 2.8H9.3a2.8 2.8 0 0 1-2.8-2.8V5.3a2.8 2.8 0 0 1 2.8-2.8zM10.6 4.6a.8.8 0 0 0 0 1.6h2.8a.8.8 0 0 0 0-1.6z"/></svg>',
}

# "Wi-Fi" broke at its hyphen ("Wi-" / "Fi") in narrow windows (1.4.1): in the page's text, never in attribute values
# (form fields keep what they hold), it gets a non-breaking hyphen.
_TEXT = re.compile(r">([^<]+)<")


def keep_words(html):
    return _TEXT.sub(lambda m: ">" + m.group(1).replace("Wi-Fi", "Wi‑Fi") + "<", html)


def url(address):
    """An address breaks before its port, not mid-number, when it has to wrap."""
    return re.sub(r"(:\d+/?)$", r"<wbr>\1", escape(address))


# Apple's standard Back symbol (a chevron, no word): the box page's way back and the 404 page's (1.6.0).
CHEVRON = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" '
           'stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>')


def back(href):
    """The leading button of a page one level down: the chevron alone, as Apple's Back button."""
    return f'<a class="done icon" href="{escape(href)}" aria-label="返回">{CHEVRON}</a>'


def reload(ms):
    """A script that reloads the page after ms, but only once the box answers: until then the page stays as it is and
    asks again every ms (a fetch, given up after 10 s). While an upgrade restarts the service, or the hotspot comes
    back, a plain reload showed the browser's error page and stopped there (1.6.4)."""
    return ('<script>(function(){function go(){if(!window.fetch){location.reload();return}'
            'var c=window.AbortController?new AbortController():null,t=c?setTimeout(function(){c.abort()},10000):0;'
            'fetch(location.href,{cache:"no-store",signal:c?c.signal:void 0}).then(function(r){clearTimeout(t);'
            'if(r.ok)location.reload();else later()},function(){clearTimeout(t);later()})}'
            f'function later(){{setTimeout(go,{ms})}}later()}})()</script>')


def page(title, body, refresh=False, done=None, out=None, capsule="", follow=False):
    """The title bar and what is under it. refresh: True reloads every 3 s, a number every that many seconds;
    done: the bar's leading button - (label, address) for 取消, or HTML (back(), a form's button); out: instead of
    done, the CarPlay page's address - the way out of the box page: the chevron on the leading edge for a visit that
    came from the CarPlay page (to the settings panel when it began there, see SCRIPT), 「CarPlay 画面」 on the
    trailing edge for a browser that came by itself. capsule: capsule()'s HTML; a page that reloads itself then waits
    until the capsule has gone (6 s), at the address without the message (SCRIPT). follow: a page that shows the box as it
    is loads itself again when that changes (FOLLOW).

    The reload is reload(): it asks the box first and reloads only when the box answers (1.6.4). An upgrade restarts
    the service under the page; a blind reload then landed on the browser's own "cannot reach" page, which never
    reloads, so the owner saw another page flash by and the upgrade still "running" after it had finished
    (2026-11-14). The refresh tag is only for a browser without scripts (noscript)."""
    body = keep_words(body)
    seconds = 3 if refresh is True else refresh
    if capsule and refresh:
        seconds = max(seconds, 6)
    # The script reloads (1.5.3: the owner had to open the page again to see what a check had found; a browser may
    # take the refresh tag to /?m=#update as a scroll). The tag is for a browser without scripts, and never with a
    # capsule: it would bring the message back.
    meta = (('' if capsule else f'<noscript><meta http-equiv=refresh content={seconds}></noscript>')
            + reload(int(seconds * 1000) + 500)) if refresh else ''
    lead = (done if isinstance(done, str) else f'<a class=done href="{escape(done[1])}">{escape(done[0])}</a>') if done else ''
    trail = ''
    if out:
        lead = f'<a class="done icon out back" href="{escape(out)}" aria-label="返回">{CHEVRON}</a>'
        trail = f'<a class="done out fwd" href="{escape(out)}">CarPlay 画面</a>'
    html = (f'<!doctype html><html lang=zh-CN><head><meta charset=utf-8>'
            f'<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name=color-scheme content="light dark">{meta}'
            f'<title>{escape(title)}</title><link rel=icon type=image/png sizes=180x180 href=/icon.png><link rel=apple-touch-icon href=/icon.png>'
            f'<script>{VISIT}</script><style>{CSS}</style></head>'
            f'<body><header><div>{lead}<h1>{escape(title)}</h1>{trail}</div></header>{body}{keep_words(capsule)}{SCRIPT}{PRESS}</body></html>')
    if refresh or not follow:
        return html
    return html.replace("<body>", f'<body data-now="{mark(html)}">', 1).replace("</body>", FOLLOW + "</body>", 1)


def alerts(banners):
    return f'<div class=alerts>{banners}</div>' if banners else ''


def flow(content):
    """A screen that is one task: adding an iPhone, a confirmation, the reset."""
    return f'<main class=flow>{content}</main>'


# The categories, in the order shown. The first is the page a visit starts on.
PANES = (("iphone", "iPhone"), ("net", "网络"), ("update", "更新"), ("more", "高级"))


def layout(panes, counts=None, notices=None):
    """panes: {id: html}; counts: {id: n}, the number on a category's corner (things to act on there: an update to
    install, notices); notices: {id: html}, banners at the top of that category's page.

    2026-12-13: each notice is on the page of what it is about (HIG Writing: an error as close to the problem as
    possible), and its category carries the count, as an iOS app's icon does. Earlier the same day every notice was on
    every page; until then they stood above the categories, across the width, and pushed them down."""
    counts, notices = counts or {}, notices or {}
    first = PANES[0][0]
    pages = "".join(f'<section class="pane{" first" if key == first else ""}" id={key} aria-label="{label}">'
                    f'{alerts(notices.get(key, ""))}{panes.get(key, "")}</section>'
                    for key, label in PANES[1:] + PANES[:1])
    # The name and its count in one span: in the side list the span gives way (display:contents) and the count stands
    # at the row's end; in the segmented control the count stands beside the name, outside the flow.
    links = "".join(f'<a href="#{key}"{" class=first" if key == first else ""}><span>{label}'
                    f'{f"<i>{counts[key]}</i>" if counts.get(key) else ""}</span></a>'
                    for key, label in PANES)
    return f'<div class=layout>{pages}<nav class=nav aria-label="分类">{links}</nav></div>'


def chain(hotspot, phone, box=("on", "盒子", "运行中")):
    """hotspot/phone/box: (state, name, caption) with state on/wait/off/bad."""
    def node(kind, value):
        state, name, caption = value
        # A name is not broken at its hyphen ("AutoPlay-" / "5G" in a narrow window): between words, or not at all.
        ours = "" if name in ("盒子", "iPhone", "AutoPlay 热点") else " translate=no"
        return (f'<div class="node {state}"><div class=glyph>{ICONS[kind]}</div>'
                f'<div class=name{ours}>{escape(name).replace("-", chr(0x2011))}</div><div class=state>{escape(caption)}</div></div>')
    return (f'<div class=chain role=img aria-label="{escape(hotspot[1])}：{escape(hotspot[2])}；'
            f'{escape(box[1])}：{escape(box[2])}；{escape(phone[1])}：{escape(phone[2])}">'
            f'{node("hotspot", hotspot)}{node("box", box)}{node("phone", phone)}'
            f'<div class="link a {hotspot[0]}"></div><div class="link b {phone[0]}"></div></div>')


# Row icons (2026-12-13, 「图标格改用实心字形」): white filled glyphs on a coloured rounded tile, as iOS's Settings draws
# them - outlines of thin lines until then. Lines are as wide as the text's strokes (class s, w wider). A line through a
# shape (class cut) is drawn in the tile's own colour (--tile); a hole that stays a hole whatever is behind is an
# even-odd subpath. The CarPlay page's tiles (receiver/web/index.html) are the same drawings.
TILES = {
    "screen": '<rect x="2.5" y="4" width="19" height="12.6" rx="2.2"/><path class="s" d="M8.5 20.2h7M12 16.6v3.6"/>',
    "wifi": '<path class="s w" d="M2.9 9.3a13.4 13.4 0 0 1 18.2 0M5.9 12.5a9.1 9.1 0 0 1 12.2 0M8.9 15.7a4.7 4.7 0 0 1 6.2 0"/>'
            '<circle cx="12" cy="19" r="1.7"/>',
    "settings": '<path class="s" d="M4 7h9.5M19.6 7h.4M4 17h2.4M12.5 17H20"/><circle cx="16.5" cy="7" r="2.9"/><circle cx="9.5" cy="17" r="2.9"/>',
    "phone": '<path fill-rule="evenodd" d="M9.3 2.5h5.4a2.8 2.8 0 0 1 2.8 2.8v13.4a2.8 2.8 0 0 1-2.8 2.8H9.3a2.8 2.8 0 0 1-2.8-2.8V5.3'
             'a2.8 2.8 0 0 1 2.8-2.8zM10.6 4.6a.8.8 0 0 0 0 1.6h2.8a.8.8 0 0 0 0-1.6z"/>',
    "globe": '<circle cx="12" cy="12" r="9.2"/><path class="cut" d="M2.8 12h18.4M12 2.8c2.7 2.5 4.1 5.6 4.1 9.2s-1.4 6.7-4.1 9.2'
             'c-2.7-2.5-4.1-5.6-4.1-9.2s1.4-6.7 4.1-9.2z"/>',
    "box": '<path fill-rule="evenodd" d="M5.6 11h12.8a2.2 2.2 0 0 1 2.2 2.2v4.6a2.2 2.2 0 0 1-2.2 2.2H5.6a2.2 2.2 0 0 1-2.2-2.2v-4.6'
           'A2.2 2.2 0 0 1 5.6 11zM7.6 14.1a1.4 1.4 0 1 0 0 2.8a1.4 1.4 0 0 0 0-2.8z"/><path class="s" d="M8.3 7.4a5.2 5.2 0 0 1 7.4 0'
           'M10.4 9.3a2.2 2.2 0 0 1 3.2 0"/>',
    "download": '<circle cx="12" cy="12" r="9.2"/><path class="cut w" d="M12 7v8.6M8.3 11.9l3.7 3.7 3.7-3.7"/>',
    "check": '<path class="s w" d="M5.5 12.6l4.1 4.1 8.9-9.3"/>',
    "alert": '<path class="s w" d="M12 6v7.4"/><circle cx="12" cy="17.6" r="1.6"/>',
    "doc": '<path class="r" d="M6.6 2.8h7.2l4.6 4.6v13.8H6.6z"/><path class="cut" d="M13.8 2.8v4.6h4.6M9.3 12.4h6.2M9.3 16h6.2"/>',
    "heat": '<path class="r" d="M9.8 5.2a2.2 2.2 0 0 1 4.4 0v8a4.6 4.6 0 1 1-4.4 0z"/><path class="cut" d="M12 8.6v7.6"/>',
    "lock": '<path fill-rule="evenodd" d="M7.2 10.4h9.6a2.2 2.2 0 0 1 2.2 2.2v6.2a2.2 2.2 0 0 1-2.2 2.2H7.2A2.2 2.2 0 0 1 5 18.8v-6.2'
            'a2.2 2.2 0 0 1 2.2-2.2zM12 14.1a1.5 1.5 0 1 0 0 3a1.5 1.5 0 0 0 0-3z"/><path class="s" d="M8.6 10.4V8a3.4 3.4 0 0 1 6.8 0v2.4"/>',
    "reset": '<path class="s w" d="M5.2 12a6.8 6.8 0 1 0 2.1-4.9"/><path class="r" d="M3.8 3.9v5.4h5.4z"/>',
}


def tile(color, name):
    return f'<span class="tile {color}"><svg viewBox="0 0 24 24" aria-hidden="true">{TILES[name]}</svg></span>'


def parts(text):
    """A notice's two parts, Apple's alert shape: (what happened, what to do). Written as one sentence wherever the
    words also stand alone (LuCI, the diagnostics, an exception): the part before the first 「：」, else before 「，请」
    (1.6.0: until then one run-on line under a prefix that said again what the line said, 「蓝牙未启动：…」)."""
    text = text.strip()
    if "：" in text:
        title, _, line = text.partition("：")
    elif "，请" in text:
        title, line = text[:text.index("，请")], text[text.index("，请") + 1:]
    else:
        title, line = text, ""
    return title.rstrip("。"), line.strip()


def banner(text, kind="ok", link=None):
    """A state the owner can act on, in the page: the title in bold, one line under it. text: (title, line), or one
    sentence for parts(); link: (label, address) of the place that fixes it (1.6.0, Apple: a direct link, not its
    location in words)."""
    if not text:
        return ""
    title, line = (text if isinstance(text, tuple) else parts(text))
    extra = (f'<span>{escape(line)}</span>' if line else '') + (
        f'<a href="{escape(link[1])}">{escape(link[0])}</a>' if link else '')
    return f'<p class="banner {kind}" role=status><span><b>{escape(title)}</b>{extra}</span></p>'


def flash(message):
    """An action's result with no place of its own (the factory reset) as a banner; an error is a capsule()."""
    if not message or message.startswith("错误："):
        return ""
    return banner(message)


def capsule(message):
    """What an action just tried and could not do (1.6.2, owner's call): one sentence in a capsule at the page's foot,
    gone by itself after 6 s, as on the CarPlay page (1.6.0-1.6.1: Apple's alert with 「好」; before: a red banner at
    the top, where a page of the 高级 category showed it out of sight). Written as one sentence where it is raised."""
    if not message.startswith("错误："):
        return ""
    return f'<p class=capsule role=status>{escape(message.removeprefix("错误：").strip().rstrip("。"))}</p>'


def hidden(nonce, **values):
    fields = {"nonce": nonce, **values}
    return "".join(f'<input type=hidden name={k} value="{escape(v)}">' for k, v in fields.items())


def group(title, cells, foot="", busy=False):
    """busy: the activity indicator beside the title (a list still being filled, 2026-12-13)."""
    head = f'<p class=group-title>{escape(title)}{"<span class=spin aria-hidden=true></span>" if busy else ""}</p>' if title else ''
    tail = f'<p class=foot>{foot}</p>' if foot else ""
    return f'<section>{head}<div class=group>{cells}</div>{tail}</section>'


def same_names(names):
    """The names more than one device carries: those rows also show the end of the Bluetooth address."""
    names = list(names)
    return {name for name in names if names.count(name) > 1}


def own(name):
    """What an iPhone or a hotspot is called: nobody translates it, neither settings_en nor the browser."""
    return f'<b translate=no>{escape(name)}</b>'


def device_name(name, address, twins):
    line = f'<span>蓝牙 …{escape(address[-5:])}</span>' if name in twins else ''
    return f'<span class=main>{own(name)}{line}</span>'


def phone_rows(devices, active, last, nonce, joining=None):
    """Bluetooth-style "My devices": a row per iPhone with its state, which unfolds to what can be done with it: connect
    it (the one in use hands over), disconnect the one in use, remove it. joining: the phone the box is inviting - its
    row says so, with a spinner (1.6.0, Apple: status beside what it describes).

    Until 1.8.4 the one in use was a plain row, since nothing could be done to it "until it disconnects", and while it
    was in use no other could be connected; nothing anywhere disconnected it (review 2026-12-27)."""
    if not devices:
        return f'<div class="cell empty">{tile("gray", "phone")}<span class=main><b>尚未添加 iPhone</b></span></div>'
    twins = same_names(devices.values())
    html = ""
    for phone, name in devices.items():
        if phone == joining and phone != active:
            html += (f'<div class=cell aria-busy=true>{tile("gray", "phone")}{device_name(name, phone, twins)}'
                     '<span class="value busy"><span class=spin></span>正在接入…</span></div>')
            continue
        used = phone == active
        summary = (f'<summary class="cell{" on" if used else ""}">{tile("green" if used else "gray", "phone")}'
                   f'{device_name(name, phone, twins)}<span class=value>'
                   f'{"正在使用" if used else "上次使用" if phone == last else "未连接"}</span><span class=chev></span></summary>')
        form = f'<form method=post action=/pair>{hidden(nonce, phone=phone)}'
        actions = form + ('<button class="cell action" name=action value=end>断开 CarPlay</button></form>' if used else
                          '<button class="cell action" name=action value=use>接入 CarPlay</button></form>')
        # No confirm() here: the question is the next screen (settings_page.confirm_screen).
        actions += form + '<button class="cell destructive" name=action value=remove>删除此 iPhone…</button></form>'
        html += f'<details>{summary}<div class=inner>{actions}</div></details>'
    return html


# How long the search shows nothing but itself before it says what the iPhone has to do for it.
SEARCH_ALONE = 12
NOT_YET = "尚未找到，请让 iPhone 停留在「设置 → 蓝牙」。"
# At the end the row itself says that nobody was found.
STAY = "请让 iPhone 停留在「设置 → 蓝牙」。"


def pairing_panel(pair, nonce):
    """The add-phone flow as its own screen. Returns (html, refresh), or (None, False) when idle.

    iOS shows an incoming pairing request only while Settings > Bluetooth is open, so the iPhone stays
    there and this page is operated on another screen, normally the head unit's browser.

    1.6.0, after Apple's guidelines (buttons, alerts, action sheets): one action per screen as a row of the list, the
    way the rest of this page acts (「配对」, the word the iPhone's own request uses; 取消 is the bar's button), no
    yes/no pair (一致 / 不一致), no numbered steps. And, the owner's rule for this page: no line that tells how to
    do the task or how long it takes - only the rows (the steps live in the install guide).

    2026-12-27: a search that comes to nothing is no longer silent. It ran beside an iPhone whose Bluetooth page was not
    open for three minutes and then went away without a word; now it says after SEARCH_ALONE seconds that it has found
    nobody yet and what it is waiting for, and at its end that it found nobody, with the button to begin again. One short
    line each, the result first (the owner's choice). Nobody who finds their iPhone sees a line.
    """
    phase = pair.get("phase", "closed")
    if phase == "confirm":
        # The phone, its code under it (the iPhone shows the same digits in its own request), then 配对: all within one
        # Tesla window (773x601 CSS px).
        return (group("", f'<div class=cell>{tile("gray", "phone")}<span class=main>{own(pair.get("name", ""))}</span></div>'
                          f'<p class=code>{escape(pair.get("passkey", ""))}</p>')
                + f'<form method=post action=/pair>{hidden(nonce, request_id=pair.get("request_id", ""))}'
                + group("", '<button class="cell action" name=action value=yes>配对</button>')
                + '</form>', True)
    if phase == "waiting":
        twins = same_names(f["name"] for f in pair.get("found", []))
        # One the box still has paired, whose iPhone has forgotten it: chosen like the others, it is paired anew.
        found = "".join(
            f'<form method=post action=/pair>{hidden(nonce, phone=f["address"])}'
            f'<button class=cell name=action value=pick>{tile("gray", "phone")}{device_name(f["name"], f["address"], twins)}'
            f'{"<span class=value>重新配对</span>" if f.get("added") else ""}<span class=chev></span></button></form>'
            for f in pair.get("found", []))
        # Still looking once some are listed: the indicator stays beside the group's title (2026-12-13; it went with
        # the first phone found, and the list looked finished while the search went on).
        listed = bool(found)
        found = found or '<div class="cell empty" aria-busy=true><span class=spin></span><span class=main><b>正在寻找附近的 iPhone…</b></span></div>'
        error = banner(pair["error"], "bad") if pair.get("error") else ""
        foot = NOT_YET if not listed and not error and pair.get("waited", 0) >= SEARCH_ALONE else ""
        return f'{error}{group("附近的 iPhone", found, foot, busy=listed)}', True
    if phase == "nothing":
        return (group("附近的 iPhone", '<div class="cell empty"><span class=main><b>没有找到 iPhone</b></span></div>', STAY)
                + f'<form method=post action=/pair>{hidden(nonce)}'
                + group("", '<button class="cell action" name=action value=start>重新搜索</button>') + '</form>', False)
    if phase == "pairing":
        return (group("", f'<div class=cell aria-busy=true><span class=spin></span><span class=main><b>正在连接「{escape(pair.get("name", ""))}」</b>'
                      '</span></div>'), True)
    if phase in ("starting", "finishing"):
        # What is happening (1.6.0, Apple: no vague words like "please wait" beside a spinner).
        doing = "正在打开配对…" if phase == "starting" else "正在完成配对…"
        return group("", f'<div class="cell empty" aria-busy=true><span class=spin></span><span class=main><b>{doing}</b></span></div>'), True
    return None, False


def pair_cancel(nonce):
    """The pairing screens' bar button (1.6.0): 取消 where every one-task screen has it, a POST as before."""
    return (f'<form method=post action=/pair>{hidden(nonce)}'
            '<button class=done name=action value=cancel>取消</button></form>')
