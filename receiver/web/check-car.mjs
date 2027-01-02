import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
async function load(name, transform = s => s) {
  const source=transform(readFileSync(new URL(`./src/${name}.ts`,import.meta.url),'utf8'));
  const {outputText}=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}});
  return import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
}
const {windowResolution,exactResolution,showsExact,windowShape,aspectChanged,shownSize,areaPlan,areaSize,areaFor,sameStream,showsShape,MAX_AREAS,frameRateCheck}=await load('display-fit');
{ // 60 fps the decoder cannot keep up with (Zeekr 7X): two 10 s reports in a row with two catch-ups each go to 30 fps.
  let c=frameRateCheck(0,3,60);assert.deepEqual(c,{run:1,lower:false},'one report is not enough');
  assert.deepEqual(frameRateCheck(c.run,2,60),{run:0,lower:true},'two in a row lower it');
  assert.deepEqual(frameRateCheck(c.run,1,60),{run:0,lower:false},'a single catch-up in between starts over');
  assert.deepEqual(frameRateCheck(1,5,30),{run:0,lower:false},'30 fps is never lowered'); }
{ // XPeng fullscreen is 876x579 or 876x641 CSS px (dock shown or not): 1280x846 or 1280x936 (F50 drive 2026-10-13).
  // With view areas the page (1280x756) and both fullscreen heights are areas: learned once, then switched. (The sizes
  // were 「增强模式」's, the long side upsized to 1280; that mode went on 2026-12-15, the view areas stay frozen, ADR-5.)
  const s846={width:1280,height:846},s936={width:1280,height:936},page={width:1280,height:756};
  const start={width:1280,height:756,hevc:false,fps:30};
  let plan=areaPlan(start,s846,false,[page]); let display=plan.display, shapes=plan.shapes;
  plan=areaPlan(display,s936,false,shapes); display=plan.display; shapes=plan.shapes;
  assert.deepEqual([display.width,display.height,display.areas.length],[1280,936,3],'three shapes, the stream as tall as the tallest');
  for (const [shape,index] of [[page,0],[s846,1],[s936,2],[page,0]]) {
    const next=areaPlan(display,shape,false,shapes);
    assert.deepEqual(next.display,{...display,area:index},'every later change only switches area');
    display=next.display; }
  assert.equal(areaPlan(display,page,false,shapes),null,'the same shape never'); }
{ // Tesla defaults (2026-10-26): long side capped at 1920 (the f50-allow-2560 switch went in 1.3.2). The two shapes a
  // Tesla page took (Model 3/Y, DPR 1.53): windowed 773x601 CSS, borderless 1256x706 CSS (gone since 1.6.6).
  const dpr=1.53;
  assert.deepEqual(windowResolution(773,601,1920),{width:774,height:602},'first session, slow or unproven decoder: the window as it is');
  assert.deepEqual(windowResolution(773*dpr,601*dpr,1920),{width:1182,height:920},'fast decoder, windowed: real pixels (1.8.0 and before)');
  assert.deepEqual(windowResolution(1256*dpr,706*dpr,1920),{width:1920,height:1080},'fast decoder, borderless: 1922 px capped to 1920');
  assert.deepEqual(windowResolution(1256*dpr,706*dpr,2560),{width:1922,height:1080},'why the 2560 switch went (1.3.2): in a Tesla it only ever added 2 px'); }
{ // Each stream pixel one of the screen's (2026-12-15). The windowed page is 1183 x 920 device pixels as Chrome lays it
  // out; the 1182-pixel stream of 1.8.0 was stretched over it, resampling every column. Now 1184 x 920, shown at its own
  // size from the top left, its last column outside the window.
  assert.deepEqual(exactResolution({width:1183,height:920}),{width:1184,height:920},'the Tesla window, rounded up to even');
  assert.ok(showsExact({width:1184,height:920},{width:1183,height:920}),'one column outside the window');
  assert.ok(showsExact({width:1184,height:920},{width:1184,height:920}),'or none');
  assert.ok(!showsExact({width:1182,height:920},{width:1183,height:920}),'1.8.0\'s stream: stretched, resampled');
  assert.ok(!showsExact({width:1186,height:920},{width:1183,height:920}),'two columns more would cut CarPlay off');
  assert.ok(!showsExact({width:1184,height:920},{width:0,height:0}),'no window measured');
  assert.equal(exactResolution({width:1921,height:1080}),null,'the full-width page passes 1920: scaled, as before');
  assert.equal(exactResolution({width:700,height:900}),null,'below 720 wide CarPlay is cramped: scaled up, as before');
  assert.deepEqual(exactResolution({width:1372,height:686}),{width:1372,height:686},'a window of even size is its own size');
  // CarPlay is told the window's real width (2026-12-15): a different width is a new stream, as a new size is.
  const told={width:1184,height:920,fps:60,uiScale:100,hevc:true,realWidthMm:205};
  assert.ok(sameStream(told,{...told}),'same width, same stream');
  assert.ok(!sameStream(told,{...told,realWidthMm:332}),'another width renegotiates');
  assert.ok(!sameStream({...told,realWidthMm:undefined},told),'the first page that gives it renegotiates once'); }
// Normal mode: the window's own size, a 720 minimum width, the same maximum (2026-10-23).
assert.deepEqual(windowResolution(876,518),{width:876,height:518},'a 2/3 window keeps its size');
assert.deepEqual(windowResolution(490,580),{width:720,height:852},'the 1/3 window gets the minimum width');
assert.deepEqual(windowResolution(1372,686),{width:1372,height:686},'the full window stays');
assert.deepEqual(windowResolution(3840,2160),{width:1920,height:1080},'and the maximum still applies');
{ // A Tesla page (2026-10-16 diagnosis): 1280x996 H.264 first, then the browser proves a fast decoder. Real pixels and
  // H.265 for the same window are sharper only: that waits for the session to end. A new shape cannot wait.
  const live={width:1280,height:996,fps:60,uiScale:100,hevc:false};
  const sharp={width:1918,height:1494};
  const plan=areaPlan(live,sharp,true,[{width:1280,height:996}]);
  assert.ok(plan&&!sameStream(live,plan.display),'sharper and H.265 is a new stream');
  assert.ok(showsShape(live,sharp),'but the phone already has this shape: it waits');
  const full={width:1280,height:760};
  assert.ok(!showsShape(live,full),'fullscreen the first time is a new shape: now');
  const both=areaPlan(live,full,false,[{width:1280,height:996}]).display;
  assert.ok(showsShape(both,{width:1280,height:996})&&showsShape(both,full),'each declared area counts');
  assert.ok(sameStream(both,{...both,area:0}),'switching area keeps the stream');
  assert.ok(!sameStream(both,{...both,fps:30}),'another fps does not');
  assert.ok(!showsShape(live,{width:720,height:1280}),'the other orientation renegotiates now'); }
assert.deepEqual(shownSize(1280,846,1280,756),{width:1280,height:756},'fullscreen picture fills the normal page without bars');
assert.deepEqual(shownSize(1280,756,1280,846),{width:1280,height:846},'and the other way round');
assert.deepEqual(shownSize(1280,846,1082,1280),{width:1082,height:1280},'no black bars even before a portrait renegotiation');
assert.deepEqual(shownSize(0,0,1280,756),{width:0,height:0},'no picture yet');
for(const [w,h] of [[1920,1080],[2560,1440],[1920,720],[720,1280],[800,480],[320,700]]){
 assert.deepEqual(shownSize(1280,720,w,h),{width:w,height:h},'always fills the view');
 const target=windowResolution(w,h);assert.ok(Object.values(target).every(v=>v>=2&&v<=1920&&v%2===0)&&target.width>=720);
 assert.ok(!aspectChanged(target,target));
}
assert.equal(aspectChanged({width:1280,height:720},{width:1920,height:1080}),false);
assert.equal(aspectChanged({width:1280,height:720},{width:1920,height:720}),true);
{ // Hiccups for the viewer log: a gap in a flowing stream (network/box) apart from frames the car's decoder held long.
  let clock=0;const realNow=performance.now;Object.defineProperty(performance,'now',{value:()=>clock,configurable:true,writable:true});
  globalThis.EncodedVideoChunk=class {constructor(v){Object.assign(this,v);}};
  const {VideoPlayer}=await load('video',s=>s.replace(/^import .*?;$/gm,''));
  const player=new VideoPlayer({getContext(){return null;}},()=>{},()=>{},()=>{});
  player.state={usesDescription:false,timestampUs:0,frameIntervalUs:16667,decoder:{decode(){},decodeQueueSize:0}};
  for(const t of [0,20,40,400,420,1400,2400]){clock=t;player.pushFrame({data:new Uint8Array([1]),keyframe:false});}
  assert.deepEqual(player.takeStalls(),{stalls:1,stallMaxMs:360,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0},'Only a gap with frames flowing on both sides counts; motion ending into an idle screen (1 frame/s) does not');
  assert.deepEqual(player.takeStalls(),{stalls:0,stallMaxMs:0,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0},'Counters restart for each report');
  // Where a freeze came from (2026-12-15), from the box's send times. Frames every 20 ms; the box sends one gap of
  // 300 ms (the iPhone's side), then sends on time while the page gets one frame 300 ms late (the car's side).
  // (A fresh player, its frames taken as painted: this check is about the gaps, not a decoder falling behind.)
  const timed=new VideoPlayer({getContext(){return null;}},()=>{},()=>{},()=>{});
  timed.state={usesDescription:false,timestampUs:0,frameIntervalUs:16667,decoder:{decode(){},decodeQueueSize:0}};
  const push=(t,sentMs)=>{clock=t;timed.arrivals.clear();timed.pushFrame({data:new Uint8Array([1]),keyframe:false,sentUs:sentMs*1000});};
  const box=[0,20,40,340,360,380,400,420,440];
  const page=[5,25,45,345,365,385,705,725,745];
  box.forEach((b,i)=>push(10_000+page[i],1_000+b));
  assert.deepEqual(timed.takeStalls(),{stalls:2,stallMaxMs:320,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,
    stallsPhone:1,stallsLink:1,stallPhoneMs:300,stallLinkMs:300,linkMaxMs:300},'one freeze on each side');
  [[10_800,900],[10_820,920],[10_840,940]].forEach(([t,sent])=>push(t,sent));
  assert.deepEqual(timed.takeStalls(),{stalls:0,stallMaxMs:0,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,linkMaxMs:0},
    'no freeze: only how much the link delayed a frame; the box\'s clock stepping back (a restart) is not counted');
  // A gap the box made by holding frames back from a page that was behind (Wire.FLAG_AFTER_HOLD) is the link's, though
  // the box's send times have it too.
  const held=(t,sentMs,afterHold=false)=>{clock=t;timed.arrivals.clear();timed.pushFrame({data:new Uint8Array([1]),keyframe:afterHold,sentUs:sentMs*1000,afterHold});};
  held(11_000,1_100);held(11_020,1_120);held(11_420,1_520,true);held(11_440,1_540);
  assert.deepEqual(timed.takeStalls(),{stalls:1,stallMaxMs:400,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,
    stallsPhone:0,stallsLink:1,stallPhoneMs:0,stallLinkMs:400,linkMaxMs:400,holes:1,holeMaxMs:160,holesLink:0},
    'frames held back by the box: the link\'s side (and the 160 ms before them, which the box\'s times have too, is a hole of the iPhone\'s)');
  // Holes (1.8.6): gaps of 125 to 250 ms in a flowing stream, too short for a freeze and long enough to see, in which
  // frames were made and came late. The drive of 2026-12-28 had one every 10.5 s and the page's report did not count
  // them. Frames every 28 ms (36 a second); one gap of 170 ms that the box's send times have too (the iPhone's side),
  // one of 140 ms that they do not have (the way to the page), one of 110 ms (too short), one of 180 ms in which the
  // iPhone had nothing new to show (the box says so on the next frame: none), and one of 180 ms with a still screen
  // after it (motion ending).
  { const holes=new VideoPlayer({getContext(){return null;}},()=>{},()=>{},()=>{});
    holes.state={usesDescription:false,timestampUs:0,frameIntervalUs:16667,decoder:{decode(){},decodeQueueSize:0}};
    let at=20_000,sent=5_000;
    const frame=(gap,boxGap=gap,flags={})=>{at+=gap;sent+=boxGap;clock=at;holes.arrivals.clear();holes.pushFrame({data:new Uint8Array([1]),keyframe:false,sentUs:sent*1000,...flags});};
    for(let i=0;i<4;i++)frame(28);
    frame(170);for(let i=0;i<4;i++)frame(28);
    frame(140,28);for(let i=0;i<4;i++)frame(28);
    frame(110);for(let i=0;i<4;i++)frame(28);
    frame(180,180,{afterPause:true});for(let i=0;i<4;i++)frame(28);
    frame(180);frame(1000);frame(1000);
    const told=holes.takeStalls();
    assert.deepEqual([told.stalls,told.holes,told.holeMaxMs,told.holesLink],[0,2,170,1],
      'two holes, one on each side, and no freeze; the iPhone\'s own pause, a gap under 125 ms and motion that ends are none');
    for(let i=0;i<6;i++)frame(28);
    assert.equal('holes' in holes.takeStalls(),false,'a report without holes does not mention them');
    // A hole is no freeze and a freeze is no hole: 260 ms counts once, as a freeze.
    frame(260);for(let i=0;i<3;i++)frame(28);
    const long=holes.takeStalls();
    assert.deepEqual([long.stalls,'holes' in long],[1,false],'a freeze is not counted as a hole as well'); }
  // 1.8.2: what is no freeze of the stream is counted apart. The drives of 2026-12-20 counted 169 freezes where about
  // four were seen: nearly all the iPhone's own pauses (a still screen, or one that changes once a second), and three
  // the car's browser stopping this page (22.7 s, 3 s, 5 min). A lone frame between two cases keeps the gap before
  // the next one from being judged itself (frames flowing on both sides of a gap is the rule).
  const player18=()=>{const p=new VideoPlayer({getContext(){return null;}},()=>{},()=>{},()=>{});
    p.state={usesDescription:false,timestampUs:0,frameIntervalUs:16667,decoder:{decode(){},decodeQueueSize:0}};return p;};
  const told=player18();
  const frame=(p,t,sentMs,flags={})=>{clock=t;p.arrivals.clear();p.pushFrame({data:new Uint8Array([1]),keyframe:false,sentUs:sentMs*1000,...flags});};
  frame(told,20_000,2_000);frame(told,20_020,2_020);frame(told,20_940,2_940,{afterPause:true});frame(told,20_960,2_960);  // the iPhone sent nothing new for 920 ms
  frame(told,21_500,3_500);
  frame(told,22_100,4_100);frame(told,22_120,4_120);frame(told,22_530,4_530);frame(told,22_550,4_550);  // made in time, 410 ms late on its Wi-Fi
  frame(told,23_100,5_100);
  frame(told,23_700,5_700);frame(told,23_720,5_720);frame(told,24_240,5_970,{afterPause:true});frame(told,24_260,5_990);  // the iPhone paused 250 ms, the link 270 more
  assert.deepEqual(told.takeStalls(),{stalls:2,stallMaxMs:520,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,
    stallsPhone:1,stallsLink:1,stallPhoneMs:410,stallLinkMs:270,linkMaxMs:270,pauses:1,pauseMaxMs:920,stopped:0,stoppedMaxMs:0},
    'the iPhone\'s own pause is not counted; its Wi-Fi\'s delay and a link that holds most of a gap are');
  assert.equal(told.freezesWithin(60_000,24_300),2,'the overlay\'s minute counts the two freezes only');
  // This page stopped: its timer says so when it runs again (main.ts), before or after the frames that came meanwhile.
  const paused=player18();
  paused.pageTick(30_000);frame(paused,30_100,10_100);frame(paused,30_120,10_120);
  paused.pageTick(33_300,3_200);frame(paused,33_310,13_310,{afterHold:true});frame(paused,33_330,13_330);  // timer first
  frame(paused,34_000,14_000);paused.pageTick(34_500);paused.pageTick(35_500);
  frame(paused,36_000,16_000);frame(paused,36_020,16_020);frame(paused,58_700,38_700,{afterHold:true});frame(paused,58_720,38_720);  // frames first
  paused.pageTick(58_800,23_300);
  assert.deepEqual(paused.takeStalls(),{stalls:0,stallMaxMs:0,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,linkMaxMs:0,
    pauses:0,pauseMaxMs:0,stopped:2,stoppedMaxMs:22680},'a page the browser stopped: no freeze, and no delay of the link either (1.8.6)');
  frame(paused,59_300,39_300);paused.pageTick(59_800);
  frame(paused,60_000,40_000);frame(paused,60_020,40_020);frame(paused,61_020,40_040);frame(paused,61_040,40_060);
  assert.deepEqual(paused.takeStalls(),{stalls:1,stallMaxMs:1000,slowFrames:0,paintMaxMs:0,skipped:0,caughtUp:0,
    stallsPhone:0,stallsLink:1,stallPhoneMs:20,stallLinkMs:980,linkMaxMs:980},'with the timer on time, a late frame is the link\'s');
  assert.equal(paused.freezesWithin(60_000,61_100),1);
  Object.defineProperty(performance,'now',{value:realNow,configurable:true,writable:true}); }
{ // A decoder slower than the stream (Zeekr 7X, 2026-10-19: 60 fps asked, 504 to 1689 frames queued, seconds behind):
  // the page skips picture frames up to the next keyframe and shows that one at once.
  let clock=0;const realNow=performance.now;Object.defineProperty(performance,'now',{value:()=>clock,configurable:true,writable:true});
  globalThis.EncodedVideoChunk=class {constructor(v){Object.assign(this,v);}};
  globalThis.document={hidden:false};
  const {VideoPlayer}=await load('video',s=>s.replace(/^import .*?;$/gm,''));
  let asks=0;const canvas={getContext(){return {drawImage(){}};},width:1280,height:720};
  const player=new VideoPlayer(canvas,()=>{},()=>{},()=>{asks++;});
  const decoded=[];let resets=0;
  const decoder={decodeQueueSize:0,decode(c){decoded.push(c);},reset(){resets++;decoded.length=0;},configure(){}};
  player.state={decoder,config:{codec:'avc1'},usesDescription:false,timestampUs:0,frameIntervalUs:16667,width:1280,height:720};
  const push=(t,keyframe=false)=>{clock=t;player.pushFrame({data:new Uint8Array([1]),keyframe});};
  const paint=chunk=>player.paint({timestamp:chunk.timestamp,displayWidth:1280,displayHeight:720});
  // Painted as fast as they come: never behind.
  for(let t=0;t<2000;t+=17){push(t,t===0);paint(decoded.at(-1));}
  assert.deepEqual([asks,player.takeStalls().skipped],[0,0],'a decoder that keeps up');
  // The decoder stops painting: once 8 frames wait, the oldest over 200 ms, frames are skipped and a keyframe asked.
  decoded.length=0;let t=2000;
  for(;t<2400;t+=17)push(t);
  const held=decoded.length;
  assert.ok(held>=8&&held<=14,`skips from the 8th waiting frame over 200 ms (${held} decoded)`);
  assert.equal(asks,1,'one keyframe asked');
  for(;t<3500;t+=17)push(t);
  assert.equal(decoded.length,held,'nothing more is decoded');
  assert.equal(asks,2,'asked again after a second, no more often');
  document.hidden=true;for(;t<5000;t+=17)push(t);
  assert.equal(asks,2,'not asked while the page is hidden');
  document.hidden=false;push(t+=17);
  assert.equal(asks,3,'asked once shown again');
  push(t+=17,true);
  assert.equal(resets,1,'the keyframe drops what the decoder held');
  assert.equal(decoded.length,1,'and is decoded at once');
  paint(decoded[0]);push(t+=17);
  assert.equal(decoded.length,2,'then frames are decoded again');
  const stalls=player.takeStalls();
  assert.equal(stalls.caughtUp,1);assert.ok(stalls.skipped>100,'the skipped frames are counted for the viewer log');
  // A still screen keeps a frame or two in the decoder for a second each: never behind.
  decoded.length=0;
  for(let i=0;i<10;i++){push(t+=1000);if(decoded.length>2)paint(decoded.at(-3));}
  assert.equal(decoded.length,10,'a still screen is never skipped');
  // A burst after a hiccup: many frames at once, none old.
  paint(decoded.at(-1));decoded.length=0;for(let i=0;i<12;i++)push(t+=1);
  assert.equal(decoded.length,12,'a burst is decoded');
  // A frame painted removes older ones the decoder let go, so they never count as waiting.
  paint(decoded.at(-1));assert.equal(player.arrivals.size,0,'nothing older stays listed');
  delete globalThis.document;
  Object.defineProperty(performance,'now',{value:realNow,configurable:true,writable:true}); }
{ // Each keyframe the box asks for comes with the same codec config again (twice, 110 times in a 42-minute drive):
  // tearing the decoder down and resizing the canvas blanked the picture until the car's slow decoder painted again.
  const decoders=[];let sizeWrites=0;
  globalThis.VideoDecoder=class {constructor(){this.state='unconfigured';this.decodeQueueSize=0;decoders.push(this);}configure(){this.state='configured';}decode(){}close(){this.state='closed';}};
  globalThis.window=globalThis.window??{};window.setTimeout=()=>1;window.clearTimeout=()=>{};
  const canvas={getContext(){return null;},set width(v){sizeWrites++;this.w=v;},get width(){return this.w;},set height(v){sizeWrites++;this.h=v;},get height(){return this.h;}};
  const {VideoPlayer}=await load('video',s=>s.replace(/^import .*?;$/gm,'')+'\nconst VideoCodec={H264:1,H265:2};function avcCodecString(){return "avc1.640028";}function annexBToAvcc(d){return d;}');
  const player=new VideoPlayer(canvas,()=>{},()=>{},()=>{});
  const config=(w=1280,h=846,last=0x40)=>({kind:'video-config',streamType:110,codec:1,width:w,height:h,codecData:new Uint8Array([1,0x64,0,0x28,last])});
  player.configure(config());await Promise.resolve();
  assert.equal(decoders.length,1);const writes=sizeWrites;
  player.configure(config());player.configure(config());await Promise.resolve();
  assert.equal(decoders.length,1,'The same config keeps the running decoder');
  assert.equal(decoders[0].state,'configured');
  assert.equal(sizeWrites,writes,'and leaves the canvas (and its picture) alone');
  player.configure(config(1280,846,0x41));await Promise.resolve();
  assert.equal(decoders.length,2,'A different config gets a new decoder');
  assert.equal(sizeWrites,writes,'but a canvas of the same size keeps showing the last picture');
  player.configure(config(1082,1280,0x41));await Promise.resolve();
  assert.equal(canvas.width,1082,'A new size resizes the canvas');assert.equal(canvas.height,1280); }
{ // The pong waits behind every queued frame, so its round trip is how far the picture lags behind.
  const {LagProbe}=await load('lag');const probe=new LagProbe();
  probe.sent(0);probe.sent(1000);probe.pong(120);probe.pong(1900);
  assert.deepEqual(probe.take(2000),{lagMs:900},'Worst round trip of the window');
  assert.deepEqual(probe.take(3000),{},'Nothing measured, nothing reported');
  probe.sent(3000);probe.sent(4000);
  assert.deepEqual(probe.take(14000),{lagMs:11000},'A pong still queued counts with its age, so a lag beyond the window shows');
  probe.reset();assert.deepEqual(probe.take(15000),{},'A new connection starts clean');
  for(let i=0;i<100;i++)probe.sent(i);assert.ok(probe.pending<=30,'No unbounded list when pongs never come'); }
const {isNight,parseNightMode}=await load('night');
const at=(h,m)=>new Date(2026,9,10,h,m);
assert.equal(parseNightMode(null),'schedule');assert.equal(parseNightMode('bogus'),'schedule');assert.equal(parseNightMode('system'),'system');
assert.equal(isNight('schedule',at(18,29),true),false);assert.equal(isNight('schedule',at(18,30),false),true);
assert.equal(isNight('schedule',at(0,0),false),true);assert.equal(isNight('schedule',at(6,29),false),true);assert.equal(isNight('schedule',at(6,30),true),false);
assert.equal(isNight('system',at(12,0),true),true);assert.equal(isNight('system',at(23,0),false),false);
assert.equal(isNight('day',at(23,0),true),false);assert.equal(isNight('night',at(12,0),false),true);
{ // 1.6.5 (owner: switch when the iPhone does): 「日落到日出」 goes by the local sunset and sunrise; 18:30-06:30 without them.
  const {sunEvents,sunTimes,zonePlace,roughPlace}=await load('sun');const {nextTurn,boxPageUrl}=await load('night');
  const zone=process.env.TZ;
  const hm=(ms,tz)=>new Date(ms).toLocaleTimeString('en-GB',{timeZone:tz,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const near=(got,want,label)=>{const [a,b]=[got,want].map(t=>{const [h,m]=t.split(':');return +h*60+ +m});assert.ok(Math.abs(a-b)<=3,`${label}: ${got}, published ${want}`)};
  // Published times (timeanddate.com): the equation is within a few minutes, both hemispheres, summer and winter.
  for(const [label,tz,lat,lon,[y,mo,d],rise,set] of [
    ['Sydney',      'Australia/Sydney',  -33.87, 151.21,[2026,10,14],'05:44','19:35'],
    ['Shanghai',    'Asia/Shanghai',      31.23, 121.47,[2026,10,14],'06:21','16:59'],
    ['Beijing',     'Asia/Shanghai',      39.90, 116.40,[2026, 5,21],'04:46','19:46'],
    ['London',      'Europe/London',      51.51,  -0.13,[2026, 5,21],'04:43','21:21'],
    ['Sydney June', 'Australia/Sydney',  -33.87, 151.21,[2026, 5,21],'07:00','16:54'],
    ['Los Angeles', 'America/Los_Angeles',34.05,-118.24,[2026,11,21],'06:55','16:47']]){
    process.env.TZ=tz;const e=sunEvents(new Date(y,mo,d,12),{lat,lon});
    near(hm(e.rise,tz),rise,`${label} sunrise`);near(hm(e.set,tz),set,`${label} sunset`);
    const minutes=sunTimes(new Date(y,mo,d,12),{lat,lon});near(`${Math.floor(minutes.set/60)}:${minutes.set%60}`,set,`${label} sunset in minutes`);
  }
  process.env.TZ='Europe/Oslo';
  assert.deepEqual(sunTimes(new Date(2026,5,21,12),{lat:69.65,lon:18.96}),{rise:0,set:1440},'midnight sun: never night');
  assert.deepEqual(sunTimes(new Date(2026,11,21,12),{lat:69.65,lon:18.96}),{rise:1440,set:0},'polar night: never day');
  assert.equal(isNight('schedule',new Date(2026,5,21,23,59),false,{rise:0,set:1440}),false);
  assert.equal(isNight('schedule',new Date(2026,11,21,12,0),false,{rise:1440,set:0}),true);
  process.env.TZ='Australia/Sydney';
  const sun={rise:5*60+44,set:19*60+35},day=new Date(2026,10,14);
  const on=(h,m)=>new Date(2026,10,14,h,m);
  assert.equal(isNight('schedule',on(19,0),false,sun),false,'18:30 has passed, the sun has not set: day, as on the iPhone');
  assert.equal(isNight('schedule',on(19,35),false,sun),true);assert.equal(isNight('schedule',on(5,43),false,sun),true);assert.equal(isNight('schedule',on(5,44),false,sun),false);
  assert.equal(isNight('schedule',on(19,0),false,null),true,'without a sunset: 18:30-06:30 as before');
  assert.equal(nextTurn('schedule',on(12,0),()=>sun),on(19,35).getTime(),'day: the next sunset');
  assert.equal(nextTurn('schedule',on(21,0),()=>sun),new Date(2026,10,15,5,44).getTime(),'evening: tomorrow\'s sunrise');
  assert.equal(nextTurn('schedule',on(3,0),()=>sun),on(5,44).getTime(),'before dawn: this morning\'s sunrise');
  assert.equal(nextTurn('schedule',on(12,0),()=>null),on(18,30).getTime(),'no sun: 18:30');
  assert.equal(nextTurn('schedule',on(12,0),()=>({rise:0,set:1440})),null,'midnight sun: nothing to turn at');
  for(const mode of ['system','day','night'])assert.equal(nextTurn(mode,on(12,0),()=>sun),null,mode);
  { // Review 2026-12-25: where the sun sets after midnight by the clock, the night is from that sunset to the sunrise. Until
    // 1.8.3 such a day was night from end to end, and nothing ever turned.
    process.env.TZ='Atlantic/Reykjavik';
    const june=sunTimes(new Date(2026,5,21,12),{lat:64.15,lon:-21.94}),at=(h,m,d=21)=>new Date(2026,5,d,h,m);
    assert.ok(june.set<30&&june.rise>150&&june.rise<200,`Reykjavik on 21 June: down just after midnight, up before three (${june.rise}, ${june.set})`);
    for(const [h,m,night] of [[12,0,false],[18,0,false],[23,59,false],[0,0,false],[0,30,true],[2,0,true],[3,30,false],[9,0,false]])
      assert.equal(isNight('schedule',at(h,m),false,june),night,`Reykjavik in June at ${h}:${m}`);
    assert.equal(nextTurn('schedule',at(12,0),()=>june),at(0,june.set,22).getTime(),'from noon: the sunset after midnight');
    assert.equal(nextTurn('schedule',at(1,0),()=>june),at(0,june.rise).getTime(),'in that short night: the sunrise');
    process.env.TZ='Australia/Sydney';
  }
  assert.equal(boxPageUrl('100.96.0.1',18080,false,'panel',on(19,35).getTime()),`http://100.96.0.1:18080/?night=0&from=panel&turn=${on(19,35).getTime()/1000}`);
  assert.deepEqual(zonePlace('Australia/Sydney'),{lat:-33.9,lon:151.2});assert.deepEqual(zonePlace('Asia/Shanghai'),{lat:31.2,lon:121.5});
  assert.equal(zonePlace('Mars/Olympus'),null);
  assert.deepEqual(roughPlace(31.23456,121.47321),{lat:31.2,lon:121.5},'kept to 0.1°');
  if(zone===undefined)delete process.env.TZ;else process.env.TZ=zone;
  const main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8');
  assert.match(main,/rememberPlace\(fix\.lat, fix\.lon\)/,'the car location feed gives the sun its place');
  assert.match(main,/if \(nightSelect\.value === 'schedule'\) placeForSun\(true\);/,'picking 「日落到日出」 asks for a position once');
  assert.match(main,/if \(state\.state === 'granted'\) ask\(\);/,'at start-up only where the browser allows it already: no prompt');
}
{ // 1.6.7: an open page reloads once when the box no longer serves it (the drive record of 2026-11-15 began with the
  // Tesla on a page from 1.4.x or earlier against a 1.6.5 box: the car keeps its tab for days).
  const {PageWatch,pageMark}=await load('fresh');
  const page=name=>`<!doctype html><script type="module" crossorigin src="./assets/${name}"></script>`;
  let watch=new PageWatch('index-aaa111.js');
  assert.equal(watch.changed(null),false,'not read: nothing concluded');assert.equal(watch.changed(''),false);
  assert.equal(watch.changed(page('index-aaa111.js')),false,'the first reading is this page');
  assert.equal(watch.changed(page('index-aaa111.js')),false,'the link opened again, the box unchanged');
  assert.equal(watch.changed(null),false,'the box did not answer');
  assert.equal(watch.changed(page('index-bbb222.js')),true,'the box was upgraded: another entry script');
  assert.equal(watch.changed(page('index-aaa111.js')+'<!-- markup -->'),true,'the same script, other markup');
  watch=new PageWatch('index-aaa111.js');
  assert.equal(watch.changed(page('index-bbb222.js')),true,'a page the browser brought back from its cache: caught on the first reading');
  watch=new PageWatch('');   // the entry is not known (an old browser): only the first reading counts
  assert.equal(watch.changed(page('index-bbb222.js')),false);assert.equal(watch.changed(page('index-bbb222.js')),false);
  assert.equal(watch.changed(page('index-ccc333.js')),true);
  watch=new PageWatch('boot.js');   // the offline build keeps its names: only other text shows
  assert.equal(watch.changed(page('boot.js')),false);assert.equal(watch.changed(page('boot.js')),false);assert.equal(watch.changed(page('boot.js')+' '),true);
  assert.equal(pageMark(page('a.js')),pageMark(page('a.js')));assert.notEqual(pageMark(page('a.js')),pageMark(page('b.js')));
  assert.match(pageMark('abc'),/^3\.-?\d+$/);
  const main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8'),boot=readFileSync(new URL('./src/boot.ts',import.meta.url),'utf8');
  assert.match(main,/else \{ state = 'waiting';[^{}]* void loadDisplay\(\); void checkPage\(\); \}/,'asked whenever the link opens');
  assert.match(main,/fetch\('\.\/index\.html', \{ cache: 'no-store'/,'never from the cache');
  assert.match(main,/if \(sessionStorage\.getItem\(RELOADED_FOR\) === mark\) return;/,'one reload for one served page: no loop');
  assert.match(main,/if \(panel\.open\) panel\.addEventListener\('close', go, \{ once: true \}\); else go\(\);/,'not under an open panel');
  assert.match(boot,/playportEntry = new URL\(import\.meta\.url\)\.pathname\.split\('\/'\)\.pop\(\)/,'the entry script names itself');
}
{ // 1.5.0: the link to the box page says which colours CarPlay is showing and where it was tapped; the box page
  // takes the colours, and its 返回 leads back to the panel (#settings=connection) or to the page.
  const {boxPageUrl,panelFromHash}=await load('night');
  assert.equal(boxPageUrl('car.example.com',18080,true,'panel'),'http://car.example.com:18080/?night=1&from=panel');
  assert.equal(boxPageUrl('100.96.0.1',80,false,'page'),'http://100.96.0.1/?night=0&from=page');
  assert.equal(boxPageUrl('[fd00::1]',18080,isNight('schedule',at(19,0),false),'page'),'http://[fd00::1]:18080/?night=1&from=page');
  // 1.8.2: and the 「CarPlay 内容大小」 in use, so the box page is as large as the panel; nothing for another value.
  assert.equal(boxPageUrl('100.96.0.1',18080,true,'panel',null,85),'http://100.96.0.1:18080/?night=1&from=panel&size=85');
  assert.equal(boxPageUrl('100.96.0.1',18080,true,'page',null,115),'http://100.96.0.1:18080/?night=1&from=page&size=115');
  assert.equal(boxPageUrl('100.96.0.1',18080,true,'page',null,75),'http://100.96.0.1:18080/?night=1&from=page');
  assert.equal(boxPageUrl('100.96.0.1',18080,true,'panel',null,100,'en'),'http://100.96.0.1:18080/?night=1&from=panel&size=100&lang=en');
  assert.equal(panelFromHash('#settings=connection'),'connection');assert.equal(panelFromHash('#settings=display'),'display');
  for(const other of ['','#','#settings','#settings=','#settings=connection&x','#settings=advanced','#net'])assert.equal(panelFromHash(other),null,other);
  // The panel's day colours are the box page's light set, value for value (a box test compares the two files), and
  // main.ts sets the theme from the same answer the links carry.
  const {readFileSync}=await import('node:fs');
  const css=readFileSync(new URL('./src/style.css',import.meta.url),'utf8'),main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8');
  assert.match(main,/boxPageUrl\([^;]*, language\);/,'the box page comes in this page\'s language');
  assert.match(css,/:root\[data-theme=light\] dialog, :root\[data-theme=light\] #overlay \{[^}]*--bg:#F2F2F7;[^}]*--cell:#FFF;[^}]*--label:#000;/);
  assert.match(css,/:root\[data-theme=light\] dialog, :root\[data-theme=light\] #overlay \{/,'the panel, its sheets and the waiting screen');
  assert.doesNotMatch(css,/:root\[data-theme=light\] (?!dialog|#overlay)/,'nothing else changes: the picture, its surround and the notices over it stay dark');
  assert.match(css,/#app \{[^}]*background:#000;/);
  // A capsule too long for one line has two lines of about the same length (review 2026-12-25). On a phone the box
  // page's 「CarPlay 正在使用中，请先断开再添加 iPhone」 broke after 「添」 and left 「加 iPhone」 on a line of its own.
  assert.match(css,/\n\.capsule \{[^}]*text-wrap:balance;/);
  assert.match(readFileSync(new URL('../../box/scripts/onecloud/settings_ui.py',import.meta.url),'utf8'),/\n\.capsule\{[^}]*text-wrap:balance;/,'and on the box page');
  { // 1.5.1: the panel's title bar sits where the box page's does. Its title and button end where the columns end
    // (1440 px at most, centred: half of it on each side here), the bar is --bar high plus its line, and narrow
    // windows take the box page's sizes - one root size down to 480 px, the box page's phone sizes below. A box test
    // compares the numbers with settings_ui.py; scripts/ui-shots.mjs twins measures the two pages.
    const bar=/\ndialog header \{([^}]*)\}/.exec(css)[1];
    assert.match(bar,/min-height:calc\(var\(--bar\) \+ 1px\)/);
    assert.equal(bar.split('calc(50% - 720px + var(--space-4))').length-1,2,'left and right');
    assert.match(css,/\.settings-layout \{[^}]*max-width:1440px;/,'the columns the bar keeps to');
    assert.match(css,/:root \{[^}]*--bar:4\.75rem;/);
    const narrow=/@media \(max-width:760px\) \{([\s\S]*?)\n\}/.exec(css)[1],phone=/@media \(max-width:480px\) \{([\s\S]*?)\n\}/.exec(css)[1];
    assert.doesNotMatch(narrow,/:root/,'no root size of its own between 480 and 760 px');
    assert.match(narrow,/dialog header \{ padding-left:var\(--space-3\); padding-right:var\(--space-3\); \}/);
    assert.match(phone,/:root \{ font-size:17px; --hit-primary:3rem; --hit-secondary:2\.7rem; --bar:4\.2rem; \}/);
    // 1.8.1 (the owner, 2026-12-15): the panel a sixth smaller in a Tesla's windows, its text as tall as CarPlay's
    // own now that CarPlay is drawn at its own size. One rem is the floor of the clamp in both windows (601 and 706
    // CSS px high): 16.667 px, a row's label 20 px, a row 60 px. The compatibility check has the same size.
    { const sheet=css;
      const [,low,vmin,high]=sheet.match(/\n  font-size:calc\(clamp\(([\d.]+)px, ([\d.]+)vmin, ([\d.]+)px\) \* var\(--content-scale\)\);/).map(Number);
      const rem=height=>Math.min(high,Math.max(low,vmin*height/100));
      assert.deepEqual([low,vmin,high],[16.667,2.3,24]);
      assert.deepEqual([601,706.5].map(rem),[16.667,16.667],'the Tesla\'s two windows: the same size');
      assert.deepEqual([Math.round(rem(601)*1.2),Math.round(rem(601)*3.6)],[20,60]);
      assert.equal(rem(1200),24,'a larger viewport grows as before');
      // The compatibility check page has the panel's root size too, times the content size (it kept one size until 2026-12-22).
      assert.match(readFileSync(new URL('./index.html',import.meta.url),'utf8'),/\.bc\{[^}]*font-size:17px;[^}]*\}[\s\S]*@media \(min-width:481px\)\{\.bc\{font-size:calc\(clamp\(16\.667px,2\.3vmin,24px\)\*var\(--content-scale,1\)\)\}/);
      assert.match(sheet,/--t-mono:max\(\.8rem, 16px\)/,'the debug overlay keeps its 16 px in the car');
      assert.match(phone,/#debug-hud \{ font-size:\.8rem; \}/,'and its 13.6 px on a phone');
      assert.ok(sheet.indexOf('#debug-hud { position:absolute')<sheet.indexOf('@media (max-width:480px)'),'the phone rule comes after the overlay\'s own');
      // 1.8.2 (the owner, 2026-12-20): 「小」 comes closest to CarPlay's Smart Display Zoom, where the panel's text stood
      // 1.2 times CarPlay's. The root size follows 「CarPlay 内容大小」 as CarPlay does: 1.25, 1 or 1/1.2 of 「标准」.
      const {contentScale}=await load('display-fit');
      assert.deepEqual([115,100,85,75,undefined].map(contentScale),[1.25,1,1/1.2,1,1],'an unknown size is 「标准」');
      const label=(height,size)=>Math.round(rem(height)*contentScale(size)*1.2*10)/10, row=(height,size)=>Math.round(rem(height)*contentScale(size)*3.6);
      assert.deepEqual([label(601,85),row(601,85),label(601,100),row(601,100),label(601,115),row(601,115)],[16.7,50,20,60,25,75],'labels and rows at 小, 标准, 大');
      assert.match(sheet,/:root \{[^}]*--content-scale:1;/,'1 until the box has said');
      const head=readFileSync(new URL('./index.html',import.meta.url),'utf8');
      assert.match(head,/localStorage\.getItem\("f50-content-scale"\);if\(s>=\.5&&s<=2\)document\.documentElement\.style\.setProperty\("--content-scale",String\(s\)\)/,'the last size before the first paint');
      assert.ok(head.indexOf('f50-content-scale')<head.indexOf('/src/style.css'),'in the head, before the sheet');
      const mainSource=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8');
      assert.match(mainSource,/function render\(\) \{\n  applyContentScale\(\);/,'every render applies it');
      assert.match(mainSource,/saveFlag\('f50-content-scale', scale\)/); }
    assert.doesNotMatch(css,/\.settings-page > \.group-title:first-child/,'a page\'s first heading keeps the heading\'s margin, as the box page\'s categories do');
  }
  // The waiting screen is drawn before the bundle runs, so index.html's head decides day or night by itself. Its few
  // lines and night.ts isNight() must agree for every mode, minute and browser preference.
  const html=readFileSync(new URL('./index.html',import.meta.url),'utf8');
  const early=/<head>.*?<script>(.*?)<\/script>.*?<\/head>/s.exec(html)?.[1];
  assert.ok(early,'the early script is in the head');
  assert.ok(html.indexOf('<script>')<html.indexOf('<body'),'before the body');
  const vm=await import('node:vm');
  // 1.6.5: with today's sunrise and sunset kept by the bundle (f50-sun-times, "rise,set" in minutes), and without them.
  // {rise:176,set:5}: a sunset after midnight (Reykjavik in June, review 2026-12-25).
  for(const sun of [null,{rise:344,set:1175},{rise:0,set:1440},{rise:1440,set:0},{rise:176,set:5}])
  for(const mode of [null,'schedule','system','day','night','nonsense'])for(const [h,m] of [[0,0],[0,4],[0,5],[2,55],[2,56],[5,43],[5,44],[6,29],[6,30],[12,0],[18,29],[18,30],[19,34],[19,35],[23,59]])for(const dark of [true,false]){
    let theme=null;
    vm.runInNewContext(early,{localStorage:{getItem:key=>key==='f50-night-mode'?mode:key==='f50-sun-times'?(sun?`${sun.rise},${sun.set}`:null):null},Date:class{getHours(){return h}getMinutes(){return m}},
      matchMedia:query=>({matches:query==='(prefers-color-scheme: dark)'&&dark}),document:{documentElement:{setAttribute:(name,value)=>{if(name==='data-theme')theme=value}}}});
    assert.equal(theme,isNight(parseNightMode(mode),at(h,m),dark,sun)?'dark':'light',`${mode} ${h}:${m} ${dark} ${JSON.stringify(sun)}`);
  }
  for(const junk of ['','1,','a,b','99999,1','1,2,3'])assert.doesNotThrow(()=>vm.runInNewContext(early,{localStorage:{getItem:key=>key==='f50-sun-times'?junk:null},Date,matchMedia:()=>({matches:false}),document:{documentElement:{setAttribute(){}}}}));
  let untouched=true; // no storage (a locked-down browser): nothing set, the page stays as the style sheet has it
  vm.runInNewContext(early,{localStorage:{getItem(){throw new Error('denied')}},Date,matchMedia:()=>({matches:false}),document:{documentElement:{setAttribute(){untouched=false}}}});
  assert.ok(untouched);
  assert.match(main,/dataset\.theme = nightNow\(\) \? 'dark' : 'light'; aimBoxLinks\(\);/);
}
console.log('Car checks passed: aspect fit, hiccups, decode backlog, night schedule, box page link and way back, day colours, the early day/night rule.');
{ // View areas (2026-10-14): a window shape seen before is an area switch, never a reconnect.
  const windowed={width:1280,height:996}, full={width:1920,height:1080};
  const start={width:1280,height:996,hevc:true,fps:30};
  const first=areaPlan(start,windowed,true,[]);
  assert.equal(first,null,'the shape in use: nothing to do');
  const learn=areaPlan(start,full,true,[windowed]);
  assert.deepEqual([learn.display.width,learn.display.height],[1920,1080],'the stream covers both shapes');
  assert.deepEqual(learn.display.areas,[windowed,full],'both shapes declared as areas');
  assert.equal(learn.display.area,1,'and the fullscreen one in use');
  const back=areaPlan(learn.display,windowed,true,learn.shapes);
  assert.deepEqual(back.display,{...learn.display,area:0},'back to the window: only the area changes');
  assert.equal(areaPlan(back.display,{width:1282,height:998},true,back.shapes),null,'a shape within 2.5% is the same area');
  const sharper=areaPlan(back.display,{width:1280,height:996},false,back.shapes);
  assert.equal(sharper.display.hevc,false,'another codec declares again');
  const s=areaSize(1920,1080,windowed,773,601);
  assert.ok(Math.abs(s.width-773*1920/1280)<1e-6 && Math.abs(s.height-601*1080/996)<1e-6,'the area fills the view');
  assert.deepEqual(areaSize(1280,996,undefined,773,601),{width:773,height:601},'without areas as before');
  const many=Array.from({length:MAX_AREAS},(_,i)=>({width:1280,height:400+60*i}));
  const capped=areaPlan(start,{width:1280,height:300},true,many);
  assert.equal(capped.display.areas.length,MAX_AREAS,'at most MAX_AREAS areas');
  assert.ok(!capped.display.areas.some(a=>a.height===400),'the least recently used shape gives way');
  assert.equal(capped.shapes.length,MAX_AREAS,'and is no longer kept');
  // Turning the window (xcertplay 1836c27): only the window's orientation is declared, so the stream is never the
  // near-square envelope of a landscape and a portrait shape; the other orientation's shapes stay remembered.
  const portrait={width:1082,height:1280};
  const turned=areaPlan(learn.display,portrait,true,learn.shapes);
  assert.deepEqual([turned.display.width,turned.display.height,turned.display.areas.length],[1082,1280,0],'portrait alone, not 1920x1280');
  assert.deepEqual(turned.shapes,[windowed,full,portrait],'the landscape shapes are kept');
  const again=areaPlan(turned.display,full,true,turned.shapes);
  assert.deepEqual([again.display.width,again.display.height],[1920,1080],'turning back is landscape only');
  assert.deepEqual(again.display.areas,[windowed,full],'with the shapes learned before');
  assert.equal(again.display.area,1);
  assert.deepEqual(again.shapes,[windowed,portrait,full],'and the portrait one is kept, the most recent last');
  // A split screen (XPeng with fnOS beside CarPlay, 2026-10-19): the window turns portrait and back as the panel opens
  // and closes. The two orientations together hardly grow the stream: declared once, then only switched.
  const page={width:1280,height:756},tall={width:1280,height:1260},side={width:1162,height:1280};
  const xp={width:1372,height:1260,fps:30,uiScale:100,hevc:true,areas:[page,tall],area:0};
  const split=areaPlan(xp,side,true,[page,tall]);
  assert.deepEqual([split.display.width,split.display.height,split.display.areas.length],[1280,1280,3],'portrait joins: 1280x1280');
  let d=split.display,k=split.shapes;
  for (const shape of [page,side,tall,side,page]) {
    const p=areaPlan(d,shape,true,k);
    if (p) { assert.deepEqual({...p.display,area:0},{...d,area:0},'opening and closing the panel only switches area'); d=p.display; k=p.shapes; }
    const index=d.areas.findIndex(a=>!aspectChanged(a,shape));
    assert.equal(d.area,index,'the area in use is the window\'s'); }
  // The F50 in the XPeng (2026-10-21) had four landscape shapes declared; the split screen's portrait joins them.
  const narrow={width:1372,height:686},fullDock={width:1280,height:846};
  const xp4={width:1372,height:1260,fps:30,uiScale:100,hevc:true,areas:[page,fullDock,narrow,tall],area:1};
  const mixed=areaPlan(xp4,side,true,[narrow,fullDock,tall,page]);
  assert.deepEqual(mixed.display.areas,[side,page,fullDock,tall,narrow],'all five, by size');
  assert.deepEqual([mixed.display.width,mixed.display.height],[1372,1280]);
  for (const shape of [page,side,narrow,side,fullDock]) {
    const p=areaPlan(mixed.display,shape,true,mixed.shapes);
    assert.ok(!p||sameStream(mixed.display,p.display),'opening and closing the panel only switches area'); }
  assert.equal(areaFor(xp4,fullDock),1,'a declared shape is found');
  assert.equal(areaFor(xp4,side),-1,'a new one is not');
  assert.equal(areaFor({width:1280,height:720,hevc:false},page),-1,'nor without areas');
}
{ // A clearly portrait 1/3 window gets its own portrait stream (2026-10-23): inside a landscape stream the phone
  // keeps its landscape layout and squeezes it into the area, so the page looked landscape in a portrait window.
  const third=windowShape(490,580,1), two=windowShape(876,580,1), whole=windowShape(1372,686,1);
  const p=areaPlan({width:1372,height:686,hevc:false},third,false,[two,whole]);
  assert.deepEqual([p.display.width,p.display.height,p.display.areas],[490,580,[]],'portrait stream, its own size');
  const back=areaPlan(p.display,two,false,p.shapes);
  assert.deepEqual([back.display.width,back.display.height],[1372,686],'back to the landscape stream');
  assert.ok(back.display.areas.some(a=>a.width===876&&a.height===580),'the 2/3 area keeps its size');
}
{ // A screen split in thirds (2026-10-22): the areas keep the windows' proportions, the set fitted to the stream at once
  // (each shape fitted on its own made a third as wide as the full screen, and CarPlay showed both the same).
  const full=windowShape(1280,720,1), two=windowShape(853,720,1), third=windowShape(427,720,1);
  assert.deepEqual([two,third],[{width:854,height:720},{width:428,height:720}]);
  let p=areaPlan({width:1280,height:720,hevc:true},two,true,[full]);
  assert.deepEqual(p.display.areas,[two,full],'two thirds of the screen, two thirds of the stream');
  p=areaPlan(p.display,third,true,p.shapes);
  assert.deepEqual([p.display.width,p.display.height,p.display.areas],[480,808,[]],'the portrait third gets its own stream (480 short side)');
  // A Mac at 2x with a fast decoder: 1728x1000 CSS px is 3456x2000, fitted to 2560 together with its half.
  const big=windowShape(1728,1000,2), half=windowShape(864,1000,2);
  const m=areaPlan({width:1280,height:720,hevc:true},big,true,[half],2560);
  assert.deepEqual([m.display.width,m.display.height,m.display.areas],[2560,1482,[{width:1280,height:1482},{width:2560,height:1482}]]);
  assert.equal(m.display.area,1,'the large window in use');
  // A small car page alone keeps its true size (2026-10-23): forcing 1280 made a 2/3 window as wide as the full one.
  assert.deepEqual(areaPlan({width:1280,height:720,hevc:false},windowShape(876,518,1),false,[]).display,
    {width:876,height:518,hevc:false,areas:[],area:0});
  // A 2/3 window keeps its size before and after the full screen joins: 876x580 stays 876x580, so returning to it is
  // the same area of the same stream, not a resolution change (2026-10-22/23).
  {
    const two=windowShape(876,580,1), whole=windowShape(1372,686,1);
    let p=areaPlan({width:1280,height:720,hevc:false},two,false,[]);
    assert.deepEqual([p.display.width,p.display.height,p.display.areas],[876,580,[]],'the 2/3 window keeps its size');
    p=areaPlan(p.display,whole,false,p.shapes);
    assert.deepEqual([p.display.width,p.display.height,p.display.areas],[1372,686,[two,whole]],'the full shape joins');
    const back=areaPlan(p.display,two,false,p.shapes);
    assert.deepEqual([back.display.width,back.display.height,back.display.area],[1372,686,0],'back to its area, same stream');
    assert.deepEqual(back.display.areas,[two,whole],'the 2/3 area does not shrink'); }
}
console.log('View areas: shapes learned once, switched without reconnecting.');

{ // Refresh timing must survive reconnects and never confuse connection time with the first painted frame.
  const {StartupTiming}=await load('startup'); let clock=12;
  const timing=new StartupTiming(()=>clock); timing.mark('bootMs');
  clock=10010;timing.mark('wsNewMs');clock=10030;timing.mark('wsOpenMs');
  clock=10040;timing.mark('wsFirstMs');clock=11600;timing.mark('firstFrameMs');
  clock=20000;timing.mark('wsNewMs');
  assert.deepEqual(timing.snapshot(),{navStartMs:0,bootMs:12,wsNewMs:10010,wsOpenMs:10030,wsFirstMs:10040,firstFrameMs:11600});
  const copy=timing.snapshot();copy.wsOpenMs=0;assert.equal(timing.snapshot().wsOpenMs,10030);
}

{ // Tesla-only build (flags.ts): the box's carMusic/tesla fields are constants now; boot reads the token and the
  // settings port only, and a stale receiver-access.json with the old fields (or 1.1.0-1.2.0's audioRouteNavigation,
  // gone with the page's sound in 1.3.0) changes nothing.
  const flags=await load('flags');
  assert.deepEqual(Object.keys(flags),['TESLA','onPhone'],'the sound flags went with audio.ts');assert.equal(flags.TESLA,true);
  // 2026-12-27: a phone's page looks on, a car's does not become a phone's by its system.
  assert.equal(flags.onPhone('Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X) AppleWebKit/605.1.15 Version/26.2 Mobile/15E148 Safari/604.1'),true);
  assert.equal(flags.onPhone('Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36'),true);
  assert.equal(flags.onPhone('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/140.0.0.0 Safari/537.36 Tesla/2026.44.3'),false);
  assert.equal(flags.onPhone('Mozilla/5.0 (Linux; Android 12; car) AppleWebKit/537.36 Version/4.0 Chrome/109.0.0.0 Safari/537.36'),false);
  const savedWindow=globalThis.window, savedStorage=globalThis.localStorage;
  const stored={};globalThis.localStorage={getItem:k=>stored[k]??null,setItem(k,v){stored[k]=String(v);}};
  const {askAccess,keptAccess}=await load('access');
  const boot=async()=>{globalThis.window={};
    const {access}=await load('boot',s=>s.replace(/^import .*?;$/gm,'').replace("startup.mark('bootMs');",'const marks=[];const startup={mark(m){marks.push(m)}};const askAccess=globalThis.askAccessForTest,keptAccess=globalThis.keptAccessForTest;')
      .replace('async function access()','export async function access()')+`\n// ${Math.random()}`);
    await access();return globalThis.window;};
  globalThis.keptAccessForTest=keptAccess;
  const answer=value=>async()=>({ok:true,json:async()=>value});
  globalThis.askAccessForTest=ms=>askAccess(ms,answer({token:'0123456789abcdef0123456789abcdef',settingsPort:18080,tesla:false,carMusic:false,audioRouteNavigation:'carplay'}));
  let given=await boot();
  assert.equal(stored['playport-token'],'0123456789abcdef0123456789abcdef');
  assert.deepEqual(given,{playportEntry:given.playportEntry,playportToken:'0123456789abcdef0123456789abcdef',playportBoxSettingsPort:18080},'no runtime car or sound flags any more; the entry script names itself for fresh.ts (1.6.7)');
  assert.equal(typeof given.playportEntry,'string');
  // 2026-12-27: a page opened while the box does not answer - it came out of the browser's keeping (public/sw.js) - has
  // what the last visit left, instead of 「无法连接盒子」 and a button.
  globalThis.askAccessForTest=ms=>askAccess(ms,async()=>{throw new TypeError('Failed to fetch');});
  given=await boot();
  assert.equal(given.playportToken,'0123456789abcdef0123456789abcdef');assert.equal(given.playportBoxSettingsPort,18080);
  for(const key of Object.keys(stored))delete stored[key];
  given=await boot();
  assert.deepEqual(Object.keys(given),['playportEntry'],'a browser that has never met the box: nothing to connect with yet');
  // The box is not waited for longer than asked, and what is not a token is not one.
  const began=Date.now();
  assert.equal(await askAccess(60,(_,{signal})=>new Promise((_,no)=>signal.addEventListener('abort',()=>no(new Error('aborted'))))),null);
  assert.ok(Date.now()-began<1000);
  assert.equal(await askAccess(60,answer({token:'<html>',settingsPort:1})),null);
  assert.equal(await askAccess(60,async()=>({ok:false,json:async()=>({})})),null,'refused: not this box\'s own page');
  globalThis.window=savedWindow;globalThis.localStorage=savedStorage;
}

{ // The hint follows the state (viewer audit V3): the box is the question while the link is down, the iPhone only
  // while the box answers; the box's own page link hides while the box is unreachable.
  const {statusHint,SLOW_LINK_S,STARTING_S,waitShown}=await load('status');
  // 1.6.0: no line under the title while things go as they should (waiting, starting, a display change): the
  // owner's rule, no explanation and no time estimate; the lines are for a box that does not answer.
  assert.deepEqual(statusHint('waiting',0),{key:null,seconds:null,boxLink:true},'the one good state: the title says it');
  assert.deepEqual(statusHint('starting',0),{key:null,seconds:null,boxLink:true},'iPhone connected: the title says it');
  assert.deepEqual(statusHint('renegotiating',0),{key:null,seconds:null,boxLink:true},'a display change: the title says it');
  { const i18n=readFileSync(new URL('./src/i18n.ts',import.meta.url),'utf8');
    assert.doesNotMatch(i18n,/waitingHint|renegotiatingHint|通常约|usually about/i);
    // the time waited follows the hint as a sentence of its own, never 「。 · 已等待」
    const main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8');
    assert.doesNotMatch(main,/ · \$\{t\('waited'\)\}/);
    assert.match(i18n,/waited: \['已等待 ', 'Waited '\]/); }
  assert.deepEqual(statusHint('connecting',1),{key:null,seconds:null,boxLink:false},'the first seconds of a connect say nothing');
  // 2026-12-27: the first minute of every start is the box starting (some 22 s from the car's power to its first answer)
  // and the car joining its Wi-Fi after it. A tab the car had kept told the driver to check the box's power from the
  // third second on, at every start; now that comes when a minute has passed, with the time in whole minutes.
  for(const state of ['connecting','reconnecting']){
    assert.deepEqual(statusHint(state,SLOW_LINK_S-.1),{key:null,seconds:null,boxLink:false},'a passing drop says nothing');
    for(const s of [SLOW_LINK_S,22,STARTING_S-.1])assert.deepEqual(statusHint(state,s),{key:'startingHint',seconds:null,boxLink:false},`${state} ${s}`);
    assert.deepEqual(statusHint(state,STARTING_S),{key:'reconnectingHint',seconds:60,boxLink:false},'from then on the box is the question');
  }
  assert.deepEqual([59.9,60,119,125,3700].map(waitShown),[null,60,60,120,3660]);
  assert.equal(statusHint('access',0).key,'accessHint');
  { // 1.5.0: the text for "no token" names what helps (power, hotspot, reload), not a button the box page no longer has.
    const i18n=readFileSync(new URL('./src/i18n.ts',import.meta.url),'utf8');
    assert.doesNotMatch(i18n,/在车机打开|open on the car/);
    assert.match(i18n,/accessHint: \['[^']*然后重新载入。', '[^']*then reload\.'\]/);
    // 2026-12-13: and a row that reloads, shown in that state only (HIG Writing: a button, not a description)
    assert.match(i18n,/reload: \['重新载入', 'Reload'\]/);
    // 「增强模式」 (1.5.2 to 1.8.0, 「性能模式」 before) rendered CarPlay larger and shrank it into the window. It went on
    // 2026-12-15 (ADR-26): the window's own pixels are the sharpest; the flag a browser still holds is dropped.
    assert.doesNotMatch(i18n,/增强模式|Enhanced mode|性能模式|Performance mode|performanceMode/);
    assert.doesNotMatch(readFileSync(new URL('./index.html',import.meta.url),'utf8'),/performance-mode/);
    assert.match(readFileSync(new URL('./src/main.ts',import.meta.url),'utf8'),/localStorage\.removeItem\('f50-performance-mode'\)/);
    // 「CarPlay 内容大小」 has three steps since 1.8.1 (the owner, 2026-12-15): 「更小」 went with CarPlay drawn at its own
    // size, and a box that had it saved reports 「小」 (DisplayState.sizeOf), so the row never shows a value it lacks.
    { const html=readFileSync(new URL('./index.html',import.meta.url),'utf8');
      const steps=[...html.match(/<select id="ui-scale"[^>]*>(.*?)<\/select>/)[1].matchAll(/value="(\d+)" data-i18n="(\w+)"/g)].map(m=>[m[1],m[2]]);
      assert.deepEqual(steps,[['85','small'],['100','standard'],['115','large']]);
      assert.doesNotMatch(i18n,/更小|Smaller/); }
  }
}
{ // Debug overlay (2026-10-16; two lines since 1.3.0, the page plays no sound): nothing for no picture yet.
  const {hudLines}=await load('debug-hud');
  const sample={width:1280,height:846,fps:29.6,hevc:false,videoKbps:2412,decodeMs:63.4,queue:1,rttMs:41.2};
  const text=lines=>lines.map(line=>line.text);
  // One fact a line, each with its name (2026-12-15, the owner's sample of another app's overlay): nothing joins two
  // facts, so no middle dot, comma or dash can come back between them. A middling figure is yellow and a bad one red,
  // as in that sample; what is as it should be stays white (the owner's choice over green, the same day).
  assert.deepEqual(hudLines(sample,true),[{text:'1280×846 H.264'},{text:'30 fps'},{text:'2.4 Mbps'},{text:'解码 63 ms',level:'bad'},
    {text:'队列 1'},{text:'往返 41 ms'}]);
  assert.deepEqual(hudLines({...sample,width:0,hevc:null,rttMs:-1},false),[{text:'No picture yet'},{text:'Round trip none'}]);
  assert.deepEqual(text(hudLines({...sample,width:0,rttMs:-1,freezes:2},true)),['尚无画面','往返 无'],'no picture: no freezes to count');
  // Whether the picture is pixel for pixel, and the width CarPlay was told, to be checked in the car.
  const exact={...sample,width:1184,height:920,hevc:true,shown:{exact:true,boxW:1183,boxH:920},widthMm:205};
  assert.deepEqual(hudLines(exact,true).slice(0,3),[{text:'1184×920 H.265'},{text:'点对点'},{text:'屏宽 205 mm'}]);
  assert.deepEqual(text(hudLines(exact,false)).slice(0,3),['1184×920 H.265','Pixel for pixel','Width 205 mm']);
  assert.deepEqual(hudLines({...sample,width:774,height:602,shown:{exact:false,boxW:1183,boxH:920}},true)[1],{text:'缩放到 1183×920',level:'fair'},'a scaled picture is not the window\'s own pixels');
  assert.equal(hudLines({...sample,width:774,height:602,shown:{exact:false,boxW:1183,boxH:920}},false)[1].text,'Scaled to 1183×920');
  // The limits are ones the program already acts on, or what the drive of 2026-12-13 showed (debug-hud.ts LIMITS), and
  // the colour goes by the figure as shown.
  { const of=(s,name)=>hudLines({...sample,...s},true).find(line=>line.text.startsWith(name));
    assert.deepEqual([11.4,11.6,40.4,40.6].map(decodeMs=>of({decodeMs},'解码')),
      [{text:'解码 11 ms'},{text:'解码 12 ms',level:'fair'},{text:'解码 40 ms',level:'fair'},{text:'解码 41 ms',level:'bad'}]);
    assert.deepEqual([0,2,3,7,8].map(queue=>of({queue},'队列').level),[undefined,undefined,'fair','fair','bad']);
    assert.deepEqual([8,49,50,149,150,400].map(rttMs=>of({rttMs},'往返').level),[undefined,undefined,'fair','fair','bad','bad']);
    assert.deepEqual(of({rttMs:-1},'往返'),{text:'往返 无'},'no round trip yet has no colour');
    assert.deepEqual([0,1,2,3,9].map(freezes=>of({freezes},'一分钟内卡顿')),[{text:'一分钟内卡顿 0 次'},{text:'一分钟内卡顿 1 次',level:'fair'},
      {text:'一分钟内卡顿 2 次',level:'fair'},{text:'一分钟内卡顿 3 次',level:'bad'},{text:'一分钟内卡顿 9 次',level:'bad'}]);
    assert.equal(hudLines({...sample,freezes:1},false).find(line=>line.text.startsWith('Freezes')).text,'Freezes in a minute 1');
    assert.deepEqual(hudLines({...sample,decodeMs:1.3,fps:1,videoKbps:3,freezes:0,shown:{exact:true,boxW:1,boxH:1}},true).filter(line=>line.level),[],'a healthy page on a still screen: every line white');
    assert.doesNotMatch(readFileSync(new URL('./src/style.css',import.meta.url),'utf8'),/#debug-hud \.good/,'no green: colour only says "look here"');
    for (const plain of ['1280×846 H.264','1 fps','3 kbps']) assert.equal(hudLines({...sample,fps:1,videoKbps:3},true).find(line=>line.text===plain).level,undefined,plain); }
  // The page counts the freezes of the last minute for the overlay (video.ts freezesWithin).
  { let clock=0;const realNow=performance.now;Object.defineProperty(performance,'now',{value:()=>clock,configurable:true,writable:true});
    const {VideoPlayer}=await load('video',s=>s.replace(/^import .*?;$/gm,''));
    const player=new VideoPlayer({getContext(){return null;}},()=>{},()=>{},()=>{});
    player.state={usesDescription:false,timestampUs:0,frameIntervalUs:16667,decoder:{decode(){},decodeQueueSize:0}};
    const run=times=>{for(const t of times){clock=t;player.arrivals.clear();player.pushFrame({data:new Uint8Array([1]),keyframe:false});}};
    run([1000,1020,1040,1400,1420,1440,1800,1820]);
    assert.equal(player.freezesWithin(60_000,2000),2,'two freezes just now');
    assert.equal(player.freezesWithin(60_000,61_500),1,'the first is over a minute old');
    assert.equal(player.freezesWithin(60_000,70_000),0);
    Object.defineProperty(performance,'now',{value:realNow,configurable:true,writable:true}); }
  // No middle dot joins phrases anywhere on this page (ADR-22 point 7: the owner reads them as machine-made). The
  // panel's texts lost them in 1.6.0; this overlay kept its own until 2026-12-15, so the page's sources are held whole.
  for (const lines of [hudLines({...sample,shown:{exact:true,boxW:1,boxH:1},widthMm:205,freezes:2,location:{perSecond:1,kmh:43.4,datum:'GCJ-02 自动'}},true),
                       hudLines({...sample,shown:{exact:false,boxW:1,boxH:1},rttMs:-1,freezes:0,location:{perSecond:1,kmh:null}},false)])
    for (const line of lines) assert.doesNotMatch(line.text,/[·•∙‧・，,;；|]|–|—/,line.text);
  { const { readdirSync } = await import('node:fs');
    const sources=[...readdirSync(new URL('./src/',import.meta.url)).map(name=>`./src/${name}`),'./index.html'];
    for (const file of sources) assert.doesNotMatch(readFileSync(new URL(file,import.meta.url),'utf8'),/[·•∙‧・]/,`${file}: a middle dot`); }
  // 1.5.0: the car-location line says which datum the box applies, so "automatic" can be checked in the car.
  assert.deepEqual(text(hudLines({...sample,location:{perSecond:1,kmh:43.4,datum:'GCJ-02 自动'}},true)).slice(-3),['车辆定位 1.0/s','43 km/h','GCJ-02 自动']);
  assert.equal(text(hudLines({...sample,location:{perSecond:0.5,kmh:null}},false)).at(-1),'Car location 0.5/s','no speed, no datum: one line');
}

{ // Compatible display (2026-10-17): a Tesla on Chrome 113 decoded at full rate and showed nothing with the
  // low-latency canvas and the hardware preference, and neither fell back without an error.
  const {compatDisplayOn}=await load('compat-display');
  const ua=v=>`Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${v}.0.0.0 Safari/537.36`;
  assert.deepEqual([113,119,120,148].map(v=>compatDisplayOn('',ua(v))),[true,true,false,false],'automatic: on below Chrome 120');
  assert.equal(compatDisplayOn('','Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15'),false,'not Chrome: as before');
  assert.equal(compatDisplayOn('0',ua(113)),false,'the switch wins either way');assert.equal(compatDisplayOn('1',ua(148)),true);
  const configs=[];
  globalThis.VideoDecoder=class {constructor(){this.state='unconfigured';this.decodeQueueSize=0;}configure(c){configs.push(c);this.state='configured';}decode(){}close(){this.state='closed';}};
  VideoDecoder.isConfigSupported=async()=>({supported:true});
  globalThis.window=globalThis.window??{};window.setTimeout=()=>1;window.clearTimeout=()=>{};
  globalThis.document={hidden:false};   // requestKeyframe() after adoption reads document.hidden (until 1.0.1 a leftover of the music block)
  const {VideoPlayer}=await load('video',s=>s.replace(/^import .*?;$/gm,'')+'\nconst VideoCodec={H264:1,H265:2};function avcCodecString(){return "avc1.640028";}function annexBToAvcc(d){return d;}');
  const hvcC=new Uint8Array([1,1,0x60,0,0,0,0x90,0,0,0,0,0,0x5d]);
  for (const compat of [false,true]) {
    const contexts=[];const canvas={getContext(kind,options){contexts.push(options??null);return {getContextAttributes:()=>({alpha:false,desynchronized:!compat})};},width:0,height:0};
    const player=new VideoPlayer(canvas,()=>{},()=>{},()=>{},()=>{},compat);
    assert.equal(player.desynchronized,compat?0:1,'what the browser gave is read back for the viewer log');
    player.configure({codec:1,width:1280,height:846,codecData:new Uint8Array([1,0x64,0,0x28,0x40])});await Promise.resolve();
    player.configure({codec:2,width:1280,height:846,codecData:hvcC});for(let i=0;i<5;i++)await Promise.resolve();
    assert.deepEqual(contexts,compat?[{alpha:false}]:[{alpha:false,desynchronized:true}],compat?'compatible: an opaque canvas, not the low-latency one':'default: the opaque low-latency canvas');
    assert.deepEqual(configs.splice(0).map(c=>c.hardwareAcceleration),compat?['no-preference','no-preference']:['prefer-hardware','prefer-hardware'],
      'H.264 and the first H.265 candidate');
  }
}
console.log('Compatible display: automatic below Chrome 120, neither low-latency canvas nor hardware preference.');
{ // The screen without a picture (waiting.ts, 2026-12-27): what the box knows about the wait reaches the car. Until then
  // it said 「等待 iPhone」 and no more, whatever kept the iPhone away.
  const status=readFileSync(new URL('./src/status.ts',import.meta.url),'utf8');
  const {screenFor}=await load('waiting',s=>s.replace(/^import .*?;$/m,()=>status));
  const i18n=readFileSync(new URL('./src/i18n.ts',import.meta.url),'utf8');
  const say=(state,seconds,note,farewell)=>{const v=screenFor(state,seconds,note,farewell);
    for(const key of [v.title,v.hint,v.box])if(key)assert.match(i18n,new RegExp(`\\b${key}: \\[`),`${key} has words`);
    return v;};
  const wait=note=>say('waiting',0,note);
  const row=v=>[v.title,v.hint,v.name,v.busy,v.call,v.box];
  // An older box says nothing of itself: the screen is as it was, without the new row.
  assert.deepEqual(row(wait(null)),['waiting',null,null,false,null,'boxLink']);
  // All is well and nobody has been called: the title says it.
  assert.deepEqual(row(wait({phones:2})),['waiting',null,null,false,'ready','boxLink']);
  // Being called, by name; the title stands still while the iPhones have their turns.
  assert.deepEqual(row(wait({phones:2,step:'calling',phone:'小王的 iPhone'})),['waiting','callingHint','小王的 iPhone',true,'busy','boxLink']);
  assert.deepEqual(row(wait({phones:2,step:'joining',phone:'B'})),['waiting','joiningHint','B',true,'busy','boxLink']);
  // It did not come: why, while the box goes on calling and after it has stopped.
  for(const [why,hint] of [['absent','absentHint'],['refused','refusedHint'],['wifi','wifiHint']]){
    assert.deepEqual(row(wait({phones:1,step:'calling',phone:'B',why})),['waiting',hint,'B',true,'busy','boxLink']);
    assert.deepEqual(row(wait({phones:1,phone:'B',why})),['waiting',hint,'B',false,'ready','boxLink']);
  }
  assert.deepEqual(row(wait({phones:2,why:'absent'})),['waiting','absentAllHint',null,false,'ready','boxLink'],'none of several');
  assert.deepEqual(row(wait({phones:1,step:'joining',phone:'B',why:'wifi'})),['waiting','wifiHint','B',true,'busy','boxLink'],'the second yes, its Wi-Fi still off');
  assert.deepEqual(row(wait({phones:2,phone:'B',why:'unpaired'})),['waiting','unpairedHint','B',false,'ready','addPhone'],'the row leads to what helps');
  // Nothing to call with, or nobody: the title says so and the row to call is not there.
  assert.deepEqual(row(wait({phones:0})),['noPhone',null,null,false,null,'addPhone']);
  assert.deepEqual(row(wait({lacks:'identity',phones:0})),['noIdentity','noIdentityHint',null,false,null,'boxLink'],'what comes first is said first');
  assert.deepEqual(row(wait({lacks:'identity-unusable'})),['badIdentity','badIdentityHint',null,false,null,'boxLink']);
  assert.deepEqual(row(wait({lacks:'bluetooth-failed',phones:1})),['noBluetooth','noBluetoothHint',null,false,null,'boxLink']);
  assert.deepEqual(row(wait({lacks:'bluetooth',phones:1,step:'calling',phone:'B'})),['waiting','bluetoothHint','B',true,'busy','boxLink']);
  // Ended on the box's page: it stays ended, and the row brings it back.
  assert.deepEqual(row(wait({phones:1,ended:true})),['ended',null,null,false,'ready','boxLink']);
  // An upgrade, before and after the box's goodbye; then it is a box that does not answer.
  assert.deepEqual(row(wait({phones:1,update:'installing'})),['updating','updatingHint',null,true,'busy','boxLink']);
  assert.deepEqual(row(wait({phones:1,update:'available'})),['waiting',null,null,false,'ready','boxLink'],'a new version is a badge on the row, no line');
  for(const [why,seconds,title,hint] of [['update',40,'updating','updatingHint'],['update',301,'reconnecting','reconnectingHint'],['restart',20,'restarting',null],['restart',61,'reconnecting','reconnectingHint']]){
    const v=say('reconnecting',seconds,{phones:1},{why,seconds});assert.deepEqual([v.title,v.hint],[title,hint],`${why} after ${seconds} s`);assert.equal(v.boxReady,false);
  }
  // Without a link the rows stand where they will be, dimmed; without a token there is only the way to load it again.
  assert.deepEqual([say('connecting',5,null).call,say('connecting',5,null).boxReady,say('access',0,null).call],['busy',false,null]);
  assert.equal(say('starting',0,{phones:1}).busy,true);
  // The words themselves: a name wherever one belongs, no middle dot, no colon that announces, in both languages.
  for(const key of ['callingHint','joiningHint','absentHint','refusedHint','wifiHint','unpairedHint'])
    assert.match(i18n,new RegExp(`${key}: \\['[^']*「\\{name\\}」[^']*', '[^']*“\\{name\\}”[^']*'\\]`));
  const {t,setLanguage}=await load('i18n',s=>s.replace(/^export function setLanguage[\s\S]*$/m,"export function setLanguage(v){language=v;}"));
  setLanguage('zh');assert.equal(t('absentHint','小王的 $& iPhone'),'没有找到「小王的 $& iPhone」，请确认它的蓝牙已打开。','a name is a name, whatever is in it');
}

{ // Option menu (1.2.0, picker.ts; a menu from the row since 1.6.0): a car browser draws a native <select> list at
  // the OS size, so the rows open the page's own list; the hidden <select> keeps the value and its change event.
  class Node {
    constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.listeners={};this.textContent='';this.hidden=false;this.disabled=false;this.open=false;}
    setAttribute(k,v){this.attrs[k]=String(v);} getAttribute(k){return this.attrs[k]??null;}
    addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);}
    dispatchEvent(ev){for(const fn of this.listeners[ev.type]??[])fn(ev);if(this['on'+ev.type])this['on'+ev.type](ev);return true;}
    replaceChildren(...kids){this.children=kids;} append(...kids){this.children.push(...kids);}
    querySelector(sel){const all=this.all();if(sel==='.main b')return all.find(n=>n.tag==='b')??null;if(sel==='b')return all.find(n=>n.tag==='b')??null;
      if(sel==='[aria-selected=true]')return all.find(n=>n.attrs['aria-selected']==='true')??null;if(sel.startsWith('#'))return all.find(n=>n.id===sel.slice(1))??null;if(sel==='.value')return all.find(n=>n.className==='value')??null;return null;}
    querySelectorAll(sel){return this.all().filter(n=>sel==='[data-picker]'?n.dataset?.picker:false);}
    all(){const out=[];const walk=n=>{for(const k of n.children){out.push(k);walk(k);}};walk(this);return out;}
    getBoundingClientRect(){return{top:0,bottom:0,height:0};} focus(){focused=this;}
    set innerHTML(html){this.children=[];if(html.includes('<b>')){const b=new Node('b');const main=new Node('span');main.children=[b];this.children.push(main);}if(html.includes('check'))this.children.push(new Node('svg'));}
    get className(){return this.attrs.class??'';} set className(v){this.attrs.class=v;}
    get selectedOptions(){return this.options.filter(o=>o.selected);}
    get value(){return (this.options??[]).find(o=>o.selected)?.value??'';} set value(v){for(const o of this.options??[])o.selected=o.value===v;}
  }
  let focused=null;
  const option=(value,text,selected=false)=>({tag:'option',value,textContent:text,selected});
  const select=new Node('select');select.id='fps';select.options=[option('30','30 fps',true),option('60','60 fps')];
  const trigger=new Node('button');trigger.dataset={picker:'fps'};const main=new Node('span');const b=new Node('b');b.textContent='帧率';main.children=[b];const value=new Node('span');value.className='value';trigger.children=[main,value];
  const root=new Node('section');root.children=[trigger,select];
  const sheet=new Node('dialog');const list=new Node('div');list.id='picker-options';sheet.children=[list];
  let shown=0;sheet.showModal=()=>{shown++;sheet.open=true;};sheet.close=()=>{sheet.open=false;sheet.dispatchEvent({type:'close'});};
  globalThis.document={getElementById:id=>id==='fps'?select:null,createElement:tag=>new Node(tag)};
  globalThis.MutationObserver=class{constructor(fn){this.fn=fn;}observe(){observers.push(this);}};const observers=[];
  const {attachPickers,refreshPickers}=await load('picker');
  attachPickers(root,sheet);
  assert.equal(value.textContent,'30 fps','the row shows the current option');
  let changes=0;select.onchange=()=>changes++;
  trigger.onclick();
  assert.equal(shown,1);assert.equal(sheet.attrs['aria-label'],'帧率','the menu is named after its row (no title: Apple\'s pop-up button)');
  assert.deepEqual(list.children.map(r=>[r.querySelector('b').textContent,r.attrs['aria-selected']]),[['30 fps','true'],['60 fps','false']]);
  assert.equal(focused,list.children[0],'the current option takes focus');
  list.children[1].onclick();
  assert.deepEqual([select.value,value.textContent,changes,sheet.open],['60','60 fps',1,false],'a tap sets the select, fires change once, closes the sheet');
  assert.equal(list.children.length,0,'closing empties the list');
  trigger.onclick();list.children[1].onclick();
  assert.equal(changes,1,'re-choosing the current option fires no change');
  select.value='30';refreshPickers();assert.equal(value.textContent,'30 fps','a value set in code is mirrored on request');
  select.disabled=true;observers[0].fn();assert.equal(trigger.disabled,true,'a disabled select greys its row');
  delete globalThis.document;delete globalThis.MutationObserver;
}
{ // 1.6.0: no title and no Cancel in the menu; a row that opens one shows the up-down chevron
  const html=readFileSync(new URL('./index.html',import.meta.url),'utf8'),css=readFileSync(new URL('./src/style.css',import.meta.url),'utf8');
  assert.match(html,/<dialog id="picker" class="picker"><div id="picker-options" class="options" role="listbox"><\/div><\/dialog>/);
  assert.match(css,/\.select-row \.chev::before, \.select-row \.chev::after/);assert.match(css,/dialog\.picker::backdrop \{ background:transparent; \}/);
}
{ // 1.6.2: every notice is a capsule (owner's call; 1.6.0-1.6.1 had Apple's alert for problems that leave no
  // picture and for taps that did not take); no text the page shows carries an aside in brackets or middle dots
  const html=readFileSync(new URL('./index.html',import.meta.url),'utf8'),i18n=readFileSync(new URL('./src/i18n.ts',import.meta.url),'utf8');
  const bc=readFileSync(new URL('./public/browser-check.js',import.meta.url),'utf8'),css=readFileSync(new URL('./src/style.css',import.meta.url),'utf8');
  const main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8');
  assert.match(html,/<div id="toast" class="capsule" role="status" hidden><\/div>/);
  assert.doesNotMatch(html+css+main,/id="alert"|dialog\.alert|alertdialog|problem\(|alert-ok/);
  assert.doesNotMatch(html,/error-banner|详细信息/);
  const shown=[...i18n.matchAll(/\['([^']*)', (?:'[^']*'|"[^"]*")\]/g)].map(m=>m[1]).concat([...bc.split('var T={')[1].split('};')[0].matchAll(/:\['([^']*)'/g)].map(m=>m[1]));
  assert(shown.length>80,'the texts were found');
  for(const text of shown){assert.doesNotMatch(text,/[（）]/,text);assert.doesNotMatch(text,/ · /,text);}
  // no picture until something changes: a capsule that stays; H.265 picked by hand leads to the codec row, and goes when
  // the codec changes or a picture comes
  assert.match(main,/stay\(t\('hevcManual'\), \(\) => openSetting\('display', 'codec'\)\)/);
  assert.match(main,/stay\(t\(isSecureContext \? 'unsupported' : 'insecure'\)\)/);
  assert.match(main,/codec'\)\.onchange=\(\) => \{ unstay\(\);/);assert.match(main,/if \(!painted\) unstay\(\);/);
  assert.match(css,/#toast\.tap \{ pointer-events:auto;/);
  // a tap that did not take: a passing capsule, one sentence (what happened, what was left as it was)
  assert.match(main,/if \(how\.reason === 'manual'\) \{ setDisplayStatus\(null\); toast\(t\('applyFail'\)\); \} else setDisplayStatus\('applyFail'\);/);
  assert.match(main,/if \(urgent !== 'manual'\) toast\(t\('autoFail'\)\)/);
  assert.match(main,/toast\(t\(permission === 'denied' \? 'locationOnDenied' : 'locationOnUnavailable'\)\)/);
  assert.match(main,/catch \{ applyLocation\(was\.on, was\.datum\); toast\(t\('locationFail'\)\); \}/);
  assert.match(main,/\(\) => toast\(t\('locationDenied'\)\)\);/);
  for (const [key, zh] of [['applyFail','无法连接盒子，设置未应用'],['locationFail','无法连接盒子，车辆定位未更改'],['locationOnDenied','车机浏览器未允许使用位置，车辆定位未开启'],
      ['hevcManual','此车机不支持 H.265 解码，请将视频编码改为「自动」'],['unsupported','此浏览器不支持视频解码，请更新车辆软件']])
    assert.match(i18n,new RegExp(`${key}: \\['${zh}'`),key);
  assert.doesNotMatch(main,/（自动）/);
  // 1.6.1: the panel is 「AutoPlay」 and the box page 「AutoPlay 设置」; the row that opens the panel shows the AutoPlay icon
  // itself (as iOS's Settings shows an app's icon), so it is not mistaken for the box page's row
  assert.match(i18n,/settings: \['AutoPlay', 'AutoPlay'\]/);assert.match(i18n,/playerSettings: \['AutoPlay', 'AutoPlay'\]/);
  assert.match(i18n,/boxLink: \['AutoPlay 设置', 'AutoPlay settings'\]/);
  assert.match(html,/<button id="btn-settings"[^>]*><span class="tile app"><svg aria-hidden="true" viewBox="0 0 1024 1024">/);
  assert.doesNotMatch(i18n+html,/AutoPlay 盒子|AutoPlay box/);
}
{ // 1.6.2: the capsule (capsule.ts) - a passing one goes after 6 s; a staying one stays; a passing one shows over it and
  // gives it back; only a staying one with a fix is a button, and a tap on it runs the fix
  const {capsule,TOAST_MS}=await load('capsule');
  const handlers={},attrs={},classes=new Set();
  const pill={textContent:'',hidden:true,tabIndex:-1,classList:{toggle:(c,on)=>on?classes.add(c):classes.delete(c)},
    setAttribute:(k,v)=>{attrs[k]=v},removeAttribute:k=>{delete attrs[k]},addEventListener:(k,f)=>{handlers[k]=f}};
  let pending=null,now=0;const timers={set:(fn,ms)=>{pending={fn,at:now+ms};return 1},clear:()=>{pending=null}};
  const run=ms=>{now+=ms;if(pending&&pending.at<=now){const f=pending.fn;pending=null;f();}};
  const n=capsule(pill,timers);
  assert.equal(TOAST_MS,6000);
  n.toast('已改为 30 帧');assert.equal(pill.hidden,false);assert.equal(attrs.role,'status');assert(!classes.has('tap'));
  assert(classes.has('passing'),'alone, a passing capsule floats in the open panel (review 2026-11-29)');
  run(5999);assert.equal(pill.hidden,false,'still there before 6 s');run(1);assert.equal(pill.hidden,true,'gone after 6 s');
  let went=0;n.stay('此车机不支持 H.265 解码，请将视频编码改为「自动」',()=>went++);
  assert.equal(attrs.role,'button');assert(classes.has('tap'));assert.equal(pill.tabIndex,0);assert(!classes.has('passing'),'a staying one keeps its room');
  run(60000);assert.equal(pill.hidden,false,'a staying capsule stays');
  handlers.click();assert.equal(went,1,'a tap goes to the fix');
  n.toast('画面解码出错，正在重新获取');assert.equal(pill.textContent,'画面解码出错，正在重新获取');assert.equal(attrs.role,'status');
  assert(!classes.has('passing'),'over a staying one, in its place: nothing moves');
  handlers.click();assert.equal(went,1,'a passing capsule over it is no button');
  run(6000);assert.equal(pill.textContent,'此车机不支持 H.265 解码，请将视频编码改为「自动」','the staying one comes back');assert.equal(attrs.role,'button');
  assert(!classes.has('passing'));
  const css=readFileSync(new URL('./src/style.css',import.meta.url),'utf8');
  // 1.7.0: at the panel's foot, as over the picture and on the box page; what lasts keeps its place at the top
  assert.match(css,/#settings-notices > #toast\.passing \{ position:absolute; z-index:1; left:50%; transform:translateX\(-50%\);[^}]*top:auto; bottom:max\(var\(--space-4\),env\(safe-area-inset-bottom\)\); margin:0; pointer-events:none;/);
  n.unstay();assert.equal(pill.hidden,true,'gone once the codec changes or a picture comes');
  n.stay('不是安全连接，请用盒子的 https:// 地址打开本页');assert.equal(attrs.role,'status','no fix here: not a button');assert(!classes.has('tap'));
}
{ // 1.7.0 (owner, 2026-11-29: pushing or floating, and the notices like it): nothing on the page moves by itself. A
  // notice that goes after 6 s floats; what takes room stays until what it says changes.
  const main=readFileSync(new URL('./src/main.ts',import.meta.url),'utf8'),css=readFileSync(new URL('./src/style.css',import.meta.url),'utf8');
  const html=readFileSync(new URL('./index.html',import.meta.url),'utf8'),i18n=readFileSync(new URL('./src/i18n.ts',import.meta.url),'utf8');
  // the panel's two lines that spoke for 6 s and went are passing capsules; the footers keep what lasts
  assert.match(main,/setDisplayStatus\(null\); if \(how\.reason === 'manual'\) toast\(t\('applied'\)\); return true;/);
  assert.match(main,/if \(body\.restarting\) toast\(t\('locationReconnecting'\)\);/);
  assert.doesNotMatch(main,/statusTimer|locationTimer|locationNote|location-status/);
  assert.doesNotMatch(html,/id="location-status"/);
  assert.match(i18n,/locationReconnecting: \['车辆定位已开启，正在重新连接 CarPlay', 'Car location is on, reconnecting CarPlay'\]/);
  assert.match(i18n,/applied: \['已保存，正在重新连接 CarPlay', 'Saved, reconnecting CarPlay'\]/);
  // 2026-12-13: no semicolons in the English strings
  assert.doesNotMatch(i18n.split('const messages = {')[1].split('} as const;')[0],/;[^\n]*'\]/);
  // a pick not applied yet survives the automatic fit's read 1.5 s after the panel opens; opening starts afresh
  assert.match(main,/if \(!keep \|\| el\('apply'\)\.hidden\) \{\n    el<HTMLSelectElement>\('fps'\)\.value = String\(display\.fps\);/);
  assert.match(main,/panel\.showModal\(\);\n  \}\n  void loadDisplay\(false\);/);
  assert.match(main,/if \(current && !expectRestart && !holding\) \{ display = current; showDisplay\(\); showLocation\(current\); \}/);
  // 「正在读取…」 only for a slow read: it came and went at every opening of the panel and every reconnection
  assert.match(main,/const slow = window\.setTimeout\(\(\) => \{ if \(!el\('display-status'\)\.textContent\) setDisplayStatus\('loading'\); \}, 500\);/);
  // the waiting screen makes room for a staying capsule only; a passing one floats over its foot
  assert.match(css,/#app:has\(> #toast:not\(\[hidden\]\):not\(\.passing\)\) #overlay \{ padding-bottom:/);
  assert.doesNotMatch(css,/#app:has\(> #toast:not\(\[hidden\]\)\) #overlay/);
  // the box page's row on the waiting screen is dimmed in place while the box does not answer, never taken away
  assert.match(main,/if \(view\.boxReady\) \{ row\.removeAttribute\('aria-disabled'\); row\.removeAttribute\('tabindex'\); \} else \{ row\.setAttribute\('aria-disabled', 'true'\); row\.tabIndex = -1; \}/);
  assert.doesNotMatch(main,/el\('box-link'\)\.hidden/);
  assert.match(css,/a\.cell\[aria-disabled=true\] \{ pointer-events:none; color:var\(--secondary\); \}/);
}
{ // 1.6.0: until a language is chosen, the car browser's own (Apple: detect what can be detected); it was zh for all
  const {defaultLanguage}=await load('i18n');
  assert.deepEqual(['zh-CN','zh-TW','zh','en-US','en-AU','de-DE',''].map(defaultLanguage),['zh','zh','zh','en','en','en','zh']);
}
console.log('Option menu: rows mirror and set their hidden select, one change event per real change, the current option focused, no title or Cancel.');
