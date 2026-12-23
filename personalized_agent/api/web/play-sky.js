/* THE SKY OVER EACH REGION (the user, 2026-11-17: "这个地区要有阴晴圆缺，环境（环境可以是个概率函数，也可以是永夜，永冬什么
   的)").

   A region's weather is the agent's choice (agent/playregions.py WEATHERS): "changing" - fair, cloudy, rain, snow or fog,
   by its land's chances, new every three hours (the same for everyone at the same hour, from the place and the time) -
   or always one thing: fair, rainy, snowy, foggy; or an eternal night, winter, dusk or spring. The light follows the
   user's own clock - night, dawn, day, dusk - unless the region's is eternal; at night the real moon, its phase drawn in
   the corner, and a full moon's night less dark. Rain and snow fall outdoors only; inside a room the weather is only a
   little of the light through the windows. Weather makes no sound of its own: every sound comes from a thing. */

/* THE GAME'S OWN TIME (the user, 2026-11-17: "游戏里也是有时间的"): a game minute each real second - a day in 24 real
   minutes - the same for everyone at the same moment. Day and night by it; the weather by it. */
const PLAY_GAME_MINUTE_MS = 1000;
function playGameTime(now = Date.now()) {
  const minutes = Math.floor(now / PLAY_GAME_MINUTE_MS);
  return { day: Math.floor(minutes / 1440) % 1000 + 1, hour: (minutes % 1440) / 60, minutes };
}

/* Each land's chances for a changing sky: fair, cloudy, rain, snow, fog. */
const PLAY_SKY_CHANCES = {
  meadow: [0.55, 0.25, 0.15, 0, 0.05], autumn: [0.4, 0.3, 0.2, 0, 0.1], enchanted: [0.35, 0.2, 0.1, 0.05, 0.3],
  desert: [0.85, 0.1, 0.05, 0, 0], seaside: [0.5, 0.2, 0.15, 0, 0.15], forest: [0.4, 0.25, 0.25, 0, 0.1],
  highland: [0.4, 0.3, 0.1, 0.1, 0.1], snow: [0.3, 0.2, 0, 0.45, 0.05], city: [0.5, 0.3, 0.15, 0, 0.05],
  farmland: [0.6, 0.2, 0.15, 0, 0.05], cavern: [1, 0, 0, 0, 0], lakeside: [0.45, 0.2, 0.15, 0, 0.2],
  toytown: [0.8, 0.12, 0.08, 0, 0], underwater: [1, 0, 0, 0, 0], skycity: [0.85, 0.15, 0, 0, 0],
  castle: [0.45, 0.3, 0.15, 0, 0.1], chinese: [0.45, 0.15, 0.25, 0, 0.15], wasteland: [0.3, 0.4, 0.15, 0, 0.15],
  space: [1, 0, 0, 0, 0], scifi: [0.6, 0.2, 0.15, 0, 0.05], graveyard: [0.3, 0.5, 0.2, 0, 0],
  christmas: [0.4, 0.2, 0, 0.4, 0], newyear: [0.8, 0.15, 0.05, 0, 0], halloween: [0.35, 0.45, 0.2, 0, 0],
  valentine: [0.85, 0.1, 0.05, 0, 0], funfair: [0.8, 0.15, 0.05, 0, 0], botanical: [0.65, 0.15, 0.2, 0, 0],
  primeval: [0.35, 0.35, 0.3, 0, 0], zoo: [0.6, 0.2, 0.15, 0, 0.05], ruins: [0.6, 0.2, 0.05, 0, 0.15],
};
const PLAY_SKY_KINDS = ["fair", "cloudy", "rain", "snow", "fog"];
const PLAY_SKY_FIXED = { fair: "fair", rainy: "rain", snowy: "snow", foggy: "fog", eternal_winter: "snow",
                         stormy: "storm", windy: "wind", dusty: "sandstorm" };
/* SEVERE WEATHER, NOW AND THEN (the user, 2026-11-21: "你的天气要包括暴雨，闪电，龙卷风，大风，沙尘暴之类"): by each land's
   kind - of its rain, a share a thunderstorm; of its fair or cloudy hours, a share a gale where it is open, a sandstorm
   where it is dry, a tornado (rare) on open plains. */
const PLAY_SEVERE = {
  storm: { from: ["rain"], share: 0.3, lands: null },
  tornado: { from: ["cloudy", "rain"], share: 0.06, lands: ["meadow", "farmland", "desert", "highland", "autumn"] },
  sandstorm: { from: ["fair", "cloudy"], share: 0.22, lands: ["desert", "ruins", "wasteland"] },
  wind: { from: ["fair", "cloudy"], share: 0.1, lands: ["highland", "seaside", "snow", "farmland", "meadow", "lakeside", "castle", "desert", "wasteland"] },
};
function playSevereOf(region, kind, block, seed) {
  const windy = ((region && region.mood_look) || {}).weather === "windy";
  for (const [severe, rule] of Object.entries(PLAY_SEVERE)) {
    if (!rule.from.includes(kind) || (rule.lands && !rule.lands.includes(region.biome))) continue;
    if (playHash(block, seed, 61 + severe.length) < rule.share * (windy && severe === "wind" ? 3 : 1)) return severe;
  }
  return kind;
}

/* THE SKY LEANING AS THE LAST STRETCH FELT (region.mood_look.weather, 2026-12-02): its land's chances, one kind made more
   likely - never fixed, never a kind the land has not (no snow where none falls); summed to one again. */
const PLAY_SKY_LEANINGS = { bright: [0, 1.6], overcast: [1, 2.4], rainy: [2, 2.6], misty: [4, 2.6], windy: [1, 1.4] };
function playSkyLeaning(chances, region) {
  const lean = PLAY_SKY_LEANINGS[((region && region.mood_look) || {}).weather];
  if (!lean || !chances[lean[0]]) return chances;
  const leant = chances.map((p, k) => (k === lean[0] ? p * lean[1] : p));
  const whole = leant.reduce((s, p) => s + p, 0) || 1;
  return leant.map((p) => p / whole);
}
/* The weather of a region now: from its setting, or by its land's chances for these three hours. */
function playSkyWeather(region, now = Date.now()) {
  const setting = region.weather || "changing";
  if (PLAY_SKY_FIXED[setting]) return PLAY_SKY_FIXED[setting];
  if (setting.startsWith("eternal")) return "fair";
  // An overcast sky the rarer (the user: "少部分地区的阴天"): cloud, rain and fog at two fifths of the land's chances.
  const base = PLAY_SKY_CHANCES[region.biome] || PLAY_SKY_CHANCES.meadow;
  const dull = (base[1] + base[2] + base[4]) * 0.6;
  const chances = playSkyLeaning([base[0] + dull, base[1] * 0.4, base[2] * 0.4, base[3], base[4] * 0.4], region);
  const block = Math.floor(playGameTime(+now).minutes / 720);      // drawn again each half game day, by its chances
  const seed = [...String(region.id || "")].reduce((n, ch) => n * 31 + ch.charCodeAt(0), 7);
  let pick = playHash(block, seed, 53);
  for (let k = 0; k < chances.length; k += 1) {
    if (pick < chances[k]) return playSevereOf(region, PLAY_SKY_KINDS[k], block, seed);
    pick -= chances[k];
  }
  return playSevereOf(region, "fair", block, seed);
}

/* A sky's wash over its land: overcast a little grey, rain greyer and bluer, fog pale. */
/* WEATHER ONLY WHERE THERE IS SOMETHING (the user, 2026-11-23: "很多区域是黑影，但是也有天气，要求改为只有有场景的地区和附近
   一部分有"): a coarse grid of the world's cells, marked within PLAY_WEATHER_REACH tiles of a place, a landmark or a path -
   made once for each map; the wash and what falls only on them. */
const PLAY_WEATHER_CELL = 6, PLAY_WEATHER_REACH = 8;
function playWeatherNear(x, y) {
  const index = play.map;
  if (!index) return true;
  let near = index.weatherNear;
  if (!near) {
    near = index.weatherNear = new Set();
    const C = PLAY_WEATHER_CELL, R = PLAY_WEATHER_REACH;
    const mark = (x0, y0, x1, y1) => {
      for (let cy = Math.floor((y0 - R) / C); cy <= Math.floor((y1 + R) / C); cy += 1) {
        for (let cx = Math.floor((x0 - R) / C); cx <= Math.floor((x1 + R) / C); cx += 1) near.add(`${cx},${cy}`);
      }
    };
    for (const one of index.zones || []) if (one.rect) mark(...one.rect);
    for (const one of index.landmarks || []) if (one.square) mark(...one.square);
    for (const key of (index.paths && index.paths.keys()) || []) {
      const [x0, y0] = key.split(",").map(Number);
      mark(x0, y0, x0 + 1, y0 + 1);
    }
  }
  return near.has(`${Math.floor(x / PLAY_WEATHER_CELL)},${Math.floor(y / PLAY_WEATHER_CELL)}`);
}
const PLAY_WEATHER_WASH = { cloudy: [90, 100, 115, 0.1], rain: [60, 75, 100, 0.14], fog: [225, 230, 235, 0.28],
                            storm: [36, 44, 66, 0.3], wind: [200, 210, 222, 0.06], sandstorm: [196, 150, 88, 0.36],
                            tornado: [70, 76, 88, 0.2], flash: [255, 255, 255, 0.5] };
/* Each land's wash on a coarse grid over the view, drawn small and laid over smoothed (as playNightFill's dark) - made
   again only when the view moves or a land's weather changes. */
function playWeatherFill(ctx, canvas, weathers) {
  const size = PLAY_TILE * play.scale;
  const cell = Math.max(size, 12);
  const cols = Math.ceil(canvas.width / cell) + 1, rows = Math.ceil(canvas.height / cell) + 1;
  const left = Math.floor(play.camera.x / cell), top = Math.floor(play.camera.y / cell);
  const key = `${left},${top},${cols},${rows},${cell.toFixed(2)},${weathers.join("/")}`;
  let small = playSky.weatherSmall;
  if (!small || small.key !== key) {
    small = playSky.weatherSmall = playSky.weatherSmall || { canvas: document.createElement("canvas") };
    small.key = key;
    small.canvas.width = cols; small.canvas.height = rows;
    const sc = small.canvas.getContext("2d");
    const image = sc.createImageData(cols, rows);
    // EACH CELL'S LAND FOUND ONCE (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的"): made again each time the
    // view moved a cell - a tile's own size out, every tile walked, ~1300 cells each asked whose land it is anew (~24 ms
    // of a frame); now each cell's land kept on the map (the same place, the same land), only the new row asked.
    const index = play.map;
    const owners = index ? (index.weatherOwners = index.weatherOwners || new Map()) : new Map();
    if (owners.size > 60000) owners.clear();
    for (let r = 0; r < rows; r += 1) {
      for (let k = 0; k < cols; k += 1) {
        const x = ((left + k + 0.5) * cell) / size, y = ((top + r + 0.5) * cell) / size;
        let wash = null;
        try {
          const at = `${x},${y}`;
          let a = owners.get(at);
          if (a === undefined) { a = playWeatherNear(x, y) ? playWhoseWinding(index, x, y).a : -1; owners.set(at, a); }
          wash = a >= 0 ? PLAY_WEATHER_WASH[weathers[a]] || null : null;
        } catch (_err) { wash = null; }
        const i = (r * cols + k) * 4;
        if (wash) { image.data[i] = wash[0]; image.data[i + 1] = wash[1]; image.data[i + 2] = wash[2]; image.data[i + 3] = Math.round(wash[3] * 255); }
      }
    }
    sc.putImageData(image, 0, 0);
  }
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(small.canvas, left * cell - play.camera.x, top * cell - play.camera.y, cols * cell, rows * cell);
}

/* LIGHTNING OVER A THUNDERSTORM, A TORNADO OVER ITS LAND: a flash every few seconds where a storm is - the storm's land
   lit white a moment, a jagged bolt down from the top, thunder a moment after (play-sound.js playSoundThunder); a tornado
   a grey funnel wandering about its land, debris turning at its foot. */
const PLAY_FLASH_EVERY = [5000, 12000], PLAY_FLASH_MS = 420;
function playSevereDraw(ctx, canvas, weathers, weather) {
  const regions = (play.map && play.map.regions) || [];
  const now = performance.now();
  const stormy = weathers ? weathers.includes("storm") : weather === "storm";
  if (stormy) {
    if (!playSky.nextFlash || now > playSky.nextFlash + 60000) playSky.nextFlash = now + 2000;
    if (now >= playSky.nextFlash) {
      playSky.flashAt = now;
      playSky.nextFlash = now + PLAY_FLASH_EVERY[0] + Math.random() * (PLAY_FLASH_EVERY[1] - PLAY_FLASH_EVERY[0]);
      playSky.bolt = null;
      if (typeof playSoundThunder === "function") setTimeout(() => playSoundThunder(), 400 + Math.random() * 1200);
    }
    const since = now - (playSky.flashAt || -1e9);
    if (since < PLAY_FLASH_MS) {
      const a = 0.55 * Math.exp(-since / 110);
      if (!weathers) { ctx.fillStyle = `rgba(255, 255, 255, ${a.toFixed(3)})`; ctx.fillRect(0, 0, canvas.width, canvas.height); }
      else {
        const flash = weathers.map((w) => (w === "storm" ? "flash" : ""));
        PLAY_WEATHER_WASH.flash = [255, 255, 255, a];
        playWeatherFill(ctx, canvas, flash);
      }
      // its bolt, from the top, over a storm's ground
      const size = PLAY_TILE * play.scale;
      if (!playSky.bolt) {
        let x = Math.random() * canvas.width;
        for (let k = 0; k < 8 && weathers; k += 1) {
          const wx = (play.camera.x + x) / size, wy = (play.camera.y + canvas.height * 0.5) / size;
          let w = "";
          try { w = weathers[playWhoseWinding(play.map, wx, wy).a]; } catch (_err) { w = ""; }
          if (w === "storm") break;
          x = Math.random() * canvas.width;
        }
        const pts = [[x, 0]];
        let y = 0;
        const end = canvas.height * (0.35 + Math.random() * 0.3);
        while (y < end) { y += 12 + Math.random() * 26; x += (Math.random() - 0.5) * 34; pts.push([x, y]); }
        playSky.bolt = pts;
        playSky.boltAt = [play.camera.x, play.camera.y];          // where the view was: the bolt stays on the map
      }
      if (since < 180) {
        ctx.save();
        ctx.strokeStyle = "rgba(255, 255, 240, 0.95)";
        ctx.shadowColor = "rgba(200, 220, 255, 0.9)";
        ctx.shadowBlur = 12;
        ctx.lineWidth = Math.max(2, play.scale * 0.6);
        ctx.beginPath();
        const [ox, oy] = playSky.boltAt ? [playSky.boltAt[0] - play.camera.x, playSky.boltAt[1] - play.camera.y] : [0, 0];
        playSky.bolt.forEach(([bx, by], k) => (k ? ctx.lineTo(bx + ox, by + oy) : ctx.moveTo(bx + ox, by + oy)));
        ctx.stroke();
        ctx.restore();
      }
    }
  }
  // a tornado on each land where one is, in view
  const size = PLAY_TILE * play.scale;
  regions.forEach((region, n) => {
    const w = weathers ? weathers[n] : (region === play.region ? weather : "");
    if (w !== "tornado" || !region.rect) return;
    const r = region.rect, t = now / 1000;
    const cx = ((r[0] + r[2]) / 2 + Math.sin(t * 0.07 + n) * (r[2] - r[0]) * 0.3) * size - play.camera.x;
    const cy = ((r[1] + r[3]) / 2 + Math.cos(t * 0.05 + n) * (r[3] - r[1]) * 0.25) * size - play.camera.y;
    if (cx < -6 * size || cx > canvas.width + 6 * size || cy < -10 * size || cy > canvas.height + 4 * size) return;
    ctx.save();
    for (let k = 0; k < 14; k += 1) {                       // its funnel, from the ground up, wider and wavering
      const f = k / 13, ry = size * 0.22, rx = size * (0.35 + f * 1.9);
      const sway = Math.sin(t * 2.2 + f * 4) * size * 0.35 * f;
      ctx.fillStyle = `rgba(${110 - f * 30 | 0}, ${115 - f * 30 | 0}, ${125 - f * 30 | 0}, ${(0.55 + 0.25 * f).toFixed(2)})`;
      ctx.beginPath();
      ctx.ellipse(cx + sway, cy - f * size * 7, rx, ry + f * size * 0.25, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    for (let k = 0; k < 10; k += 1) {                       // debris turning at its foot
      const a = t * 4 + k * 0.63, rr = size * (0.6 + (k % 3) * 0.35);
      ctx.fillStyle = "rgba(90, 70, 50, 0.85)";
      ctx.fillRect(Math.round(cx + Math.cos(a) * rr), Math.round(cy - size * 0.4 + Math.sin(a) * rr * 0.35), Math.max(1, size * 0.12), Math.max(1, size * 0.12));
    }
    ctx.restore();
  });
}

/* How light it is, by the user's clock: 0 deep night, 1 full day - and the warmth of dawn and dusk. */
function playSkyDaylight(region, now = Date.now()) {
  const setting = region.weather || "changing";
  if (setting === "eternal_night") return { light: 0, warm: 0 };
  if (setting === "eternal_dusk") return { light: 0.45, warm: 1 };
  if (setting === "eternal_spring") return { light: 1, warm: 0 };
  const hour = playGameTime(+now).hour;
  const up = (h, a, b) => Math.max(0, Math.min(1, (h - a) / (b - a)));
  const light = hour < 12 ? up(hour, 5, 8) : 1 - up(hour, 17.5, 20.5);
  const warm = Math.max(0, 1 - Math.abs(hour - 6.5) / 1.5, 1 - Math.abs(hour - 19) / 1.5);
  return { light, warm };
}

/* The moon's phase: 0 new, 0.5 full - by the game's days (no date in the game), a month of them. */
function playMoonPhase() {
  const days = playGameTime().minutes / 1440;
  return ((days % 29.530589) + 29.530589) % 29.530589 / 29.530589;
}

const playSky = { flakes: [], last: 0, timer: 0, kind: "fair" };

/* Laid over the view, after the ground and the walker: the light, the weather's wash, what falls, the moon. */
function playSkyDraw(ctx, canvas) {
  // Where the walker stands, even before its region is said - never a bright first look at night.
  const region = play.region || (play.map && playRegionAt(play.map, play.me.x, play.me.y));
  if (!region) return;
  const now = Date.now();
  const inside = Boolean(play.zone && !PLAY_OUTDOOR[play.zone.kind]);
  const weather = playSkyWeather(region, now);
  const { light, warm } = playSkyDaylight(region, now);
  const moon = playMoonPhase();
  ctx.save();
  // DAY AND NIGHT (the user: "白天晚上的景色要变，比如夜晚周围暗，但是有路灯什么的"): at night the world dark - less inside
  // a room - and lit where a lamp, a torch, a fire, a candle or a window is; the walker a little light of its own.
  // Dawn and dusk warmer.
  const night = (1 - light) * (inside ? 0.3 : 0.66);
  if (warm > 0.01 && light > 0.05) {
    ctx.fillStyle = `rgba(255, 140, 70, ${(0.12 * warm).toFixed(3)})`;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  // EACH REGION ITS OWN NIGHT (the user, 2026-11-21: "你整个地图的图现在也都是夜晚呀" - the walker in a place of eternal
  // night, the whole world drawn dark): outdoors, each region dark as its own light says; in a room, the room's.
  const nights = inside ? null : playRegionNights(now);
  const darkest = nights && nights.length ? Math.max(...nights) : night;
  if (darkest > 0.02) playNightDraw(ctx, canvas, darkest, nights);
  // NO DARKER OUTDOORS BY THE HOUR (the user, 2026-11-17: "我现在不是很喜欢你那个出了室外就变暗的设计，可以不要";
  // "除非是少部分地区的阴天之类"): day or night, inside or out, as light - only an overcast sky, rare, a little dimmer
  // outdoors. The hour is said in the status bar (the moon no more - the land, 2026-11-23); the moon drawn at night.
  // EACH REGION ITS OWN WEATHER (the user, 2026-11-21: "你不同区块的天气可以是不一样的"): outdoors, a land's wash over its
  // own ground only, soft where two lands meet (playWeatherFill); rain and snow falling only over the lands where they
  // fall - all alike, as before, over the whole view.
  const regionsHere = (play.map && play.map.regions) || [];
  const weathers = inside ? null : regionsHere.map((one) => playSkyWeather(one, now));
  const alikeW = !weathers || !weathers.length || weathers.every((w) => w === weathers[0]);
  if (!inside) {
    if (alikeW && !regionsHere.length) {
      const wash = PLAY_WEATHER_WASH[weather];
      if (wash) { ctx.fillStyle = `rgba(${wash[0]}, ${wash[1]}, ${wash[2]}, ${wash[3].toFixed(3)})`; ctx.fillRect(0, 0, canvas.width, canvas.height); }
    } else playWeatherFill(ctx, canvas, weathers);
  }
  // What falls, outdoors - where it falls.
  const falls = (w) => ["rain", "snow", "storm", "wind", "sandstorm", "tornado"].includes(w);
  const falling = !inside && (alikeW ? falls(weather) : weathers.some(falls));
  if (falling) {
    const t = performance.now();
    const step = Math.min(0.1, (t - (playSky.last || t)) / 1000);
    playSky.last = t;
    const want = (alikeW ? ["storm", "sandstorm", "wind"].includes(weather) : weathers.some((w) => ["storm", "sandstorm", "wind"].includes(w))) ? 150 : 90;
    while (playSky.flakes.length < want) playSky.flakes.push({ x: Math.random(), y: Math.random(), s: 0.6 + Math.random() * 0.8 });
    const u = Math.max(2, Math.round(play.scale * 0.7));
    const size = PLAY_TILE * play.scale;
    // ON THE MAP, NOT THE SCREEN (the user, 2026-11-22: "雨雪天气好像是在屏幕上的，而不是在地图上的（我移动屏幕那个会跟着
    // 走）"): each drop's place a share of a field as large as the view, laid over the WORLD and repeated - the view moved,
    // the drops stay where they fall and the view passes over them.
    const W = canvas.width, H = canvas.height;
    const onMap = (f) => [((f.x * W - play.camera.x) % W + W) % W, ((f.y * H - play.camera.y) % H + H) % H];
    for (const f of playSky.flakes) {
      let kind = weather;
      const [sx, sy] = onMap(f);
      const wx = (play.camera.x + sx) / size, wy = (play.camera.y + sy) / size;
      if (!alikeW) {
        try { kind = weathers[playWhoseWinding(play.map, wx, wy).a] || ""; } catch (_err) { kind = ""; }
      }
      if (!playWeatherNear(wx, wy)) kind = "";            // over the dark: nothing falls
      if (kind === "rain") {
        f.y += step * 1.6 * f.s; f.x += step * 0.25 * f.s;
        ctx.fillStyle = "rgba(190, 210, 240, 0.55)";
        ctx.fillRect(Math.round(sx), Math.round(sy), Math.max(1, u / 2), u * 3);
      } else if (kind === "storm") {                       // a downpour: more, faster, longer, slanting
        f.y += step * 2.6 * f.s; f.x += step * 0.55 * f.s;
        ctx.fillStyle = "rgba(200, 215, 240, 0.7)";
        ctx.fillRect(Math.round(sx), Math.round(sy), Math.max(1, u / 2), u * 5);
      } else if (kind === "wind" || kind === "tornado") {  // a gale: streaks across, fast
        f.x += step * 1.8 * f.s; f.y += step * 0.08 * Math.sin(t / 300 + f.s * 7);
        ctx.fillStyle = "rgba(240, 245, 250, 0.45)";
        ctx.fillRect(Math.round(sx), Math.round(sy), u * 7, Math.max(1, Math.round(u / 3)));
      } else if (kind === "sandstorm") {                   // sand flying sideways, thick
        f.x += step * 1.3 * f.s; f.y += step * 0.15 * Math.sin(t / 250 + f.s * 11);
        ctx.fillStyle = "rgba(214, 170, 104, 0.75)";
        ctx.fillRect(Math.round(sx), Math.round(sy), u, Math.max(1, Math.round(u * 0.7)));
      } else if (kind === "snow") {
        f.y += step * 0.22 * f.s; f.x += step * 0.06 * Math.sin(t / 700 + f.s * 9);
        ctx.fillStyle = "rgba(255, 255, 255, 0.9)";
        ctx.fillRect(Math.round(sx), Math.round(sy), u, u);
      } else {
        f.y += step * 0.6 * f.s;                          // over a dry land: moving on, unseen
      }
      if (f.y > 1) { f.y -= 1; f.x = Math.random(); }
      if (f.x > 1) f.x -= 1;
    }
  } else playSky.last = 0;
  if (!inside) playSevereDraw(ctx, canvas, alikeW ? null : weathers, weather);
  // The moon at night, top left: its lit part as the real one's tonight.
  if (light < 0.35 && !inside) playMoonDraw(ctx, moon, 1 - light / 0.35);
  ctx.restore();
}

/* WHAT GIVES LIGHT AT NIGHT, and how far: things in the rooms, what stands about, windows (a warm glow below them). */
const PLAY_ITEM_LIGHTS = { lamp: 4.5, lamp_post: 5.5, wall_torch: 4, candelabra: 3.5, candle: 2.2, fireplace: 4.5, stove: 2.5,
                           window: 2.5 };
const PLAY_DECO_LIGHTS = { lamp: 5.5, torch: 4.5, campfire: 5.5, streetLamp: 6, gasLamp: 5.5, torchPost: 4.5, brazier: 5, stoneLantern: 4.5 };
/* How dark each region of the world is now, outdoors (0 day): by its own light (playSkyDaylight). */
function playRegionNights(now = Date.now()) {
  const regions = (play.map && play.map.regions) || [];
  return regions.map((region) => (1 - playSkyDaylight(region, now).light) * 0.66);
}
/* THE DARK, REGION BY REGION: a coarse grid over the view, each cell as dark as its region (playWhoseWinding - the
   lands' own winding borders), drawn once small and laid over the view smoothed - soft where two lands meet. Made again
   only when the view moves or a region's night changes. */
const PLAY_NIGHT_CELL_PX = 12;
/* THE DARK PAST THE LANDS, ONE DARK (the user, 2026-11-24: "你现在这个地块是不是阴影区域太大了" - at night a small lit land,
   a great dim purple round it, then the dark): each land's night colour was laid over all the dark nearest it, out to
   no end - round a land of the sky (its night a purple blue) the dark itself purple, beside the next land's darker
   dark. Where the ground under the whole view is laid (playCellIfLaid - walking, looking about), a tile of the plain
   dark ("none") takes the dark's own colour, the same for every land; a land's colour stays on the land - its ground,
   its sea, its edge, its sky. Not all laid (far out, none laid then): every land's own, as before - never a patch of
   one beside the other. */
const PLAY_NIGHT_BEYOND_RGB = [6, 7, 10];
function playNightBeyond(map, x, y) {
  const cell = map && typeof playCellIfLaid === "function" ? playCellIfLaid(map, Math.floor(x), Math.floor(y)) : null;
  return Boolean(cell) && cell[0].ground[cell[1]] === "none";
}
/* Which of the blocks under the view are laid - the dark made again when one more is; all of them, or not (a "0"). */
function playNightLaidMark(map, x0, y0, x1, y1) {
  if (!map || !map.laid || typeof PLAY_CHUNK === "undefined") return "";
  let mark = "";
  for (let by = Math.floor(y0 / PLAY_CHUNK); by <= Math.floor(y1 / PLAY_CHUNK); by += 1) {
    for (let bx = Math.floor(x0 / PLAY_CHUNK); bx <= Math.floor(x1 / PLAY_CHUNK); bx += 1) mark += map.laid.has(`${bx},${by}`) ? "1" : "0";
  }
  return mark;
}
function playNightFill(c, canvas, nights) {
  const size = PLAY_TILE * play.scale;
  const cell = Math.max(size, PLAY_NIGHT_CELL_PX);
  const cols = Math.ceil(canvas.width / cell) + 1, rows = Math.ceil(canvas.height / cell) + 1;
  const left = Math.floor(play.camera.x / cell), top = Math.floor(play.camera.y / cell);
  // Each land's dark in its own colour (playNightLook: its sky).
  const skies = ((play.map && play.map.regions) || []).map((region) => playHexRgb(playNightLook(region).sky));
  const laid = playNightLaidMark(play.map, (left * cell) / size, (top * cell) / size, ((left + cols) * cell) / size, ((top + rows) * cell) / size);
  const key = `${left},${top},${cols},${rows},${cell.toFixed(2)},${nights.map((n) => n.toFixed(2)).join("/")},${skies.join("/")},${laid}`;
  let small = playSky.nightSmall;
  if (!small || small.key !== key) {
    small = playSky.nightSmall = playSky.nightSmall || { canvas: document.createElement("canvas") };
    small.key = key;
    const whole = Boolean(laid) && !laid.includes("0");          // the plain dark told apart only where all is laid
    small.canvas.width = cols; small.canvas.height = rows;
    const sc = small.canvas.getContext("2d");
    const image = sc.createImageData(cols, rows);
    for (let r = 0; r < rows; r += 1) {
      for (let k = 0; k < cols; k += 1) {
        const x = ((left + k + 0.5) * cell) / size, y = ((top + r + 0.5) * cell) / size;
        let dark = nights[0] || 0, which = 0;
        try { which = playWhoseWinding(play.map, x, y).a; dark = nights[which] ?? dark; } catch (_err) { /* its first region's */ }
        const [sr, sg, sb] = whole && playNightBeyond(play.map, x, y) ? PLAY_NIGHT_BEYOND_RGB : skies[which] || skies[0] || [8, 12, 36];
        const i = (r * cols + k) * 4;
        image.data[i] = sr; image.data[i + 1] = sg; image.data[i + 2] = sb; image.data[i + 3] = Math.round(dark * 255);
      }
    }
    sc.putImageData(image, 0, 0);
  }
  c.imageSmoothingEnabled = true;
  // On whole pixels, as the ground is (play.js playDraw rounds each chunk): no shimmer of its edges as the view moves.
  c.drawImage(small.canvas, Math.round(left * cell - play.camera.x), Math.round(top * cell - play.camera.y), cols * cell, rows * cell);
}
/* EACH THEME'S NIGHT (the user, 2026-11-21: "那个晚上灯光是有不同颜色的，不同区块的颜色是不一样的，也可以有不同的special
   effect"; "你给每个主题都设计一下"; "颜色的区别现在看起来还不明显"; "天空之城要圣洁一点 ... 中国城是那种老式的灯笼颜色"): the
   theme's own - its lights' colours (mixed among its lamps), how they move, the colour of its dark. What the art director
   said of a land (region.night: colours, effect, sky - agent/playmuse.py AESTHETICS_SYSTEM) comes first; these where it
   said nothing. */
const PLAY_NIGHT_LOOKS = {
  meadow: { colours: ["#ffe08a", "#fff3c4"], effect: "fireflies", sky: "#0a1626" },
  autumn: { colours: ["#ffab4a", "#ff7b2e"], effect: "flicker", sky: "#1c1018" },
  enchanted: { colours: ["#c77dff", "#7df9ff", "#ff9df5"], effect: "twinkle", sky: "#180a30" },
  desert: { colours: ["#ffb347", "#ff8a3c"], effect: "flicker", sky: "#1e1420" },
  seaside: { colours: ["#9ad8ff", "#fff1c8"], effect: "halo", sky: "#06142e" },
  forest: { colours: ["#c8f27c", "#ffe9a0"], effect: "fireflies", sky: "#061810" },
  highland: { colours: ["#ffd27a", "#ffb35a"], effect: "flicker", sky: "#0e1224" },
  snow: { colours: ["#bfe6ff", "#e8f6ff"], effect: "twinkle", sky: "#0e1830" },
  city: { colours: ["#ff4fd8", "#3fe0ff", "#fff2c0"], effect: "neon", sky: "#140830" },
  farmland: { colours: ["#ffd36b", "#ffefb0"], effect: "fireflies", sky: "#0e1220" },
  cavern: { colours: ["#ff9a3c", "#7fd8ff"], effect: "flicker", sky: "#100a06" },
  lakeside: { colours: ["#8fd3ff", "#ffe9a8"], effect: "shimmer", sky: "#06122a" },
  toytown: { colours: ["#ff8fc8", "#ffffff", "#ffd6ec"], effect: "twinkle", sky: "#24102a" },
  underwater: { colours: ["#4ff0e0", "#8a9bff"], effect: "shimmer", sky: "#001a2e" },
  skycity: { colours: ["#fff3c0", "#ffffff", "#ffe08a"], effect: "holy", sky: "#141a34" },
  castle: { colours: ["#ff9d3a", "#ffcf7a"], effect: "flicker", sky: "#0e0c1c" },
  chinese: { colours: ["#e8402a", "#ffb03a", "#ffd56b"], effect: "sway", sky: "#1c0a12" },
  // the abandoned city: fires in barrels, a last sign half-lit - flickering
  wasteland: { colours: ["#ff8a2a", "#b8ff6a", "#ffd04a"], effect: "flicker", sky: "#16120c" },
  space: { colours: ["#8a7dff", "#4fe3ff"], effect: "pulse", sky: "#06041a" },
  scifi: { colours: ["#3fe0ff", "#7dff9a"], effect: "pulse", sky: "#040e22" },
  graveyard: { colours: ["#7dffb2", "#a98bff"], effect: "wisp", sky: "#061410" },
  christmas: { colours: ["#ff4a4a", "#4aff6e", "#ffe08a"], effect: "twinkle", sky: "#0a1028" },
  newyear: { colours: ["#ffd700", "#ff4a4a"], effect: "twinkle", sky: "#1a0a16" },
  halloween: { colours: ["#ff7a00", "#a64dff"], effect: "flicker", sky: "#180622" },
  valentine: { colours: ["#ff6fa8", "#ffd1e3"], effect: "pulse", sky: "#24081e" },
  funfair: { colours: ["#ff4fd8", "#ffe14f", "#4fd8ff"], effect: "neon", sky: "#180a2a" },
  botanical: { colours: ["#c8ff7d", "#ffe08a", "#ff9ed8"], effect: "fireflies", sky: "#061612" },
  primeval: { colours: ["#ff8a3c", "#ffcf5a"], effect: "flicker", sky: "#160e08" },
  zoo: { colours: ["#ffe08a", "#ffcf7a"], effect: "steady", sky: "#0c1220" },
  ruins: { colours: ["#ffcf7a", "#9ad8ff"], effect: "flicker", sky: "#121018" },
};
/* A NIGHT OF ITS OWN FOR A LAND OF ETERNAL NIGHT (the user: "永夜可以有这个灯光设计"): eerie where the art director said
   nothing - sickly green and violet, drifting. */
const PLAY_ETERNAL_NIGHT_LOOK = { colours: ["#8dffb0", "#a46bff", "#5ad7ff"], effect: "wisp", sky: "#08141a" };
function playNightLook(region) {
  const own = (region && region.night) || {};
  const base = (region && region.weather === "eternal_night" ? PLAY_ETERNAL_NIGHT_LOOK : null)
    || PLAY_NIGHT_LOOKS[region && region.biome] || PLAY_NIGHT_LOOKS.meadow;
  const colours = (own.colours && own.colours.length ? own.colours : null) || base.colours;
  const look = { colours, effect: own.effect || base.effect, sky: own.sky || base.sky };
  const mood = region && region.mood_look;
  if (!mood) return look;
  return { ...look, strength: PLAY_LAMP_STRENGTHS[mood.lamps_strength] || 1,
           colours: mood.lamps === "warm" || mood.lamps === "cool" ? colours.map((hex) => playLampTint(hex, mood.lamps)) : colours };
}
/* THE LAMPS AS THESE NIGHTS WERE (region.mood_look.lamps, lamps_strength - 2026-12-02): each colour a third of the way to
   a warm or a cool light; softer or brighter. */
const PLAY_LAMP_STRENGTHS = { soft: 0.75, usual: 1, bright: 1.25 };
function playLampTint(hex, lamps) {
  const to = lamps === "warm" ? [255, 176, 96] : [176, 214, 255];
  const rgb = playHexRgb(hex, [255, 190, 110]).map((v, k) => Math.round(v + (to[k] - v) / 3));
  return `#${rgb.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}
function playHexRgb(hex, fallback = [8, 12, 36]) {
  return /^#[0-9a-f]{6}$/i.test(hex || "") ? [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16)) : fallback;
}
/* WHEN EACH LIGHT IS ON (the user, 2026-11-21: "你那些灯，不要入夜了一直都开着，每个地方开的时间是不同的（比如有些商店会早
   关）。这个你要作为设计的一部分"): by the game's clock, [on, off] - as the art director said for the land
   (region.night.hours: "streets" and each kind of place), as a great piece was designed (spec.night.hours), else these;
   each lamp a few minutes apart from the next, so a street lights up and goes dark one by one. */
const PLAY_LIGHT_HOURS = {
  streets: [17.5, 6.5], home: [17.5, 23.5], apartment: [17, 0.5], cafe: [17, 22], office: [17, 19.5], lab: [17, 2],
  library: [17, 21], classroom: [17, 19], lecture_hall: [17, 20], studio: [17, 1], study: [18, 1], screening: [18, 0.5],
  civic: [17, 22], estate: [17, 23], greenhouse: [17, 21], aquarium: [17, 21], funfair: [17, 1], roller_coaster: [17, 23],
  station: [0, 24], terminal: [0, 24], sea_tunnel: [0, 24], volcano: [0, 24], plaza: [17, 1], park: [18, 23],
  garden: [18, 22.5], courtyard: [18, 23], terrace: [18, 0], pool: [18, 22], cemetery: [19, 5],
  grove: [18, 6], meadow: [18, 6], lake: [18, 6], mountain: [18, 6], peak: [18, 6], waterfall: [18, 6],
};
const PLAY_LIGHT_APART_H = 0.35;            // how far apart two lamps of one place go on and off (hours, either way)
function playLitNow(hours, seed = 0, hour = playGameTime().hour) {
  if (!hours) return true;
  const [on, off] = hours;
  if (on <= 0 && off >= 24) return true;
  const h = (hour + (playHash(seed, 7, 61) - 0.5) * 2 * PLAY_LIGHT_APART_H + 24) % 24;
  return on <= off ? h >= on && h < off : h >= on || h < off;
}
function playHoursOf(region, kind) {
  const said = (region && region.night && region.night.hours) || {};
  // A land of eternal night: its streets lit always, where the art director said nothing (its night never ends).
  if (!said[kind] && kind === "streets" && playEndlessNight(region)) return [0, 24];
  return said[kind] || PLAY_LIGHT_HOURS[kind] || [17, 23];
}
/* A LAND WHOSE NIGHT NEVER ENDS KEEPS ITS OWN CLOCK FOR ITS LIGHTS (the user, 2026-11-21: "永夜区自己算" - by the game's day
   its lamps went out at "dawn" in a land still dark): the game's whole day is one night there - its lights' hour runs
   from five in the evening to seven in the morning over the game's 24 hours, then the evening again; so its shops still
   close early and its homes go dark one by one, and it never comes to a day with every lamp out. */
const PLAY_ENDLESS_FROM = 17, PLAY_ENDLESS_SPAN = 14;
function playEndlessNight(region) {
  return Boolean(region) && (region.weather === "eternal_night" || region.weather === "eternal_dusk");
}
function playLightHour(region, hour = playGameTime().hour) {
  return playEndlessNight(region) ? (PLAY_ENDLESS_FROM + (hour / 24) * PLAY_ENDLESS_SPAN) % 24 : hour;
}

/* HOW A LIGHT MOVES (agent/playpieces.py NIGHT_EFFECTS): for one light at a time `t` (s) and its seed - how bright, how
   far it reaches, where it is moved to, and which of its colours. */
const PLAY_NIGHT_EFFECTS = new Set(["steady", "flicker", "pulse", "neon", "twinkle", "sway", "halo", "shimmer", "fireflies", "wisp", "holy"]);
function playLightMotion(effect, t, seed, colours) {
  const s = seed % 997;
  let bright = 1, reach = 1, dx = 0, dy = 0, colour = colours[s % colours.length];
  // NO BLINKING AS THE VIEW MOVES (the user, 2026-11-22: "夜间移动view会闪烁"): still, the world is drawn every few seconds
  // and these stood still; moving, sixty times a second - a flame's flicker at 2-5 a second and nearly half its light
  // was every lamp blinking. Now slow and slight: a flame breathing, alike whether the view moves or not.
  if (effect === "flicker") {
    bright = 0.9 + 0.06 * Math.sin(t * 2.4 + s) + 0.04 * Math.sin(t * 4.1 + s * 1.7);
    reach = 0.96 + 0.04 * Math.sin(t * 1.9 + s * 2.1);
  } else if (effect === "pulse") {
    bright = 0.7 + 0.3 * Math.sin(t * 1.6 + s);
    reach = 0.85 + 0.15 * Math.sin(t * 1.6 + s);
  } else if (effect === "neon") {
    colour = colours[(s + Math.floor(t / 1.4 + (s % 7) * 0.31)) % colours.length];
    bright = 0.92 + 0.08 * Math.sin(t * 1.3 + s);                   // a sign's hum, soft (no sudden dark frame)
  } else if (effect === "twinkle") {
    colour = colours[(s + Math.floor(t * 0.8 + s * 0.13)) % colours.length];
    bright = 0.8 + 0.2 * Math.max(0, Math.sin(t * 1.2 + s * 1.3));
  } else if (effect === "sway") {
    dx = 0.18 * Math.sin(t * 1.3 + s);
    dy = 0.05 * Math.sin(t * 2.6 + s);
    bright = 0.93 + 0.07 * Math.sin(t * 1.8 + s);
  } else if (effect === "halo") {
    reach = 1.15 + 0.1 * Math.sin(t * 0.9 + s);
  } else if (effect === "shimmer") {
    reach = 0.9 + 0.12 * Math.sin(t * 2.3 + s) * Math.sin(t * 1.7 + s * 0.6);
    dx = 0.08 * Math.sin(t * 2.1 + s); dy = 0.05 * Math.cos(t * 1.9 + s);
  } else if (effect === "wisp") {
    dx = 0.5 * Math.sin(t * 0.7 + s); dy = 0.35 * Math.sin(t * 0.53 + s * 1.9);
    bright = 0.55 + 0.45 * Math.sin(t * 1.1 + s);
    colour = colours[(s + Math.floor(t / 3 + s * 0.2)) % colours.length];
  } else if (effect === "holy") {
    bright = 0.85 + 0.15 * Math.sin(t * 0.8 + s);
    reach = 1.2;
  }
  return { bright: Math.max(0.2, bright), reach, dx, dy, colour };
}
/* What an effect draws besides its light, in the light's colour: fireflies about it, rays, a ring, sparks. */
function playLightExtra(ctx, effect, px, py, r, rgb, here, t, seed, size) {
  const [cr, cg, cb] = rgb;
  const dot = (x, y, w, a) => { ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${(a * here).toFixed(3)})`; ctx.fillRect(Math.round(x), Math.round(y), w, w); };
  const u = Math.max(1, Math.round(size / 10));
  if (effect === "fireflies") {
    for (let k = 0; k < 4; k += 1) {
      const a = t * (0.5 + k * 0.13) + seed + k * 1.7;
      dot(px + Math.cos(a) * r * (0.35 + 0.15 * k), py + Math.sin(a * 1.3) * r * 0.4, u, 0.5 + 0.5 * Math.sin(t * 4 + k + seed));
    }
  } else if (effect === "twinkle") {
    if (Math.sin(t * 5 + seed) > 0.6) { dot(px - u, py - r * 0.3, u, 0.9); dot(px + r * 0.25, py - u, u, 0.7); }
  } else if (effect === "holy") {
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(t * 0.12 + seed);
    for (let k = 0; k < 6; k += 1) {                                   // soft rays turning slowly
      ctx.rotate(Math.PI / 3);
      const g = ctx.createLinearGradient(0, 0, r * 1.4, 0);
      g.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${(0.12 * here).toFixed(3)})`);
      g.addColorStop(1, `rgba(${cr}, ${cg}, ${cb}, 0)`);
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(r * 1.4, -r * 0.08); ctx.lineTo(r * 1.4, r * 0.08); ctx.fill();
    }
    ctx.restore();
  } else if (effect === "halo") {
    ctx.strokeStyle = `rgba(${cr}, ${cg}, ${cb}, ${(0.18 * here).toFixed(3)})`;
    ctx.lineWidth = Math.max(1, u);
    ctx.beginPath(); ctx.arc(px, py, r * (0.45 + 0.05 * Math.sin(t + seed)), 0, Math.PI * 2); ctx.stroke();
  } else if (effect === "wisp") {
    for (let k = 1; k <= 3; k += 1) dot(px - Math.sin(t * 0.7 + seed - k * 0.3) * r * 0.12 * k, py + k * u * 2, u, 0.4 / k);
  } else if (effect === "flicker" && Math.sin(t * 6 + seed) > 0.7) {
    dot(px + Math.sin(seed + t) * u * 2, py - r * 0.25 - (t * 30 + seed) % (r * 0.3), u, 0.7);   // a spark going up
  }
}

/* EACH LAND'S OWN LIGHTS FOR THE LOOK OF IT (the user, 2026-11-21: "灯塔，海上浮标这种东西，在没有灯火的区域设置（单纯为了美观
   考虑）"; "每种区域/地形都有自己独特的点缀灯（至少一种，可以多种）"): set in its dark - on its coast, on its water, on its
   open ground - by the land's place and a hash (the same every time), as many as PLAY_BEACONS_EACH of each kind the art
   director chose (region.night.beacons) and the theme's own always. Only where the ground is laid already. */
const PLAY_BEACONS_OF = {
  meadow: ["firefly_cloud", "glow_flower"], autumn: ["harvest_lantern"], enchanted: ["fairy_ring", "glow_mushroom"],
  desert: ["oasis_fire"], seaside: ["lighthouse", "buoy"], forest: ["firefly_cloud", "glow_mushroom"],
  highland: ["beacon_fire"], snow: ["aurora", "ice_lantern"], city: ["rooftop_beacon", "holo_sign"],
  farmland: ["barn_lamp", "firefly_cloud"], cavern: ["glow_crystal", "glowworm"], lakeside: ["lantern_boat", "firefly_cloud"],
  toytown: ["candy_lamp", "star_garland"], underwater: ["anglerfish", "jellyfish"], skycity: ["halo_star", "sky_lantern"],
  castle: ["tower_torch", "beacon_fire"], chinese: ["river_lantern", "sky_lantern"], wasteland: ["beacon_fire", "rooftop_beacon"], space: ["satellite", "comet"],
  scifi: ["drone_light", "holo_sign"], graveyard: ["will_o_wisp", "grave_candle"], christmas: ["christmas_star", "string_lights"],
  newyear: ["firework", "sky_lantern"], halloween: ["jack_o_lantern", "will_o_wisp"], valentine: ["heart_lantern", "string_lights"],
  funfair: ["string_lights", "firework"], botanical: ["glow_flower", "firefly_cloud"], primeval: ["lava_glow", "glowworm"],
  zoo: ["glow_eyes", "firefly_cloud"], ruins: ["glow_crystal", "will_o_wisp"],
};
// where: "coast" a free tile by the water, "water" open water, "ground" free ground; how: how it is drawn.
const PLAY_BEACONS = {
  lighthouse: { where: "coast", how: "beam", colours: ["#fff4c8"], each: 1, reach: 4, hours: [0, 24] },
  buoy: { where: "water", how: "blink", colours: ["#ff4040", "#40ff70"], each: 4, reach: 1.4 },
  lantern_boat: { where: "water", how: "drift", colours: ["#ffcf6a"], each: 3, reach: 2 },
  river_lantern: { where: "water", how: "drift", colours: ["#ff5a3a", "#ffb04a"], each: 6, reach: 1.4 },
  sky_lantern: { where: "ground", how: "rise", colours: ["#ffb04a", "#ff7a3a"], each: 5, reach: 1.4, hours: [19, 23] },
  beacon_fire: { where: "ground", how: "flame", colours: ["#ff8a2a", "#ffd04a"], each: 2, reach: 3.5 },
  firefly_cloud: { where: "ground", how: "swarm", colours: ["#d8ff6a", "#fff38a"], each: 4, reach: 1.6 },
  glow_mushroom: { where: "ground", how: "cluster", colours: ["#5affd8", "#b07dff"], each: 4, reach: 1.4 },
  fairy_ring: { where: "ground", how: "ring", colours: ["#ff9df5", "#9dfcff"], each: 2, reach: 1.8 },
  harvest_lantern: { where: "ground", how: "flame", colours: ["#ff9a2e"], each: 4, reach: 2, hours: [17.5, 23] },
  oasis_fire: { where: "ground", how: "flame", colours: ["#ff9a3c", "#ffd36a"], each: 3, reach: 3 },
  aurora: { where: "ground", how: "aurora", colours: ["#5affa8", "#7d8bff", "#d07dff"], each: 1, reach: 0 },
  ice_lantern: { where: "ground", how: "pulse", colours: ["#bfeaff"], each: 4, reach: 1.8 },
  rooftop_beacon: { where: "ground", how: "blink", colours: ["#ff3030"], each: 5, reach: 1, hours: [0, 24] },
  holo_sign: { where: "ground", how: "holo", colours: ["#3fe0ff", "#ff4fd8"], each: 3, reach: 2, hours: [17, 2] },
  barn_lamp: { where: "ground", how: "flame", colours: ["#ffd36b"], each: 3, reach: 2.4, hours: [18, 22] },
  glow_crystal: { where: "ground", how: "cluster", colours: ["#7fd8ff", "#c07dff"], each: 4, reach: 1.6 },
  glowworm: { where: "ground", how: "swarm", colours: ["#6ad8ff"], each: 4, reach: 1.2 },
  candy_lamp: { where: "ground", how: "pulse", colours: ["#ff8fc8", "#9fe8ff", "#fff08a"], each: 5, reach: 1.8 },
  star_garland: { where: "ground", how: "string", colours: ["#ffffff", "#ffd6ec", "#fff08a"], each: 3, reach: 1.4 },
  anglerfish: { where: "ground", how: "drift", colours: ["#a8fff0"], each: 3, reach: 1.6 },
  jellyfish: { where: "ground", how: "rise", colours: ["#ff9df5", "#8a9bff"], each: 4, reach: 1.6 },
  halo_star: { where: "ground", how: "star", colours: ["#fff8d8", "#ffffff"], each: 6, reach: 1.4 },
  tower_torch: { where: "ground", how: "flame", colours: ["#ff9d3a"], each: 4, reach: 2.6 },
  satellite: { where: "ground", how: "orbit", colours: ["#ffffff", "#ff5050"], each: 2, reach: 1 },
  comet: { where: "ground", how: "comet", colours: ["#d8f0ff"], each: 1, reach: 0 },
  drone_light: { where: "ground", how: "orbit", colours: ["#3fe0ff", "#7dff9a"], each: 3, reach: 1.2 },
  will_o_wisp: { where: "ground", how: "drift", colours: ["#7dffd0", "#9a8bff"], each: 4, reach: 1.8 },
  grave_candle: { where: "ground", how: "cluster", colours: ["#ffd88a"], each: 4, reach: 1.2 },
  christmas_star: { where: "ground", how: "star", colours: ["#ffe08a"], each: 2, reach: 2.4 },
  firework: { where: "ground", how: "burst", colours: ["#ff4a4a", "#ffd700", "#4ad8ff", "#ff7df5"], each: 2, reach: 0, hours: [20, 0.5] },
  jack_o_lantern: { where: "ground", how: "flame", colours: ["#ff7a00"], each: 5, reach: 1.6 },
  heart_lantern: { where: "ground", how: "pulse", colours: ["#ff6fa8", "#ffb0cf"], each: 4, reach: 1.8 },
  string_lights: { where: "ground", how: "string", colours: ["#ff4fd8", "#ffe14f", "#4fd8ff", "#7dff6a"], each: 3, reach: 1.4, hours: [18, 1] },
  glow_flower: { where: "ground", how: "cluster", colours: ["#ff9ed8", "#c8ff7d", "#9ad8ff"], each: 4, reach: 1.2 },
  lava_glow: { where: "ground", how: "pulse", colours: ["#ff4a1a", "#ff9a2a"], each: 3, reach: 2.6 },
  glow_eyes: { where: "ground", how: "eyes", colours: ["#ffe84a", "#9aff6a"], each: 4, reach: 0.6 },
};
function playBeaconKinds(region) {
  const own = ((region && region.night && region.night.beacons) || []).filter((k) => PLAY_BEACONS[k]);
  const theirs = PLAY_BEACONS_OF[region && region.biome] || ["firefly_cloud"];
  return [...new Set([...theirs.slice(0, 1), ...own, ...theirs])].slice(0, 3);
}
/* The tile a beacon may stand on - looked at only where the ground is laid (never laid for it). */
function playBeaconTile(x, y, where) {
  const laid = play.map && play.map.laid;
  if (!laid || !laid.has(`${Math.floor(x / PLAY_CHUNK)},${Math.floor(y / PLAY_CHUNK)}`)) return null;
  try {
    const [block, i] = playCell(play.map, Math.floor(x), Math.floor(y));
    if (block.none[i]) return false;
    const water = String(block.ground[i] || "").startsWith("water");
    if (where === "water") return water && playIsWater(x + 1, y) && playIsWater(x - 1, y) && playIsWater(x, y + 1) && playIsWater(x, y - 1);
    if (water || !playActFree(x, y)) return false;
    if (where === "coast") return [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([ox, oy]) => playIsWater(x + 2 * ox, y + 2 * oy));
    return true;
  } catch (_err) { return null; }
}
/* Each land's beacons in sight: found once each (kept on the map, the same every time), more looked for as more is laid. */
function playBeaconsNear(view) {
  const map = play.map;
  if (!map || !map.regions) return [];
  const kept = map.beacons || (map.beacons = new Map());
  const out = [];
  const nowMs = performance.now();
  map.regions.forEach((region, n) => {
    const rect = region.rect;
    if (!rect || rect[2] < view[0] || rect[0] > view[2] || rect[3] < view[1] || rect[1] > view[3]) return;
    for (const kind of playBeaconKinds(region)) {
      const spec = PLAY_BEACONS[kind];
      const key = `${n}:${kind}`;
      let one = kept.get(key);
      if (!one) { one = { found: [], tried: 0, at: 0 }; kept.set(key, one); }
      // Looked for a little at a time - a few tiles a frame, again a while after the ground there is laid.
      if (one.found.length < spec.each && one.tried < 400 && nowMs - one.at > 300) {
        one.at = nowMs;
        const pad = spec.where === "ground" ? 0 : 10;
        const w = rect[2] - rect[0] + 2 * pad, h = rect[3] - rect[1] + 2 * pad;
        for (let k = 0; k < 24 && one.found.length < spec.each && one.tried < 400; k += 1) {
          const m = one.tried;
          const x = Math.floor(rect[0] - pad + playHash(m, n * 37 + kind.length, 211) * w);
          const y = Math.floor(rect[1] - pad + playHash(m, n * 41 + kind.length, 223) * h);
          const fit = playBeaconTile(x, y, spec.where);
          if (fit === null) { one.tried += 0.25; continue; }   // not laid yet: tried again later, not for ever
          one.tried += 1;
          if (fit && playWhose(map, x, y).a === n && !one.found.some(([fx, fy]) => Math.abs(fx - x) + Math.abs(fy - y) < 5)) one.found.push([x, y]);
        }
      }
      for (const [x, y] of one.found) {
        if (!(x > view[0] && x < view[2] && y > view[1] && y < view[3])) continue;
        if (!playLitNow(spec.hours || [17.5, 6], x * 31 + y * 17, playLightHour(region))) continue;   // its own hours
        out.push({ x, y, kind, spec, region, n, seed: x * 31 + y * 17 });
      }
    }
  });
  return out;
}
/* A beacon drawn (over the dark, "lighter"): its own shape and motion, in its colours. Returns the light it casts. */
function playBeaconDraw(ctx, one, size, t, here) {
  const { spec, seed } = one;
  const colour = spec.colours[seed % spec.colours.length];
  const [cr, cg, cb] = playHexRgb(colour);
  const at = (x, y) => [x * size - play.camera.x, y * size - play.camera.y];
  const glow = (x, y, r, a, rgb = [cr, cg, cb]) => {
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${Math.min(1, a * here).toFixed(3)})`);
    g.addColorStop(1, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0)`);
    ctx.fillStyle = g; ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
  };
  const dot = (x, y, w, a, rgb = [cr, cg, cb]) => {
    ctx.fillStyle = `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${Math.min(1, a * here).toFixed(3)})`;
    ctx.fillRect(Math.round(x - w / 2), Math.round(y - w / 2), Math.max(1, Math.round(w)), Math.max(1, Math.round(w)));
  };
  const u = Math.max(1, size / 8);
  let [px, py] = at(one.x + 0.5, one.y + 0.5);
  const s = seed % 997;
  const pick = (k) => playHexRgb(spec.colours[(s + k) % spec.colours.length]);
  switch (spec.how) {
    case "beam": {                                     // a lighthouse: its tower, its lamp, its beam going round
      ctx.save(); ctx.globalCompositeOperation = "source-over";
      ctx.fillStyle = "#f2efe6"; ctx.fillRect(px - u, py - size * 1.6, 2 * u, size * 1.6);
      ctx.fillStyle = "#c8322a"; ctx.fillRect(px - u, py - size * 1.1, 2 * u, size * 0.25); ctx.fillRect(px - u, py - size * 0.5, 2 * u, size * 0.25);
      ctx.restore();
      const ly = py - size * 1.7, a = t * 0.9 + s;
      ctx.save(); ctx.translate(px, ly); ctx.rotate(a);
      const g = ctx.createLinearGradient(0, 0, size * 14, 0);
      g.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${(0.35 * here).toFixed(3)})`); g.addColorStop(1, `rgba(${cr}, ${cg}, ${cb}, 0)`);
      ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(size * 14, -size * 1.6); ctx.lineTo(size * 14, size * 1.6); ctx.fill();
      ctx.restore();
      glow(px, ly, size * 1.4, 0.8); dot(px, ly, u * 1.6, 1);
      return [one.x + 0.5, one.y - 1.2, spec.reach];
    }
    case "blink": {
      const on = Math.sin(t * 2.2 + s) > 0.2;
      const bob = Math.sin(t * 1.5 + s) * u * 0.6;
      if (on) { glow(px, py + bob, size * 1.1, 0.75); dot(px, py + bob, u * 1.2, 1); } else dot(px, py + bob, u, 0.25);
      return on ? [one.x + 0.5, one.y + 0.5, spec.reach] : null;
    }
    case "drift": {
      px += Math.sin(t * 0.35 + s) * size * 1.2; py += Math.sin(t * 0.27 + s * 1.3) * size * 0.6;
      glow(px, py, size * 1.2, 0.7); dot(px, py, u * 1.3, 0.95);
      glow(px, py + size * 0.5, size * 0.6, 0.25);                    // its light on the water below
      return [(px + play.camera.x) / size, (py + play.camera.y) / size, spec.reach];
    }
    case "rise": {
      const span = 10, k = ((t * 0.25 + s * 0.37) % span + span) % span;
      const fade = Math.min(1, k / 1.5) * Math.min(1, (span - k) / 3);
      px += Math.sin(t * 0.6 + s) * u * 2; py -= k * size * 0.9;
      glow(px, py, size * 0.9, 0.6 * fade); dot(px, py, u * 1.4, 0.95 * fade);
      return null;
    }
    case "flame": {
      const f = 0.75 + 0.15 * Math.sin(t * 13 + s) + 0.1 * Math.sin(t * 31 + s);
      glow(px, py - u, size * 1.6 * f, 0.7); dot(px, py - u, u * 1.4, 1, pick(1));
      if (Math.sin(t * 5 + s) > 0.5) dot(px + Math.sin(t + s) * u, py - size * 0.6 - (t * 20 + s) % (size * 0.6), u * 0.6, 0.8);
      return [one.x + 0.5, one.y + 0.4, spec.reach * f];
    }
    case "swarm": {
      for (let k = 0; k < 9; k += 1) {
        const a = t * (0.4 + k * 0.07) + s + k * 2.3;
        const x = px + Math.cos(a) * size * (0.8 + (k % 3) * 0.5), y = py + Math.sin(a * 1.3 + k) * size * 0.7;
        const lit = 0.5 + 0.5 * Math.sin(t * 3 + k * 1.9 + s);
        glow(x, y, size * 0.35, 0.5 * lit, pick(k)); dot(x, y, u * 0.8, lit, pick(k));
      }
      return null;
    }
    case "cluster": {
      for (let k = 0; k < 5; k += 1) {
        const x = px + (playHash(s, k, 31) - 0.5) * size * 2, y = py + (playHash(s, k, 37) - 0.5) * size * 1.2;
        const lit = 0.6 + 0.4 * Math.sin(t * 1.2 + k * 1.7 + s);
        glow(x, y, size * 0.6, 0.55 * lit, pick(k)); dot(x, y, u, lit, pick(k));
      }
      return [one.x + 0.5, one.y + 0.5, spec.reach];
    }
    case "ring": {
      for (let k = 0; k < 10; k += 1) {
        const a = (k / 10) * Math.PI * 2 + t * 0.2;
        const x = px + Math.cos(a) * size * 1.3, y = py + Math.sin(a) * size * 0.7;
        const lit = 0.5 + 0.5 * Math.sin(t * 2 + k);
        glow(x, y, size * 0.4, 0.6 * lit, pick(k)); dot(x, y, u * 0.8, lit, pick(k));
      }
      return [one.x + 0.5, one.y + 0.5, spec.reach];
    }
    case "pulse": {
      const b = 0.65 + 0.35 * Math.sin(t * 1.8 + s);
      glow(px, py, size * 1.3 * b, 0.75, pick(0)); dot(px, py, u * 1.5, 1, pick(0));
      return [one.x + 0.5, one.y + 0.5, spec.reach * b];
    }
    case "holo": {
      const rgb = pick(Math.floor(t / 1.5));
      const on = Math.sin(t * 23 + s) < 0.97;
      if (on) {
        ctx.fillStyle = `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${(0.35 * here).toFixed(3)})`;
        ctx.fillRect(Math.round(px - size * 0.8), Math.round(py - size * 1.4), Math.round(size * 1.6), Math.round(size * 0.8));
        glow(px, py - size, size * 1.6, 0.4, rgb);
      }
      return on ? [one.x + 0.5, one.y - 0.5, spec.reach] : null;
    }
    case "string": {
      for (let k = 0; k <= 8; k += 1) {
        const f = k / 8, x = px - size * 2 + f * size * 4, y = py - size * 1.2 + Math.sin(f * Math.PI) * size * 0.5;
        const lit = Math.sin(t * 2.5 + k * 1.3 + s) > -0.3 ? 1 : 0.3;
        glow(x, y, size * 0.4, 0.6 * lit, pick(k)); dot(x, y, u * 0.9, lit, pick(k));
      }
      return [one.x + 0.5, one.y - 0.5, spec.reach];
    }
    case "star": {
      const b = 0.6 + 0.4 * Math.sin(t * 2.2 + s);
      py -= size * (1.5 + 0.3 * Math.sin(t * 0.5 + s));
      ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${(0.9 * b * here).toFixed(3)})`;
      const L = size * 0.6 * b;
      ctx.fillRect(Math.round(px - L), Math.round(py - u / 2), Math.round(2 * L), Math.max(1, Math.round(u)));
      ctx.fillRect(Math.round(px - u / 2), Math.round(py - L), Math.max(1, Math.round(u)), Math.round(2 * L));
      glow(px, py, size * 0.9, 0.6 * b);
      return [one.x + 0.5, one.y - 1, spec.reach * b];
    }
    case "orbit": {
      for (let k = 0; k < 3; k += 1) {
        const a = t * (0.8 + k * 0.1) + s + (k * Math.PI * 2) / 3;
        const x = px + Math.cos(a) * size * 1.5, y = py - size * 2 + Math.sin(a) * size * 0.6;
        const on = k > 0 || Math.sin(t * 4 + s) > 0;
        if (on) { glow(x, y, size * 0.4, 0.6, pick(k)); dot(x, y, u, 1, pick(k)); }
      }
      return null;
    }
    case "comet": {
      const k = ((t * 0.08 + s * 0.13) % 1 + 1) % 1;
      const x = px - size * 20 + k * size * 40, y = py - size * 8 - k * size * 6;
      for (let n2 = 0; n2 < 10; n2 += 1) dot(x - n2 * u * 1.5, y + n2 * u * 0.45, u * (1.6 - n2 * 0.12), 0.9 - n2 * 0.08);
      glow(x, y, size * 0.8, 0.7);
      return null;
    }
    case "burst": {
      const every = 5, k = ((t + s * 0.7) % every + every) % every;
      if (k < 1.6) {
        const r = size * (0.5 + k * 1.6), fade = 1 - k / 1.6, cy = py - size * 7;
        for (let n2 = 0; n2 < 14; n2 += 1) {
          const a = (n2 / 14) * Math.PI * 2;
          dot(px + Math.cos(a) * r, cy + Math.sin(a) * r + k * k * size * 0.4, u * 1.2, fade, pick(n2 + Math.floor((t + s) / every)));
        }
        glow(px, cy, r * 1.2, 0.35 * fade, pick(Math.floor((t + s) / every)));
      }
      return null;
    }
    case "eyes": {
      const open = Math.sin(t * 0.9 + s) > -0.85;
      if (open) { dot(px - u * 1.5, py, u, 0.95); dot(px + u * 1.5, py, u, 0.95); glow(px, py, size * 0.5, 0.25); }
      return null;
    }
    case "aurora": {                                   // ribbons over the land, waving
      for (let band = 0; band < 3; band += 1) {
        const rgb = pick(band);
        ctx.beginPath();
        for (let k = 0; k <= 24; k += 1) {
          const x = px - size * 18 + k * size * 1.5;
          const y = py - size * (9 + band * 1.6) + Math.sin(k * 0.45 + t * 0.6 + band) * size * 1.2;
          if (k === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${(0.22 * here * (0.7 + 0.3 * Math.sin(t * 0.4 + band))).toFixed(3)})`;
        ctx.lineWidth = size * (1.4 - band * 0.3);
        ctx.stroke();
      }
      return null;
    }
    default:
      glow(px, py, size, 0.6); dot(px, py, u, 1);
      return [one.x + 0.5, one.y + 0.5, spec.reach];
  }
}

function playNightDraw(ctx, canvas, night, nights = null) {
  const size = PLAY_TILE * play.scale;
  const t = performance.now() / 1000;
  const off = playSky.night || (playSky.night = document.createElement("canvas"));
  if (off.width !== canvas.width || off.height !== canvas.height) { off.width = canvas.width; off.height = canvas.height; }
  const c = off.getContext("2d", PLAY_OFF_PAGE);
  c.globalCompositeOperation = "source-over";
  c.clearRect(0, 0, off.width, off.height);
  const regions = (play.map && play.map.regions) || [];
  // One night over all (in a room, or every land alike in its dark and its colour), else each land's.
  const alike = !nights || !nights.length || (nights.every((n) => Math.abs(n - nights[0]) < 0.01)
    && regions.every((r) => playNightLook(r).sky === playNightLook(regions[0]).sky));
  if (alike) {
    const [sr, sg, sb] = playHexRgb(playNightLook(play.region || regions[0]).sky);
    c.fillStyle = `rgba(${sr}, ${sg}, ${sb}, ${(nights && nights.length ? nights[0] : night).toFixed(3)})`;
    c.fillRect(0, 0, off.width, off.height);
  } else playNightFill(c, canvas, nights);
  const darkHere = (x, y) => {
    if (alike) return nights && nights.length ? nights[0] : night;
    try { return nights[playWhoseWinding(play.map, x, y).a] ?? night; } catch (_err) { return night; }
  };
  const regionAt = (x, y) => { try { return regions[playWhose(play.map, Math.floor(x), Math.floor(y)).a] || play.region; } catch (_err) { return play.region; } };
  // [x, y, reach, own (the land's night as said), region, kind ("" a lamp, "piece", "vehicle"), seed, colour (its own)]
  const lights = [[play.me.x, play.me.y - 0.4, 2.6]];
  const view = [play.camera.x / size - 8, play.camera.y / size - 8, (play.camera.x + canvas.width) / size + 8, (play.camera.y + canvas.height) / size + 8];
  const inView = (x, y) => x > view[0] && x < view[2] && y > view[1] && y < view[3];
  // EACH LAND'S NIGHT, AS ITS ART DIRECTOR SAID (agent/playworld.py _aesthetics; the user, 2026-11-20: "不同地形的灯/照明的
  // 样子，照明的亮度，扩散范围，也不一样。晚上要形成比较好的夜景"): its lights' colour, brightness and reach; how many of
  // its windows glow.
  const regionById = new Map((play.world.regions || []).map((r) => [r.id, r]));
  const zoneRegion = new Map((play.world.zones || []).map((z) => [z.id, z.region]));
  const zoneKind = new Map((play.world.zones || []).map((z) => [z.id, z.kind]));
  for (const item of play.world.items) {
    // A KEEPSAKE GLOWS AT NIGHT AS A LIGHT DOES (the user, 2026-11-24: "所有的keepsakes需要有金光/高亮之类的"): soft gold,
    // breathing - steady where the reader asks for less motion (play.js playKeepsakeStill).
    if (item.keepsake && inView(item.x, item.y)) {
      const kw = Math.max(1, item.w || 1), kh = Math.max(1, item.h || 1);
      lights.push([item.x + kw / 2, item.y + kh / 2, Math.max(1.6, Math.max(kw, kh) * 0.7), null,
                   regionById.get(zoneRegion.get(item.zone)) || regionAt(item.x, item.y), "piece",
                   (Number(String(item.id || "").replace(/\D/g, "").slice(-6)) || 1) * 7,
                   { colours: [PLAY_KEEPSAKE_GOLD], effect: typeof playKeepsakeStill === "function" && playKeepsakeStill() ? "steady" : "pulse" }]);
    }
    // A GREAT PIECE'S OWN LIGHT, AS IT WAS DESIGNED (agent/playpieces.py night_of; the user, 2026-11-21: "大件自己也可以发
    // 光，有动画"; "大件是可以有灯光，也可以没有"): where it glows, its colours and effect; or a soft glow round all of it.
    if (item.kind === "piece" && item.spec && item.spec.night && item.w > 0 && inView(item.x + item.w / 2, item.y)) {
      const own = item.spec.night, region = regionById.get(zoneRegion.get(item.zone)) || regionAt(item.x, item.y);
      if (!playLitNow(own.hours || playHoursOf(region, zoneKind.get(item.zone) || ""), item.x * 7 + item.y, playLightHour(region))) continue;
      const seedOf = (k) => (Number(String(item.id || "").replace(/\D/g, "").slice(-6)) || item.x * 13 + item.y) + k * 101;
      const spot = { colours: own.colours, effect: PLAY_NIGHT_EFFECTS.has(own.effect) ? own.effect : "steady" };
      (own.lights || []).forEach(([lx, ly], k) => lights.push([item.x + lx, item.y - PLAY_PIECE_UP_SVG + ly, 2.4, null, region, "piece", seedOf(k), spot]));
      if (own.aura) lights.push([item.x + item.w / 2, item.y + item.h / 2, Math.max(item.w, item.h) * 0.75, null, region, "piece", seedOf(9), spot]);
      continue;
    }
    let reach = PLAY_ITEM_LIGHTS[item.kind];
    if (!reach || !inView(item.x, item.y)) continue;
    if (play.lightsOff && play.lightsOff.has(`i:${item.id}`)) continue;          // put out (play-act.js)
    const region = regionById.get(zoneRegion.get(item.zone)) || null;
    const own = (region && region.night) || null;
    if (own && item.kind === "window" && playHash(item.x, item.y, 95) > (own.windows ?? 1)) continue;
    if (!playLitNow(playHoursOf(region, zoneKind.get(item.zone) || ""), item.x * 31 + item.y * 17, playLightHour(region))) continue;
    if (own && own.reach) reach *= own.reach / 5;
    const [iw, ih] = playItemSize(item);
    // a tall lamp in a room lit from its top, not its middle; a window's glow below it
    lights.push([item.x + iw / 2, item.y + (item.kind === "window" ? 1.6 : ih > 1 ? 0.35 : ih / 2), reach * Math.max(1, Number(item.scale) || 1), own,
                 region, "", item.x * 31 + item.y * 17]);
  }
  for (const zone of play.world.zones) {
    if (zone.kind === "volcano" && inView(zone.x + zone.w / 2, zone.y + zone.h / 2)) lights.push([zone.x + zone.w / 2, zone.y + 1 + zone.h / 2, 7]);
  }
  // ONLY WHAT IS LAID ALREADY (the user, 2026-11-20: "音乐在view最大的时候一卡一卡的"): the lamps standing about were read
  // from every block in sight, each laid for it - far out, the whole world's, 3 to 4 s at a time, again and again as
  // the night was drawn. Those laid (close up, every block in sight is) give their lamps; far out, a lamp is a speck.
  const chunkTiles = PLAY_CHUNK, laid = (play.map && play.map.laid) || new Map();
  for (let cy = Math.floor(view[1] / chunkTiles); cy <= Math.floor(view[3] / chunkTiles); cy += 1) {
    for (let cx = Math.floor(view[0] / chunkTiles); cx <= Math.floor(view[2] / chunkTiles); cx += 1) {
      const block = laid.get(`${cx},${cy}`);
      if (!block) continue;
      for (const one of block.deco) {
        const reach = PLAY_DECO_LIGHTS[one.name];
        if (reach && inView(one.x, one.y) && Math.floor(one.x / chunkTiles) === cx && Math.floor(one.y / chunkTiles) === cy
            && !(play.lightsOff && play.lightsOff.has(`d:${one.x},${one.y}`))) {
          const own = (one.region && one.region.night) || null;
          if (!playLitNow(playHoursOf(one.region, "streets"), one.x * 31 + one.y * 17, playLightHour(one.region))) continue;
          // FROM ITS HEAD (the user, 2026-11-21: "应该是上面那里发光，你弄到下面了"): a tall lamp drawn up from its foot
          // (play.js: `tall`, its height spec[4]) gives its light where its lamp is, not at its foot.
          const up = one.tall ? Math.max(0, (Number(one.spec && one.spec[4]) || 1) - 1) : 0;
          lights.push([one.x + 0.5, one.y + (up ? 0.25 - up : 0.3), own && own.reach ? own.reach : reach, own, one.region || null, "", one.x * 31 + one.y * 17]);
        }
      }
    }
  }
  // WHAT GOES BY, LIT (the user, 2026-11-21: "交通工具也可以有灯光，这样是流动的"): each line's vehicle where it is drawn -
  // its lamp ahead and its windows - moving through the night.
  if (typeof playLines === "function" && typeof playLineAt === "function") {
    const nowS = performance.now() / 1000;
    playLines().forEach((line, n) => {
      if (play.ride && play.ride.line === line) return;
      let at;
      try { at = playVehicleWhere(line, nowS * PLAY_LINE_SPEED[line.kind] * 0.35 + line.length * 0.37); } catch (_err) { return; }
      if (!at || !inView(at[0], at[1])) return;
      lights.push([at[0], at[1], line.kind === "plane" || line.kind === "airship" ? 1.6 : 2.6, null, regionAt(at[0], at[1]), "vehicle", n * 53,
                   null, at[2], line.kind, line.look || line.kind]);
    });
  }
  // NO LIGHT UNDER THE FOG (the user, 2026-12-23: "没探过的地方灯光效果应该也没有"): the night is drawn over the fog
  // (playFogDraw, play.js), so a lamp, a window, a beacon where the walker has never been would glow through it - only
  // those on explored ground (the fog's own record, so the two always agree), and the walker's own always.
  const explored = typeof playExplored === "function" ? playExplored() : null;
  const seen = (x, y) => !explored || playIsExplored(explored, Math.floor(x), Math.floor(y));
  const beacons = playBeaconsNear(view).filter((one) => seen(one.x, one.y));
  for (let k = lights.length - 1; k > 0; k -= 1) if (!seen(lights[k][0], lights[k][1])) lights.splice(k, 1);
  // Each light a hole in the dark, soft at its edge - as bright and as far as its effect says this moment.
  const shown = lights.map((one) => {
    const [x, y, reach, own, region, kind, seed = 0, spot, heading, vehicle, body] = one;
    if (!region && !spot) return { x, y, reach, own, kind, strength: own && own.brightness ? 0.55 + 0.45 * own.brightness : 1, colour: null, effect: "steady", seed };
    const look = spot || playNightLook(region);
    const effect = kind === "vehicle" ? "steady" : look.effect;
    const m = playLightMotion(effect, t, seed, look.colours);
    return { x: x + m.dx, y: y + m.dy, reach: reach * m.reach, own, kind, effect, seed, heading, vehicle, body,
             strength: (own && own.brightness ? 0.55 + 0.45 * own.brightness : 1) * m.bright * (look.strength || 1),
             colour: kind === "vehicle" ? "#fff6d8" : m.colour };
  });
  c.globalCompositeOperation = "destination-out";
  const hole = (x, y, reach, strength) => {
    const px = x * size - play.camera.x, py = y * size - play.camera.y, r = reach * size;
    const g = c.createRadialGradient(px, py, 0, px, py, r);
    const s = Math.min(1, strength);
    g.addColorStop(0, `rgba(0, 0, 0, ${s.toFixed(2)})`);
    g.addColorStop(0.55, `rgba(0, 0, 0, ${(0.7 * s).toFixed(2)})`);
    g.addColorStop(1, "rgba(0, 0, 0, 0)");
    c.fillStyle = g;
    c.fillRect(px - r, py - r, 2 * r, 2 * r);
  };
  // ITS HEADLIGHTS (the user, 2026-11-21: "火车的灯光效果应该是更远的那种远光灯"): a long cone ahead of a train, a shorter
  // one ahead of what runs on the roads - lit through the dark the way it is going.
  const beamOf = (one) => (one.kind !== "vehicle" || typeof one.heading !== "number" || ["plane", "airship"].includes(one.vehicle)) ? null
    : one.vehicle === "train" ? { length: 13, half: 0.2 } : { length: 6, half: 0.28 };
  const cone = (context, one, beam, alphaNear, colour) => {
    const px = one.x * size - play.camera.x, py = one.y * size - play.camera.y, L = beam.length * size;
    const ex = px + Math.cos(one.heading) * L, ey = py + Math.sin(one.heading) * L;
    const g = context.createLinearGradient(px, py, ex, ey);
    g.addColorStop(0, `rgba(${colour}, ${alphaNear.toFixed(3)})`);
    g.addColorStop(0.6, `rgba(${colour}, ${(alphaNear * 0.4).toFixed(3)})`);
    g.addColorStop(1, `rgba(${colour}, 0)`);
    context.fillStyle = g;
    context.beginPath();
    context.moveTo(px, py);
    context.lineTo(px + Math.cos(one.heading - beam.half) * L, py + Math.sin(one.heading - beam.half) * L);
    context.lineTo(px + Math.cos(one.heading + beam.half) * L, py + Math.sin(one.heading + beam.half) * L);
    context.closePath();
    context.fill();
  };
  // a plane's light is on its wings, up in the air - none cast on the ground (the user, 2026-11-21: "飞机的灯放在机翼，不需要在地上
  // 投影")
  const flying = (one) => one.kind === "vehicle" && one.vehicle === "plane" && one.body === "plane";
  for (const one of shown) {
    if (flying(one)) continue;
    hole(one.x, one.y, one.reach, one.strength);
    const beam = beamOf(one);
    if (beam) cone(c, one, beam, 0.85, "0, 0, 0");
  }
  for (const one of beacons) if (one.spec.reach > 0) hole(one.x + 0.5, one.y + 0.5, one.spec.reach, 0.7);   // their light too
  ctx.drawImage(off, 0, 0);
  // And its colour where it is lit (not round the walker) - plain enough to tell one land from the next - and what its
  // effect draws besides; then the beacons, over all.
  ctx.globalCompositeOperation = "lighter";
  for (const one of shown.slice(1)) {
    const here = darkHere(one.x, one.y);
    if (here < 0.02) continue;
    const px = one.x * size - play.camera.x, py = one.y * size - play.camera.y, r = one.reach * size * 0.85;
    if (flying(one) && typeof one.heading === "number") {
      // A PLANE'S WING LIGHTS (the user, 2026-11-21: "那个固定翼飞机，改成机翼两边有红灯"; "飞机的灯放在机翼 ... 两边都有，是红色的
      // 那种灯，一闪一闪的"): a red light at each wingtip of the plane as it is drawn - up in the air (play-act.js
      // playVehicleDraw: 2.2 tiles over its place, three tiles across) - blinking together; nothing on the ground.
      const on = Math.sin(t * 5 + one.seed) > -0.2;
      const across = one.heading + Math.PI / 2, span = size * 1.25, wy0 = py - size * 2.2;
      for (const side of [-1, 1]) {
        const wx = px + Math.cos(across) * span * side, wy = wy0 + Math.sin(across) * span * side;
        const glowR = size * 0.55;
        const red = ctx.createRadialGradient(wx, wy, 0, wx, wy, glowR);
        red.addColorStop(0, `rgba(255, 40, 40, ${((on ? 0.75 : 0.12) * here).toFixed(3)})`);
        red.addColorStop(1, "rgba(255, 40, 40, 0)");
        ctx.fillStyle = red;
        ctx.fillRect(wx - glowR, wy - glowR, 2 * glowR, 2 * glowR);
        ctx.fillStyle = `rgba(255, 70, 60, ${((on ? 1 : 0.3) * here).toFixed(3)})`;
        const dot = Math.max(1, Math.round(size * 0.14));
        ctx.fillRect(Math.round(wx - dot / 2), Math.round(wy - dot / 2), dot, dot);
      }
      continue;
    }
    const hex = one.colour || (one.own && /^#[0-9a-f]{6}$/i.test(one.own.colour || "") ? one.own.colour : "#ffbe6e");
    const rgb = playHexRgb(hex, [255, 190, 110]);
    const g = ctx.createRadialGradient(px, py, 0, px, py, r);
    const glow = 0.3 * here * Math.min(1.3, one.strength) * (one.own && one.own.brightness ? 0.6 + one.own.brightness : 1);
    g.addColorStop(0, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${glow.toFixed(3)})`);
    g.addColorStop(0.5, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${(glow * 0.4).toFixed(3)})`);
    g.addColorStop(1, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0)`);
    ctx.fillStyle = g;
    ctx.fillRect(px - r, py - r, 2 * r, 2 * r);
    const beam = beamOf(one);
    if (beam) cone(ctx, one, beam, 0.22 * here, "255, 246, 214");
    if (one.kind === "vehicle") {                                      // a lamp ahead, small and bright
      ctx.fillStyle = `rgba(255, 250, 220, ${(0.9 * here).toFixed(3)})`;
      ctx.fillRect(Math.round(px - size * 0.12), Math.round(py - size * 0.12), Math.max(1, Math.round(size * 0.24)), Math.max(1, Math.round(size * 0.24)));
    } else if (one.effect && one.effect !== "steady") playLightExtra(ctx, one.effect, px, py, r, rgb, here, t, one.seed, size);
  }
  for (const one of beacons) {
    const here = darkHere(one.x, one.y);
    if (here < 0.05) continue;
    playBeaconDraw(ctx, one, size, t, here);
    ctx.globalCompositeOperation = "lighter";
  }
  ctx.globalCompositeOperation = "source-over";
}

/* A pixel moon: a disc, its dark part shaped by the phase (waxing lit on the right, waning on the left). */
function playMoonDraw(ctx, phase, strength) {
  const r = Math.max(10, Math.round(play.scale * 5));                  // under the corner's buttons, on the right
  const cx = play.canvas.width - r - 18, cy = Math.round(play.scale * 14) + r;   // below the corner's buttons
  const u = Math.max(1, Math.round(play.scale * 0.6));
  const lit = Math.cos(phase * 2 * Math.PI);                // 1 new, -1 full
  ctx.globalAlpha = Math.min(1, strength);
  for (let y = -r; y <= r; y += u) {
    for (let x = -r; x <= r; x += u) {
      if (x * x + y * y > r * r) continue;
      const edge = Math.sqrt(Math.max(0, r * r - y * y));
      const terminator = edge * lit;
      const litHere = phase < 0.5 ? x > terminator : x < -terminator;
      ctx.fillStyle = litHere ? "#f4f0d8" : "rgba(60, 66, 92, 0.85)";
      ctx.fillRect(cx + x, cy + y, u, u);
    }
  }
  ctx.globalAlpha = 1;
}

/* What falls keeps falling while nothing else moves - a light, slow loop, only while it rains or snows outdoors. */
function playSkyTick() {
  if (!play.on || !play.region) return;
  if (!playRunning && Date.now() - (playSky.drawnAt || 0) > 5000) { playSky.drawnAt = Date.now(); playDraw(); return; }
  const inside = Boolean(play.zone && !PLAY_OUTDOOR[play.zone.kind]);
  const weather = playSkyWeather(play.region);
  if (!inside && (weather === "rain" || weather === "snow") && !playRunning) playDraw();
}
setInterval(playSkyTick, 66);
