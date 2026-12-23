/* THE PLAY VIEW - THE AGENT'S WORLD OF THE USER'S DAYS, TO WALK IN (agent/playworld.py; the user, 2026-11-17: "切换到一个play
   view之后，你的agent会根据他对你的理解和看法，生成不同的场景 ... 到某个位置就会有你当时的activity的图片显示出来 ... 你可以操控这个
   agent在这个世界上下左右走"; "要做好优化，agent在里面跑的时候不会卡"; "到一个不同的区域要大屏幕显示名字（就和游戏里到另一个区域
   一样）").

   One tile set (Kenney's Roguelike packs, CC0 - play/ASSETS.txt), 16 pixels a tile, drawn larger without smoothing.
   The world as the agent keeps it (rooms, things, where each is) is laid into tiles here; drawn ONCE into blocks of
   32 by 32 tiles, each made when it first comes into sight and kept - each frame only the blocks in sight are put on
   the screen, then the agent. Nothing is drawn while nothing moves: the frames run only while a key is held, the
   agent is still walking, or a room's name is showing. A room entered: its name large, on a wooden sign. A thing
   near: what it is, when it was made, and why the agent made it - in its own words - with the user's picture when it
   holds one. */

const PLAY_TILE = 16;
// EVERY PICTURE MADE OFF THE PAGE IN THE PAGE'S OWN MEMORY (the user, 2026-11-20: "现在web还是占用2000MB呀"; "我现在都已经把
// play关了"): the blocks, the map's pictures, the pixel pictures, the tiles - canvases the GPU process held 1.5 GB of
// a minute after Play opened, 2 GB after a walk across the world, and gave back nothing when Play was shut or switched
// off. Kept as software canvases (willReadFrequently) they cost the GPU process ~200 MB and draw as fast; let go,
// they are gone. Only the view itself and the map on the page are the GPU's.
const PLAY_OFF_PAGE = { willReadFrequently: true };
/* A CANVAS LET GO OF AT ONCE (the user, 2026-11-20: switched off, "mem还是很高" - 2 GB held by the GPU process): its
   pixels freed by making it nothing - not left for the scripts' garbage collector, which runs only when the scripts'
   own memory is short and never counts a canvas's pixels. Canvases, and those inside a map, a set, a list or an
   object, two levels down. */
function playFree(held, depth = 0) {
  if (!held || depth > 3) return;
  if (typeof ImageBitmap !== "undefined" && held instanceof ImageBitmap) { held.close(); return; }
  if (typeof HTMLCanvasElement !== "undefined" && held instanceof HTMLCanvasElement) {
    if (held === play.canvas || held === play.mini) return;    // the view's own, and the map's on the page
    held.width = 0; held.height = 0;
    if (held.soft) { playFree(held.soft, depth + 1); held.soft = null; }   // its twin in the page's memory (playFinePixel)
    return;
  }
  const values = held instanceof Map || held instanceof Set ? [...held.values()] : Array.isArray(held) ? held
    : typeof held === "object" && !(held instanceof Node) ? Object.values(held) : [];
  for (const one of values) if (one && typeof one === "object") playFree(one, depth + 1);
}
const PLAY_CHUNK = 32;
const PLAY_SPEED = 4.6;                 // tiles a second
const PLAY_SHEETS = { rpg: "/play/rpg.png", indoor: "/play/indoor.png", me: "/play/watermelon.png", city: "/play/city.png",
                      cave: "/play/cave.png", town: "/play/town.png", urban: "/play/urban.png", dungeon: "/play/dungeon.png",
                      creatures: "/play/creatures.png", farm: "/play/farm.png", ships: "/play/ships.png",
                      grave: "/play/grave.png", festive: "/play/festive.png", drawn: "/play/drawn.png",
                      sea: "/play/sea.png", love: "/play/love.png", yard: "/play/yard.png", produce: "/play/produce.png" };
/* [sheet, column, row] of each ground piece. */
const PLAY_GROUND = {
  grass: ["rpg", 5, 0], grass2: ["rpg", 5, 1], road: ["rpg", 6, 0], road2: ["rpg", 6, 1],
  wood: ["rpg", 5, 2], stone: ["rpg", 6, 2], tiles: ["rpg", 7, 2], flowers: ["rpg", 0, 9],
  wallTL: ["rpg", 16, 12], wallT: ["rpg", 14, 12], wallTR: ["rpg", 17, 12], wallSide: ["rpg", 15, 13],
  faceHi: ["rpg", 18, 15], faceLo: ["rpg", 13, 15], wallBL: ["rpg", 16, 13], wallBR: ["rpg", 17, 13],
  outHiL: ["rpg", 17, 15], outHiR: ["rpg", 19, 15], outLoL: ["rpg", 14, 15], outLoR: ["rpg", 16, 15],
  doorL: ["rpg", 13, 12], doorR: ["rpg", 15, 12],
};
/* [sheet, column, row, width, height] of each kind of thing (agent/playworld.py ITEM_KINDS); a frame is drawn. */
const PLAY_ITEMS = {
  window: ["rpg", 42, 2, 1, 1], mirror: ["rpg", 25, 7, 1, 2], bookshelf: ["rpg", 42, 12, 1, 2],
  bookcase: ["rpg", 44, 12, 2, 2], desk: ["rpg", 25, 5, 1, 1], table: ["rpg", 26, 3, 2, 1], chair: ["rpg", 19, 3, 1, 1],
  bed: ["indoor", 12, 0, 2, 2], wardrobe: ["rpg", 26, 5, 1, 2], cabinet: ["rpg", 28, 3, 1, 2], lamp: ["indoor", 19, 4, 1, 2],
  piano: ["indoor", 23, 8, 2, 1], plant: ["indoor", 16, 0, 1, 1], kitchen: ["indoor", 4, 12, 4, 1],
  stove: ["indoor", 14, 14, 1, 1], fireplace: ["rpg", 13, 0, 1, 1], flowerpot: ["rpg", 28, 9, 1, 1], tree: ["rpg", 13, 10, 1, 1],
  pine: ["rpg", 16, 10, 1, 1], bush: ["rpg", 23, 9, 1, 1], frame: null,
};
/* A FEW LOOKS FOR A KIND (the user, 2026-11-17: "你现在的item太单调了"): each thing one of its kind's, chosen by the
   thing itself - two beds, two bookshelves, never quite the same room twice. [sheet, column, row, width, height]. */
const PLAY_LOOKS = {
  bed: [["indoor", 12, 0, 2, 2], ["indoor", 14, 0, 2, 2]], plant: [["indoor", 16, 0, 1, 1], ["indoor", 17, 0, 1, 1]],
  bookshelf: [["rpg", 42, 12, 1, 2], ["rpg", 43, 12, 1, 2], ["rpg", 41, 12, 1, 2], ["dungeon", 3, 5, 1, 2]],
  chest: [["dungeon", 5, 7, 1, 1], ["dungeon", 6, 7, 1, 1]], well: [["town", 8, 7, 1, 2]], beehive: [["town", 10, 7, 1, 1]],
  bookcase: [["rpg", 44, 12, 2, 2], ["rpg", 46, 12, 2, 2]], cabinet: [["rpg", 28, 3, 1, 2], ["rpg", 34, 10, 1, 2], ["rpg", 36, 10, 1, 2]],
  sofa: [["indoor", 14, 8, 2, 1]], armchair: [["indoor", 14, 9, 1, 1], ["indoor", 15, 9, 1, 1], ["indoor", 14, 10, 1, 1]],
  dining_table: [["indoor", 3, 0, 2, 2]], candelabra: [["indoor", 19, 0, 1, 1], ["indoor", 20, 0, 1, 1]],
  candle: [["indoor", 16, 6, 1, 1], ["rpg", 21, 7, 1, 1]], sink: [["indoor", 8, 12, 1, 1]],
  counter: [["indoor", 1, 13, 1, 1], ["indoor", 5, 13, 1, 1], ["indoor", 6, 13, 1, 1]], organ: [["indoor", 25, 8, 1, 2]],
  barrel: [["rpg", 23, 0, 1, 1], ["rpg", 24, 0, 1, 1], ["dungeon", 6, 5, 1, 1]], wall_torch: [["indoor", 20, 6, 1, 1]],
  painting: [["indoor", 16, 12, 1, 1], ["indoor", 17, 12, 1, 1], ["indoor", 18, 12, 1, 1]], map: [["indoor", 19, 12, 1, 1]],
  tapestry: [["indoor", 16, 14, 3, 1], ["indoor", 16, 15, 3, 1], ["indoor", 16, 16, 3, 1]],
  portrait: [["indoor", 19, 15, 1, 2], ["indoor", 20, 15, 1, 2], ["indoor", 21, 15, 1, 2]],
  wall_shelf: [["indoor", 19, 17, 1, 1], ["indoor", 20, 17, 1, 1], ["indoor", 21, 17, 1, 1]],
  shield: [["indoor", 22, 8, 1, 1], ["indoor", 22, 10, 1, 1]], rug: [null], paint: [null],
  statue_of: [null], banner: [null], poster: [null], pixel_art: [null], pixel_art_large: [null], wall_art: [null],
  pixel_art_huge: [null], pixel_art_wide: [null],
  cat: [["creatures", 4, 9, 1, 1]], dog: [["creatures", 9, 16, 1, 1]], rabbit: [["creatures", 7, 17, 1, 1]],
  gravestone: [["yard", 12, 0, 1, 1], ["yard", 13, 0, 1, 1], ["yard", 10, 0, 1, 1], ["yard", 16, 0, 1, 1]], coffin: [["grave", 18, 0, 2, 2]],
  pumpkin: [["love", 9, 0, 1, 1], ["festive", 17, 0, 1, 1], ["festive", 18, 0, 1, 1]],
  lantern: [["drawn", 0, 0, 1, 1]], firecrackers: [["drawn", 1, 0, 1, 1]], heart: [["love", 0, 0, 1, 1], ["love", 1, 0, 1, 1]], roses: [["love", 4, 0, 1, 1], ["love", 5, 0, 1, 1]],
  balloons: [["drawn", 4, 0, 1, 1]], present: [["festive", 0, 0, 1, 1], ["festive", 1, 0, 1, 1], ["festive", 2, 0, 1, 1], ["festive", 3, 0, 1, 1]],
  xmas_tree: [["festive", 4, 0, 1, 1], ["festive", 5, 0, 1, 1]], fish_tank: [["drawn", 20, 0, 2, 1]], jellyfish: [["drawn", 6, 0, 1, 1]],
  coral: [["drawn", 7, 0, 1, 1], ["drawn", 8, 0, 1, 1]], ticket_booth: [["drawn", 34, 0, 2, 2]], candy_stand: [["drawn", 40, 0, 2, 2], ["drawn", 36, 0, 2, 2], ["drawn", 38, 0, 2, 2]],
  ferris_wheel: [["drawn", 62, 0, 5, 5]], carousel: [["drawn", 56, 0, 4, 4]], coaster_car: [["drawn", 13, 0, 1, 1]],
  sunflower: [["farm", 11, 6, 1, 1]],
  whiteboard: [["drawn", 89, 0, 2, 1]],  school_desk: [["drawn", 91, 0, 1, 1]],  lab_bench: [["drawn", 92, 0, 2, 1]],  microscope: [["drawn", 94, 0, 1, 1]],  computer: [["drawn", 95, 0, 1, 1]],  cubicle: [["drawn", 96, 0, 2, 2]],  water_cooler: [["drawn", 98, 0, 1, 2]],  printer: [["drawn", 99, 0, 1, 1]],  lockers: [["drawn", 100, 0, 2, 2]],  bunk_bed: [["drawn", 102, 0, 2, 2]],  kitchenette: [["drawn", 104, 0, 2, 1]],  server_rack: [["drawn", 106, 0, 1, 2]],
 // Crops and robots as they are now (produce.png): the ripe plants of the harvest; robots of the fifty.
 crops: [["produce", 7, 2, 1, 1], ["produce", 1, 2, 1, 1], ["produce", 1, 9, 1, 1], ["produce", 1, 5, 1, 1], ["produce", 1, 6, 1, 1], ["produce", 1, 3, 1, 1], ["produce", 1, 7, 1, 1], ["produce", 1, 1, 1, 1]],
  robot: [["produce", 0, 13, 1, 1], ["produce", 4, 13, 1, 1], ["produce", 8, 13, 1, 1], ["produce", 0, 14, 1, 1], ["produce", 4, 14, 1, 1], ["produce", 8, 14, 1, 1], ["produce", 0, 15, 1, 1], ["produce", 4, 15, 1, 1], ["produce", 8, 15, 1, 1], ["produce", 0, 16, 1, 1], ["produce", 4, 16, 1, 1], ["produce", 8, 16, 1, 1], ["produce", 0, 17, 1, 1]],
  // Outdoors (agent/playplaces.py): a fountain, a lounger, a parasol, a statue, a lamp post, a hedge, a flowerbed.
  fountain: [["city", 26, 4, 3, 3]], lounger: [["rpg", 18, 4, 1, 1]], parasol: [["city", 34, 14, 1, 1], ["city", 35, 14, 1, 1]],
  statue: [["rpg", 50, 10, 1, 2]], lamp_post: [["rpg", 15, 7, 1, 1]], hedge: [["rpg", 21, 9, 1, 1], ["rpg", 19, 9, 1, 1]],
  flowerbed: [["rpg", 29, 9, 1, 1], ["rpg", 31, 9, 1, 1], ["rpg", 30, 9, 1, 1]],
};
for (const [kind, looks] of Object.entries(PLAY_LOOKS)) if (looks[0]) PLAY_ITEMS[kind] = looks[0];
PLAY_ITEMS.rug = null;
for (const kind of ["statue_of", "banner", "poster", "pixel_art", "pixel_art_large", "wall_art"]) PLAY_ITEMS[kind] = null;
const PLAY_RUG_INKS = [["#9b3b2e", "#e9c38a"], ["#2f6b5a", "#e8dcb5"], ["#3a4f8f", "#e6d9a8"], ["#7b4a8c", "#f0d8a0"],
                       ["#b8742c", "#f6e7c1"], ["#5b6b2e", "#efe0b0"]];
const PLAY_SIZES = Object.fromEntries(Object.entries(PLAY_ITEMS).map(([k, v]) => [k, v ? [v[3], v[4]] : [2, 2]]));
// A progress widget and a great piece: their sizes their own (playItemSize) - these only if none is given.
Object.assign(PLAY_SIZES, { widget: [2, 2], piece: [3, 3], keepsake: [1, 1] });   // a keepsake: its own "w" and "h"
/* MADE TO HANG (agent/playworld.py; the user, 2026-11-19: "现在为什么还是大量用灯笼这个挂件"): drawn here - a chandelier,
   a hanging plant, a wind chime, a birdcage, a mobile, a hanging cloth. */
const PLAY_HANGINGS = {
  chandelier: [2, 1], hanging_plant: [1, 1], wind_chime: [1, 1], birdcage: [1, 1], mobile: [1, 1], hanging_cloth: [1, 2],
  crystal_chandelier: [2, 2], pumpkin_lantern: [1, 1],
};
Object.assign(PLAY_SIZES, PLAY_HANGINGS);
/* A THEME'S THING TO HANG (play/hangings.json): its cord, its shape in its colour, its glow if it has one. */
function playThemeHangingDraw(c, look, x, y) {
  const tall = ["lantern", "banner", "net"].includes(look.shape), H = tall ? 32 : 16, cx = x + 8, top = y + 3;
  const colour = /^#[0-9a-f]{6}$/i.test(look.colour || "") ? look.colour : "#c9a227";
  c.save();
  if (look.glow) { c.fillStyle = look.glow; c.globalAlpha = 0.25; c.beginPath(); c.arc(cx, y + H * 0.6, 9, 0, Math.PI * 2); c.fill(); c.globalAlpha = 1; }
  c.strokeStyle = "#4a3424"; c.lineWidth = 1; c.beginPath(); c.moveTo(cx, y); c.lineTo(cx, top); c.stroke();
  c.fillStyle = colour; c.strokeStyle = "rgba(0, 0, 0, 0.45)";
  const path = (pts) => { c.beginPath(); pts.forEach(([px, py], i) => (i ? c.lineTo(x + px, y + py) : c.moveTo(x + px, y + py))); c.closePath(); c.fill(); c.stroke(); };
  const ball = (px, py, r, fill = colour) => { c.fillStyle = fill; c.beginPath(); c.arc(x + px, y + py, r, 0, Math.PI * 2); c.fill(); c.stroke(); };
  const s = look.shape;
  if (s === "ball") ball(8, 9, 4.5);
  else if (s === "lantern") { c.fillRect(x + 4, top + 3, 8, H - 12); c.strokeRect(x + 4.5, top + 3.5, 7, H - 13); c.fillStyle = "#3a2a1a"; c.fillRect(x + 5, top + 1, 6, 2); c.fillRect(x + 5, top + H - 9, 6, 2); if (look.glow) { c.fillStyle = look.glow; c.fillRect(x + 6, top + 6, 4, H - 18); } }
  else if (s === "star") path([[8, 3], [9.8, 7.5], [14.5, 7.8], [10.8, 10.8], [12, 15], [8, 12.6], [4, 15], [5.2, 10.8], [1.5, 7.8], [6.2, 7.5]]);
  else if (s === "heart") { c.beginPath(); c.moveTo(x + 8, y + 14); c.bezierCurveTo(x + 1, y + 9, x + 3, y + 3, x + 8, y + 6.5); c.bezierCurveTo(x + 13, y + 3, x + 15, y + 9, x + 8, y + 14); c.fill(); c.stroke(); }
  else if (s === "bell") { c.beginPath(); c.moveTo(x + 3, y + 13); c.quadraticCurveTo(x + 4, y + 4, x + 8, y + 4); c.quadraticCurveTo(x + 12, y + 4, x + 13, y + 13); c.closePath(); c.fill(); c.stroke(); if (look.glow) ball(8, 13, 1.6, look.glow); }
  else if (s === "cage") { c.strokeStyle = colour; for (const px of [4, 8, 12]) { c.beginPath(); c.moveTo(x + px, y + 5); c.lineTo(x + px, y + 14); c.stroke(); } c.beginPath(); c.arc(x + 8, y + 9, 5, Math.PI, 0); c.stroke(); c.fillStyle = colour; c.fillRect(x + 3, y + 14, 10, 1.5); }
  else if (s === "ring") { c.strokeStyle = colour; c.lineWidth = 2.2; c.beginPath(); c.arc(x + 8, y + 9.5, 5, 0, Math.PI * 2); c.stroke(); if (look.glow) { c.strokeStyle = look.glow; c.lineWidth = 0.8; c.stroke(); } }
  else if (s === "drop" || s === "crystal") path(s === "drop" ? [[8, 4], [11.5, 10], [8, 15], [4.5, 10]] : [[8, 3], [11, 7], [10, 14], [6, 14], [5, 7]]);
  else if (s === "flags") { c.strokeStyle = "#4a3424"; c.beginPath(); c.moveTo(x, y + 4); c.quadraticCurveTo(x + 8, y + 8, x + 16, y + 4); c.stroke(); const cs = [colour, "#f2c230", "#3a6ea5", "#3a9a6a"]; [1, 5, 9, 13].forEach((px, k) => { c.fillStyle = cs[k % 4]; c.beginPath(); c.moveTo(x + px, y + 5 + (k % 2)); c.lineTo(x + px + 3, y + 5 + (k % 2)); c.lineTo(x + px + 1.5, y + 10); c.fill(); }); }
  else if (s === "bulb") { c.fillStyle = "#3a3a40"; c.fillRect(x + 6, top, 4, 3); ball(8, 9, 3.5, look.glow || colour); }
  else if (s === "skull") { ball(8, 8.5, 4.5, colour); c.fillStyle = "#2a2a2a"; c.fillRect(x + 5.5, y + 7, 2, 2); c.fillRect(x + 8.5, y + 7, 2, 2); c.fillRect(x + 7, y + 11, 2, 2); }
  else if (s === "bat") path([[8, 7], [10, 5], [11, 7], [15, 6], [13, 10], [10, 9], [8, 12], [6, 9], [3, 10], [1, 6], [5, 7], [6, 5]]);
  else if (s === "planet") { ball(8, 9, 4); c.strokeStyle = "#e8e0cc"; c.beginPath(); c.ellipse(x + 8, y + 9, 7, 2, -0.3, 0, Math.PI * 2); c.stroke(); }
  else if (s === "fish") { c.beginPath(); c.ellipse(x + 7, y + 9, 4.5, 2.8, 0, 0, Math.PI * 2); c.fill(); c.stroke(); path([[11, 9], [15, 6], [15, 12]]); }
  else if (s === "leaf") { for (const [px, py] of [[4, 6], [8, 9], [12, 6], [6, 12], [10, 13]]) { c.fillStyle = colour; c.beginPath(); c.ellipse(x + px, y + py, 2.6, 1.5, 0.6, 0, Math.PI * 2); c.fill(); } }
  else if (s === "paper") { c.beginPath(); c.ellipse(x + 8, y + 9.5, 5, 5.5, 0, 0, Math.PI * 2); c.fill(); c.stroke(); c.strokeStyle = "rgba(0, 0, 0, 0.2)"; for (const dy of [-2.5, 0, 2.5]) { c.beginPath(); c.moveTo(x + 3.5, y + 9.5 + dy); c.lineTo(x + 12.5, y + 9.5 + dy); c.stroke(); } }
  else if (s === "pot") { c.fillRect(x + 4, y + 8, 8, 5); c.strokeRect(x + 4.5, y + 8.5, 7, 4); for (const [px, py] of [[4, 8], [8, 6], [12, 8], [6, 14], [11, 14]]) { c.fillStyle = "#4f8a2f"; c.beginPath(); c.arc(x + px, y + py, 2, 0, Math.PI * 2); c.fill(); } }
  else if (s === "net") { c.strokeStyle = colour; for (let k = 2; k <= 14; k += 3) { c.beginPath(); c.moveTo(x + k, y + 3); c.lineTo(x + 8, y + H - 4); c.stroke(); } for (let k = 8; k < H - 4; k += 5) { c.beginPath(); c.moveTo(x + 3, y + k); c.lineTo(x + 13, y + k); c.stroke(); } }
  else if (s === "gear") { c.beginPath(); for (let k = 0; k < 16; k += 1) { const a = k * Math.PI / 8, r = k % 2 ? 4 : 5.5; c.lineTo(x + 8 + Math.cos(a) * r, y + 9.5 + Math.sin(a) * r); } c.closePath(); c.fill(); c.stroke(); ball(8, 9.5, 1.5, "#3a3a40"); }
  else if (s === "drone") { c.fillRect(x + 5, y + 8, 6, 3); c.strokeStyle = "#3a3a40"; c.beginPath(); c.moveTo(x + 1, y + 7); c.lineTo(x + 6, y + 7); c.moveTo(x + 10, y + 7); c.lineTo(x + 15, y + 7); c.stroke(); if (look.glow) ball(8, 12.5, 1.2, look.glow); }
  else if (s === "cloud") { for (const [px, py, r] of [[5, 10, 3], [8, 8, 4], [11.5, 10, 3]]) ball(px, py, r); }
  else if (s === "feather") { c.beginPath(); c.ellipse(x + 8, y + 9.5, 2.2, 5.5, 0.4, 0, Math.PI * 2); c.fill(); c.stroke(); }
  else if (s === "snowflake") { c.strokeStyle = colour; c.lineWidth = 1.3; for (let k = 0; k < 3; k += 1) { const a = k * Math.PI / 3; c.beginPath(); c.moveTo(x + 8 - Math.cos(a) * 5, y + 9.5 - Math.sin(a) * 5); c.lineTo(x + 8 + Math.cos(a) * 5, y + 9.5 + Math.sin(a) * 5); c.stroke(); } }
  else if (s === "moon") { ball(8, 9.5, 5); c.fillStyle = "rgba(20, 20, 40, 0.85)"; c.beginPath(); c.arc(x + 10.5, y + 8, 4.2, 0, Math.PI * 2); c.fill(); }
  else if (s === "shell") { c.beginPath(); c.moveTo(x + 3, y + 13); c.quadraticCurveTo(x + 8, y + 2, x + 13, y + 13); c.closePath(); c.fill(); c.stroke(); }
  else if (s === "mushroom") { c.beginPath(); c.arc(x + 8, y + 10, 5, Math.PI, 0); c.fill(); c.stroke(); c.fillStyle = "#f7f4ec"; c.fillRect(x + 7, y + 10, 2, 4); }
  else if (s === "book") { c.fillRect(x + 3, y + 6, 10, 7); c.strokeRect(x + 3.5, y + 6.5, 9, 6); c.fillStyle = "#f7f4ec"; c.fillRect(x + 8, y + 6.5, 0.8, 6); }
  else if (s === "candle") { for (const px of [4, 8, 12]) { c.fillStyle = colour; c.fillRect(x + px - 1, y + 7 + (px % 3), 2, 6); c.fillStyle = look.glow || "#ffd88a"; c.beginPath(); c.arc(x + px, y + 6 + (px % 3), 1.2, 0, Math.PI * 2); c.fill(); } }
  else if (s === "banner") { c.fillRect(x + 3, top + 1, 10, H - 9); c.strokeRect(x + 3.5, top + 1.5, 9, H - 10); c.beginPath(); c.moveTo(x + 3, top + H - 8); c.lineTo(x + 8, top + H - 5); c.lineTo(x + 13, top + H - 8); c.fill(); if (look.glow) { c.fillStyle = look.glow; c.fillRect(x + 5, top + 5, 6, 2); } }
  else ball(8, 9, 4);
  c.restore();
}
function playHangingDraw(c, kind, x, y) {
  const T = 16;
  const line = (x0, y0, x1, y1, colour, width = 1) => { c.strokeStyle = colour; c.lineWidth = width; c.beginPath(); c.moveTo(x + x0, y + y0); c.lineTo(x + x1, y + y1); c.stroke(); };
  const dot = (px, py, r, colour) => { c.fillStyle = colour; c.beginPath(); c.arc(x + px, y + py, r, 0, Math.PI * 2); c.fill(); };
  if (kind === "chandelier") {
    line(T, 0, T, 5, "#6b5a3a");
    c.fillStyle = "#c9a227"; c.fillRect(x + 6, y + 5, 2 * T - 12, 3);
    for (const px of [7, 12, 16, 20, 25]) { line(px, 8, px, 11, "#c9a227"); dot(px, 6 + 7, 1.6, "#fff4c2"); }
    c.fillStyle = "rgba(255, 240, 190, 0.25)"; c.beginPath(); c.arc(x + T, y + 11, 10, 0, Math.PI * 2); c.fill();
  } else if (kind === "hanging_plant") {
    line(8, 0, 4, 7, "#6b5a3a"); line(8, 0, 12, 7, "#6b5a3a");
    c.fillStyle = "#a0662f"; c.fillRect(x + 4, y + 7, 8, 4);
    for (const [px, py] of [[4, 11], [7, 13], [10, 12], [12, 14], [6, 15]]) dot(px, py, 2, "#4f8a2f");
  } else if (kind === "wind_chime") {
    line(8, 0, 8, 3, "#6b5a3a"); c.fillStyle = "#8b5a2b"; c.fillRect(x + 3, y + 3, 10, 2);
    for (const [px, len] of [[4, 7], [6, 9], [8, 11], [10, 9], [12, 7]]) line(px, 5, px, 5 + len, "#c8ccd2", 1.4);
  } else if (kind === "birdcage") {
    line(8, 0, 8, 3, "#6b5a3a");
    c.strokeStyle = "#c9a227"; c.lineWidth = 1;
    c.beginPath(); c.arc(x + 8, y + 9, 5, Math.PI, 0); c.lineTo(x + 13, y + 15); c.lineTo(x + 3, y + 15); c.closePath(); c.stroke();
    for (const px of [5, 8, 11]) line(px, 5, px, 15, "#c9a227");
    dot(8, 11, 2, "#f2c230");
  } else if (kind === "mobile") {
    line(8, 0, 8, 4, "#6b5a3a"); line(2, 4, 14, 4, "#6b5a3a");
    for (const [px, colour] of [[2, "#d94a3a"], [8, "#3a6ea5"], [14, "#f2c230"]]) { line(px, 4, px, 9, "#6b5a3a"); dot(px, 11, 2.2, colour); }
  } else if (kind === "crystal_chandelier") {
    // A CRYSTAL CHANDELIER (the user: "水晶吊灯"): tiers of gilt arms, drops of glass catching the light, a glow round it.
    c.fillStyle = "rgba(255, 245, 210, 0.22)"; c.beginPath(); c.arc(x + T, y + 14, 15, 0, Math.PI * 2); c.fill();
    line(T, 0, T, 4, "#8a7440");
    for (const [w, yy] of [[10, 6], [16, 12], [22, 18]]) {
      c.fillStyle = "#d4b24a"; c.fillRect(x + T - w / 2, y + yy, w, 2);
      for (let k = 0; k <= w; k += 3) {
        const px = T - w / 2 + k;
        line(px, yy + 2, px, yy + 5, "rgba(220, 240, 255, 0.9)");
        dot(px, yy + 6, 1.3, k % 6 ? "#e8f6ff" : "#bfe3ff");
      }
      for (let k = 0; k <= w; k += w / 2) dot(T - w / 2 + k, yy - 1, 1.2, "#fff6c8");   // its candles
    }
    dot(T, 28, 2.2, "#dff2ff");
  } else if (kind === "pumpkin_lantern") {
    // A PUMPKIN LANTERN (the user: "南瓜灯"), hung on a cord: its ribbed shell, its carved face lit from inside.
    line(8, 0, 8, 4, "#4a3424");
    c.fillStyle = "#e07b1f"; c.beginPath(); c.ellipse(x + 8, y + 10, 6.5, 5.5, 0, 0, Math.PI * 2); c.fill();
    c.strokeStyle = "#b35a10"; c.lineWidth = 1;
    for (const dx of [-3, 0, 3]) { c.beginPath(); c.ellipse(x + 8 + dx, y + 10, 2.2, 5.2, 0, 0, Math.PI * 2); c.stroke(); }
    c.fillStyle = "#4f6b2a"; c.fillRect(x + 7, y + 3.5, 2, 2);
    c.fillStyle = "#ffd85a";
    c.beginPath(); c.moveTo(x + 4.5, y + 9); c.lineTo(x + 6.5, y + 7.5); c.lineTo(x + 7, y + 9.5); c.fill();
    c.beginPath(); c.moveTo(x + 11.5, y + 9); c.lineTo(x + 9.5, y + 7.5); c.lineTo(x + 9, y + 9.5); c.fill();
    c.fillRect(x + 5, y + 12, 6, 1.6);
    c.fillStyle = "rgba(255, 200, 80, 0.2)"; c.beginPath(); c.arc(x + 8, y + 10, 9, 0, Math.PI * 2); c.fill();
  } else if (kind === "hanging_cloth") {
    line(2, 1, 14, 1, "#6b5a3a", 2);
    c.fillStyle = "#8e3b46"; c.fillRect(x + 3, y + 2, 10, 2 * T - 6);
    c.fillStyle = "#d9b44a"; c.fillRect(x + 3, y + 8, 10, 2); c.fillRect(x + 3, y + 2 * T - 10, 10, 2);
    c.beginPath(); c.moveTo(x + 3, y + 2 * T - 4); c.lineTo(x + 8, y + 2 * T - 1); c.lineTo(x + 13, y + 2 * T - 4); c.fillStyle = "#8e3b46"; c.fill();
  }
}
PLAY_SIZES.paint = [1, 1];                     // a tile of a picture laid in things
PLAY_SIZES.frame = [2, 2];
PLAY_SIZES.rug = [3, 2];
Object.assign(PLAY_SIZES, { statue_of: [1, 2], banner: [1, 2], poster: [2, 2], pixel_art: [1, 1], pixel_art_large: [2, 2], wall_art: [2, 1],
                            pixel_art_huge: [4, 4], pixel_art_wide: [6, 3] });
const PLAY_UNDER_KINDS = new Set(["rug", "parasol", "flowerbed", "paint"]);       // walked over (a rug drawn first)
/* THE AGENT IS THE WATERMELON (the user, 2026-11-17: "logo就不在显示在屏幕上，但是会显示在游戏视图里（主角的avatar, 有行走动画
   什么的)"): scripts/play_watermelon.py - a row each way it faces, four frames of a step; while the view is open the
   avatar is off the screen (ui/desktop.py avatar_in_play). */
const PLAY_ME_ROWS = { down: 0, left: 1, right: 2, up: 3 };
const PLAY_STEPS_A_SECOND = 7;
const PLAY_RUN = 1.9;                    // how much faster, running
const PLAY_DUST_MS = 450;
const PLAY_WALL_KINDS = new Set(["frame", "window", "mirror", "wall_torch", "painting", "map", "tapestry", "portrait",
                                 "wall_shelf", "shield", "banner", "poster", "wall_art"]);
const PLAY_FLOORS = { home: "wood", study: "stone", library: "wood", screening: "stone", cafe: "tiles", studio: "wood",
                      station: "tiles", garden: "grass", park: "grass", pool: "paving", courtyard: "cobble", terrace: "bridge",
                      lake: "grass", waterfall: "rock", plaza: "paving", grove: "grass2", meadow: "grass", mountain: "grass2",
                      volcano: "rock", peak: "grass2", aquarium: "tiles", classroom: "wood", lab: "tiles", office: "tiles",
                      apartment: "wood", lecture_hall: "wood", estate: "grass", sea_tunnel: "water", roller_coaster: "grass",
                      cemetery: "grass2", greenhouse: "grass", funfair: "paving" };
/* OPEN PLACES, no walls (agent/playplaces.py OUTDOOR): their edge, and a pool's water in its middle. */
const PLAY_OUTDOOR = { terminal: "paving", civic: "paving", garden: "flowers", park: "grass2", pool: "paving", courtyard: "paving", terrace: "paving",
                       lake: "grass2", waterfall: "rock2", plaza: "cobble", grove: "grass", meadow: "grass2", mountain: "grass2",
                       volcano: "rock2", peak: "grass2", sea_tunnel: "water", roller_coaster: "grass2", cemetery: "dirt2", estate: "grass2",
                       funfair: "cobble" };
/* A building's style: its walls' material and its floor (agent/playplaces.py STYLES); unset, its region's. */
const PLAY_STYLES = { cottage: ["timber", "wood"], classic: ["sandstone", "wood"], modern: ["stone", "tiles"],
                      rustic: ["timber", "wood"], zen: ["timber", "stone"], industrial: ["stone", "stone"],
                      mansion: ["marble", "tiles"], toy: ["marble", "tiles"], magic: ["marble", "stone"],
                      futuristic: ["stone", "tiles"], ruins: ["sandstone", "stone"], sky: ["marble", "tiles"],
                      haunted: ["timber", "wood"], skyscraper: ["stone", "tiles"], office: ["stone", "tiles"],
                      apartment: ["sandstone", "wood"], school: ["sandstone", "wood"], laboratory: ["stone", "tiles"] };
/* A toy house's walls bright as a toy's; a magic one's violet (the user, 2026-11-17: "玩具城风格，魔法风格"). */
const PLAY_STYLE_WALLS = { skyscraper: [70, 110, 160, 0.45], office: [90, 120, 150, 0.4], apartment: [180, 120, 90, 0.35],
                           school: [190, 80, 60, 0.4], laboratory: [230, 236, 240, 0.5], haunted: [58, 40, 78, 0.55], toy: [232, 72, 85, 0.45], magic: [128, 82, 214, 0.45], futuristic: [70, 200, 225, 0.42],
                           ruins: [120, 108, 88, 0.38], sky: [236, 246, 255, 0.45] };
const PLAY_CELL = [18, 15];

const play = {
  on: false, sheets: {}, world: null, map: null, chunks: new Map(), pictures: new Map(), keys: new Set(),
  me: { x: 0, y: 0, facing: "down", step: 0, jump: 0 }, said: null, running: false, dust: [], leaves: [], touched: null, camera: { x: 0, y: 0 }, zone: null, banner: null, near: null,
  frame: 0, last: 0, scale: 3, zoom: 0, el: null, canvas: null, ctx: null,
};
/* ZOOMED IN AND OUT (the user, 2026-11-17: "你那个游戏界面也要能放大缩小"): the wheel, + and -, 0 back - the world alone, in
   whole steps of its pixels (crisp at each); the panel's own zoom untouched. Kept for the next time. */
const PLAY_ZOOM_KEY = "playZoom";
const PLAY_ZOOM_MOST = 4;
// FARTHER OUT (the user, 2026-11-20: "视野最大值调大 ... 可以很方便的看更大的景"): past a tile's own 16 pixels, three steps
// more - a half, a quarter, an eighth; from a quarter out the land drawn from the map's own picture of the world
// (PLAY_MINI_PX a tile), not block by block.
const PLAY_ZOOM_FAR = 3;
const PLAY_ZOOM_ON_OPEN = 1;
const PLAY_WHERE_KEY = "playWhere";
/* A NEW WORLD OPENS CLOSE, AND ONE SEES NO FARTHER THAN IT IS DRAWN (the user, 2026-11-23: "为什么我一开始的view就可以很大，
   这是个新世界，一开始我的view应该是很小的"): the zoom is kept with the world it was kept for (its "born") - another
   world opens at PLAY_ZOOM_ON_OPEN, the kept one let go (one kept before this, a bare number, let go too). And how far
   out one may look follows what is drawn so far (playDrawnBox): out only to the first step whose view holds all of it -
   a house and a little land round it, little more than that; farther as the world grows, PLAY_ZOOM_FAR past a tile's
   own at most. Zooming in as before. */
const PLAY_ZOOM_ROOM = { closed: 2, open: 6 };    // tiles round what is drawn: the house alone; a land's ground round its places
function playZoomKept(born) {
  let kept = null;
  try { kept = JSON.parse(localStorage.getItem(PLAY_ZOOM_KEY) || "null"); } catch (_err) { kept = null; }
  return kept && typeof kept === "object" && born && kept.born === born && Number.isFinite(kept.zoom) ? kept.zoom : PLAY_ZOOM_ON_OPEN;
}
function playZoomKeep() {
  try {
    localStorage.setItem(PLAY_ZOOM_KEY, JSON.stringify({ zoom: play.zoom, born: (play.world && play.world.born) || "" }));
  } catch (_err) { /* this time only */ }
}
/* What is drawn of the world laid (its places, its landmarks' squares, its roads), with the ground round it: [x0, y0,
   x1, y1] in tiles - once for each laid world. The house alone: the house and a tile or two. */
function playDrawnBox(map) {
  if (!map) return null;
  if (map.drawnBox !== undefined) return map.drawnBox;
  let box = null;
  const add = (x0, y0, x1, y1) => {
    box = box ? [Math.min(box[0], x0), Math.min(box[1], y0), Math.max(box[2], x1), Math.max(box[3], y1)] : [x0, y0, x1, y1];
  };
  for (const one of map.zones || []) if (one.rect) add(...one.rect);
  if (!map.closed) {
    for (const one of map.landmarks || []) if (one.square) add(...one.square);
    for (const key of (map.paths ? map.paths.keys() : [])) { const [x, y] = key.split(",").map(Number); add(x, y, x + 1, y + 1); }
  }
  if (box) {
    const room = map.closed ? PLAY_ZOOM_ROOM.closed : PLAY_ZOOM_ROOM.open;
    box = [box[0] - room, box[1] - room, box[2] + room, box[3] + room];
  }
  map.drawnBox = box;
  return box;
}
/* The farthest zoom out: the first step out from a tile's own (0) whose view, `width` x `height` pixels, holds the
   drawn box whole - never past PLAY_ZOOM_FAR, never nearer than 0. Nothing drawn: as far as ever. */
function playZoomFarthest(base, width, height, box) {
  const floor = 1 - base - PLAY_ZOOM_FAR;
  if (!box) return floor;
  const wide = box[2] - box[0], tall = box[3] - box[1];
  for (let z = 0; z > floor; z -= 1) {
    const whole = base + z, scale = whole >= 1 ? whole : Math.pow(2, whole - 1);
    if (width / (PLAY_TILE * scale) >= wide && height / (PLAY_TILE * scale) >= tall) return z;
  }
  return floor;
}

/* Where the walker is, kept - while it walks (now and then), and when the view shuts or is hidden. */
function playKeepWhere() {
  if (!play.world) return;
  try {
    localStorage.setItem(PLAY_WHERE_KEY, JSON.stringify({ born: play.world.born, x: +play.me.x.toFixed(2),
                                                          y: +play.me.y.toFixed(2), facing: play.me.facing, area: play.area }));
  } catch (_err) { /* this time only */ }
  playExploredKeep();
}

/* THE FOG OF WHAT IS NOT EXPLORED YET - BY CODE, AS IN HEROES OF MIGHT AND MAGIC (the user, 2026-12-15: "把user还没有走过的
   路（比如刚生成出来的路）标注出来" - then "能不能类似英雄无敌的阴影的样子，探到就显示并且保持显示"). Every tile within
   PLAY_SIGHT of the walker - on foot or riding, never only looked at on the map - is explored and stays so; the rest of
   the land lies under a dark fog, its edge soft (playFogDraw; on the map, playMiniDraw). A road grown where no one went
   is under it till it is walked to. Kept in this browser for this world, each area its own - a bit a tile, a block of
   PLAY_CHUNK x PLAY_CHUNK at a time; another world, all fog again. */
const PLAY_FOG_KEY = "playExplored";
const PLAY_SIGHT = 6;                          // tiles seen round the walker, a circle
// WHOLLY BLACK, nothing of the land under it seen (the user, 2026-12-16: "没探过的地方小地图和大地图都是全黑的（和英雄无敌的
// 迷雾一模一样）" - "我说的是完全全黑"); its edge still soft.
const PLAY_FOG_RGB = [0, 0, 0], PLAY_FOG_ALPHA = 1;
const PLAY_FOG_BYTES = (PLAY_CHUNK * PLAY_CHUNK) / 8;
function playExplored() {
  if (!play.world || !play.map) return null;
  const born = play.world.born, area = play.area;
  if (play.explored && play.explored.born === born && play.explored.area === area) return play.explored;
  const blocks = new Map();
  try {
    const kept = JSON.parse(localStorage.getItem(PLAY_FOG_KEY) || "null");
    const mine = kept && kept.born === born && kept.areas && kept.areas[area];
    for (const [key, text] of Object.entries(mine || {})) {
      const raw = atob(String(text || ""));
      if (raw.length !== PLAY_FOG_BYTES) continue;
      blocks.set(key, Uint8Array.from(raw, (ch) => ch.charCodeAt(0)));
    }
  } catch (_err) { /* all fog */ }
  play.explored = { born, area, blocks, at: "", dirty: false, version: 1, changed: performance.now() };
  return play.explored;
}
function playIsExplored(explored, x, y) {
  const cx = Math.floor(x / PLAY_CHUNK), cy = Math.floor(y / PLAY_CHUNK);
  const bits = explored.blocks.get(`${cx},${cy}`);
  if (!bits) return false;
  const i = (y - cy * PLAY_CHUNK) * PLAY_CHUNK + (x - cx * PLAY_CHUNK);
  return (bits[i >> 3] & (1 << (i & 7))) !== 0;
}
/* What is round the walker, explored - each frame, only when it has come to another tile. */
function playExploreNote() {
  const explored = playExplored();
  if (!explored) return;
  const tx = Math.floor(play.me.x), ty = Math.floor(play.me.y);
  const at = `${tx},${ty}`;
  if (explored.at === at) return;
  explored.at = at;
  let grew = false;
  for (let dy = -PLAY_SIGHT; dy <= PLAY_SIGHT; dy += 1) {
    for (let dx = -PLAY_SIGHT; dx <= PLAY_SIGHT; dx += 1) {
      if (dx * dx + dy * dy > PLAY_SIGHT * PLAY_SIGHT + PLAY_SIGHT) continue;
      const x = tx + dx, y = ty + dy, cx = Math.floor(x / PLAY_CHUNK), cy = Math.floor(y / PLAY_CHUNK);
      const key = `${cx},${cy}`;
      let bits = explored.blocks.get(key);
      if (!bits) { bits = new Uint8Array(PLAY_FOG_BYTES); explored.blocks.set(key, bits); }
      const i = (y - cy * PLAY_CHUNK) * PLAY_CHUNK + (x - cx * PLAY_CHUNK);
      if (!(bits[i >> 3] & (1 << (i & 7)))) { bits[i >> 3] |= 1 << (i & 7); grew = true; }
    }
  }
  if (grew) { explored.dirty = true; explored.version += 1; explored.changed = performance.now(); }
}
function playExploredKeep() {
  const explored = play.explored;
  if (!explored || !explored.dirty) return;
  try {
    let kept = JSON.parse(localStorage.getItem(PLAY_FOG_KEY) || "null");
    if (!kept || kept.born !== explored.born || typeof kept.areas !== "object" || !kept.areas) kept = { born: explored.born, areas: {} };
    const mine = {};
    for (const [key, bits] of explored.blocks) mine[key] = btoa(String.fromCharCode(...bits));
    kept.areas[explored.area] = mine;
    localStorage.setItem(PLAY_FOG_KEY, JSON.stringify(kept));
    explored.dirty = false;
  } catch (_err) { /* kept the next time */ }
}
/* A picture of the fog over tiles x0..x0+cols-1, y0..y0+rows-1: a pixel a tile, dark where not explored - drawn large
   and smoothed, its edge falls soft over a tile. */
function playFogPicture(explored, x0, y0, cols, rows, canvas) {
  canvas = canvas || document.createElement("canvas");
  if (canvas.width !== cols || canvas.height !== rows) { canvas.width = cols; canvas.height = rows; }
  const c = canvas.getContext("2d");
  const image = c.createImageData(cols, rows), data = image.data;
  const alpha = Math.round(PLAY_FOG_ALPHA * 255);
  for (let r = 0; r < rows; r += 1) {
    for (let q = 0; q < cols; q += 1) {
      if (playIsExplored(explored, x0 + q, y0 + r)) continue;
      const p = (r * cols + q) * 4;
      data[p] = PLAY_FOG_RGB[0]; data[p + 1] = PLAY_FOG_RGB[1]; data[p + 2] = PLAY_FOG_RGB[2]; data[p + 3] = alpha;
    }
  }
  c.putImageData(image, 0, 0);
  return canvas;
}
/* In the view: the fog over what is in sight, its picture made again only when the view has moved a tile or more was
   explored. */
function playFogDraw(size) {
  const explored = playExplored();
  if (!explored) return;
  const { ctx, canvas, camera } = play;
  // FAR OUT, THE MAP'S OWN PICTURE OF THE FOG (playFogMap), the whole world's - not a view's worth made again each tile.
  const whole = size < PLAY_TILE * 0.5 && play.miniBase && play.miniBase.tiles ? playFogMap(play.miniBase) : null;
  if (whole) {
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(whole.canvas, Math.round(play.miniBase.left * size - camera.x), Math.round(play.miniBase.top * size - camera.y),
                  whole.cols * size, whole.rows * size);
    ctx.imageSmoothingEnabled = false;
    return;
  }
  const x0 = Math.floor(camera.x / size) - 1, y0 = Math.floor(camera.y / size) - 1;
  const cols = Math.ceil(canvas.width / size) + 3, rows = Math.ceil(canvas.height / size) + 3;
  const key = `${x0},${y0},${cols},${rows},${explored.version},${explored.born},${explored.area}`;
  let fog = play.fogView;
  if (!fog || fog.key !== key) {
    fog = play.fogView = { key, canvas: playFogPicture(explored, x0, y0, cols, rows, fog && fog.canvas) };
  }
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(fog.canvas, Math.round(x0 * size - camera.x), Math.round(y0 * size - camera.y), cols * size, rows * size);
  ctx.imageSmoothingEnabled = false;
}
/* On the map: the fog over the whole of its world, made again when more was explored (at most every
   PLAY_FOG_MAP_MS) or the map was drawn again. */
const PLAY_FOG_MAP_MS = 500;
function playFogMap(base) {
  const explored = playExplored();
  if (!explored || !base || !base.tiles) return null;
  const cols = Math.round(base.tiles.width / PLAY_MINI_PX), rows = Math.round(base.tiles.height / PLAY_MINI_PX);
  let mine = play.fogMap;
  const stale = !mine || mine.base !== base || mine.explored !== explored
    || (mine.version !== explored.version && performance.now() - mine.made > PLAY_FOG_MAP_MS);
  if (stale) {
    mine = play.fogMap = { base, explored, version: explored.version, made: performance.now(), cols, rows,
                           canvas: playFogPicture(explored, base.left, base.top, cols, rows, mine && mine.canvas) };
  }
  return mine;
}
/* THE KEEPSAKES NOT LOOKED AT YET, MARKED TOO (the user, 2026-12-15: "包括还没有看过的纪念品也要标出来"): one is looked at
   once its card has been shown (playCard - the walker came to it); till then a mint mark bobs over it in the view and it
   is a dot on the map - where it is explored (playExplored): under the fog nothing shows. Kept in this browser for
   this world. */
const PLAY_SEEN_KEY = "playKeepsakesSeen";
const PLAY_UNSEEN_MINT = [124, 240, 176];     // its mark: a mint the map's yellow view and blue portals are not
function playKeepsakesSeen() {
  if (!play.world) return null;
  const born = play.world.born;
  if (play.keepsakesSeen && play.keepsakesSeen.born === born) return play.keepsakesSeen.ids;
  let ids = new Set();
  try {
    const kept = JSON.parse(localStorage.getItem(PLAY_SEEN_KEY) || "null");
    if (kept && kept.born === born && Array.isArray(kept.ids)) ids = new Set(kept.ids.map(String));
  } catch (_err) { /* none looked at yet */ }
  play.keepsakesSeen = { born, ids };
  return ids;
}
function playKeepsakeSeen(item) {
  const ids = playKeepsakesSeen();
  if (!ids || !item || !item.keepsake || item.id === undefined || ids.has(String(item.id))) return;
  ids.add(String(item.id));
  try { localStorage.setItem(PLAY_SEEN_KEY, JSON.stringify({ born: play.world.born, ids: [...ids] })); } catch (_err) { /* this time only */ }
}
function playKeepsakesUnseen() {
  const ids = playKeepsakesSeen();
  return ids ? playKeepsakeList().filter((one) => one.id !== undefined && !ids.has(String(one.id))) : [];
}
/* In the view: over each keepsake not looked at, a mint diamond bobbing. */
function playUnseenDraw(size) {
  const list = playKeepsakesUnseen();
  if (!list.length) return;
  const { ctx, canvas } = play;
  const t = performance.now() / 1000, still = playKeepsakeStill();
  const r = Math.max(3, size * 0.22);
  for (const item of list) {
    const w = Math.max(1, item.w || 1);
    const up = item.kind === "piece" ? Math.min(Math.max(1, item.h || 1) + 2, 4) : 0;
    const x = (item.x + w / 2) * size - play.camera.x;
    const y = (item.y - up) * size - play.camera.y - size * 0.55 - (still ? 0 : Math.sin(t * 3 + item.x) * size * 0.12);
    if (x < -size || x > canvas.width + size || y < -size || y > canvas.height + size) continue;
    ctx.beginPath();
    ctx.moveTo(x, y - r); ctx.lineTo(x + r * 0.75, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r * 0.75, y); ctx.closePath();
    ctx.fillStyle = `rgb(${PLAY_UNSEEN_MINT.join(", ")})`; ctx.fill();
    ctx.lineWidth = Math.max(1, size / 16); ctx.strokeStyle = "rgba(20, 60, 40, 0.85)"; ctx.stroke();
  }
}

/* -- the view, opened and shut ---------------------------------------------------------------------------------- */
function playEl() {
  if (play.el) return play.el;
  const box = document.createElement("section");
  box.id = "side-play";
  box.className = "side-play";
  box.hidden = true;
  box.setAttribute("aria-label", "Play");
  box.innerHTML = `<canvas class="side-play-canvas" tabindex="0" data-play-label="Your world - walk with the arrow keys" aria-label="${escapeHtml(playWords("Your world - walk with the arrow keys"))}"></canvas>
    <p class="side-play-hint" data-play-say="Arrow keys to walk, WASD to look around, Shift to run, Space to jump, E to look, Q for the next thing, M for the map">${escapeHtml(playWords("Arrow keys to walk, WASD to look around, Shift to run, Space to jump, E to look, Q for the next thing, M for the map"))}</p>
    <p class="side-play-off" hidden data-play-say="Your world is not growing - switched off in Settings > Usage > Play.">${
      (typeof gotoLinkify === "function" ? gotoLinkify : (html) => html)(escapeHtml(playWords("Your world is not growing - switched off in Settings > Usage > Play.")))}</p>
    <div class="side-play-corner"><p class="side-play-growing" hidden></p>
    <canvas class="side-play-mini" width="336" height="256" data-play-label="Map of your world" aria-label="${escapeHtml(playWords("Map of your world"))}"
      data-play-title="Map of your world - press or drag to look there, an arrow key to come back; press twice to make it larger or smaller" title="${escapeHtml(playWords("Map of your world - press or drag to look there, an arrow key to come back; press twice to make it larger or smaller"))}"></canvas></div>
    <div class="side-play-card" hidden></div>
    <div class="side-play-zoom"><button type="button" data-play-map data-play-label="Map (M)" aria-label="${escapeHtml(playWords("Map (M)"))}"
      title="${escapeHtml(playWords("Map (M)"))}">▦</button><button type="button" data-play-unstuck data-play-label="Go to the middle of the view" aria-label="${escapeHtml(playWords("Go to the middle of the view"))}"
      title="${escapeHtml(playWords("Go to the middle of the view"))}">⤨</button><button type="button" data-play-sound data-play-label="Sound" aria-label="${escapeHtml(playWords("Sound"))}"
      title="${escapeHtml(playWords("Sound"))}">♪</button><button type="button" data-play-mute data-play-label="Mute" aria-label="${escapeHtml(playWords("Mute"))}"
      aria-pressed="false" title="${escapeHtml(playWords("Mute"))}">🔊</button><button type="button" data-play-pause hidden data-play-label="Pause drawing"
      aria-pressed="false" aria-label="${escapeHtml(playWords("Pause drawing"))}" title="${escapeHtml(playWords("Pause drawing"))}">⏸</button><button type="button" data-play-language data-play-label="Language of the world" aria-label="${escapeHtml(playWords("Language of the world"))}"
      title="${escapeHtml(playWords("Language of the world"))}">${escapeHtml((PLAY_LANGUAGES.find(([code]) => code === playLanguage()) || PLAY_LANGUAGES[0])[1])}</button><button type="button" data-play-power data-play-label="Turn Play off - nothing loaded, nothing drawn"
      aria-label="${escapeHtml(playWords("Turn Play off - nothing loaded, nothing drawn"))}" title="${escapeHtml(playWords("Turn Play off - nothing loaded, nothing drawn"))}">⏻</button></div>`;
  document.body.appendChild(box);
  play.el = box;
  if (typeof playSoundMuteShown === "function") playSoundMuteShown();
  playPaused();                                // the debugger's pause: shown only where there is one
  play.canvas = box.querySelector("canvas");
  play.ctx = play.canvas.getContext("2d");
  play.mini = box.querySelector(".side-play-mini");
  try { play.mini.hidden = localStorage.getItem("playMini") === "off"; } catch (_err) { /* shown */ }
  // A PRESS LOOKS THERE (the user, 2026-11-18: "你现在小地图允许我用鼠标点，view会跳到我小地图上看的那个位置（所以我的小地图
  // 上面移动可以看全景）。然后我操作上下左右的时候又跳回agent视角"): pressed, or dragged over, the view goes where it points;
  // a step brings it back to the walker. Pressed twice, larger or smaller - never hidden (2026-11-17: "现在小地图怎么一点
  // 就没有了"); the map button in the corner, or M, hides and shows it.
  let looking = false;
  // THE LEFT BUTTON ALONE (the user, 2026-11-19: "在play的小地图上，点击鼠标中键之后就变成可以移动上下作用view了"): the
  // middle one started the browser's own scrolling, its release never came, and the view went on following the mouse.
  play.mini.addEventListener("mousedown", (event) => { if (event.button === 1) event.preventDefault(); });
  play.mini.addEventListener("auxclick", (event) => event.preventDefault());
  play.mini.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    looking = true; play.mini.setPointerCapture?.(event.pointerId); playMiniLook(event);
  });
  play.mini.addEventListener("pointermove", (event) => { if (looking && (event.buttons & 1)) playMiniLook(event); else looking = false; });
  play.mini.addEventListener("pointerup", () => { looking = false; play.canvas.focus({ preventScroll: true }); });
  play.mini.addEventListener("pointercancel", () => { looking = false; });
  play.mini.addEventListener("dblclick", () => playMiniLarger());
  try { play.mini.classList.toggle("large", localStorage.getItem("playMiniLarge") === "on"); } catch (_err) { /* small */ }
  new ResizeObserver(() => playFit()).observe(box);
  play.canvas.addEventListener("pointerdown", () => play.canvas.focus());
  play.canvas.addEventListener("blur", () => setTimeout(() => playNote(`the world lost the keys to ${playNoteKeys()}`), 0));
  play.zoom = PLAY_ZOOM_ON_OPEN;              // as kept for this world once it is loaded (playOpen, playZoomKept)
  box.querySelector(".side-play-zoom").addEventListener("click", (event) => {
    const step = event.target.closest && event.target.closest("[data-play-zoom]");
    if (step) playZoom(Number(step.dataset.playZoom));
    if (event.target.closest && event.target.closest("[data-play-sound]")) playSoundPanel(box);
    if (event.target.closest && event.target.closest("[data-play-mute]") && typeof playSoundMute === "function") playSoundMute();
    const pause = event.target.closest && event.target.closest("[data-play-pause]");
    if (pause) playPaused(pause.getAttribute("aria-pressed") !== "true");
    if (event.target.closest && event.target.closest("[data-play-language]")) playLanguagePanel(box);
    if (event.target.closest && event.target.closest("[data-play-unstuck]")) playUnstuck(true);
    if (event.target.closest && event.target.closest("[data-play-map]")) playMiniToggle();
    if (event.target.closest && event.target.closest("[data-play-power]")) playPowerSet(!playPowered());
  });
  // THE VIEW MOVED BY THE POINTER AT ITS EDGE (the user, 2026-11-21: "我的鼠标在play的时候，放在屏幕特别左边，右边，上边，下边会支持
  // 移动"; "按住shift移动加快"): within PLAY_EDGE_PAN_PX of a side, the view moves that way as W A S D move it (and faster
  // with Shift); away from the edges, or off the view, it stops.
  play.canvas.addEventListener("mousemove", (event) => {
    const rect = play.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left, y = event.clientY - rect.top, m = PLAY_EDGE_PAN_PX;
    const ways = new Set();
    if (x < m) ways.add("left"); else if (x > rect.width - m) ways.add("right");
    if (y < m) ways.add("up"); else if (y > rect.height - m) ways.add("down");
    play.edgePan = ways;
    // ITS POINTER AN ARROW THAT WAY (the user, 2026-11-21: "鼠标移动的时候，鼠标要变成箭头的形式"): n, s, e, w - or a corner's.
    const way = `${ways.has("up") ? "n" : ways.has("down") ? "s" : ""}${ways.has("left") ? "w" : ways.has("right") ? "e" : ""}`;
    play.canvas.style.cursor = way ? playEdgeCursor(way) : "";
    play.running = event.shiftKey || play.running;
    if (ways.size) {
      if (!play.lookAt) play.lookAt = [play.me.x, play.me.y];
      playRun();
    }
  });
  play.canvas.addEventListener("mouseleave", () => { play.edgePan = null; play.canvas.style.cursor = ""; });
  play.canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    event.stopPropagation();                   // the world's, not the panel's
    // ROUND THE POINTER, NOT THE MIDDLE (the user, 2026-11-21: "鼠标view放大的时候 ... 要改成以我鼠标为中心放大"): what is under
    // the pointer stays under it - the view then looks there (play.lookAt) till a step is taken, as WASD's look does.
    const rect = play.canvas.getBoundingClientRect();
    const ratio = rect.width ? play.canvas.width / rect.width : 1;
    const px = (event.clientX - rect.left) * ratio - play.canvas.width / 2;
    const py = (event.clientY - rect.top) * ratio - play.canvas.height / 2;
    const before = PLAY_TILE * play.scale, middle = play.lookAt || [play.me.x, play.me.y];
    const under = [middle[0] + px / before, middle[1] + py / before];
    playZoom(event.deltaY < 0 ? 1 : -1);
    const after = PLAY_TILE * play.scale;
    if (after !== before && Math.hypot(px, py) > 4 * ratio) {
      play.lookAt = [under[0] - px / after, under[1] - py / after];
      playDraw();
    }
  }, { passive: false });
  box.querySelector(".side-play-card").addEventListener("click", (event) => {
    const picture = event.target.closest && event.target.closest("img");
    if (picture && typeof sideLarger === "function") sideLarger(picture.src);
  });
  return box;
}

/* WHAT HAPPENED IN ITS FIRST SECONDS, TOLD TO THE AGENT'S LOG (the user, 2026-11-18: "刚刚又出现了，开始的时候play不能操控"
   - not seen where it was tried): when it opened and loaded, each key pressed - where the keys were, whether the
   panel had them at all, whether the walker moved - and any frame that failed; told once, ten seconds after it
   opened. Keys' names and focus only, nothing of what is in it. */
// WATCHED LONGER (the user, 2026-11-19: "又加载play卡住了"; "点一下 ... 好像没用，过了几秒才有用"): its first minute, not ten
// seconds - and what holds the page: each task of the page longer than PLAY_LONG_TASK_MS, the window's focus coming and
// going, each load of the world and how long it took, each frame slower than PLAY_SLOW_FRAME_MS.
const PLAY_WATCH_MS = 60000, PLAY_NOTES_MOST = 150, PLAY_LONG_TASK_MS = 200, PLAY_SLOW_FRAME_MS = 120;
const playFirst = { at: 0, sent: true, notes: [] };
function playNote(what) {
  if (playFirst.sent || playFirst.notes.length > PLAY_NOTES_MOST) return;
  playFirst.notes.push(`${Math.round(performance.now() - playFirst.at)}ms ${what}`);
}
function playNoteKeys() {
  const one = document.activeElement;
  return `${one ? one.tagName.toLowerCase() + (one.id ? "#" + one.id : "") + (one.className && typeof one.className === "string" ? "." + one.className.split(" ")[0] : "") : "none"} panel-has-keys=${document.hasFocus()}`;
}
function playNoteSend() {
  if (playFirst.sent) return;
  playFirst.sent = true;
  api.post("/api/play/note", { notes: playFirst.notes.slice(0, PLAY_NOTES_MOST) }).catch(() => {});
}
/* AFTER THE FIRST MINUTE, WHERE IT HELD (the user, 2026-11-21: "我现在在的这个位置还是会卡"): each task of the page longer
   than PLAY_LATER_TASK_MS and each frame slower than PLAY_SLOW_FRAME_MS, with where the walker stood, the zoom and how many
   vehicles were heard - kept a while and told at most every PLAY_LATER_EVERY_MS (debugger mode only, as the first seconds). */
const PLAY_LATER_TASK_MS = 250, PLAY_LATER_EVERY_MS = 30000, PLAY_LATER_MOST = 30;
const playLater = { notes: [], timer: 0 };
function playLaterNote(what) {
  if (!playFirst.sent || !play.on || play.off || playLater.notes.length >= PLAY_LATER_MOST) return;
  const heard = typeof playSound !== "undefined" && playSound.passing ? playSound.passing.size : 0;
  playLater.notes.push(`${new Date().toTimeString().slice(0, 8)} ${what}; walker ${play.me.x.toFixed(1)},${play.me.y.toFixed(1)}`
    + ` zoom ${Number(play.zoom || 1).toFixed(2)} vehicles heard ${heard}`);
  if (!playLater.timer) playLater.timer = setTimeout(playLaterSend, PLAY_LATER_EVERY_MS);
}
function playLaterSend() {
  playLater.timer = 0;
  const notes = playLater.notes.splice(0);
  if (notes.length) api.post("/api/play/note", { notes, later: true }).catch(() => {});
}
(function playWatchThePage() {
  try {
    new PerformanceObserver((list) => {
      for (const one of list.getEntries()) {
        if (one.duration >= PLAY_LONG_TASK_MS) playNote(`the page held ${Math.round(one.duration)}ms (from ${Math.round(one.startTime - playFirst.at)}ms)`);
        if (one.duration >= PLAY_LATER_TASK_MS) playLaterNote(`the page held ${Math.round(one.duration)}ms`);
      }
    }).observe({ type: "longtask", buffered: false });
  } catch (_err) { /* not in this browser */ }
  window.addEventListener("blur", () => playNote(`the window lost the keys; keys at ${playNoteKeys()}`));
  window.addEventListener("focus", () => playNote(`the window has the keys again; keys at ${playNoteKeys()}`));
})();

async function playOpen() {
  // THE CHAT'S "ASK ABOUT" PUT AWAY WITH THE CHAT (the user, 2026-11-19: "你现在chat的ask about 在切换进play之后还留在屏幕上"):
  // the button over what was picked, and the picking itself - the world over the chat now.
  document.querySelectorAll(".side-ask, #fu-pick").forEach((one) => one.remove());
  try { window.getSelection()?.removeAllRanges(); } catch (_err) { /* nothing picked */ }
  playFirst.at = performance.now();
  playFirst.sent = false;
  playFirst.notes = [];
  playNote(`opened; keys at ${playNoteKeys()}`);
  setTimeout(playNoteSend, PLAY_WATCH_MS);
  const box = playEl();
  playPlace();
  box.hidden = false;
  clearTimeout(play.letGoTimer);                    // opened again in time: kept as it was
  play.on = true;
  // SWITCHED OFF (the user, 2026-11-20: "play要有一个开关 ... 我可以把这个关掉，这样play就不加载，不占资源，我切换play panel就是
  // 全黑的"): the view dark - no world, no pictures, no sound, nothing drawn or moving - and its one button to turn it on.
  play.off = !playPowered();
  box.classList.toggle("off", play.off);
  // THE SAME BUTTON, IN ITS PLACE (the user, 2026-11-20: "你这个按钮和原来关机的放在一个位置不就行了"): off, the one thing
  // left on the dark is the switch where it always is - pressed, Play is on again.
  const power = box.querySelector("[data-play-power]");
  const said = playWords(play.off ? "Turn Play on" : "Turn Play off - nothing loaded, nothing drawn");
  power.title = said; power.setAttribute("aria-label", said); power.setAttribute("aria-pressed", String(!play.off));
  document.body.classList.add("side-playing");
  playPressed();
  if (play.off) { playNote("opened switched off: nothing loaded"); return; }
  if (!play.motionTimer) play.motionTimer = setTimeout(playMotionTick, 1000 / PLAY_MOTION_FPS);   // the land moving
  document.body.classList.add("side-playing");
  playPressed();
  playAvatarOff(true);
  // opened by a press: the page may make sound now. ITS OWN MOMENT (the user, 2026-11-24: "你现在的play还是一闪一闪的，你看看"
  // - the page held 1002 ms as Play opened): the sound's start (a new AudioContext, ~350-470 ms on Windows) in a task
  // of its own, not in the one that opens the view - pressed already, the page may still make sound then.
  setTimeout(playSoundStart, 0);
  play.canvas.focus({ preventScroll: true });  // the keys the world's at once, not the button's while it loads
  await playLoadSheets();
  await playLoadWorld();
  // AS IT WAS LEFT (the user, 2026-11-20: "你每次切换到play的时候，要保存上一次退出的view size"): the zoom it was closed
  // at, the walker in the middle; the first time ever, a close look (2026-11-17: "比较narrow的view").
  // A new world: a close look again (2026-11-23, playZoomKept).
  play.zoom = playZoomKept(play.world && play.world.born);
  playFit();
  playWhere();
  // NEVER OPENED BOXED IN (the user, 2026-11-18: "还是刚刚的问题，一开始不能移动"): a place grown full since it was left
  // may hold the walker where no step is free - moved, at once, to free ground near.
  if ([[0.35, 0], [-0.35, 0], [0, 0.35], [0, -0.35]].every(([dx, dy]) => playBlocked(play.me.x + dx, play.me.y + dy))) playUnstuck();
  playDraw();                                  // drawn again with its place known: its sky from the first look
  playSoundRoom(playMusicHeard());
  play.canvas.focus({ preventScroll: true });
  playNote(`loaded; walker ${play.me.x.toFixed(1)},${play.me.y.toFixed(1)} boxed=${[[0.35, 0], [-0.35, 0], [0, 0.35], [0, -0.35]]
    .every(([dx, dy]) => playBlocked(play.me.x + dx, play.me.y + dy))}; keys at ${playNoteKeys()}`);
  playRun();
}

const PLAY_POWER_KEY = "playPower";
function playPowered() {
  try { return localStorage.getItem(PLAY_POWER_KEY) !== "off"; } catch (_err) { return true; }
}
function playPowerSet(on) {
  try { localStorage.setItem(PLAY_POWER_KEY, on ? "on" : "off"); } catch (_err) { /* this time only */ }
  playPressed();
  const open = play.on;
  if (open) playClose();
  if (!on) playUnload();
  if (open) playOpen();
}
/* EVERYTHING PLAY HOLDS, LET GO (switched off): its world and map, the blocks laid and drawn, the map's pictures, the
   tiles and pictures made, its timers and sound - the page keeps nothing of it; turned on, all is loaded again. */
function playUnload() {
  // EVERY CACHE OF PICTURES (the user, 2026-11-23: the side panel at 2 GB after Play was shut - the great pieces', the
  // coasters' and the clouds' pictures, and the sky's small canvases, had been added after this list and were kept;
  // tests/test_play_layers.py holds every `play.X = play.X || new Map()` to being let go here).
  for (const held of [play.chunks, play.wallTiles, play.pictures, play.materialTiles, play.madeTiles, play.wallFaces,
                      play.fineThings, play.svgPieces, play.floorPixels, play.miniBase, play.miniBuilding,
                      play.pieces, play.coasters, play.cloudPictures, play.keepsakeSprites,
                      typeof playSky === "object" && playSky ? playSky.night : null,
                      typeof playSky === "object" && playSky ? playSky.weatherSmall : null,
                      typeof playSky === "object" && playSky ? playSky.nightSmall : null]) {
    try { playFree(held); } catch (_err) { /* let go all the same */ }
  }
  if (playKeepWorker) { try { playKeepWorker.terminate(); } catch (_err) { /* gone */ } }
  playKeepWorker = undefined;                              // started again when Play is
  playRouteMemo = null;
  play.svgPiecesWaiting = null; play.svgPieceIdle = false;
  playSoundStop();
  if (play.motionTimer) { clearTimeout(play.motionTimer); play.motionTimer = null; }
  play.keys.clear();
  play.map = null;
  play.world = null;
  play.lookAt = null;
  if (play.chunks) playChunksClear(false);         // the old pictures too
  if (play.wallTiles) play.wallTiles.clear();
  if (play.pictures && play.pictures.clear) play.pictures.clear();
  play.miniBase = null; play.miniBuilding = null; play.miniKept = null; play.miniKeptDirty = null;
  play.materialTiles = {}; play.madeTiles = {};
  // AND THE PICTURES MADE FOR IT (2026-11-20: after switching off, 98 pixel pictures, 34 great pieces and 31 wall faces
  // were still held - their pixels in the page's memory and the GPU's, never in the scripts' own count).
  // NONE OF THEM MADE ANOTHER KIND OF THING (the user, 2026-11-24: "为什么我现在关闭play的按钮，memory使用还是居高不下"):
  // one never made - `svgPieces` - became a plain object here, and Play opened again after its minute threw at the
  // first frame ("play.svgPieces is not iterable", playLetGoFar). Let go, it is made again as it was.
  for (const name of ["fineThings", "svgPieces", "wallFaces"]) {
    const kept = play[name];
    if (kept instanceof Map) kept.clear(); else play[name] = null;
  }
  play.miniWhole = null; play.signLifts = null; play.region = null; play.zone = null; play.near = null;
  if (play.floorPixels) play.floorPixels.clear();
  play.keepsakeList = null; play.keepsakeListOf = null;
  for (const name of ["pieces", "coasters", "cloudPictures", "chunkAsked", "svgPiecesWaiting", "keepsakeSprites"]) {
    if (play[name] instanceof Map) play[name].clear();
  }
  if (typeof playSky === "object" && playSky) {
    playSky.night = null;                            // the night's own canvas, as large as the view
    playSky.weatherSmall = null; playSky.nightSmall = null;
  }
  play.birds = []; play.critters = []; play.dust = [];
  if (play.canvas) { play.canvas.width = 1; play.canvas.height = 1; }
  if (play.mini) { play.mini.getContext("2d").clearRect(0, 0, play.mini.width, play.mini.height); }
  // AND WHAT IT IS DRAWN AND HEARD WITH (the user, 2026-11-24: "为什么我现在关闭play的按钮，memory使用还是居高不下"): the
  // tile sheets' pictures, the rooms' materials (asked for again when it opens: it had kept only that they were asked,
  // and opened again its rooms had no floors of their own), the sound's own context with every piece of music and
  // sound it had made ready (a tune decoded is tens of MB), and the store of blocks' open handle.
  play.sheets = {};
  play.materialsLoaded = null;
  playSoundLetGo();
  if (playChunkDbOpen) { playChunkDbOpen.then((db) => { try { if (db) db.close(); } catch (_err) { /* closed */ } }); playChunkDbOpen = null; }
}
/* THE SOUND LET GO OF WHOLE (playUnload): its context closed, its music and sounds made ready dropped, its timers ended -
   opened again, playSoundStart makes it all anew (play-sound.js, which asks for a context only when it has none). */
function playSoundLetGo() {
  if (typeof playSound !== "object" || !playSound) return;
  try { if (typeof playSoundStop === "function") playSoundStop(); } catch (_err) { /* stopped all the same */ }
  clearInterval(playSound.timer); clearTimeout(playSound.fireTimer); clearInterval(playSound.birds);
  const ctx = playSound.ctx;
  Object.assign(playSound, { ctx: null, out: null, music: null, effects: null, ambience: null, noise: null, musicIn: null,
                             beds: null, heard: null, tracks: null, sfx: null, trackNow: null, trackName: "", passing: null,
                             pending: null, timer: 0, fireTimer: 0, birds: 0 });
  if (ctx && typeof ctx.close === "function") ctx.close().catch(() => {});
}

function playClose() {
  playKeepWhere();
  playAvatarOff(false);
  playSoundStop();
  play.on = false;
  play.keys.clear();
  playPressed();
  if (play.el) play.el.hidden = true;
  document.body.classList.remove("side-playing");
  // SHUT, LET GO OF SOON (the user, 2026-11-20: "我现在把play关掉了，mem还是很高"): back within PLAY_KEPT_SHUT_MS, it is
  // as it was left; later, all it holds is let go (playUnload) - opened again, loaded again (a few seconds).
  clearTimeout(play.letGoTimer);
  play.letGoTimer = setTimeout(() => { if (!play.on) playUnload(); }, PLAY_KEPT_SHUT_MS);
}
// LET GO OF AT ONCE, NEARLY (the user, 2026-11-24: "为什么我现在关闭play的按钮，memory使用还是居高不下"): kept a minute, a
// Play just shut held all it had - ~500 MB of the GPU's and ~200 MB of the page's in a test - for that minute; now a
// moment only, for a press that opens it again at once. Opened later, it loads again (its blocks from the store).
const PLAY_KEPT_SHUT_MS = 3000;

/* The avatar off the screen while it walks here; back when the view shuts, or the panel is put away. */
function playAvatarOff(on) {
  if (play.avatarOff === on) return;
  play.avatarOff = on;
  api.post("/api/play/showing", { on }).catch(() => { play.avatarOff = !on; });
}
document.addEventListener("visibilitychange", () => {
  if (!play.on) return;
  if (document.hidden) playKeepWhere();
  playAvatarOff(!document.hidden);
  if (document.hidden) playSoundStop(); else { playSoundStart(); playSoundRoom(playMusicHeard()); }
});

/* ITS BUTTON BLUE WHILE IT IS OPEN, as Pin's while pinned (the user, 2026-11-17: "你选择play的时候，你要和pin的按钮一样，
   显示蓝色"): however it was opened or shut. */
function playPressed() {
  const button = document.getElementById("side-play-open");
  button?.setAttribute("aria-pressed", String(play.on));
  // ON OR OFF AT A GLANCE (the user, 2026-11-20: "这个play 的按钮要根据是否on /off 变色，让别人一看就知道是否on"): its
  // colour says whether Play is switched on (playPowerSet), whether or not it is open now.
  button?.setAttribute("data-power", playPowered() ? "on" : "off");
}
// Shown as the page opens - the page may be loaded already when this script is read.
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => { try { playPressed(); } catch (_err) { /* as before */ } });
else setTimeout(() => { try { playPressed(); } catch (_err) { /* as before */ } }, 0);

/* -- JUMPING AND LOOKING (the user, 2026-11-17: "你那个游戏空格是跳跃吧，增加点交互") ---------------------------------- */
const PLAY_JUMP_MS = 420;
function playJump() {
  if (playJumpHeight() > 0) return;
  play.me.jump = performance.now();
  playSoundHop();
  playRun();
}
function playJumpHeight() {
  const age = performance.now() - (play.me.jump || 0);
  return age >= 0 && age < PLAY_JUMP_MS ? Math.sin(Math.PI * age / PLAY_JUMP_MS) : 0;
}

/* E or Enter: the watermelon says what the thing near is to it - why it made it - in a bubble over its head, a word at a
   time; a picture's frame opens the picture large. Nothing near: what this room, or this land, is to it. */
const PLAY_SAY_MOST = 160;
function playPages(text, most) {
  const pages = [];
  let rest = String(text || "").trim();
  while (rest.length > most) {
    let cut = Math.max(rest.lastIndexOf(". ", most), rest.lastIndexOf("。", most), rest.lastIndexOf("！", most), rest.lastIndexOf("? ", most));
    if (cut < most * 0.4) cut = rest.lastIndexOf(" ", most);
    if (cut < most * 0.4) cut = most - 1;
    pages.push(rest.slice(0, cut + 1).trim());
    rest = rest.slice(cut + 1).trim();
  }
  if (rest) pages.push(rest);
  return pages;
}
function playSayPage(pages, page) {
  const more = page < pages.length - 1;
  const words = more ? `${pages[page]}  ▸ E` : pages[page];
  play.said = { text: words, pages, page, at: performance.now(), until: performance.now() + playSayFor(words) + (more ? 4000 : 0),
                x: play.me.x, y: play.me.y };
}
/* How long something said stays (the user, 2026-11-17: "E之后打开的look持续的时间太长了"): short, at most five seconds;
   gone at once if E is pressed again or the walker steps away. */
// Three seconds longer than it was (the user, 2026-11-17: "look agent 说的话（游戏里) 稍微多留3秒").
function playSayFor(text) { return Math.min(8000, 4200 + text.length * 35); }
function playLook() {
  if (typeof playAct === "function" && playAct()) { playDraw(); return; }   // done (play-act.js): sat, lit, cast, gone
  if (play.said && performance.now() < play.said.until) {
    const said = play.said;
    if (said.pages && said.page < said.pages.length - 1) { playSayPage(said.pages, said.page + 1); playRun(); return; }   // the next page
    play.said = null; playDraw(); return;                                                     // pressed again: gone
  }
  const near = play.near;
  if (near && !near.at && /book|shelf|desk|map|scroll/.test(near.kind)) playSfx("book-flip", 0.45);
  const place = play.zone || play.region;
  const sign = near && near.at ? (near.zone || near.region) : null;
  const text = sign ? (sign.why || near.name || "") : near ? (near.why || near.name || "") : (place && (place.why || place.name)) || "";
  if (!text) return;
  // PAGED, NEVER CUT (the user, 2026-11-18: "agent look还有省略内容，不要省略 ... 省略继续展开"): what is longer than a
  // bubble is said a page at a time; E turns to the next, after the last it is gone.
  const pages = playPages(text, PLAY_SAY_MOST);
  playSayPage(pages, 0);
  // IN THE LANGUAGE CHOSEN, AT ONCE (the user, 2026-11-19: "你play切换语言的时候，你look生成的话也要换语言"): looked at before
  // the rounds of translation reached it, it is put into it now - said again in it while it is still being looked at.
  const holder = sign || near || place;
  const key = holder && holder.id ? `${near && !sign ? "items" : holder.ox !== undefined ? "regions" : "zones"}:${holder.id}` : "";
  if (key && playNotIn(text, playLanguage())) {
    const shown = play.said;
    api.post("/api/play/translate", { key }).then((said) => {
      const words = (said && said.words) || {};
      for (const field of PLAY_WORDS) if (words[field]) holder[field] = words[field];
      const again = sign ? (sign.why || near.name || "") : near ? (near.why || near.name || "") : (holder.why || holder.name || "");
      if (again && again !== text && play.said === shown) { playSayPage(playPages(again, PLAY_SAY_MOST), 0); playRun(); }
    }).catch(() => {});
  }
  playSoundNear();
  playRun();
}

/* WORDS WHOLE ON A LINE (the user, 2026-11-18: "你现在英文显示怎么老把一个词拆成2行显示 在look的时候"): a line broken
   between words - Chinese between any two characters, as it is written - and a word longer than a whole line alone
   broken within it. Each line is the text's own run, so what is shown a letter at a time keeps its count. */
function playWrapped(ctx, text, most) {
  const parts = String(text).match(/[⺀-鿿豈-﫿＀-￯　-〿]|\s+|[^\s⺀-鿿豈-﫿＀-￯　-〿]+/g) || [];
  const lines = [];
  let line = "";
  const fits = (words) => ctx.measureText(words).width <= most;
  for (const part of parts) {
    if (fits(line + part.replace(/\s+$/, "")) || !line.trim()) {
      if (!fits(line + part) && !line.trim() && !/^\s+$/.test(part)) {
        for (const ch of part) {                       // a word longer than a line: broken within it
          if (!fits(line + ch) && line) { lines.push(line); line = ch; } else line += ch;
        }
      } else line += part;
    } else {
      lines.push(line);
      line = part;
    }
  }
  if (line) lines.push(line);
  return lines;
}

/* The bubble: white, a dark edge, its tail to the watermelon's head; the words wrapped to the view's width. */
function playSaidDraw(cx, top) {
  const said = play.said;
  if (!said) return;
  const now = performance.now();
  const away = said.x !== undefined && Math.hypot(play.me.x - said.x, play.me.y - said.y) > 1.5;
  if (now > said.until || away) { play.said = null; return; }
  const { ctx, canvas } = play;
  const shown = said.text.slice(0, Math.max(1, Math.floor((now - said.at) / 28)));     // a letter at a time
  const fontPx = Math.max(13, Math.round(play.scale * 4.2));
  ctx.save();
  ctx.font = `${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
  const most = Math.min(canvas.width * 0.8, fontPx * 18);
  const lines = playWrapped(ctx, said.text, most);   // wrapped as the whole will be, so it does not jump about
  const pad = Math.round(fontPx * 0.6), lineH = Math.round(fontPx * 1.35);
  const w = Math.max(...lines.map((one) => ctx.measureText(one).width)) + pad * 2, h = lines.length * lineH + pad * 2 - (lineH - fontPx);
  const x = Math.max(6, Math.min(canvas.width - w - 6, cx - w / 2)), y = Math.max(6, top - h - fontPx);
  ctx.fillStyle = "#fffdf6";
  ctx.strokeStyle = "#3b2414";
  ctx.lineWidth = Math.max(2, Math.round(play.scale * 0.7));
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, Math.round(fontPx * 0.5));
  ctx.moveTo(cx - fontPx * 0.4, y + h);
  ctx.lineTo(cx, y + h + fontPx * 0.7);
  ctx.lineTo(cx + fontPx * 0.4, y + h);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "#fffdf6";
  ctx.fillRect(cx - fontPx * 0.4 + ctx.lineWidth, y + h - ctx.lineWidth, fontPx * 0.8 - 2 * ctx.lineWidth, ctx.lineWidth * 1.5);
  ctx.fillStyle = "#3b2414";
  ctx.textBaseline = "top";
  let left = shown.length;
  lines.forEach((one, n) => {
    if (left <= 0) return;
    ctx.fillText(one.slice(0, left), x + pad, y + pad + n * lineH);
    left -= one.length;
  });
  ctx.restore();
}

/* UNSTUCK (the user, 2026-11-17: "为了防止再次卡住，要有防卡按钮"; "防止卡顿会随机刷新在比较附近的区域，而不是全地图随机"):
   a short way off, at random - the nearest ring round the walker (two tiles out, then three, up to six) that has a
   free spot, free all round so it is not another corner; one on a road first if that ring has one.
   THE BUTTON TAKES THE WALKER TO THE MIDDLE OF THE VIEW (the user, 2026-11-19: "stuck那个改成在view的中心（或者附近，
   如果中心不能站）刷新，这样我可以直接到任意地方"): where the view is - the walker, or wherever the minimap was pressed or
   dragged to - its middle if free, else the nearest free spot round it; the view then follows the walker again. */
const PLAY_UNSTUCK_RINGS = [2, 3, 4, 5, 6];
const PLAY_TO_VIEW_RINGS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 20, 24];
function playUnstuck(toView = false) {
  const map = play.map;
  if (!map) return;
  const middle = toView && play.lookAt ? play.lookAt : [play.me.x, play.me.y];
  const mx = Math.floor(middle[0]), my = Math.floor(middle[1]);
  let pool = [];
  for (const ring of toView ? PLAY_TO_VIEW_RINGS : PLAY_UNSTUCK_RINGS) {
    const free = [], roads = [];
    for (let dy = -ring; dy <= ring; dy += 1) {
      for (let dx = -ring; dx <= ring; dx += 1) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== ring) continue;
        const cx = mx + dx + 0.5, cy = my + dy + 0.6;
        if (playBlocked(cx, cy) || [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([ax, ay]) => playBlocked(cx + ax, cy + ay))) continue;
        free.push([cx, cy]);
        const [block, i] = playCell(map, mx + dx, my + dy);
        if (/^(road|dirt|cobble|bridge|asphalt|paving|pavement|caveSand)/.test(block.ground[i])) roads.push([cx, cy]);
      }
    }
    pool = roads.length ? roads : free;
    if (pool.length) break;
  }
  play.atEdge = false;
  if (!pool.length) return;
  const [x, y] = pool[Math.floor(Math.random() * pool.length)];
  if (toView) {
    play.sit = null;                           // up from any seat, and the view on the walker where it lands
    play.lookAt = null;
  }
  play.me.x = x;
  play.me.y = y;
  play.me.jump = performance.now();            // a hop to land
  playSoundHop();
  playWhere();
  playKeepWhere();
  playRun();
  playDraw();
}

function playToggle() {
  if (play.on) playClose(); else playOpen();
}

/* Under the panel's head, down to its foot - over the chat and its box. */
function playPlace() {
  const head = document.querySelector("#notes-page .notes-head");
  const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
  // NO STRIP OF THE CHAT SHOWING BETWEEN THE HEAD AND IT (the user, 2026-11-22: "这个似乎有个毛边是什么" - rounded, it sat a
  // pixel or two under the head and the chat's words showed through): down, and one pixel under the head.
  play.el.style.top = `${Math.max(0, Math.floor((head ? head.getBoundingClientRect().bottom : 0) / zoom) - 1)}px`;
}

function playZoom(step) {
  if (step === 0) play.zoom = 0; else play.zoom += step;
  playFit();
  playZoomKeep();                              // as far as it went (playFit holds it within the world drawn)
}

function playFit() {
  if (!play.canvas || play.el.hidden) return;
  const ratio = window.devicePixelRatio || 1;
  const box = play.canvas.getBoundingClientRect();
  play.canvas.width = Math.max(1, Math.round(box.width * ratio));
  play.canvas.height = Math.max(1, Math.round(box.height * ratio));
  // About fourteen tiles across at first, whole pixels each: crisp - then as zoomed.
  const base = Math.max(1, Math.round(play.canvas.width / (14 * PLAY_TILE)));
  play.zoom = Math.max(playZoomFarthest(base, play.canvas.width, play.canvas.height, playDrawnBox(play.map)),
                       Math.min(PLAY_ZOOM_MOST, play.zoom));
  const whole = base + play.zoom;
  play.scale = whole >= 1 ? whole : Math.pow(2, whole - 1);
  play.ctx.imageSmoothingEnabled = false;
  playDraw();
}

/* -- what it is made of ------------------------------------------------------------------------------------------ */
/* WHAT ROOMS ARE MADE OF (play/materials.json; agent/playmade.py): its floors' tiles drawn from their SVG into pixels
   (each 16 x 16, its colours brought to a palette of its own), its walls a wall set and a wash; the agent's own made
   floors beside them (said.made). Loaded with the sheets, so a room is laid in its own. */
let PLAY_ROOM_MATERIALS = { floors: {}, walls: {} };
function playMaterialTiles(floors, store = "materialTiles") {
  const tiles = play[store] = play[store] || {};
  for (const [name, one] of Object.entries(floors || {})) {
    if (!one || !one.svg || tiles[name]) continue;
    tiles[name] = "loading";
    play.tilesLoading = (play.tilesLoading || 0) + 1;
    playSvgImage(one.svg, (image) => {
      if (image) tiles[name] = playFinePixel(image, 16, 16, { outline: false, colours: 12 });
      else delete tiles[name];
      play.tilesLoading = Math.max(0, (play.tilesLoading || 1) - 1);
      if (!play.tilesLoading) playTilesLaidAgain();
    });
  }
  // (one that never answers: laid again all the same, a moment later)
  clearTimeout(play.tilesFallback);
  play.tilesFallback = setTimeout(() => { if (play.tilesLoading) { play.tilesLoading = 0; playTilesLaidAgain(); } }, 4000);
}
/* THE WORLD LAID AGAIN ONCE, WHEN THE MATERIALS' TILES ARE ALL IN (the user, 2026-11-19: "刚刚又卡了" - laid again for each
   of the 47 tiles as it came, about 300 ms each, the first seconds held again and again). */
function playTilesLaidAgain() {
  if (play.wallTiles) play.wallTiles.clear();
  if (play.chunks) playChunksClear();
  if (play.on) playDraw();
}
/* A room's floor as a piece of ground: a built-in one by its own name, any other "mat:" and its name. */
function playFloorPiece(name) {
  const one = (PLAY_ROOM_MATERIALS.floors || {})[name] || ((play.made && play.made.floors) || {})[name];
  if (!one) return "";
  return one.builtin || `mat:${name}`;
}
function playLoadSheets() {
  if (!play.materialsLoaded) {
    play.materialsLoaded = fetch("/play/materials.json").then((r) => (r.ok ? r.json() : {})).then((said) => {
      PLAY_ROOM_MATERIALS = { floors: (said && said.floors) || {}, walls: (said && said.walls) || {} };
      playMaterialTiles(PLAY_ROOM_MATERIALS.floors);
      playMaterialTiles(PLAY_ROOM_MATERIALS.walls, "wallFaces");     // each wall's own face (playWallTile)
    }).catch(() => {});
  }
  // EACH THEME'S THINGS TO HANG (play/hangings.json): their shapes and colours, drawn here (playThemeHangingDraw).
  if (!play.themeHangings) {
    play.themeHangings = {};
    fetch("/play/hangings.json").then((r) => (r.ok ? r.json() : {})).then((said) => {
      for (const ones of Object.values((said && said.hangings) || {})) {
        for (const [name, shape, colour, glow] of ones) {
          play.themeHangings[name] = { shape, colour, glow };
          PLAY_SIZES[name] = ["lantern", "banner", "net"].includes(shape) ? [1, 2] : [1, 1];
        }
      }
      if (play.chunks) playChunksClear();
      if (play.on) playDraw();
    }).catch(() => {});
  }
  return Promise.all([play.materialsLoaded, ...Object.entries(PLAY_SHEETS).map(([name, url]) => play.sheets[name] || new Promise((done) => {
    const one = new Image();
    one.onload = () => { play.sheets[name] = one; done(); };
    one.onerror = () => done();
    one.src = url;
  }))]);
}

/* IN THE LANGUAGE CHOSEN (the user, 2026-11-18: "你的play mode, 要给中英文都有，我可以在setting里选择dispay 中文或者英文";
   "让他做双语翻译"): each place, thing, land and project carries its words in both ("words": {"en": {...}, "zh": {...}},
   agent/playworld.py _translate); the world shown in the one chosen - what has no words of that language yet, as it
   was written. Chosen again in settings: the world shown again in it. */
const PLAY_WORDS = ["name", "why", "room_idea", "grounds_name", "summary", "floor_text", "card_title", "news_text",
                    "feeling", "to_them", "look", "task_note", "fun_fact", "task_title",
                    // A KEEPSAKE'S CARD (agent/playkeepsakes.py CARD_WORDS; 2026-11-24): its moment, its surprise, its design
                    "moment_what", "moment_project", "keepsake_idea", "surprise", "design_poem", "design_music", "design_painting", "design_how"];   // a land's feeling and its words to them; a card's lines (agent/playworld.py _words_of)
/* Whether words hold another language than the one shown (agent/playworld.py _not_in - the same test). */
function playNotIn(text, language) {
  const words = String(text || "");
  if (language !== "zh") return /[\u3400-\u9fff]/.test(words);
  // Mostly Chinese, a proper noun or two in it, is Chinese (as agent/playworld.py _not_in, 2026-11-20).
  if (!/[A-Za-z]{2,}/.test(words)) return false;
  const latin = (words.match(/[A-Za-z]+/g) || []).length, han = (words.match(/[\u4e00-\u9fff]/g) || []).length;
  return latin >= han || /[A-Za-z]+(?:[\s-]+[A-Za-z]+){2,}/.test(words);
}
function playLanguage() {
  // PLAY'S OWN (the user, 2026-11-19: "选语言的setting, 要放在play panel里（这个setting是只对play panel内生效的，即使display
  // languagde还是英文，play也可以选中文）"): as the world says it is shown (its "play_language", else the display's).
  if (play.language === "zh" || play.language === "en") return play.language;
  return /^zh/i.test(document.documentElement.lang || "") ? "zh" : "en";
}
/* THE PANEL'S LANGUAGE BUTTON (the user, 2026-11-19: "language那个符号应该是点一下出来一个panel, 显示当前语言是什么并且
   切换。那个符号显示的就是当前语言"): it shows the language the world is in now; pressed, a small panel says which it is
   and offers the others - the one chosen kept as Play's own setting, the world put into it as it is translated
   (agent/playworld.py translate_all), shown a batch at a time. */
const PLAY_LANGUAGES = [["en", "EN", "English"], ["zh", "中", "中文"]];
function playLanguagePanel(box) {
  const open = box.querySelector(".side-play-language");
  if (open) { open.remove(); return; }
  const now = playLanguage();
  const panel = document.createElement("div");
  panel.className = "side-play-language";
  // The one chosen ticked (the user, 2026-11-19: "在按钮上加上打勾(selected)来表示当前是什么").
  panel.setAttribute("aria-label", playWords("Language of the world"));
  panel.innerHTML = PLAY_LANGUAGES.map(([code, , name]) => `<button type="button" data-play-language-to="${code}"${code === now
    ? ' aria-pressed="true" disabled' : ""}><span class="side-play-tick" aria-hidden="true">${code === now ? "✓" : ""}</span>${escapeHtml(name)}</button>`).join("");
  panel.addEventListener("click", (event) => {
    const to = event.target.closest && event.target.closest("[data-play-language-to]");
    if (!to || to.disabled) return;
    panel.remove();
    playLanguageSwitch(to.dataset.playLanguageTo);
  });
  box.appendChild(panel);
}
async function playLanguageSwitch(next) {
  if (next !== "zh" && next !== "en") return;
  if (next === playLanguage()) return;
  play.language = next;
  playLanguageButton();
  try { await api.post("/api/settings", { values: { play_language: next } }); } catch (err) { toast(err.message, "error"); }
  await playWordsTable();
  playLoadWorld().then(playDraw);
}
function playLanguageButton() {
  const button = play.el && play.el.querySelector("[data-play-language]");
  if (button) button.textContent = (PLAY_LANGUAGES.find(([code]) => code === playLanguage()) || PLAY_LANGUAGES[0])[1];
  playRelabel();
}
/* ITS OWN BUTTONS AND HINTS IN ITS OWN LANGUAGE (the user, 2026-11-19: "你play翻译成中文之后，你的那些按钮(比如music) 也要
   变成中文"): each said again in Play's language - the page's own translation leaves the Play view to it (i18n.js). */
function playRelabel() {
  if (!play.el) return;
  for (const one of play.el.querySelectorAll("[data-play-label]")) {
    const said = playWords(one.dataset.playLabel);
    one.setAttribute("aria-label", said);
    if (one.hasAttribute("title")) one.setAttribute("title", playWords(one.dataset.playTitle || one.dataset.playLabel));
  }
  for (const one of play.el.querySelectorAll("[data-play-say]")) one.textContent = playWords(one.dataset.playSay);
  const open = play.el.querySelector(".side-play-sound");      // the sound panel, if open: said again
  if (open && typeof playSoundPanel === "function") { open.remove(); playSoundPanel(play.el); }
}
/* Its own words in Chinese when the page's are not (the display language another): the application's table, once. */
async function playWordsTable() {
  if (playLanguage() !== "zh" || play.wordsZh) return;
  try {
    const response = await fetch("/lang/zh.json", { headers: { Accept: "application/json" } });
    if (response.ok) play.wordsZh = await response.json();
  } catch (_err) { /* its words as written */ }
}
function playInLanguage(world, language) {
  const swap = (one) => {
    if (!one || !one.words) return;
    const said = one.words[language] || {};
    for (const field of PLAY_WORDS) if (said[field]) one[field] = said[field];
    if (said.idea && one.concept) one.concept.idea = said.idea;
    if (said.design && one.muse) one.muse.design = said.design;
  };
  for (const key of ["zones", "items", "regions", "projects"]) (world[key] || []).forEach(swap);
  ((world.transport || {}).lines || []).forEach(swap);   // the lines' names too
  return world;
}
let playLanguageWatch = null;
function playWatchLanguage() {
  if (playLanguageWatch || typeof MutationObserver !== "function") return;
  playLanguageWatch = new MutationObserver(() => { if (play.on && play.world) playLoadWorld().then(playDraw); });
  playLanguageWatch.observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
}
async function playLoadWorld() {
  playWatchLanguage();
  let said = null;
  try { said = await api.get("/api/play/world"); } catch (err) { toast(err.message, "error"); return; }
  const fresh = JSON.stringify(said.world);
  if (said.language === "zh" || said.language === "en") play.language = said.language;
  await playWordsTable();
  playLanguageButton();
  // WHAT IT IS DRAWN FROM, ALWAYS SAID (the user, 2026-11-17: "你的world 要显示，是基于截止到XX日期前的activity画的"):
  // the day the world is drawn up to - and that more is being added, while it is.
  play.upTo = String((said.world && said.world.caught_up) || "").slice(0, 10);
  // MORE COMING WHILE IT IS BEHIND (the user, 2026-11-19: "这个是停滞了吗，怎么没有adding more了"): growing now, or not yet
  // caught up - between two parts too - "adding more", and looked at again.
  play.growing = Boolean(said.growing || said.behind);
  // NOT ENOUGH TOKENS, SAID WHERE IT SAYS IT IS ADDING MORE - NOT AN ERROR (the user, 2026-11-22: "包括play什么的暂停，也要让
  // 他知道是token不够而不是没有subscription"): its calls held for the subscription's room, or a usage limit met
  // (agent/playworld.py held) - when it should come back, and looked at again each minute meanwhile.
  play.held = said.held && typeof said.held === "object" && Object.keys(said.held).length ? said.held : null;
  playStatus();
  play.el.querySelector(".side-play-off").hidden = said.grows !== false;
  if (play.growing || play.held) setTimeout(() => {
    if (!play.on) return;
    const began = performance.now();
    playLoadWorld().then(() => { playDraw(); playNote(`the world loaded again in ${Math.round(performance.now() - began)}ms`); });
  }, play.held ? 60000 : 8000);
  const language = playLanguage();
  if (play.world && play.worldText === fresh && play.worldLanguage === language) return;
  const first = !play.world, bornBefore = play.world && play.world.born;
  // the marks of what is laid and drawn now, under the world as it was - the same world grown, in the same words
  const carry = !first && said.world && said.world.born === bornBefore && play.worldLanguage === language
    ? playCarryMarks(play.map) : null;
  const areaBefore = play.area;
  play.world = playInLanguage(said.world, language);
  // THE AGENT'S MADE THINGS AND FLOORS (agent/playmade.py): each thing a kind of its size, drawn from its picture.
  play.made = said.made || { items: {}, floors: {}, walls: {} };
  for (const [name, one] of Object.entries(play.made.items || {})) if (Array.isArray(one.size)) PLAY_SIZES[name] = one.size;
  playMaterialTiles(play.made.floors);
  playMaterialTiles(play.made.walls, "wallFaces");
  play.worldText = fresh;
  play.worldLanguage = language;
  if (first) {                                 // the area the walker was left in, if the world has several
    try {
      const kept = JSON.parse(localStorage.getItem(PLAY_WHERE_KEY) || "null");
      if (kept && kept.born === play.world.born && kept.area) play.area = kept.area;
    } catch (_err) { /* the first area */ }
  }
  if (!playAreas(play.world).includes(play.area)) play.area = playAreaOf((play.world.regions || [])[0]);
  await playRouteMemoReady(play.area);                  // the ways found the last time this world was laid
  setTimeout(playChunkStorePrune, 20000);                 // the store of blocks kept within its most
  play.map = playLay(play.world, play.area);
  // what did not change kept as it is (playCarryOver): its ground laid, its clouds, its pictures (playChunksClear)
  const same = carry && play.area === areaBefore ? playCarryOver(carry, play.map) : null;
  setTimeout(playRouteMemoKeep, 4000);                    // kept once laid (and its lines found)
  setTimeout(playRouteMemoKeep, 30000);
  // The minimap drawn again for this world - out of sight, the one shown kept till the new one is whole; the first
  // time, as it comes.
  // THE MAP HIDDEN, ITS PICTURE KEPT TOO (the user, 2026-11-24: "现在play 移动屏幕还是会闪烁，而且走路也会一卡一卡的"): far
  // out the view is the map's picture - let go when the map was hidden (M), the next frame was the dark alone and the
  // land came back block by block, at each new part of the world (every few seconds while it grows). The same
  // world's, in the same area: drawn again out of sight too, the old one shown till then.
  const sameMap = play.miniBase && play.miniBase.area === play.area && bornBefore === play.world.born;
  if (play.miniBase && play.mini && (!play.mini.hidden || sameMap)) playMiniBase(true);
  else play.miniBase = null;
  play.zoneKinds = null;
  playChunksClear(bornBefore === play.world.born, same);  // the same world grown: its old pictures shown till drawn again
  // ANOTHER WORLD DRAWN WHILE IT IS OPEN (2026-11-23): a close look at it, as at a world opened new (playZoomKept).
  if (!first && bornBefore !== play.world.born) { play.zoom = PLAY_ZOOM_ON_OPEN; playFit(); playZoomKeep(); }
  if (first) {
    const home = play.map.zones.length ? play.map.zones[0].zone : play.world.zones[0];
    const at = playDoor(home);
    play.me.x = at[0] + 0.5;
    play.me.y = at[1] - 1.5;                 // just inside its door
    // WHERE IT WAS LEFT (the user, 2026-11-17: "每次重新打开agent, 要从上次退出的地方重生"): kept in this browser,
    // for this world - unless something stands there now.
    try {
      const kept = JSON.parse(localStorage.getItem(PLAY_WHERE_KEY) || "null");
      if (kept && kept.born === play.world.born && Number.isFinite(kept.x) && Number.isFinite(kept.y)
          && !playBlocked(kept.x, kept.y)) {
        play.me.x = kept.x;
        play.me.y = kept.y;
        play.me.facing = PLAY_ME_ROWS[kept.facing] !== undefined ? kept.facing : "down";
      }
    } catch (_err) { /* home's door, then */ }
    play.atEdge = false;
  }
}

/* -- the world laid into tiles ------------------------------------------------------------------------------------ */
function playDoor(zone) { return [zone.door || zone.x + 1 + Math.floor(zone.w / 2), zone.y + 3 + zone.h]; }
function playFloorOf(zone) {
  return PLAY_OUTDOOR[zone.kind] ? [zone.x, zone.y + 1, zone.w, zone.h] : [zone.x + 1, zone.y + 3, zone.w, zone.h];
}

/* playLay - the world laid into tiles, region by region: play-regions.js. */

/* -- drawn: blocks made once, kept --------------------------------------------------------------------------------- */
/* A WALL OF ITS OWN MATERIAL (the user, 2026-11-19: "房间的墙壁是不是只有土色和灰色，加多种形态，比如冰块，石块，木头"):
   "wallT~stone^ice" - the wall set's piece for its outline and its shading, its material's face (play/materials.json
   "svg") laid over it, the shading multiplied back in. Made once each; meanwhile the set's own. */
function playWallTile(piece) {
  play.wallTiles = play.wallTiles || new Map();
  if (play.wallTiles.has(piece)) return play.wallTiles.get(piece);
  const [base, face] = piece.split("^");
  const spec = playPieceSpec(base), sheet = spec && spec.length > 1 && play.sheets[spec[0]];
  if (!sheet) return null;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 16;
  const c = canvas.getContext("2d", PLAY_OFF_PAGE);
  const set = () => c.drawImage(sheet, spec[1] * 17, spec[2] * 17, 16, 16, 0, 0, 16, 16);
  set();
  const tex = (play.wallFaces || {})[face];
  if (!tex || tex === "loading") return canvas;           // not kept: made again once its face is drawn
  // its face's twin in the page's memory, as this tile is (playSoftOf) - not read back from the GPU
  c.globalCompositeOperation = "source-atop"; c.globalAlpha = 0.9; c.drawImage(playSoftOf(tex), 0, 0);
  c.globalCompositeOperation = "multiply"; c.globalAlpha = 0.45; set();
  c.globalCompositeOperation = "destination-in"; c.globalAlpha = 1; set();
  play.wallTiles.set(piece, canvas);
  return canvas;
}
function playTile(context, piece, x, y) {
  if (piece && piece.includes("^")) {                     // a wall of its own material
    const tile = playWallTile(piece);
    if (tile) context.drawImage(tile, x, y, 16, 16);
    return;
  }
  if (piece && piece.startsWith("mat:")) {                // a material's floor: its tile, else its colour meanwhile
    const tile = (play.materialTiles || {})[piece.slice(4)];
    if (tile && tile !== "loading") context.drawImage(tile, x, y, 16, 16);
    else { context.fillStyle = "#b9a58a"; context.fillRect(x, y, 16, 16); }
    return;
  }
  const spec = playPieceSpec(piece);
  if (spec && spec.length === 1) { context.fillStyle = spec[0]; context.fillRect(x, y, 16, 16); return; }
  const sheet = spec && play.sheets[spec[0]];
  if (!sheet) return;
  context.drawImage(sheet, spec[1] * 17, spec[2] * 17, 16, 16, x, y, 16, 16);
  if (piece.startsWith("waterFresh")) {                    // fresh water: a river's, a lake's - greener and clearer
    context.fillStyle = "rgba(70, 190, 150, 0.42)";
    context.fillRect(x, y, 16, 16);
  }
}

/* KEPT BY DISTANCE, NOT BY COUNT (the user, 2026-11-20: "4个都做"): when the view comes over another block, what lies
   more than PLAY_KEEP_RING blocks from it is let go of - its block pictures (freed at once), its laid blocks, and the
   great pieces' pictures not drawn for PLAY_PIECE_UNSEEN_MS. However large the world, Play holds what is about the
   view, and a block drawn at the other size than the view's now is let go of too. */
// a great piece's picture is small now (all of a world's 183, 8 MB): kept two minutes unseen, not made again and again
const PLAY_KEEP_RING = 2, PLAY_PIECE_UNSEEN_MS = 120000;
function playLetGoFar(c0, c1, r0, r1, half) {
  const bounds = `${c0},${c1},${r0},${r1},${half}`;
  if (play.keptBounds === bounds) return;
  play.keptBounds = bounds;
  const R = PLAY_KEEP_RING, out = (cx, cy, ring) => cx < c0 - ring || cx > c1 + ring || cy < r0 - ring || cy > r1 + ring;
  for (const key of [...play.chunks.keys()]) {
    const isHalf = key.endsWith("h"), [cx, cy] = key.replace("h", "").split(",").map(Number);
    if (isHalf !== half || out(cx, cy, R)) {
      playFree(play.chunks.get(key)); play.chunks.delete(key);
      if (play.chunkAsked) play.chunkAsked.delete(key);      // asked again from the store when it comes back
    }
  }
  for (const key of [...((play.chunksBefore && play.chunksBefore.keys()) || [])]) {   // the old pictures far off too
    const isHalf = key.endsWith("h"), [cx, cy] = key.replace("h", "").split(",").map(Number);
    if (isHalf !== half || out(cx, cy, R)) { playFree(play.chunksBefore.get(key)); play.chunksBefore.delete(key); }
  }
  if (play.chunksBefore && !play.chunksBefore.size) play.chunksBefore = null;
  if (play.map && play.map.laid) {
    const wx = Math.floor(play.me.x / PLAY_CHUNK), wy = Math.floor(play.me.y / PLAY_CHUNK);
    for (const key of [...play.map.laid.keys()]) {
      const [cx, cy] = key.split(",").map(Number);
      if (out(cx, cy, R + 1) && (Math.abs(cx - wx) > 1 || Math.abs(cy - wy) > 1)) play.map.laid.delete(key);   // the walker's kept
    }
  }
  if (play.svgPieces) {
    const now = performance.now();
    for (const [key, made] of [...play.svgPieces]) {
      if (made && now - (made.seenAt || 0) > PLAY_PIECE_UNSEEN_MS) { playFree(made); play.svgPieces.delete(key); }
    }
  }
}
/* WHETHER THEY ARE MOVING: a key held, the view moving, a ride. */
function playMoving() {
  return Boolean((play.keys && play.keys.size) || (play.pan && play.pan.size) || play.ride || playRunning);
}
/* WALKING SMOOTH, THE LAND IN SIGHT DRAWN ALL THE SAME (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的").
   Before (after "你现在还是跑步的时候屏幕会一闪一闪的" - land run into shown as the map's blur till each stop), a whole
   block was laid, or drawn, every 250 ms while moving: ~100-200 ms of the page's thread in one frame, four jerks a
   second. Now each is laid and painted in steps (play-regions.js playLaySteps, playChunkPaintSteps), a few
   milliseconds of each frame - PLAY_PREP_MOVING_MS while moving, PLAY_PREP_STILL_MS standing - and more while the page
   is idle between frames (requestIdleCallback), in this order (playPrepWanted): the walker's own block laid; the blocks
   in sight not drawn; the blocks in sight laid (its bushes, its water moving, its lamps); the walker's next block the
   way it goes; then PLAY_PREP_AHEAD rows of blocks past the edge it goes towards, drawn before they come into sight;
   standing, the ring round the view. Each asked of the store first (read off the page's thread). Zoomed out past a
   tile's own size, while moving, nothing in sight laid (2026-11-20: "view很大的时候（比如1/2的时候)，拖动还是卡"). */
const PLAY_PREP_MOVING_MS = 6, PLAY_PREP_STILL_MS = 12, PLAY_PREP_IDLE_MS = 8, PLAY_PREP_AHEAD = 2;
/* The way the view goes: the keys held, the view's W A S D, the pointer at an edge - else as the view moved since the
   last frame (a ride, a walk to a place). [dx, dy], each -1, 0 or 1. */
function playPrepWay() {
  const ways = new Set([...(play.keys || []), ...(play.pan || []), ...(play.edgePan || [])]);
  let dx = (ways.has("right") ? 1 : 0) - (ways.has("left") ? 1 : 0), dy = (ways.has("down") ? 1 : 0) - (ways.has("up") ? 1 : 0);
  const was = play.prepCamera, now = [play.camera.x, play.camera.y];
  play.prepCamera = now;
  if (!dx && !dy && was) { dx = Math.sign(Math.round(now[0] - was[0])); dy = Math.sign(Math.round(now[1] - was[1])); }
  return [dx, dy];
}
/* What is to be made ready, most wanted first: [cx, cy, drawn (its picture too, else laid only), urgent (in sight or
   under the walker: frames run on till it is done)]. */
function playPrepWanted(c0, c1, r0, r1, half, moving, far) {
  const out = [], had = new Set();
  const add = (cx, cy, draw, urgent) => {
    const key = `${cx},${cy},${draw ? 1 : 0}`;
    if (!had.has(key)) { had.add(key); out.push([cx, cy, draw, urgent]); }
  };
  const [mx, my] = (play.lookAt || [play.me.x, play.me.y]).map((v) => v / PLAY_CHUNK);
  const nearest = (list) => list.sort((p, q) => Math.hypot(p[0] + 0.5 - mx, p[1] + 0.5 - my) - Math.hypot(q[0] + 0.5 - mx, q[1] + 0.5 - my));
  const wx = Math.floor(play.me.x / PLAY_CHUNK), wy = Math.floor(play.me.y / PLAY_CHUNK);
  const [dx, dy] = playPrepWay();
  add(wx, wy, false, true);                                  // where the walker stands: its steps, laid
  const sight = [];
  for (let cy = r0; cy <= r1; cy += 1) for (let cx = c0; cx <= c1; cx += 1) sight.push([cx, cy]);
  nearest(sight);
  const drawn = !far && !(moving && half);                   // zoomed out and moving: what is in sight stands in
  if (drawn) {
    for (const [cx, cy] of sight) add(cx, cy, true, true);
    for (const [cx, cy] of sight) add(cx, cy, false, true);
  }
  if (dx || dy) add(wx + dx, wy + dy, false, false);        // the walker's next block, laid before it is walked into
  if (!drawn) return out;
  if (moving && !half && (dx || dy)) {
    // AHEAD: the rows of blocks past the edge it goes towards, the nearest first
    for (let k = 1; k <= PLAY_PREP_AHEAD; k += 1) {
      const ahead = [], col = dx > 0 ? c1 + k : c0 - k, row = dy > 0 ? r1 + k : r0 - k;
      if (dx) for (let cy = r0 - (dy < 0 ? k : 0); cy <= r1 + (dy > 0 ? k : 0); cy += 1) ahead.push([col, cy]);
      if (dy) for (let cx = c0 - (dx < 0 ? k : 0); cx <= c1 + (dx > 0 ? k : 0); cx += 1) ahead.push([cx, row]);
      for (const [cx, cy] of nearest(ahead)) add(cx, cy, true, false);
      if (k === 1) for (const [cx, cy] of ahead) add(cx, cy, false, false);
    }
  } else if (!moving) {
    // STANDING: the ring a block wide round the view (2026-11-20, "复用") - walked into, they are there
    const ring = [];
    for (let cy = r0 - 1; cy <= r1 + 1; cy += 1) {
      for (let cx = c0 - 1; cx <= c1 + 1; cx += 1) if (cx < c0 || cx > c1 || cy < r0 || cy > r1) ring.push([cx, cy]);
    }
    for (const [cx, cy] of nearest(ring)) add(cx, cy, true, false);
  }
  // last, the nine round the walker laid: what is heard (playHeard) from them
  for (let cy = wy - 1; cy <= wy + 1; cy += 1) for (let cx = wx - 1; cx <= wx + 1; cx += 1) add(cx, cy, false, false);
  return out;
}
/* The work of making ready, in `list`'s order, for `ms` at most: each block's picture asked of the store first, laid a
   little (playBlockSlice), painted a little (playChunkSlice). { spent, painted (pictures made whole), left (time ran
   out first), urgent (on one in sight or under the walker) }. */
function playPrepWork(list, half, ms) {
  // enough when the next step - as long as the longest so far - would run past `ms` (one step at the least)
  const start = performance.now();
  let last = start, longest = 0;
  const enough = () => {
    const now = performance.now();
    longest = Math.max(longest, now - last);
    last = now;
    return now - start + longest > ms;
  };
  const out = { spent: 0, painted: 0, left: false, urgent: false };
  const map = play.map;
  for (const [cx, cy, draw, urgent] of list) {
    if (!map || play.map !== map) break;
    const laid = map.laid.has(`${cx},${cy}`);
    if (draw) {
      if (play.chunks.has(playChunkKey(cx, cy, half))) continue;
      // FROM THE STORE FIRST (playChunkFromStore): drawn anew only when it has none; asked, it draws when read
      const state = playChunkFromStore(cx, cy, half);
      if (state !== "missing") continue;
    } else if (laid) continue;
    if (enough()) { out.left = true; out.urgent = urgent; break; }
    if (!laid && !playBlockSlice(map, cx, cy, enough)) { out.left = true; out.urgent = urgent; break; }
    if (!draw) continue;
    if (enough()) { out.left = true; out.urgent = urgent; break; }
    if (!playChunkSlice(cx, cy, half, enough)) { out.left = true; out.urgent = urgent; break; }
    out.painted += 1;
  }
  out.spent = performance.now() - start;
  return out;
}
/* This frame's share of the work (PLAY_PREP_MOVING_MS / PLAY_PREP_STILL_MS) - however many times the frame is drawn
   (a picture read from the store draws it again). */
function playPrepFrame(list, half, moving) {
  const now = performance.now(), budget = moving ? PLAY_PREP_MOVING_MS : PLAY_PREP_STILL_MS;
  if (!play.prepFrame || now - play.prepFrame.at > 16) play.prepFrame = { at: now, spent: 0 };
  const ms = budget - play.prepFrame.spent;
  if (ms <= 0.5) return { spent: 0, painted: 0, left: true, urgent: list.length > 0 && list[0][3] };
  const out = playPrepWork(list, half, ms);
  play.prepFrame.spent += out.spent;
  return out;
}
/* MORE WHILE THE PAGE IS IDLE: between frames, what the frames left (play.prepList), PLAY_PREP_IDLE_MS at a time; a
   picture made whole for the view drawn at once when nothing else draws it. */
function playPrepIdle() {
  if (play.prepIdle || typeof requestIdleCallback !== "function") return;
  play.prepIdle = true;
  requestIdleCallback((deadline) => {
    play.prepIdle = false;
    if (!play.on || play.off || !play.map || !play.prepList) return;
    const ms = deadline.didTimeout ? 3 : Math.min(PLAY_PREP_IDLE_MS, deadline.timeRemaining() - 1);
    if (ms < 2) { playPrepIdle(); return; }
    const done = playPrepWork(play.prepList, play.prepHalf, ms);
    if (done.painted && !playRunning) playDraw();           // shown now (and the rest asked again from there)
    else if (done.left) playPrepIdle();
  }, { timeout: 1000 });
}
function playChunkKey(cx, cy, half) { return half ? `${cx},${cy}h` : `${cx},${cy}`; }
/* The ways found the last time this world was laid in this area (play-regions.js playRoute), read before it is laid. */
const PLAY_ROUTES_VERSION = 1;
async function playRouteMemoReady(area) {
  const text = play.worldText || "";
  const key = `routes|${area}|${PLAY_ROUTES_VERSION}|${text.length}|${playMiniHash(text).toString(36)}`;
  if (playRouteMemo && playRouteMemo.key === key) return;
  playRouteMemo = { key, routes: new Map(), added: 0 };
  try {
    const db = await playChunkDb();
    if (!db) return;
    const said = await new Promise((done) => {
      const read = db.transaction("blocks").objectStore("blocks").get(key);
      read.onsuccess = () => done(read.result);
      read.onerror = () => done(null);
    });
    if (said && Array.isArray(said.routes) && playRouteMemo && playRouteMemo.key === key) playRouteMemo.routes = new Map(said.routes);
  } catch (_err) { /* searched again */ }
}
function playRouteMemoKeep() {
  const memo = playRouteMemo;
  if (!memo || !memo.added) return;
  memo.added = 0;
  playChunkDb().then((db) => {
    if (!db) return;
    try { db.transaction("blocks", "readwrite").objectStore("blocks").put({ routes: [...memo.routes] }, memo.key); } catch (_err) { /* not kept */ }
  });
}
/* All the blocks' pictures let go of - freed at once (a new world, new tiles, a picture come in). */
/* THE BLOCKS DRAWN AGAIN, THE OLD SHOWN TILL THEN (the user, 2026-11-23: "而且你现在play走路的时候屏幕一闪一闪的"): every
   block was let go at once each time something it shows came in - a floor's picture loaded (one at a time, in a new
   world many), the materials' tiles, the hangings, the world reloaded while it grows (every few seconds) - and while
   the walker walks none is laid, so each was the dark or the map's blurred picture of it till the walk stopped: the
   whole view blinking. Now the old pictures are kept aside (play.chunksBefore) and drawn where a block is not yet drawn
   again; each let go when its new one is there, or when it is far from the view. `keepShown` false (another area, Play
   let go of): all let go at once. */
// `same`: the blocks (cx,cy) whose marks did not change (playCarryOver) - their pictures stay as they are.
function playChunksClear(keepShown = true, same = null) {
  if (!play.chunks) return;
  const before = play.chunksBefore || new Map();
  for (const [key, one] of [...play.chunks]) {
    if (keepShown && same && same.has(key.replace("h", ""))) {
      if (before.has(key)) { playFree(before.get(key)); before.delete(key); }    // an older one of it, not needed
      continue;
    }
    play.chunks.delete(key);
    if (!keepShown) { playFree(one); continue; }
    if (before.has(key) && before.get(key) !== one) playFree(before.get(key));
    before.set(key, one);
  }
  if (!keepShown) { for (const one of before.values()) playFree(one); before.clear(); }
  play.chunksBefore = before.size ? before : null;
  if (play.chunkAsked) play.chunkAsked.clear();
  // the pictures half painted too (playChunkSlice): painted with what is let go of, or of another world
  if (play.painting) { for (const job of play.painting.values()) playFree(job.canvas); play.painting.clear(); }
}
/* WHAT DID NOT CHANGE, KEPT AS IT IS WHEN THE WORLD COMES AGAIN (the user, 2026-11-24: "你现在的play还是一闪一闪的，你看
   看"): a world that grows is sent again every few seconds, and each time every block was let go - its picture asked
   of the store again or painted anew, its ground laid anew (and till then no bush, no moving water, no lamp's light,
   no cloud of it), the night's dark made again as each came back: the view blinking at each new part of the world.
   Each block's mark (playMiniSig - what it is made of, as far as it reaches) is taken under the world as it was
   (playCarryMarks, before play.world changes), and after the new world is laid the blocks whose marks are the same
   keep their ground laid, their clouds and their pictures (playCarryOver, playChunksClear `same`); only the others
   are laid and drawn again, their old pictures shown till then. */
function playCarryMarks(map) {
  if (!map || !map.laid) return null;
  const keys = new Set(map.laid.keys());
  for (const key of play.chunks.keys()) keys.add(key.replace("h", ""));
  const marks = new Map();
  for (const key of keys) {
    const [cx, cy] = key.split(",").map(Number);
    if (Number.isFinite(cx) && Number.isFinite(cy)) marks.set(key, playMiniSig(map, cx, cy));
  }
  return { map, marks };
}
function playCarryOver(carry, next) {
  const same = new Set();
  if (!carry || !next || !next.laid) return same;
  const was = carry.map;
  // THE CLOUDS AS THEY WERE, EVERY BLOCK'S (far out they are drawn from these alone - all of them were gone till the
  // map was made again, the whole sky blinking at each new part of the world): a block laid again, or drawn again on
  // the map, puts its own in their place.
  if (was.cloudsSeen && was.cloudsSeen.size) next.cloudsSeen = new Map(was.cloudsSeen);
  for (const [key, mark] of carry.marks) {
    const [cx, cy] = key.split(",").map(Number);
    if (playMiniSig(next, cx, cy) !== mark) continue;
    same.add(key);
    if (was.laid.has(key) && !next.laid.has(key)) next.laid.set(key, was.laid.get(key));
  }
  return same;
}
/* A block drawn again: its old picture let go. */
function playChunkBeforeGone(key) {
  const before = play.chunksBefore && play.chunksBefore.get(key);
  if (!before) return;
  if (before !== play.chunks.get(key)) playFree(before);
  play.chunksBefore.delete(key);
  if (!play.chunksBefore.size) play.chunksBefore = null;
}
/* BLOCKS DRAWN ONCE, KEPT (the user, 2026-11-20: "4个都做" - what was drawn reused): each block's picture, as drawn,
   kept in the page's own store (IndexedDB, in the panel's folder) with the mark of what made it (playMiniSig) - drawn
   again from it, read off the page's thread (createImageBitmap), not laid and drawn again; a block whose things
   changed has another mark and is drawn anew. THE DRAWING IN THE MARK TOO (2026-11-20, a note on it: a change to how
   blocks are drawn - a road's edge, a colour - kept the old pictures unless a number was raised by hand): the mark
   carries a print of the drawing's own code and grounds (playChunkDrawing), so a block drawn another way is drawn
   anew by itself; PLAY_CHUNK_KEPT_VERSION is left for what that print cannot see (a tile sheet's picture). At most
   PLAY_CHUNKS_STORED_MOST kept, the oldest kept let go. */
const PLAY_CHUNK_KEPT_VERSION = 2, PLAY_CHUNK_DB = "play-blocks", PLAY_CHUNKS_STORED_MOST = 1500;
let playChunkDrawingPrint = null;
function playChunkDrawing() {
  if (playChunkDrawingPrint) return playChunkDrawingPrint;
  let text = "";
  for (const one of [playChunk, playChunkPaint, playTile, playWallTile, playLight, playThing, playFloorArt, playLayBlock,
                     playLandRims, playRimMark, playRimsOf, playPixelDisc, playChunkPaintSteps, playLaySteps,
                     typeof playFinePixel === "function" ? playFinePixel : null]) {
    if (typeof one === "function") text += one.toString();
  }
  try { text += JSON.stringify(PLAY_GROUND) + JSON.stringify(typeof PLAY_MORE_GROUND === "object" ? PLAY_MORE_GROUND : null); } catch (_err) { /* the code alone */ }
  playChunkDrawingPrint = `${text.length.toString(36)}${playMiniHash(text).toString(36)}`;
  return playChunkDrawingPrint;
}
/* The store kept within PLAY_CHUNKS_STORED_MOST: once a Play opening, the oldest kept let go of. */
function playChunkStorePrune() {
  playChunkDb().then((db) => {
    if (!db) return;
    const kept = [];
    const store = db.transaction("blocks").objectStore("blocks");
    const walk = store.openCursor();
    walk.onsuccess = () => {
      const at = walk.result;
      if (at) { if (at.value && at.value.mark) kept.push([at.key, at.value.at || 0]); at.continue(); return; }
      if (kept.length <= PLAY_CHUNKS_STORED_MOST) return;
      kept.sort((a, b) => a[1] - b[1]);
      const out = db.transaction("blocks", "readwrite").objectStore("blocks");
      for (const [key] of kept.slice(0, kept.length - PLAY_CHUNKS_STORED_MOST)) out.delete(key);
    };
  }).catch(() => {});
}
let playChunkDbOpen = null;
function playChunkDb() {
  if (playChunkDbOpen) return playChunkDbOpen;
  playChunkDbOpen = new Promise((done) => {
    try {
      const asked = indexedDB.open(PLAY_CHUNK_DB, 1);
      asked.onupgradeneeded = () => asked.result.createObjectStore("blocks");
      asked.onsuccess = () => done(asked.result);
      asked.onerror = () => done(null);
    } catch (_err) { done(null); }
  });
  return playChunkDbOpen;
}
function playChunkStoreKey(cx, cy, half) { return `${play.area || "a1"}|${half ? "h" : "f"}|${cx},${cy}`; }
function playChunkMark(cx, cy) {
  return `${PLAY_CHUNK_KEPT_VERSION}|${playChunkDrawing()}|${play.language || ""}|${playMiniSig(play.map, cx, cy)}`;
}
/* Asked for once: from the store into the blocks kept, then drawn - or, not there, laid as before. */
function playChunkFromStore(cx, cy, half) {
  play.chunkAsked = play.chunkAsked || new Map();
  const key = playChunkKey(cx, cy, half);
  if (play.chunkAsked.has(key)) return play.chunkAsked.get(key);
  play.chunkAsked.set(key, "asking");
  const map = play.map, mark = playChunkMark(cx, cy);
  playChunkDb().then((db) => {
    if (!db) { play.chunkAsked.set(key, "missing"); return null; }
    return new Promise((done) => {
      const read = db.transaction("blocks").objectStore("blocks").get(playChunkStoreKey(cx, cy, half));
      read.onsuccess = () => done(read.result && read.result.mark === mark ? read.result.blob : null);
      read.onerror = () => done(null);
    });
  }).then((blob) => (blob ? createImageBitmap(blob) : null)).then((bitmap) => {
    if (!bitmap || play.map !== map || !play.on) { if (bitmap) bitmap.close(); play.chunkAsked.set(key, "missing"); if (play.on) playDraw(); return; }
    play.chunkAsked.set(key, "kept");
    play.chunks.set(key, bitmap);
    playChunkBeforeGone(key);
    playDraw();
  }).catch(() => { play.chunkAsked.set(key, "missing"); });
  return "asking";
}
/* KEPT OFF THE PAGE'S THREAD (the user, 2026-11-20: "4个都做" - the drawing work in the background): a block's
   picture made a file was the GPU's pixels read back, ~10 ms of the page's thread a block - more than drawing it. Now
   the page takes a copy of it (createImageBitmap, ~0.1 ms) and hands it to a worker of its own, which makes the file and
   keeps it; the worker's code is here (started from it, not from a file of its own). Without workers: while idle. */
const PLAY_KEEP_WORKER_SOURCE = `
const opening = new Promise((done) => {
  try {
    const asked = indexedDB.open(${JSON.stringify(PLAY_CHUNK_DB)}, 1);
    asked.onupgradeneeded = () => asked.result.createObjectStore("blocks");
    asked.onsuccess = () => done(asked.result);
    asked.onerror = () => done(null);
  } catch (_err) { done(null); }
});
const fileOf = async (bitmap) => {
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
  canvas.getContext("2d").drawImage(bitmap, 0, 0);
  bitmap.close();
  const blob = await canvas.convertToBlob({ type: "image/png" });
  canvas.width = canvas.height = 0;
  return blob;
};
onmessage = async (event) => {
  const { key, mark, bitmap, bitmaps, meta } = event.data;
  try {
    const kept = { mark, at: Date.now() };
    if (bitmap) kept.blob = await fileOf(bitmap);
    if (bitmaps) { kept.blobs = []; for (const one of bitmaps) kept.blobs.push(await fileOf(one)); kept.meta = meta; }
    const db = await opening;
    if (db) db.transaction("blocks", "readwrite").objectStore("blocks").put(kept, key);
  } catch (_err) { /* not kept: drawn again the next time */ }
};`;
let playKeepWorker;
function playKeeper() {
  if (playKeepWorker !== undefined) return playKeepWorker;
  playKeepWorker = null;
  try {
    if (typeof Worker !== "undefined" && typeof OffscreenCanvas !== "undefined" && typeof createImageBitmap !== "undefined") {
      const url = URL.createObjectURL(new Blob([PLAY_KEEP_WORKER_SOURCE], { type: "text/javascript" }));
      playKeepWorker = new Worker(url);
    }
  } catch (_err) { playKeepWorker = null; }
  return playKeepWorker;
}
/* A block just drawn, kept for the next time - unless something in it was still to come (a picture, the tiles). */
function playChunkKeep(cx, cy, half, canvas) {
  if (play.chunkIncomplete || (play.tilesLoading || 0) > 0) return;
  const mark = playChunkMark(cx, cy), key = playChunkStoreKey(cx, cy, half);
  const worker = playKeeper();
  if (worker) {
    createImageBitmap(canvas).then((bitmap) => worker.postMessage({ key, mark, bitmap }, [bitmap])).catch(() => {});
    return;
  }
  if (!canvas.toBlob) return;
  const later = window.requestIdleCallback || ((fn) => setTimeout(fn, 200));
  later(() => canvas.toBlob((blob) => {
    if (!blob) return;
    playChunkDb().then((db) => {
      if (!db) return;
      try { db.transaction("blocks", "readwrite").objectStore("blocks").put({ mark, blob, at: Date.now() }, key); } catch (_err) { /* not kept */ }
    });
  }, "image/png"));
}
/* EACH LAND'S EDGE IN ITS THEME'S OWN WAYS (the user, 2026-11-21: "天空之城这块地，这个地的边缘变成白云状的块"; "硬边可以有好几种，
   让模型交错着选 - 比如有部分是云朵，有部分是你的黑底的"; "每个主题有自己的代码边，好几种，agent可以挑着设计"): where a land
   meets what is past it (the dark, the open sea, the sky, space), its edge drawn one of its theme's ways (PLAY_RIMS_OF) -
   those the art director chose for it (region.rims: agent/playmuse.py RIMS_OF), alternating along it in stretches, else
   its theme's first two. "plain" is the edge as it falls, nothing drawn. On the land's last row and a tile or two past it;
   each mark inside its own tile, so blocks meet without a seam. */
const PLAY_RIMS_OF = {
  meadow: ["grass", "flowers", "bushes"], autumn: ["leaves", "grass", "mist"], enchanted: ["flowers", "stardust", "mist"],
  desert: ["dunes", "pebbles", "plain"], seaside: ["foam", "dunes", "pebbles"], forest: ["bushes", "roots", "grass"],
  highland: ["pebbles", "grass", "mist"], snow: ["snowdrift", "icicles", "plain"], city: ["neon", "plain", "pebbles"],
  farmland: ["grass", "reeds", "flowers"], cavern: ["pebbles", "plain", "crystals"], lakeside: ["reeds", "foam", "grass"],
  toytown: ["candyfloss", "sweets", "plain"], underwater: ["bubbles", "coral", "plain"], skycity: ["clouds", "balustrade", "cloud_wisps"],
  castle: ["crenels", "hedge", "pebbles"], chinese: ["mountain_mist", "bamboo", "plain"], space: ["asteroids", "stardust", "plain"],
  scifi: ["neon", "plain", "stardust"], graveyard: ["mist", "pebbles", "plain"], christmas: ["snowdrift", "icicles", "sweets"],
  newyear: ["confetti", "plain", "snowdrift"], halloween: ["pumpkins", "mist", "leaves"], valentine: ["hearts", "flowers", "candyfloss"],
  funfair: ["confetti", "neon", "plain"], botanical: ["flowers", "bushes", "grass"], primeval: ["bushes", "lava_glow", "roots"],
  zoo: ["grass", "bushes", "pebbles"], ruins: ["pebbles", "overgrowth", "plain"], wasteland: ["rust_debris", "overgrowth", "plain"],
};
// how each is drawn: puffs (round heaps: body, shade, highlight), blocks, strokes, rings, dots, a glowing line, icicles
const PLAY_RIM_LOOKS = {
  // BIG, HEAVY CLOUD (the user, 2026-11-21: "你这个边缘应该是大团的厚重的白云"): the sky next to the land filled with it, its
  // outer edge in great round heaps, shaded below, lit above.
  // CUMULUS OVER THE EDGE (the user, 2026-11-21: "大团的厚重的白云"; "云朵实际占用的格子要超过1格，能够部分覆盖那个里面的黑色
  // （但是碰撞体积只有一格，人走上去像在云下走）"): drawn as a layer of their own over the walker (playCloudsOverDraw) -
  // nothing in the ground's tiles.
  clouds: { how: "over", out: 1 },
  cloud_wisps: { how: "over", out: 1 },                    // long flat wisps, drawn over (playCloudsOverDraw)
  mountain_mist: { how: "puff", body: "rgba(214, 224, 232, 0.85)", shade: "rgba(160, 178, 196, 0.6)", r: [4, 7], out: 2 },
  mist: { how: "puff", body: "rgba(200, 210, 205, 0.55)", shade: "rgba(150, 165, 160, 0.4)", r: [4, 7], out: 2 },
  snowdrift: { how: "puff", body: "#f4f8fc", shade: "#b9cde3", r: [3, 6], out: 1 },
  dunes: { how: "puff", body: "#e6cd8f", shade: "#c4a466", r: [4, 7], out: 1 },
  foam: { how: "puff", body: "#f2fbff", shade: "#8fc7e6", r: [2, 4], out: 1 },
  bushes: { how: "puff", body: "#4f8f3a", shade: "#2f5e24", light: "#7dbb5a", r: [3, 6], out: 1 },
  hedge: { how: "block", body: "#3f7a34", shade: "#244d1f", size: [5, 9], out: 1 },
  leaves: { how: "puff", body: "#d9822b", shade: "#8f4a17", light: "#f2b45a", r: [2, 5], out: 1 },
  candyfloss: { how: "puff", body: "#ffd6ec", shade: "#f29cc8", light: "#ffffff", r: [4, 7], out: 2 },
  coral: { how: "puff", body: "#ff8a7a", shade: "#c25a5a", light: "#ffc2a8", r: [2, 4], out: 1 },
  pumpkins: { how: "puff", body: "#ff7a1a", shade: "#a8480c", light: "#ffb35a", r: [2, 4], out: 1 },
  overgrowth: { how: "puff", body: "#3c6b2e", shade: "#22401b", light: "#5f9443", r: [2, 5], out: 1 },
  lava_glow: { how: "puff", body: "rgba(255, 110, 40, 0.8)", shade: "rgba(150, 40, 10, 0.7)", light: "#ffd04a", r: [2, 4], out: 1 },
  pebbles: { how: "block", body: "#8f939a", shade: "#5c6067", size: [2, 5], out: 1 },
  asteroids: { how: "block", body: "#5b5866", shade: "#34323d", size: [3, 7], out: 2 },
  crenels: { how: "block", body: "#9a958a", shade: "#5f5a50", size: [5, 7], out: 1 },
  rust_debris: { how: "block", body: "#8a4b2a", shade: "#4d2a17", size: [2, 6], out: 1 },
  crystals: { how: "block", body: "#9ad8ff", shade: "#5a7fd0", size: [2, 4], out: 1 },
  sweets: { how: "dots", colours: ["#ff6fa8", "#7fd8ff", "#fff06a", "#9aff8a"], size: 3, count: 4, out: 1 },
  confetti: { how: "dots", colours: ["#ff4a4a", "#ffd700", "#4ad8ff", "#ff7df5", "#7dff6a"], size: 2, count: 6, out: 2 },
  hearts: { how: "dots", colours: ["#ff6fa8", "#ff9ec0"], size: 3, count: 3, out: 1 },
  flowers: { how: "dots", colours: ["#ffffff", "#ffe14a", "#ff9ed8", "#9ad8ff"], size: 2, count: 4, out: 1, under: "#5f9a43" },
  stardust: { how: "dots", colours: ["#ffffff", "#ffe9a8", "#bcd4ff"], size: 1, count: 6, out: 2 },
  grass: { how: "strokes", colour: "#5f9a43", dark: "#3f6f2c", length: [3, 6], count: 6, out: 1 },
  reeds: { how: "strokes", colour: "#8a9a4a", dark: "#5a6a2c", length: [6, 11], count: 5, out: 1 },
  bamboo: { how: "strokes", colour: "#7fae4a", dark: "#4f7a2c", length: [9, 14], count: 3, out: 1, thick: 2 },
  roots: { how: "strokes", colour: "#6b4a2c", dark: "#3f2a17", length: [3, 7], count: 4, out: 1, slant: true },
  bubbles: { how: "rings", colour: "rgba(220, 245, 255, 0.85)", r: [1, 4], count: 3, out: 2 },
  neon: { how: "line", colour: "#3fe0ff", glow: "rgba(63, 224, 255, 0.35)", second: "#ff4fd8", out: 0 },
  icicles: { how: "icicles", colour: "#dff3ff", shade: "#9ec9e6", out: 1 },
  // a white balustrade of sculpted stone along a sky land's last row: its rail, its balusters, a post now and then
  // its posts gold-capped (the user, 2026-11-21: "可以加金色柱头，有种罗马风")
  balustrade: { how: "balustrade", colour: "#f7f9fc", light: "#ffffff", shade: "#dde4ee", line: "#bcc6d4",
                gold: "#e2b84a", goldLight: "#fff0b0", goldShade: "#a07a24", out: 0 },
};
const PLAY_RIM_FAR = 3, PLAY_RIM_STRETCH = 9;
function playPixelDisc(context, cx, cy, r) {
  for (let dy = -r; dy <= r; dy += 1) {
    const half = Math.floor(Math.sqrt(r * r - dy * dy));
    context.fillRect(Math.round(cx - half), Math.round(cy + dy), half * 2 + 1, 1);
  }
}
/* The ways a land's edge is drawn: those chosen for it of its theme's, else its theme's first two. */
function playRimsOf(region) {
  const own = PLAY_RIMS_OF[region && region.biome] || PLAY_RIMS_OF.meadow;
  const chosen = ((region && region.rims) || []).filter((one) => own.includes(one));
  return chosen.length ? chosen : own.slice(0, 2);
}
/* One tile's mark of one way, inside the tile (tx, ty in pixels of the block); `near` 1 on the edge, 2 a tile past it. */
function playRimMark(context, look, px, py, wx, wy, near, side, past = false) {
  const at = (k, r) => [px + Math.round(r + playHash(wx, wy, 411 + k) * Math.max(0, 14 - 2 * r)),
                        py + Math.round(r + playHash(wx, wy, 421 + k) * Math.max(0, 14 - 2 * r))];
  const many = near > 1 ? 0.6 : 1;
  if (look.how === "over") return;                         // drawn over all, apart (playCloudsOverDraw)
  if (look.how === "puff" && look.mass && past) {
    // a cloud's mass: the sky within its reach filled whole, shaded along its bottom; its outermost row heaped round
    if (near < look.out) {
      context.fillStyle = look.body; context.fillRect(px, py, 16, 16);
      context.fillStyle = look.shade; context.fillRect(px, py + 13, 16, 3);
      context.fillStyle = look.light; playPixelDisc(context, px + 5 + Math.floor(playHash(wx, wy, 551) * 6), py + 5, 3);
      return;
    }
    for (let k = 0; k < 4; k += 1) {
      const r = Math.round(look.r[0] + playHash(wx, wy, 401 + k) * (look.r[1] - look.r[0]));
      const [cx, cy] = at(k, r);
      context.fillStyle = look.shade; playPixelDisc(context, cx, Math.min(py + 15 - r, cy + 1), r);
      context.fillStyle = look.body; playPixelDisc(context, cx, cy, r);
      context.fillStyle = look.light; playPixelDisc(context, cx - Math.ceil(r / 3), cy - Math.ceil(r / 3), Math.max(1, Math.floor(r / 3)));
    }
    return;
  }
  if (look.how === "puff") {
    const puffs = Math.max(1, Math.round(3 * many));
    for (let k = 0; k < puffs; k += 1) {
      const r = Math.round(look.r[0] + playHash(wx, wy, 401 + k) * (look.r[1] - look.r[0]) * (near > 1 ? 0.7 : 1));
      const [cx, cy] = at(k, r);
      context.fillStyle = look.shade; playPixelDisc(context, cx + 1, cy + 1, r);
      context.fillStyle = look.body; playPixelDisc(context, cx, cy, r);
      if (look.light && r > 2) { context.fillStyle = look.light; playPixelDisc(context, cx - Math.ceil(r / 3), cy - Math.ceil(r / 3), Math.max(1, Math.floor(r / 3))); }
    }
  } else if (look.how === "block") {
    const n = Math.max(1, Math.round(3 * many));
    for (let k = 0; k < n; k += 1) {
      const w = Math.round(look.size[0] + playHash(wx, wy, 431 + k) * (look.size[1] - look.size[0]));
      const h = Math.max(2, Math.round(w * (0.6 + 0.5 * playHash(wx, wy, 441 + k))));
      const x = px + Math.floor(playHash(wx, wy, 451 + k) * (15 - w)), y = py + Math.floor(playHash(wx, wy, 461 + k) * (15 - h));
      context.fillStyle = look.shade; context.fillRect(x + 1, y + 1, w, h);
      context.fillStyle = look.body; context.fillRect(x, y, w, h);
    }
  } else if (look.how === "dots") {
    // A BED, NOT A DASH (the user, 2026-11-23: "旁边这些东西是什么" - the green under the flowers was one 12 x 4 bar in
    // every tile, the same place in each, so a row of them read as a ruled dashed line): ragged, each tile its own -
    // its ends and its height by where it is, now and then none.
    if (look.under && near === 1 && playHash(wx, wy, 497) < 0.8) {
      context.fillStyle = look.under;
      const from = Math.floor(playHash(wx, wy, 498) * 5), to = 16 - Math.floor(playHash(wx, wy, 499) * 5);
      for (let x = from; x < to; x += 2) {
        const h = 2 + Math.floor(playHash(wx * 16 + x, wy, 496) * 4);
        context.fillRect(px + x, py + 14 - h, Math.min(2, to - x), h);
      }
    }
    const n = Math.round(look.count * many);
    for (let k = 0; k < n; k += 1) {
      context.fillStyle = look.colours[Math.floor(playHash(wx, wy, 471 + k) * look.colours.length)];
      const x = px + Math.floor(playHash(wx, wy, 481 + k) * (15 - look.size)), y = py + Math.floor(playHash(wx, wy, 491 + k) * (15 - look.size));
      context.fillRect(x, y, look.size, look.size);
    }
  } else if (look.how === "strokes") {
    if (near > 1) return;
    for (let k = 0; k < look.count; k += 1) {
      const length = Math.round(look.length[0] + playHash(wx, wy, 501 + k) * (look.length[1] - look.length[0]));
      const x = px + 1 + Math.floor(playHash(wx, wy, 511 + k) * 13), base = py + 15;
      context.fillStyle = k % 2 ? look.dark : look.colour;
      const thick = look.thick || 1;
      for (let s = 0; s < length; s += 1) {
        const lean = look.slant ? Math.round((s / length) * 3 * (k % 2 ? 1 : -1)) : 0;
        const xx = Math.max(px, Math.min(px + 15 - thick, x + lean));
        context.fillRect(xx, base - s, thick, 1);
      }
    }
  } else if (look.how === "rings") {
    for (let k = 0; k < look.count; k += 1) {
      const r = Math.round(look.r[0] + playHash(wx, wy, 521 + k) * (look.r[1] - look.r[0]));
      const [cx, cy] = at(k + 5, r);
      context.fillStyle = look.colour;
      for (let a = 0; a < 12; a += 1) context.fillRect(Math.round(cx + Math.cos(a / 12 * Math.PI * 2) * r), Math.round(cy + Math.sin(a / 12 * Math.PI * 2) * r), 1, 1);
    }
  } else if (look.how === "line") {
    if (near > 1 || !side) return;
    const colour = playHash(Math.floor(wx / 5), Math.floor(wy / 5), 531) < 0.5 ? look.colour : (look.second || look.colour);
    context.fillStyle = look.glow;
    const [sx, sy] = side;
    if (sx) context.fillRect(sx > 0 ? px + 11 : px + 1, py, 4, 16); else context.fillRect(px, sy > 0 ? py + 11 : py + 1, 16, 4);
    context.fillStyle = colour;
    if (sx) context.fillRect(sx > 0 ? px + 13 : px + 2, py, 1, 16); else context.fillRect(px, sy > 0 ? py + 13 : py + 2, 16, 1);
  } else if (look.how === "balustrade") {
    // FINE, NOT HEAVY (the user, 2026-11-21: "栏杆不够大，不够白"; then "栏杆细一点，精美一点"): a slender white balustrade - a
    // narrow rail lit along its top, vase-shaped balusters, now and then a post with its cap and a ball - pale lines.
    if (near > 1 || !side) return;
    const [sx, sy] = side;
    const post = Math.floor(playHash(Math.floor(wx / 3), Math.floor(wy / 3), 561) * 3) === 0;
    const W = look.colour, S = look.shade, O = look.line, L = look.light || W;
    if (sy) {                                               // along the top or the bottom: seen from the front
      const top = py + 5, depth = 8;                        // its rail at top + 0..1, its base at top + 7
      context.fillStyle = O; context.fillRect(px, top - 1, 16, 1); context.fillRect(px, top + depth, 16, 1);
      context.fillStyle = W; context.fillRect(px, top, 16, 2); context.fillRect(px, top + depth - 1, 16, 1);
      context.fillStyle = L; context.fillRect(px, top, 16, 1);                         // the rail lit along its top
      context.fillStyle = S; context.fillRect(px, top + 2, 16, 1);                     // its shade under the rail
      const vase = [1, 2, 2, 1, 1];                                                    // a baluster's width, row by row
      for (let x = 1; x < 16; x += 3) {
        vase.forEach((w, row) => {
          context.fillStyle = W; context.fillRect(px + x, top + 2 + row, w, 1);
          if (w > 1) { context.fillStyle = S; context.fillRect(px + x + 1, top + 2 + row, 1, 1); }
        });
      }
      if (post) {
        context.fillStyle = O; context.fillRect(px + 6, top - 3, 5, 12);
        context.fillStyle = W; context.fillRect(px + 7, top - 2, 3, 10);
        context.fillStyle = S; context.fillRect(px + 9, top - 1, 1, 9);
        const G = look.gold || W, GL = look.goldLight || L, GS = look.goldShade || O;
        context.fillStyle = GS; context.fillRect(px + 5, top - 3, 7, 1);               // its cap, gold
        context.fillStyle = G; context.fillRect(px + 6, top - 4, 5, 1);
        context.fillStyle = G; context.fillRect(px + 7, top - 5, 3, 1);                // and its ball, gold, lit
        context.fillStyle = GL; context.fillRect(px + 7, top - 5, 1, 1);
        context.fillStyle = GS; context.fillRect(px + 7, top + depth - 1, 3, 1);       // a gold band at its foot
      }
    } else {                                                // along its left or its right: seen from above
      const rail = sx > 0 ? px + 10 : px + 3;
      context.fillStyle = S; context.fillRect(sx > 0 ? rail + 4 : rail - 2, py, 1, 16);   // its side, toward the sky
      context.fillStyle = O; context.fillRect(rail - 1, py, 1, 16); context.fillRect(rail + 3, py, 1, 16);
      context.fillStyle = W; context.fillRect(rail, py, 3, 16);
      context.fillStyle = L; context.fillRect(rail, py, 1, 16);                          // lit along one side
      context.fillStyle = S; context.fillRect(rail + 2, py, 1, 16);
      for (let y = 2; y < 16; y += 4) {                                                // its balusters' little knobs
        context.fillStyle = O; context.fillRect(rail - 2, py + y, 1, 1); context.fillRect(rail + 4, py + y, 1, 1);
        context.fillStyle = W; context.fillRect(rail - 1, py + y, 5, 1);
      }
      if (post) {                                                                    // a post: a round gold cap, lit
        const G = look.gold || W, GL = look.goldLight || L, GS = look.goldShade || O;
        context.fillStyle = GS; context.fillRect(rail - 1, py + 6, 5, 5); context.fillRect(rail - 2, py + 7, 7, 3);
        context.fillStyle = G; context.fillRect(rail, py + 7, 3, 3); context.fillRect(rail - 1, py + 8, 5, 1);
        context.fillStyle = GL; context.fillRect(rail, py + 7, 1, 1);
      }
    }
  } else if (look.how === "icicles") {
    if (near > 1) return;
    for (let k = 0; k < 4; k += 1) {
      const x = px + 1 + k * 4, length = 3 + Math.floor(playHash(wx, wy, 541 + k) * 7);
      for (let s = 0; s < length; s += 1) {
        const w = Math.max(1, 3 - Math.floor(s * 3 / length));
        context.fillStyle = s === 0 ? look.shade : look.colour;
        context.fillRect(x + Math.floor((3 - w) / 2), py + s, w, 1);
      }
    }
  }
}
function playLandRims(context, block, x0, y0, rows = [0, PLAY_CHUNK]) {
  // THE HOUSE ALONE HAS NO LAND'S EDGE (the user, 2026-11-23, of green bars with coloured dots in a row along the top
  // and down the side of a new world's house, grass tufts below it, in the dark: "旁边这些东西是什么"): while the first
  // land is closed, all past the house's walls is dark (play-regions.js index.closed) - and its edge was drawn as a
  // land's, a meadow's flowers and grass on the walls and the tile past them. Its walls are its edge.
  if (play.map && play.map.closed) return;
  const M = PLAY_LAY_MARGIN, W = block.W, H = block.ground.length / W, none = block.none;
  let any = false;
  for (let k = 0; k < none.length && !any; k += 5) any = Boolean(none[k]);
  if (!any) return;
  const regions = (play.map && play.map.regions) || [];
  // ITS ROWS `rows` ONLY (playChunkPaintSteps paints a block's edge a few rows at a time), and each ring round a tile
  // looked over once - not the whole square again for each ring (the user, 2026-11-24: "走路会一卡一卡的": ~50 ms a
  // block at the land's edge, in one go); the same tile found first, so the same edge drawn.
  for (let ty = rows[0]; ty < Math.min(PLAY_CHUNK, rows[1]); ty += 1) {
    for (let tx = 0; tx < PLAY_CHUNK; tx += 1) {
      const bx = tx + M, by = ty + M, here = Boolean(none[by * W + bx]);     // past the land's edge
      // how far from the other side - the land, for a tile past it; what is past, for one of the land - and which way
      let near = 0, side = null;
      for (let r = 1; r <= PLAY_RIM_FAR && !near; r += 1) {
        for (let dy = -r; dy <= r && !near; dy += 1) {
          const y = by + dy;
          if (y < 0 || y >= H) continue;
          const edgeRow = dy === -r || dy === r;
          for (let dx = -r; dx <= r; dx += edgeRow ? 1 : 2 * r) {
            const x = bx + dx;
            if (x < 0 || x >= W || Boolean(none[y * W + x]) === here) continue;
            near = r; side = Math.abs(dx) >= Math.abs(dy) ? [Math.sign(dx), 0] : [0, Math.sign(dy)];
            break;
          }
        }
      }
      if (!near || (!here && near > 1)) continue;          // the land's own last row only; past it a tile or two
      const region = regions[block.owner[by * W + bx]] || regions[0];
      const ways = playRimsOf(region);
      const wx = x0 + tx, wy = y0 + ty;
      // ALTERNATING ALONG IT, in stretches (PLAY_RIM_STRETCH tiles about): which of its ways this stretch is
      const way = ways[Math.min(ways.length - 1, Math.floor(playNoise(wx, wy, 77, PLAY_RIM_STRETCH) * ways.length))];
      const look = PLAY_RIM_LOOKS[way];
      if (!look || way === "plain" || (here && near > (look.out || 0))) continue;
      playRimMark(context, look, tx * 16, ty * 16, wx, wy, near, here ? null : side, here);
    }
  }
}
/* A SKY LAND IN A SEA OF CLOUD (the user, 2026-11-21: "大团的厚重的白云"; "云朵实际占用的格子要超过1格，能够部分覆盖那个里面的
   黑色（但是碰撞体积只有一格，人走上去像在云下走）"; "有点像泡沫铺在云边缘，没有一种城市被云包围的感觉"): where its edge is drawn
   in clouds (playRimsOf, its stretches), a big soft clump every three tiles or so on the sky beside it, its middle pulled
   over the land; out in its sky, three or four tiles off, a far layer, bluer and paler, drawn behind; where its edge is in
   wisps, long flat ones. Each clump a few great puffs heaped, flat below - shaded only round its outline and in a fold or
   two low in it, lit above left. Found once for each block laid (kept on it); each picture made once at 16 pixels a tile
   and drawn over the walker, scaled, before the sky. What stops a step is the edge as it was. */
const PLAY_CUMULUS = { body: "#f6f9fd", light: "#ffffff", shade: "#d6e0ee", deep: "#b0c0d8" };
const PLAY_CUMULUS_FAR = { body: "#d6e6f6", light: "#e8f2fc", shade: "#bed0e6", deep: "#a5bad6" };
function playCloudClumps(block) {
  if (block.cloudClumps) return block.cloudClumps;
  const out = [];
  const M = PLAY_LAY_MARGIN, W = block.W, H = block.ground.length / W;
  const sky = (bx, by) => bx >= 0 && by >= 0 && bx < W && by < H && block.ground[by * W + bx] === "voidSky";
  const land = (bx, by) => bx >= 0 && by >= 0 && bx < W && by < H && !block.none[by * W + bx];
  const regions = (play.map && play.map.regions) || [];
  const x0 = block.cx * PLAY_CHUNK, y0 = block.cy * PLAY_CHUNK;
  for (let ty = 0; ty < PLAY_CHUNK; ty += 1) {
    for (let tx = 0; tx < PLAY_CHUNK; tx += 1) {
      const bx = tx + M, by = ty + M;
      if (!sky(bx, by)) continue;
      // the nearest land within the block's margin, and which way it lies
      let far = 0, lx = 0, ly = 0;
      for (let r = 1; r <= M && !far; r += 1) {
        for (let dy = -r; dy <= r && !far; dy += 1) {
          for (let dx = -r; dx <= r; dx += 1) {
            if (Math.max(Math.abs(dx), Math.abs(dy)) === r && land(bx + dx, by + dy)) { far = r; lx = dx; ly = dy; break; }
          }
        }
      }
      if (!far || far === 2) continue;
      const wx = x0 + tx, wy = y0 + ty;
      const region = regions[block.owner[by * W + bx]] || regions[0];
      const ways = playRimsOf(region);
      if (!ways.includes("clouds") && !ways.includes("cloud_wisps")) continue;
      const way = ways[Math.min(ways.length - 1, Math.floor(playNoise(wx, wy, 77, PLAY_RIM_STRETCH) * ways.length))];
      const seed = (wx * 73856093) ^ (wy * 19349663);
      if (far >= 3) {                                     // the far layer, out in the sky (wherever the land has clouds)
        if (playHash(wx, wy, 621) < 0.07) {
          out.push({ x: wx + 0.5, y: wy + 0.5, seed, size: Math.round((2.6 + playHash(wx, wy, 631) * 1.6) * 4) / 4, far: true });
        }
        continue;
      }
      const k = Math.hypot(lx, ly) || 1;
      if (way === "clouds" && playHash(wx, wy, 601) < 0.34) {
        out.push({ x: wx + 0.5 + (lx / k) * 0.7, y: wy + 0.5 + (ly / k) * 0.7, seed,
                   size: Math.round((2.0 + playHash(wx, wy, 611) * 1.4) * 4) / 4 });
      } else if (way === "cloud_wisps" && playHash(wx, wy, 641) < 0.3) {
        out.push({ x: wx + 0.5 + (lx / k) * 0.4, y: wy + 0.5 + (ly / k) * 0.4, seed,
                   size: Math.round((1.6 + playHash(wx, wy, 651) * 1.2) * 4) / 4, wisp: true });
      }
    }
  }
  out.sort((a, b) => (b.far ? 1 : 0) - (a.far ? 1 : 0) || a.y - b.y);   // the far behind, then from the top down
  block.cloudClumps = out;
  return out;
}
/* One clump's picture, at 16 pixels a tile - kept by its seed, size and kind. */
function playCloudPicture(seed, size, kind = "") {
  play.cloudPictures = play.cloudPictures || new Map();
  const key = `${seed}:${size}:${kind}`;
  if (play.cloudPictures.has(key)) return play.cloudPictures.get(key);
  const T = 16, wisp = kind === "wisp";
  const w = Math.ceil((size * (wisp ? 3.4 : 2.4) + 1) * T), h = Math.ceil((size * (wisp ? 0.9 : 1.8) + 1) * T);
  const mx = w / 2, my = h / 2;
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const c = canvas.getContext("2d");
  const colours = kind === "far" ? PLAY_CUMULUS_FAR : PLAY_CUMULUS;
  if (kind === "far") c.globalAlpha = 0.9;
  if (wisp) c.globalAlpha = 0.75;
  const rnd = (k) => playHash(seed & 0xffff, (seed >> 16) & 0xffff, 700 + k);
  const disc = (cx, cy, rx, ry = rx) => {
    for (let dy = -Math.floor(ry); dy <= Math.floor(ry); dy += 1) {
      const half = Math.floor(rx * Math.sqrt(Math.max(0, 1 - (dy * dy) / (ry * ry))));
      c.fillRect(Math.round(cx - half), Math.round(cy + dy), half * 2 + 1, 1);
    }
  };
  if (wisp) {                                              // a few long, flat streaks, one over another
    for (let k = 0; k < 3; k += 1) {
      const cx = mx + (rnd(k * 2 + 1) - 0.5) * size * T, cy = my + (k - 1) * size * 0.22 * T;
      const rx = (0.7 + rnd(k * 2 + 2) * 0.5) * size * T, ry = (0.14 + rnd(k + 9) * 0.08) * size * T;
      c.fillStyle = colours.shade; disc(cx + 1, cy + 2, rx, ry);
      c.fillStyle = colours.body; disc(cx, cy, rx, ry);
    }
  } else {
    const base = my + size * 0.5 * T;
    const puffs = [];
    const n = 6 + Math.floor(rnd(0) * 4);
    for (let k = 0; k < n; k += 1) {
      const u = rnd(k * 3 + 1) * 2 - 1;                    // across, -1 to 1
      const r = (0.42 + rnd(k * 3 + 3) * 0.33) * size * T;
      const top = 1 - Math.pow(Math.abs(u), 1.4);          // higher in the middle: a heap
      puffs.push([mx + u * size * 0.8 * T, base - r * 0.7 - top * size * 0.55 * T * (0.5 + 0.5 * rnd(k * 3 + 2)), r]);
    }
    c.fillStyle = colours.deep;
    for (const [cx, cy, r] of puffs) disc(cx + 2, Math.min(base + 2, cy + 3), r);   // the outline's shadow, below right
    c.fillStyle = colours.shade;
    for (const [cx, cy, r] of puffs) disc(cx, cy, r);
    c.fillStyle = colours.body;
    for (const [cx, cy, r] of puffs) disc(cx - r * 0.12, cy - r * 0.16, r * 0.9);   // one lit body over all
    const lower = [...puffs].sort((p, q) => q[1] - p[1]).slice(0, Math.max(2, Math.floor(puffs.length / 3)));
    for (const [cx, cy, r] of lower) {                                              // a soft fold low in it
      c.fillStyle = colours.shade; disc(cx + r * 0.1, cy + r * 0.35, r * 0.55);
      c.fillStyle = colours.body; disc(cx, cy + r * 0.22, r * 0.55);
    }
    c.fillStyle = colours.light;
    for (const [cx, cy, r] of [...puffs].sort((p, q) => p[1] - q[1]).slice(0, 2)) disc(cx - r * 0.3, cy - r * 0.35, r * 0.4);
  }
  if (play.cloudPictures.size > 500) play.cloudPictures.delete(play.cloudPictures.keys().next().value);
  const picture = { canvas, w, h };
  play.cloudPictures.set(key, picture);
  return picture;
}
/* Each block's clouds once found - kept with the map's picture of it, so they are seen from far out too ("你现在的白云为什么
   俯视图看不出来"), where no block is laid. */
function playCloudsSeen() {
  if (!play.map) return new Map();
  return play.map.cloudsSeen || (play.map.cloudsSeen = new Map());
}
function playCloudsOverDraw(size, c0, c1, r0, r1, far = false) {
  const laid = play.map && play.map.laid;
  if (!laid) return;
  const { ctx } = play, k = size / 16;
  const smooth = ctx.imageSmoothingEnabled;
  ctx.imageSmoothingEnabled = k < 1;                      // shrunk far out: smoothed, not a speckle
  // the far layer first, every block's, then the near (a far clump of the next block never over a near one)
  const clumps = [];
  const seen = playCloudsSeen();
  for (let cy = r0 - 1; cy <= r1 + 1; cy += 1) {
    for (let cx = c0 - 1; cx <= c1 + 1; cx += 1) {
      const block = far ? null : laid.get(`${cx},${cy}`);
      if (block) { const found = playCloudClumps(block); seen.set(`${cx},${cy}`, found); clumps.push(...found); }
      else { const kept = seen.get(`${cx},${cy}`); if (kept) clumps.push(...kept); }
    }
  }
  clumps.sort((a, b) => (b.far ? 1 : 0) - (a.far ? 1 : 0) || a.y - b.y);
  for (const one of clumps) {
    const picture = playCloudPicture(one.seed, one.size, one.far ? "far" : one.wisp ? "wisp" : "");
    const w = picture.w * k, h = picture.h * k;
    const sx = one.x * size - play.camera.x - w / 2, sy = one.y * size - play.camera.y - h / 2;
    if (sx > play.canvas.width || sy > play.canvas.height || sx + w < 0 || sy + h < 0) continue;
    ctx.drawImage(picture.canvas, Math.round(sx), Math.round(sy), Math.round(w), Math.round(h));
  }
  ctx.imageSmoothingEnabled = smooth;
}
/* A block's ground, roads, floors, what stands about, its light and its things - painted into `context` (at whatever
   scale it is set to: the screen's block, or the map's, playChunk) - whole, at once. */
function playChunkPaint(context, block, cx, cy, mini) {
  const steps = playChunkPaintSteps(context, block, cx, cy, mini);
  while (!steps.next().done) { /* on to its end */ }
}
/* PAINTED A FEW ROWS AT A TIME (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的"): as a block is laid
   (play-regions.js playLaySteps), its picture is painted in steps that stop where they are - a few rows of tiles, its
   edges, its light - over a few frames (playChunkSlice), shown only once it is whole. */
function* playChunkPaintSteps(context, block, cx, cy, mini) {
  const x0 = cx * PLAY_CHUNK, y0 = cy * PLAY_CHUNK, M = PLAY_LAY_MARGIN;
  for (let ty = 0; ty < PLAY_CHUNK; ty += 1) {
    for (let tx = 0; tx < PLAY_CHUNK; tx += 1) {
      const i = (ty + M) * block.W + (tx + M);
      const piece = block.ground[i];
      if (block.under[i] !== piece) playTile(context, block.under[i], tx * 16, ty * 16);   // under what is not whole
      playTile(context, piece, tx * 16, ty * 16);
      if (piece === "voidSpace") {                             // the dark of space, its stars
        const wx = x0 + tx, wy = y0 + ty;
        for (let s = 0; s < 3; s += 1) {
          if (playHash(wx, wy, 300 + s) < 0.22) {
            context.fillStyle = playHash(wx, wy, 310 + s) < 0.2 ? "#ffe9a8" : "#e8eefc";
            context.fillRect(tx * 16 + Math.floor(playHash(wx, wy, 320 + s) * 15), ty * 16 + Math.floor(playHash(wx, wy, 330 + s) * 15), 1, 1);
          }
        }
      }
    }
    if (ty % 4 === 3) yield;
  }
  for (let ty = 0; ty < PLAY_CHUNK; ty += 4) { playLandRims(context, block, x0, y0, [ty, ty + 4]); yield; }
  // EACH ROAD ITS EDGE (the user, 2026-11-20: "路都黏在一块了 ... 还是一团"): where a road meets what is not road, a
  // darker line - a road told from the paved ground of a city, and two roads side by side from each other.
  const paths = play.map && play.map.paths;
  if (paths) {
    context.fillStyle = "rgba(20, 22, 28, 0.42)";
    for (let ty = 0; ty < PLAY_CHUNK; ty += 1) {
      for (let tx = 0; tx < PLAY_CHUNK; tx += 1) {
        const wx = x0 + tx, wy = y0 + ty;
        const here = paths.get(`${wx},${wy}`);
        if (!here) continue;
        // where it meets what is not road - or another road, of another stuff, running BESIDE it (the user, 2026-11-21:
        // "路和路交界这种不需要线（应该是个T形）": where one road runs into another, no line - a T, a crossing)
        const same = (x, y, m) => { const r = paths.get(`${x},${y}`); return Boolean(r) && (r.material || "") === m; };
        const along = (x, y, m, across) => across ? same(x - 1, y, m) || same(x + 1, y, m) : same(x, y - 1, m) || same(x, y + 1, m);
        const apart = (nx, ny) => {
          const there = paths.get(`${nx},${ny}`);
          if (!there) return true;
          const mine = here.material || "", theirs = there.material || "";
          if (theirs === mine) return false;
          const across = ny !== wy;                       // the edge lies across (above or below): side by side if both run along it
          return along(wx, wy, mine, across) && along(nx, ny, theirs, across);
        };
        if (apart(wx, wy - 1)) context.fillRect(tx * 16, ty * 16, 16, 2);
        if (apart(wx, wy + 1)) context.fillRect(tx * 16, ty * 16 + 14, 16, 2);
        if (apart(wx - 1, wy)) context.fillRect(tx * 16, ty * 16, 2, 16);
        if (apart(wx + 1, wy)) context.fillRect(tx * 16 + 14, ty * 16, 2, 16);
      }
      if (ty % 8 === 7) yield;
    }
  }
  // A place's floor made its project's: its logo, a picture the agent drew, its name spelled large (playFloorArt).
  for (const zone of play.world.zones) playFloorArt(context, zone, x0, y0);
  yield;
  // What stands about (the land's, the theme's, the landmark), then the light of each tile over all of it.
  for (const one of block.deco) {
    if (one.rustle) continue;                   // a bush: drawn each frame (playBushesDraw), to sway when touched
    const [sheet, col, row, sw, sh] = one.spec;
    const up = one.tall ? sh - 1 : 0;                          // a tall tree or lamp: drawn up from its foot
    // Whether it reaches this block counted from its top, not its foot: a tree standing on the next block's first row
    // has its crown here (the user, 2026-11-17: "这个树，是不是上面没有显示完整").
    if (one.x + sw <= x0 || one.x >= x0 + PLAY_CHUNK || one.y - up + sh <= y0 || one.y - up >= y0 + PLAY_CHUNK) continue;
    const image = play.sheets[sheet];
    const scaled = one.spec[5];                                // a giant one: one small tile drawn large
    if (image) context.drawImage(image, col * 17, row * 17, scaled ? 16 : sw * 17 - 1, scaled ? 16 : sh * 17 - 1,
                                 (one.x - x0) * 16, (one.y - up - y0) * 16, sw * 16, sh * 16);
  }
  yield;
  playLight(context, block);
  yield;
  // The things in the rooms, top to bottom - in their own colours (the user's pictures among them).
  const items = play.world.items.filter((one) => {
    const [iw, ih] = playItemSize(one);
    return one.x + iw > x0 && one.x < x0 + PLAY_CHUNK && one.y + ih > y0 && one.y < y0 + PLAY_CHUNK;
  }).sort((a, b) => (PLAY_UNDER_KINDS.has(b.kind) - PLAY_UNDER_KINDS.has(a.kind)) || (playLayer(a) - playLayer(b)) || a.y - b.y);
  for (const [n, item] of items.entries()) {
    if (n && n % 8 === 0) yield;                               // eight things at a time
    const x = (item.x - x0) * 16, y = (item.y - y0) * 16;
    // ITS CARD OF THE WORK AS IT STANDS (agent/playworld.py _mark_card): set aside, faded; under way, its scaffold.
    if (item.card_status === "set_aside") context.globalAlpha = 0.45;
    if (item.hang) {                                           // hung from above: its cord, it a little higher
      context.fillStyle = "rgba(40, 30, 24, 0.85)"; context.fillRect(x + 7, y - 14, 2, 8);
      playThing(context, item, x, y - 8);
    } else playThing(context, item, x, y - (item.on ? 5 : 0));   // set on a table: on its top
    context.globalAlpha = 1;
    if (item.card_status === "working") {
      const [w] = playItemSize(item);
      for (let i = 0; i < w * 4; i += 1) {                     // a band of yellow and black along its foot
        context.fillStyle = i % 2 ? "#2a2a2a" : "#f2c230";
        context.fillRect(x + i * 4, y + 14, 4, 2);
      }
    }
  }
}
function playChunk(cx, cy, half = false, mini = false) {
  const key = playChunkKey(cx, cy, half);
  if (!mini && play.chunks.has(key)) return play.chunks.get(key);
  const block = playBlock(play.map, cx, cy);            // laid now, if it was not
  if (!mini && play.painting && play.painting.has(key)) return playChunkSlice(cx, cy, half, () => false);   // begun: on to its end
  const canvas = document.createElement("canvas");
  // FOR THE MAP (`mini`, the user, 2026-11-20: "音乐在view最大的时候一卡一卡的"): drawn at the map's own size, in the page's
  // memory - a block drawn whole on the GPU and shrunk had to be read back from it, the page held for it; not kept.
  if (mini) {
    canvas.width = canvas.height = PLAY_CHUNK * PLAY_MINI_PX;
    // NOTHING OF THE GPU'S DRAWN INTO IT (the user, 2026-11-24: "现在play 移动屏幕还是会闪烁，而且走路也会一卡一卡的"): each
    // tile the GPU held, read back as the block was finished, held the page 150-600 ms a block - drawn from its twin.
    const small = playSoftContext(canvas.getContext("2d", PLAY_OFF_PAGE));
    small.scale(PLAY_MINI_PX / PLAY_TILE, PLAY_MINI_PX / PLAY_TILE);
    small.imageSmoothingEnabled = true;
    small.imageSmoothingQuality = "high";
    playChunkPaint(small, block, cx, cy, true);
    small.setTransform(1, 0, 0, 1, 0, 0);
    return canvas;
  }
  // HALF ITS SIZE FAR OUT (the user, 2026-11-20: "4个都做" - drawn as it is shown): out at a half or more, a block
  // is drawn at half its pixels - a quarter of the memory and of the drawing; close up, whole.
  canvas.width = canvas.height = PLAY_CHUNK * PLAY_TILE * (half ? 0.5 : 1);
  play.chunkIncomplete = false;                          // set while drawing when a picture in it is still to come
  // THE GPU'S (2026-11-20, "移动会卡"): put on the screen every frame - a software one was sent to the GPU again each
  // time; at most `chunksWanted` of them kept, let go when Play is switched off (playUnload). PAINTED IN THE PAGE'S
  // MEMORY, THEN COPIED THERE ONCE (playChunkContext, playChunkDone).
  playChunkPaint(playChunkContext(canvas, half), block, cx, cy, false);
  return playChunkDone(key, cx, cy, half, canvas);
}
/* RUNNING, THE GPU NOT HELD BY THE PAINTING (the user, 2026-11-24: "我现在play, 还是会shift 走的时候，走两步就卡"): a block
   painted on the GPU - its thousand tiles, a few rows each frame - held the GPU's own thread 16-92 ms at a time while
   running into land not yet drawn (20-21 such in a 26 s run, 40-44 frames dropped), the page's thread free all along.
   Now painted in the page's memory (drawing from the GPU's pictures' twins there, playSoftContext - nothing read back),
   and copied to the GPU in one piece once whole (playChunkDone): none over 16 ms, 5-7 frames dropped. */
function playChunkContext(canvas, half) {
  const context = playSoftContext(canvas.getContext("2d", PLAY_OFF_PAGE));
  if (half) context.scale(0.5, 0.5);
  context.imageSmoothingEnabled = false;
  return context;
}
/* A block's picture whole: among the blocks drawn, its old one let go, kept in the store. */
function playChunkDone(key, cx, cy, half, painted) {
  // the GPU's copy, made once from what was painted in the page's memory (playChunkContext) - that let go of at once
  const canvas = document.createElement("canvas");
  canvas.width = painted.width; canvas.height = painted.height;
  canvas.getContext("2d").drawImage(painted, 0, 0);
  playFree(painted);
  play.chunks.set(key, canvas);
  playChunkBeforeGone(key);
  playChunkKeep(cx, cy, half, canvas);
  // Kept within reason: the blocks longest out of sight let go of.
  if (play.chunks.size > Math.max(48, play.chunksWanted || 0)) {
    const oldest = play.chunks.keys().next().value;
    playFree(play.chunks.get(oldest));                  // its pixels freed now, not when the scripts collect
    play.chunks.delete(oldest);
    if (play.chunkAsked) play.chunkAsked.delete(oldest);
  }
  return canvas;
}
/* A block's picture painted on a little (the user, 2026-11-24: "走路会一卡一卡的"): its steps (playChunkPaintSteps)
   until `enough()` says the time is up - its picture once whole, else null (painted on the next time). Its block laid
   first (play-regions.js playBlockSlice): null till it is. At most PLAY_PAINTING_MOST half painted, the oldest let go;
   all let go when the pictures are (playChunksClear: a picture come in, another world, Play shut). */
const PLAY_PAINTING_MOST = 3;
function playChunkSlice(cx, cy, half, enough) {
  const key = playChunkKey(cx, cy, half);
  if (play.chunks.has(key)) return play.chunks.get(key);
  if (!play.painting) play.painting = new Map();
  let job = play.painting.get(key);
  if (!job) {
    const block = play.map.laid.get(`${cx},${cy}`);
    if (!block) return null;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = PLAY_CHUNK * PLAY_TILE * (half ? 0.5 : 1);
    job = { canvas, incomplete: false, steps: playChunkPaintSteps(playChunkContext(canvas, half), block, cx, cy, false) };
    play.painting.set(key, job);
    if (play.painting.size > PLAY_PAINTING_MOST) {
      const [oldKey, old] = play.painting.entries().next().value;
      playFree(old.canvas);
      play.painting.delete(oldKey);
    }
  }
  for (;;) {
    play.chunkIncomplete = false;                        // a picture still to come, told by this one's own steps
    const step = job.steps.next();
    job.incomplete = job.incomplete || play.chunkIncomplete;
    if (step.done) {
      play.painting.delete(key);
      play.chunkIncomplete = job.incomplete;
      return playChunkDone(key, cx, cy, half, job.canvas);
    }
    if (enough()) return null;
  }
}

/* A THING MADE LARGE (agent/playworld.py item_size: its "scale" - the user, 2026-11-18: "可以是做一个item但是那个Item
   很大"): its tiles, and its picture, that many times its kind's every way. */
function playItemScale(item) {
  // A picture of the user's alone is made large - its grain its own; anything else would only be coarser (the user,
  // 2026-11-18: "对这种大的东西，一定要细粒度").
  return item.picture_url || item.picture ? Math.max(1, Math.min(6, Math.floor(Number(item.scale) || 1))) : 1;
}
function playItemSize(item) {
  if (item.kind === "piece" || item.kind === "keepsake") return [Math.max(1, item.w || 1), Math.max(1, item.h || 1)];
  if (item.kind === "widget") return PLAY_WIDGET_SIZES[item.widget] || (String(item.widget || "").startsWith("field_") ? [3, 2] : [2, 2]);
  const [w, h] = PLAY_SIZES[item.kind] || [1, 1], s = playItemScale(item);
  return [w * s, h * s];
}
/* A ROOM IN LAYERS (agent/playmuse.py; the user, 2026-11-18: "室内的东西的size就正常 ... 你只能靠加布置"): what lies under
   foot first, then what stands, what is set on a table, what hangs from above. */
function playLayer(item) {
  return item.hang ? 2 : item.on ? 1 : 0;
}
/* PROGRESS WIDGETS (agent/playwidgets.py; the user, 2026-11-19: "里面支持养鸡场，植物种植之类，不同阶段会变化形态，作为控件给
   模型"): the stage shown is the work's - from the card's status as it is now (or a great ground's stage), so it moves on
   by itself. Each widget drawn here, from the packs' pictures where they have one, else in plain shapes. */
const PLAY_CROPS = ["turnip", "rose", "cucumber", "tulip", "tomato", "melon", "eggplant", "lemon", "pineapple", "rice", "wheat",
  "grapes", "strawberry", "cassava", "potato", "coffee", "sunflower", "corn", "orange", "avocado"];
const PLAY_CROP_STAGES = ["Seeded", "Sprout", "Young", "Growing", "Ripe", "Picked"];
const PLAY_WIDGETS = {
  orchard: 5, chicken_farm: 5, pasture: 5, apiary: 4, fish_pond: 5, building_site: 5, rocket_pad: 5, vineyard: 5,
  greenhouse: 5, mushroom_farm: 4, workbench: 4, bookshelf: 4, bakery: 4, easel: 4, writing_desk: 4, forge: 4,
  aquarium: 4, loom: 4, kiln: 4, telescope: 4,
};
for (const crop of PLAY_CROPS) PLAY_WIDGETS[`field_${crop}`] = 6;
const PLAY_WIDGET_SIZES = {
  orchard: [3, 2], chicken_farm: [3, 2], pasture: [4, 3], apiary: [2, 2], fish_pond: [3, 2], building_site: [3, 3],
  rocket_pad: [2, 3], vineyard: [3, 2], greenhouse: [3, 2], mushroom_farm: [2, 2], workbench: [2, 1], bookshelf: [2, 2],
  bakery: [2, 1], easel: [1, 2], writing_desk: [2, 1], forge: [2, 1], aquarium: [2, 1], loom: [2, 1], kiln: [2, 2], telescope: [2, 2],
};
/* How far the work it stands for has gone, 0 to 1 - and whether it was set aside: its card and every card under it
   (the done share), else a great ground's stage. */
function playWidgetProgress(item) {
  const trees = (play.world && play.world.work_trees) || {};
  if (item.card) {
    // its card now - else, gone from its tree, as it last was (agent/playworld.py _keep_gone, 2026-11-22)
    const all = Object.values(trees).flat().concat(Object.values((play.world && play.world.work_trees_before) || {}).flat());
    const card = all.find((one) => one.id === item.card);
    if (!card) return { share: 0, aside: false };
    if (card.status === "done") return { share: 1, aside: false };
    if (card.status === "set_aside") return { share: 0, aside: true };
    const under = [], todo = [card.id];
    while (todo.length) {
      const id = todo.pop();
      for (const one of all) if (one.parent === id && !under.includes(one)) { under.push(one); todo.push(one.id); }
    }
    const done = under.filter((one) => one.status === "done").length;
    const going = card.status === "working" || card.status === "waiting";      // waiting: begun, paused for another's part
    return { share: under.length ? done / under.length : (going ? 0.5 : 0), aside: false, working: going };
  }
  const zone = play.world && play.world.zones.find((one) => one.id === item.zone);
  const kept = zone && zone.great && ((play.world.great || {})[zone.great] || {});
  const stage = kept && item.stage && (kept.stages || []).find((one) => one.n === item.stage);
  if (stage) return { share: stage.of ? stage.done / stage.of : 0, aside: false, working: stage.status === "working" };
  return { share: 0, aside: false };
}
/* Its stage of `count`: not begun the first, done the last, under way between by how much is done; -1 set aside. */
function playWidgetStage(item) {
  const count = PLAY_WIDGETS[item.widget] || 4;
  const { share, aside, working } = playWidgetProgress(item);
  if (aside) return -1;
  if (share >= 1) return count - 1;
  if (share <= 0 && !working) return 0;
  return Math.max(1, Math.min(count - 2, 1 + Math.floor(share * (count - 2))));
}
function playWidgetDraw(context, item, x, y) {
  const T = 16, name = item.widget || "", [w, h] = PLAY_WIDGET_SIZES[name] || (name.startsWith("field_") ? [3, 2] : [2, 2]);
  const stage = playWidgetStage(item), last = (PLAY_WIDGETS[name] || 4) - 1;
  const spr = (piece, tx, ty, tw = 1, th = 1) => {           // a picture of the packs, at a tile of it
    const spec = PLAY_SCENERY[piece] || (typeof PLAY_ITEMS !== "undefined" && PLAY_ITEMS[piece]);
    const sheet = spec && play.sheets[spec[0]];
    if (!sheet) return false;
    context.drawImage(sheet, spec[1] * 17, spec[2] * 17, (spec[3] || 1) * 17 - 1, (spec[4] || 1) * 17 - 1, x + tx * T, y + ty * T, tw * T, th * T);
    return true;
  };
  const box = (tx, ty, tw, th, fill, edge) => {
    context.fillStyle = fill; context.fillRect(x + tx * T, y + ty * T, tw * T, th * T);
    if (edge) { context.strokeStyle = edge; context.lineWidth = 1; context.strokeRect(x + tx * T + 0.5, y + ty * T + 0.5, tw * T - 1, th * T - 1); }
  };
  const dot = (px, py, r, fill) => { context.fillStyle = fill; context.beginPath(); context.arc(x + px, y + py, r, 0, Math.PI * 2); context.fill(); };
  const soil = () => box(0, 0, w, h, "#7a5230", "#5c3c22");
  const each = (fn) => { for (let ty = 0; ty < h; ty += 1) for (let tx = 0; tx < w; tx += 1) fn(tx, ty); };
  context.save();
  if (stage < 0) context.globalAlpha = 0.5;                  // set aside: faded, covered
  if (name.startsWith("field_")) {
    // A FIELD: each plant its stage - under way, as many ripe as the share done, the rest still growing.
    soil();
    const crop = name.slice(6), share = playWidgetProgress(item).share, tiles = w * h;
    let n = 0;
    each((tx, ty) => {
      const s = stage < 0 ? 0 : stage === last ? last : n < Math.round(share * tiles) ? 4 : Math.min(3, Math.max(1, stage));
      spr(`${crop}${PLAY_CROP_STAGES[s]}`, tx, ty);
      n += 1;
    });
  } else if (name === "orchard") {
    box(0, 0, w, h, "#6c8f3a");
    const tree = ["seedling", "smallTree", "roundTree", "fruitTree", "fruitTree"][Math.max(0, stage)];
    for (let k = 0; k < w; k += 1) spr(tree, k, 0, 1, stage >= 2 ? 2 : 1) || box(k, 0, 1, 1, "#3d7a2e");
    if (stage === last) for (let k = 0; k < w; k += 1) { box(k + 0.2, h - 0.5, 0.6, 0.4, "#a0662f"); dot(k * T + 8, h * T - 9, 2.5, "#d94a3a"); }
  } else if (name === "chicken_farm") {
    box(0, 0, w, h, "#c9b27c");
    box(0, 0, 1.4, 1.2, "#8b5a2b", "#5c3c22"); box(0, -0.25, 1.4, 0.3, "#a83c2c");           // the coop
    if (stage >= 1) for (let k = 0; k < 3; k += 1) dot(26 + k * 6, 10, 2.5, "#fdf6e3");          // eggs in the nests
    if (stage === 2) for (let k = 0; k < 4; k += 1) { dot(14 + k * 9, 26, 3, "#f2d24a"); dot(16 + k * 9, 25, 1, "#e07b1f"); }   // chicks
    if (stage >= 3) for (let k = 0; k < Math.min(w, 3); k += 1) spr("chicken", k, 1);
    if (stage === last) { box(2.2, 0.2, 0.7, 0.5, "#a0662f"); for (let k = 0; k < 3; k += 1) dot(38 + k * 3, 6, 2, "#fdf6e3"); }
  } else if (name === "pasture") {
    box(0, 0, w, h, "#7fae4b");
    for (let k = 0; k < w; k += 1) { spr("fence", k, 0) || box(k, 0, 1, 0.2, "#8b5a2b"); }
    if (stage >= 1) spr("hayBale", 0, 1);
    if (stage >= 2) { spr("cow", 1, 1); spr("sheep", 2, 2); }
    if (stage >= 3) { spr("cow", 2, 1); spr("sheep", 3, 1); spr("sheep", 1, 2); }
    if (stage === last) for (let k = 0; k < 2; k += 1) box(3 + k * 0.4, 2.3, 0.3, 0.6, "#c8ccd2", "#7d8490");   // milk churns
  } else if (name === "apiary") {
    box(0, 0, w, h, "#9cc25a");
    if (stage === 0) box(0.5, 0.6, 1, 0.8, "#c9a46a", "#7a5230");
    if (stage >= 1) { spr("beehive", 0, 0) || box(0.2, 0.3, 0.7, 0.8, "#e0b84a"); if (stage >= 2) spr("beehive", 1, 0); }
    if (stage >= 2) for (let k = 0; k < 6; k += 1) dot(6 + (k * 13) % 26, 22 + (k * 7) % 8, 1.2, "#2a2a2a");   // bees
    if (stage === last) for (let k = 0; k < 3; k += 1) { box(0.2 + k * 0.55, 1.4, 0.4, 0.5, "#f2a71b", "#b06d00"); }
  } else if (name === "fish_pond") {
    box(0, 0, w, h, "#7a5230");
    if (stage >= 1) box(0.25, 0.25, w - 0.5, h - 0.5, "#3e8fc9", "#2b6aa9");
    if (stage === 2) for (let k = 0; k < 5; k += 1) dot(12 + k * 6, 14 + (k % 2) * 6, 1.2, "#f6e7a0");
    if (stage >= 3) { spr("fish1", 1, 0); spr("smallFish", 0, 1); }
    if (stage === last) { box(w - 0.9, h - 0.8, 0.8, 0.6, "#a0662f"); dot(w * T - 7, h * T - 9, 2.5, "#9fc6e0"); }
  } else if (name === "building_site" || name === "rocket_pad") {
    // SCAFFOLDING UP TO WHERE IT IS BUILT (the user: "施工到哪一步"): the built part, the frame round the rest.
    box(0, h - 0.4, w, 0.4, "#8a8f98");
    const built = [0.15, 0.3, 0.55, 0.8, 1][Math.max(0, stage)];
    if (name === "building_site") {
      const top = h - 0.4 - (h - 0.6) * built;
      box(0.3, top, w - 0.6, h - 0.4 - top, "#c96f4a", "#7a3b22");
      for (let k = 0; k < w - 1; k += 1) if (top < h - 1.4) box(0.7 + k, top + 0.4, 0.4, 0.4, "#cfe8f5");
      if (stage >= 3) { context.fillStyle = "#7d3b2a"; context.beginPath(); context.moveTo(x, y + top * T); context.lineTo(x + w * T / 2, y + (top - 0.8) * T); context.lineTo(x + w * T, y + top * T); context.fill(); }
    } else {
      const tall = (h - 0.4) * built;
      box(w / 2 - 0.35, h - 0.4 - tall, 0.7, tall, "#e8e8ec", "#7d8490");
      if (stage >= 3) { context.fillStyle = "#d9482b"; context.beginPath(); context.moveTo(x + (w / 2 - 0.35) * T, y + (h - 0.4 - tall) * T); context.lineTo(x + w * T / 2, y + (h - 1 - tall) * T); context.lineTo(x + (w / 2 + 0.35) * T, y + (h - 0.4 - tall) * T); context.fill(); }
      if (stage === last) for (let k = 0; k < 4; k += 1) dot(w * T / 2 - 8 + k * 5, h * T - 4, 3, "rgba(230, 230, 230, 0.85)");   // its smoke
    }
    if (stage < last) {                                         // the scaffold: poles and boards
      context.strokeStyle = "#a07a45"; context.lineWidth = 1;
      for (let k = 0; k <= w; k += 1) { context.beginPath(); context.moveTo(x + k * T, y + h * T); context.lineTo(x + k * T, y + 2); context.stroke(); }
      for (let k = 1; k < h * 2; k += 1) { context.beginPath(); context.moveTo(x, y + k * T / 2); context.lineTo(x + w * T, y + k * T / 2); context.stroke(); }
    }
  } else if (name === "vineyard") {
    box(0, 0, w, h, "#9a7b4f");
    for (let k = 0; k < w; k += 1) {
      box(k + 0.45, 0.2, 0.1, h - 0.4, "#6b4a2a");
      if (stage >= 1) box(k + 0.3, 0.4, 0.4, h - 0.8, stage >= 2 ? "#4f8a2f" : "#7a6a3a");
      if (stage >= 3) for (let j = 0; j < h; j += 1) dot(k * T + 8, j * T + 10, 2.5, "#6b2d7a");
    }
    if (stage === last) spr("barrel", w - 1, h - 1);
  } else if (name === "greenhouse") {
    box(0, 0, w, h, stage >= 1 ? "rgba(190, 230, 240, 0.55)" : "#9aa3ad");
    context.strokeStyle = "#e8e8ec"; context.lineWidth = 1;
    for (let k = 0; k <= w * 2; k += 1) { context.beginPath(); context.moveTo(x + k * T / 2, y); context.lineTo(x + k * T / 2, y + h * T); context.stroke(); }
    if (stage >= 2) each((tx, ty) => spr(stage >= 4 ? "sunflowerRipe" : stage >= 3 ? "tulipGrowing" : "tulipSprout", tx, ty));
  } else if (name === "mushroom_farm") {
    box(0, 0, w, h, "#5f6b3a");
    for (let k = 0; k < w; k += 1) spr("log", k, 1) || box(k, 1.3, 1, 0.5, "#6b4a2a");
    if (stage === 1) for (let k = 0; k < w; k += 1) dot(k * T + 8, 22, 2.5, "#e8d5b0");
    if (stage >= 2) for (let k = 0; k < w; k += 1) spr(k % 2 ? "mushroom2" : "mushroom", k, 0);
    if (stage === last) box(0.6, 0.1, 0.8, 0.5, "#a0662f");
  } else {
    // THINGS OF A ROOM: a bench, shelves, an oven, an easel, a desk, a forge, a tank, a loom, a kiln, a telescope.
    box(0, 0, w, h, "#8b5a2b", "#5c3c22");
    const s = Math.max(0, stage), share = s / Math.max(1, last);
    if (name === "workbench") { if (s === 0) spr("crate", 0, 0); for (let k = 0; k < s * 3; k += 1) box(0.1 + (k % 6) * 0.3, 0.15, 0.2, 0.2, "#9aa3ad"); if (s === last) spr("robot1", 1, 0); }
    else if (name === "bookshelf") { for (let r = 0; r < h * 2; r += 1) for (let k = 0; k < Math.round(share * 8); k += 1) box(0.1 + k * 0.23, r * 0.5 + 0.08, 0.18, 0.38, ["#a83c2c", "#3a6ea5", "#d9b44a", "#4f8a2f"][(k + r) % 4]); }
    else if (name === "bakery") { box(1.1, 0.05, 0.85, 0.9, "#5b4a42"); if (s >= 2) box(1.25, 0.4, 0.55, 0.4, "#f2a71b"); if (s === 0) box(0.1, 0.3, 0.4, 0.6, "#ece3cf"); if (s === 1) dot(14, 10, 5, "#f1e2c1"); if (s === last) for (let k = 0; k < 3; k += 1) dot(6 + k * 6, 9, 3, "#c98a3f"); }
    else if (name === "easel") { box(0.15, 0.1, 0.7, 1.1, ["#f7f4ec", "#f0ebdf", "#f7f4ec", "#f7f4ec"][s], "#5c3c22"); if (s >= 1) { context.strokeStyle = "#555"; context.beginPath(); context.moveTo(x + 5, y + 14); context.lineTo(x + 11, y + 6); context.stroke(); } if (s >= 2) { box(0.25, 0.3, 0.3, 0.3, "#3a6ea5"); box(0.45, 0.6, 0.3, 0.3, "#d94a3a"); } if (s === last) { context.strokeStyle = "#d9b44a"; context.lineWidth = 2; context.strokeRect(x + 2, y + 1, 12, 18); } }
    else if (name === "writing_desk") { for (let k = 0; k < Math.max(1, s * 3); k += 1) box(0.3 + k * 0.03, 0.4 - k * 0.04, 0.6, 0.4, "#f7f4ec"); if (s === last) box(1.1, 0.2, 0.7, 0.55, "#7a2e3a", "#3a1010"); }
    else if (name === "forge") { box(0, 0, 0.9, 1, "#5b5b60"); if (s >= 1) dot(7, 9, 4, "#f2701b"); if (s === 0) for (let k = 0; k < 3; k += 1) dot(20 + k * 4, 10, 2.5, "#6e6a64"); if (s >= 2) spr("goldIngot", 1, 0); if (s === last) { box(1.2, 0.2, 0.1, 0.6, "#9aa3ad"); box(1.5, 0.2, 0.1, 0.6, "#9aa3ad"); } }
    else if (name === "aquarium") { box(0.05, 0.05, w - 0.1, 0.9, s >= 1 ? "rgba(80, 160, 220, 0.75)" : "rgba(220, 235, 245, 0.6)", "#9aa3ad"); for (let k = 0; k < (s === 2 ? 2 : s === 3 ? 6 : 0); k += 1) dot(5 + k * 4, 6 + (k % 2) * 4, 1.6, ["#f2701b", "#f2d24a", "#d94a3a"][k % 3]); }
    else if (name === "loom") { for (let k = 0; k < 8; k += 1) box(0.1 + k * 0.23, 0.05, 0.03, 0.9, "#e8e0cc"); box(0.1, 0.95 - share * 0.85, 1.8, share * 0.85, "#a83c2c"); }
    else if (name === "kiln") { box(0.6, 0.2, 1.1, 1.6, "#a0522d", "#5c3c22"); if (s === 2) dot(19, 24, 4, "#f2701b"); for (let k = 0; k < (s >= 1 ? 3 : 0); k += 1) box(0.1 + k * 0.6, 1.5, 0.4, 0.45, s === last ? "#3a7bd5" : "#c98a5a"); if (s === 0) dot(8, 26, 4, "#b07a55"); }
    else if (name === "telescope") { box(0.2, 1.4, 1.6, 0.4, "#5b5b60"); if (s >= 1) box(0.9, 0.9, 0.2, 0.6, "#3a3a40"); if (s >= 2) { context.save(); context.translate(x + 16, y + 16); context.rotate(s === last ? -0.9 : -0.3); context.fillStyle = "#c8ccd2"; context.fillRect(-12, -3, 24, 6); context.restore(); } if (s === last) dot(26, 4, 1.5, "#ffe9a8"); }
  }
  context.restore();
}
function playThing(context, item, x, y) {
  if (item.kind === "widget") { playWidgetDraw(context, item, x, y); return; }   // a progress widget: its stage now
  if (item.kind === "piece") return;                     // a great piece: drawn over the world (playPiecesDraw)
  if (item.kind === "keepsake") { playKeepsakeDraw(context, item, x, y); return; }   // its pixels in a gold edge
  if (PLAY_HANGINGS[item.kind]) { playHangingDraw(context, item.kind, x, y); return; }   // made to hang: drawn here
  if (play.made && (play.made.items || {})[item.kind]) return;   // made by the agent: in fine pixels (playFineThingsDraw)
  if (play.themeHangings && play.themeHangings[item.kind]) { playThemeHangingDraw(context, play.themeHangings[item.kind], x, y); return; }
  const scale = playItemScale(item);
  if (scale > 1) {                                       // drawn at its own size, then made large - its pixels crisp
    context.save();
    context.translate(x, y);
    context.scale(scale, scale);
    playThing(context, { ...item, scale: 1 }, 0, 0);
    context.restore();
    return;
  }
  if (item.kind === "rug") { playRug(context, item, x, y); return; }
  // A tile of a picture laid in things (agent/playworld.py _lay_picture): its paint on the ground, a little worn.
  if (item.kind === "paint") {
    context.fillStyle = /^#[0-9a-f]{6}$/i.test(item.colour || "") ? item.colour : "#c94a4a";
    context.fillRect(x, y, 16, 16);
    context.fillStyle = "rgba(0, 0, 0, 0.06)"; context.fillRect(x, y + 14, 16, 2);
    return;
  }
  if (item.pixels) { playPixels(context, item, x, y); return; }
  if (item.kind === "statue_of" || item.kind === "banner" || item.kind === "poster") { playPictureThing(context, item, x, y); return; }
  const looks = PLAY_LOOKS[item.kind];
  let spec = looks && looks.length > 1
    ? looks[Math.floor(playHash(Number(String(item.id).replace(/\D/g, "")) || 0, 7, 31) * looks.length)]
    : PLAY_ITEMS[item.kind];
  // A thing of the catalogue (agent/playcatalogue.py): its picture is the scenery's of that name, scaled if giant.
  if (!spec && PLAY_SCENERY[item.kind]) {
    const s = PLAY_SCENERY[item.kind], sheet = play.sheets[s[0]], w = s[3] || 1, h = s[4] || 1;
    if (sheet) context.drawImage(sheet, s[1] * 17, s[2] * 17, s[5] ? 16 : w * 17 - 1, s[5] ? 16 : h * 17 - 1, x, y, w * 16, h * 16);
    return;
  }
  if (spec) {
    const sheet = play.sheets[spec[0]];
    if (sheet) context.drawImage(sheet, spec[1] * 17, spec[2] * 17, spec[3] * 17 - 1, spec[4] * 17 - 1, x, y, spec[3] * 16, spec[4] * 16);
    return;
  }
  // A FRAME: a little cartoon painting in a wooden frame - never their picture, which is in its card (the user,
  // 2026-11-19: "这个地图上应该画的是卡通物品，然后交互细节里有图片").
  context.fillStyle = "#5a3a1e";
  context.fillRect(x + 2, y + 3, 28, 26);
  context.fillStyle = "#a8743c";
  context.fillRect(x + 3, y + 4, 26, 24);
  playCartoonPainting(context, item, x + 5, y + 6, 22, 20);
}

/* A CARTOON PAINTING, ITS OWN BY THE THING'S ID: a sky, hills, the sun or the moon, a tree or a house. */
const PLAY_PAINTING_SKIES = [["#9fd3f0", "#f6d36b"], ["#f4b393", "#fff2b0"], ["#2e3a6b", "#f2efd8"], ["#bfe3c8", "#ffffff"],
                             ["#d9b8e8", "#fbe6a2"]];
const PLAY_PAINTING_HILLS = ["#6aa84f", "#4f8a5b", "#c9a15a", "#7f9cc9", "#8fbf6a"];
function playCartoonPainting(context, item, x, y, w, h) {
  const n = Number(String(item.id || "").replace(/\D/g, "")) || 1;
  const [sky, light] = PLAY_PAINTING_SKIES[Math.floor(playHash(n, 1, 61) * PLAY_PAINTING_SKIES.length)];
  const hill = PLAY_PAINTING_HILLS[Math.floor(playHash(n, 2, 61) * PLAY_PAINTING_HILLS.length)];
  context.fillStyle = sky; context.fillRect(x, y, w, h);
  context.fillStyle = light;                                        // the sun, or the moon
  const sx = x + 3 + Math.floor(playHash(n, 3, 61) * (w - 8));
  context.fillRect(sx, y + 2, 4, 4); context.fillRect(sx - 1, y + 3, 6, 2); context.fillRect(sx + 1, y + 1, 2, 6);
  context.fillStyle = hill;                                         // two hills
  for (let i = 0; i < w; i += 1) {
    const top = Math.round(h * 0.55 + Math.sin((i + n) / 3.1) * 2.5 + Math.sin((i * 2 + n) / 5) * 1.5);
    context.fillRect(x + i, y + Math.max(2, Math.min(h - 2, top)), 1, h - Math.max(2, Math.min(h - 2, top)));
  }
  if (playHash(n, 4, 61) < 0.5) {                                   // a tree
    const tx = x + 4 + Math.floor(playHash(n, 5, 61) * (w - 10));
    context.fillStyle = "#6b4a2b"; context.fillRect(tx + 2, y + h - 7, 2, 5);
    context.fillStyle = "#3f7a3a"; context.fillRect(tx, y + h - 11, 6, 5);
  } else {                                                          // a little house
    const hx = x + 5 + Math.floor(playHash(n, 6, 61) * (w - 12));
    context.fillStyle = "#f2e6cf"; context.fillRect(hx, y + h - 8, 6, 5);
    context.fillStyle = "#b5543c"; context.fillRect(hx - 1, y + h - 10, 8, 2);
    context.fillStyle = "#6b4a2b"; context.fillRect(hx + 2, y + h - 6, 2, 3);
  }
}

/* A THING THE AGENT DREW (agent/playworld.py drawn_pixels): its pixels, a world's pixel each, in its tiles. */
function playPixels(context, item, x, y) {
  const [w, h] = PLAY_SIZES[item.kind] || [1, 1];
  const rows = item.pixels.rows, cols = Math.max(1, ...rows.map((r) => r.length));
  const cell = Math.max(1, Math.floor(Math.min((w * 16) / cols, (h * 16) / rows.length)));
  const ox = x + Math.floor((w * 16 - cols * cell) / 2), oy = y + (h * 16 - rows.length * cell);
  rows.forEach((row, ry) => [...row].forEach((ch, rx) => {
    if (ch === ".") return;
    const colour = item.pixels.palette[Number(ch)];
    if (!colour) return;
    context.fillStyle = colour;
    context.fillRect(ox + rx * cell, oy + ry * cell, cell, cell);
  }));
}

/* A KEEPSAKE (agent/playkeepsakes.py; the user, 2026-11-24: "那你所有的keepsakes需要有金光/高亮之类的，明显看出和其他item的
   区别"): its own pixels at its own size with a soft gold edge round them - drawn once into a picture of its own (kept by
   its id), never worked out again a pixel at a time each frame. Its breathing glow and the sparks drifting up off it are
   a light layer of their own (playKeepsakesDraw), and at night it glows as a light does (play-sky.js playNightDraw). A
   plain thing - the catalogue's furniture, the scenery - has neither. */
const PLAY_KEEPSAKE_GOLD = "#ffd34d";
function playKeepsakeSprite(item) {
  play.keepsakeSprites = play.keepsakeSprites || new Map();
  const key = `${item.id}:${item.w}x${item.h}`;
  if (play.keepsakeSprites.has(key)) return play.keepsakeSprites.get(key);
  const w = Math.max(1, item.w || 1), h = Math.max(1, item.h || 1);
  const rows = (item.pixels && item.pixels.rows) || [], palette = (item.pixels && item.pixels.palette) || [];
  const cols = Math.max(1, ...rows.map((r) => r.length));
  const cell = Math.max(1, Math.floor(Math.min((w * 16) / cols, (h * 16) / Math.max(1, rows.length))));
  const pad = 2 * cell;
  const canvas = document.createElement("canvas");
  canvas.width = w * 16 + pad * 2; canvas.height = h * 16 + pad * 2;
  const c = canvas.getContext("2d", PLAY_OFF_PAGE);
  const ox = pad + Math.floor((w * 16 - cols * cell) / 2), oy = pad + (h * 16 - rows.length * cell);
  const solid = new Set();
  rows.forEach((row, ry) => [...row].forEach((ch, rx) => { if (ch !== "." && palette[Number(ch)]) solid.add(`${rx},${ry}`); }));
  // ITS GOLD EDGE: every empty pixel beside one of its own, bright; the ring outside that, faint.
  const ring = (inner, alpha) => {
    const out = new Set();
    for (const at of inner) {
      const [rx, ry] = at.split(",").map(Number);
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const k = `${rx + dx},${ry + dy}`;
        if (!inner.has(k)) out.add(k);
      }
    }
    c.globalAlpha = alpha; c.fillStyle = PLAY_KEEPSAKE_GOLD;
    for (const k of out) { const [rx, ry] = k.split(",").map(Number); c.fillRect(ox + rx * cell, oy + ry * cell, cell, cell); }
    c.globalAlpha = 1;
    return out;
  };
  const edge = ring(solid, 0.95);
  ring(new Set([...solid, ...edge]), 0.35);
  rows.forEach((row, ry) => [...row].forEach((ch, rx) => {
    const colour = ch === "." ? null : palette[Number(ch)];
    if (!colour) return;
    c.fillStyle = colour;
    c.fillRect(ox + rx * cell, oy + ry * cell, cell, cell);
  }));
  const made = { canvas, pad };
  play.keepsakeSprites.set(key, made);
  return made;
}
function playKeepsakeDraw(context, item, x, y) {
  const made = playKeepsakeSprite(item);
  context.drawImage(made.canvas, x - made.pad, y - made.pad);
}
/* The world's keepsakes - small and large - kept as a list till the world is read again. */
function playKeepsakeList() {
  const items = (play.world && play.world.items) || [];
  if (play.keepsakeListOf !== items) { play.keepsakeListOf = items; play.keepsakeList = items.filter((one) => one.keepsake); }
  return play.keepsakeList;
}
/* Still where the reader asks the screen to move less: its glow steady, no sparks. */
function playKeepsakeStill() {
  try { return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (_err) { return false; }
}
/* EVERY KEEPSAKE GLOWS (the user, 2026-11-24): a breathing gold light round it and a few sparks drifting up off it, by day
   and by night - over its picture, never hiding it (added light only); a great piece's ringed in gold at its foot too.
   Only what is in sight; nothing for a plain thing. */
function playKeepsakesDraw(size) {
  const list = playKeepsakeList();
  if (!list.length) return;
  const { ctx, canvas } = play;
  const still = playKeepsakeStill(), t = performance.now() / 1000;
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  for (const item of list) {
    const w = Math.max(1, item.w || 1), h = Math.max(1, item.h || 1);
    const up = item.kind === "piece" ? Math.min(h + 2, 4) : 0;          // a great piece rises over its ground
    const x0 = item.x * size - play.camera.x, y0 = (item.y - up) * size - play.camera.y;
    const pw = w * size, ph = (h + up) * size;
    if (x0 > canvas.width + size || x0 + pw < -size || y0 > canvas.height + size || y0 + ph < -size) continue;
    const seed = Number(String(item.id || "").replace(/\D/g, "")) || 1;
    const breath = still ? 0.6 : 0.5 + 0.5 * Math.sin(t * 1.6 + seed);
    const cx = x0 + pw / 2, cy = y0 + ph * 0.6, r = Math.max(pw, ph) * 0.75 + size * 0.4;
    const g = ctx.createRadialGradient(cx, cy, r * 0.15, cx, cy, r);
    g.addColorStop(0, `rgba(255, 211, 77, ${(0.14 + 0.12 * breath).toFixed(3)})`);
    g.addColorStop(1, "rgba(255, 211, 77, 0)");
    ctx.fillStyle = g;
    ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
    if (item.kind === "piece") {                                       // its foot ringed in gold
      ctx.strokeStyle = `rgba(255, 211, 77, ${(0.35 + 0.25 * breath).toFixed(3)})`;
      ctx.lineWidth = Math.max(1, size / 10);
      ctx.beginPath(); ctx.ellipse(cx, (item.y + h) * size - play.camera.y - size * 0.2, pw * 0.55, size * 0.45, 0, 0, Math.PI * 2); ctx.stroke();
    }
    if (still) continue;
    for (let k = 0; k < 4; k += 1) {                                   // sparks drifting up, each its own way
      const life = (t * 0.45 + playHash(seed, k, 37)) % 1;
      const sx = x0 + pw * (0.15 + 0.7 * playHash(seed, k + 9, 37)) + Math.sin(t * 2 + k) * size * 0.08;
      const sy = y0 + ph * 0.9 - life * (ph * 0.8 + size);
      const s = Math.max(1, size * 0.09) * (1 - life * 0.5);
      ctx.fillStyle = `rgba(255, 236, 150, ${((1 - life) * 0.9).toFixed(3)})`;
      ctx.fillRect(sx - s / 2, sy - s * 1.5, s, s * 3);
      ctx.fillRect(sx - s * 1.5, sy - s / 2, s * 3, s);
    }
  }
  ctx.restore();
}
/* A KEEPSAKE'S CARD (the user, 2026-11-24: "要说明对应的意义"; then "我是怎么设计它的，不要机械的说诗是什么，就说一个设计想法和
   创意，介绍图上的内容是什么，为什么这么画，和它为什么会让你惊喜合并"): its painting, the moment it keeps (its project, its day,
   what happened), why it is here, and THE IDEA - one paragraph: the design idea, what is in the picture, why it is drawn
   so, why it may surprise - with the paintings it was designed from listed small under it, each a link. All in the
   world's own words, put into the language shown as its name is. (One of the first keepsakes, before the one
   paragraph: its design's last line and its surprise said as one.) */
function playKeepsakeCard(item) {
  const m = item.moment || {};
  // THE PAINTING ITSELF, AS THE PAGE DRAWS IT (the user, 2026-11-24: "你这个图片和你的构思match吗？" - the kept picture,
  // turned from it on the server, had drawn its light over everything): its SVG first, in an <img> (nothing of it runs);
  // the kept picture only where there is no SVG.
  const src = item.painting_svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(item.painting_svg)}`
    : item.painting ? `/api/play/picture?id=${encodeURIComponent(item.painting)}` : "";
  const kept = [item.moment_project || m.project, playPeriod(item.days) || m.when, item.moment_what || m.what].filter(Boolean).join(" · ");
  const idea = item.keepsake_idea || [item.design_how, item.surprise].filter(Boolean).join(" ");
  return `<div class="side-play-keepsake">
      ${src ? `<img class="side-play-card-real side-play-keepsake-painting" src="${escapeHtml(src)}" alt="${escapeHtml(item.painting_title || item.name || "")}" style="cursor: zoom-in">` : ""}
      <span class="side-play-card-when side-play-keepsake-mark">${escapeHtml(playWords("A keepsake"))}</span>
      ${kept ? `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("The moment it keeps"))}:</b> ${escapeHtml(kept)}</p>` : ""}
      ${item.why ? `<p class="chat-message side-play-card-said">${escapeHtml(item.why)}</p>` : ""}
      ${idea ? `<p class="side-play-card-from chat-message side-play-keepsake-idea"><b>${escapeHtml(playWords("The idea"))}:</b> ${escapeHtml(idea)}</p>` : ""}
      ${""/* (What it was designed from is no longer listed on the card - the user, 2026-11-24: "取材自哪些画不需要";
            kept in the library for the designer only.) */}
    </div>`;
}

/* ONE OF ITS PICTURES MADE A THING: a statue - the picture made small and stony on a pedestal; a banner - hanging cloth
   with it; a poster - on the wall, framed thin. */
function playPictureThing(context, item, x, y) {
  // CARTOON THINGS, THEIR PICTURE ONLY IN THE CARD (the user, 2026-11-19: "这个地图上应该画的是卡通物品"): a statue a
  // grey figure, a banner its emblem, a poster a headline and its blocks.
  const n = Number(String(item.id || "").replace(/\D/g, "")) || 1;
  const ink = ["#c94f3a", "#3a6fc9", "#3a9c6a", "#c9a23a", "#8a4fc9"][Math.floor(playHash(n, 7, 61) * 5)];
  if (item.kind === "statue_of") {
    context.fillStyle = "#7d7f86"; context.fillRect(x + 2, y + 24, 12, 8);          // its pedestal
    context.fillStyle = "#a3a6ad"; context.fillRect(x + 1, y + 22, 14, 3);
    context.fillStyle = "#b9bcc3";                                                  // a figure, arms up
    context.fillRect(x + 6, y + 5, 4, 4); context.fillRect(x + 5, y + 10, 6, 8); context.fillRect(x + 6, y + 18, 4, 4);
    context.fillRect(x + 3, y + 7, 2, 5); context.fillRect(x + 11, y + 7, 2, 5);
    context.fillStyle = "rgba(255,255,255,0.25)"; context.fillRect(x + 5, y + 10, 2, 8);
  } else if (item.kind === "banner") {
    context.fillStyle = "#5a3a1e"; context.fillRect(x, y + 1, 16, 2);                // its rod
    context.fillStyle = "#8c2f39"; context.fillRect(x + 2, y + 3, 12, 25);
    context.fillStyle = "#f2d16b";                                                  // its emblem, a star
    context.fillRect(x + 7, y + 8, 2, 8); context.fillRect(x + 4, y + 11, 8, 2); context.fillRect(x + 5, y + 9, 6, 6);
    context.fillStyle = "#8c2f39"; context.beginPath(); context.moveTo(x + 2, y + 28); context.lineTo(x + 8, y + 31);
    context.lineTo(x + 14, y + 28); context.fill();
  } else {
    context.fillStyle = "#e9e4d8"; context.fillRect(x + 1, y + 2, 30, 28);           // a poster
    context.fillStyle = ink; context.fillRect(x + 4, y + 5, 24, 5);                  // its headline
    context.fillStyle = "#9a9384"; context.fillRect(x + 4, y + 12, 16, 2); context.fillRect(x + 4, y + 16, 20, 2);
    context.fillStyle = ink; context.globalAlpha = 0.55; context.fillRect(x + 4, y + 20, 10, 7);
    context.globalAlpha = 1; context.fillStyle = "#c7c0b0"; context.fillRect(x + 16, y + 20, 12, 7);
  }
}

/* A RUG, drawn here: a border, a field, a pattern down its middle - its colours and pattern its own. Walked over. */
function playRug(context, item, x, y) {
  const n = Number(String(item.id).replace(/\D/g, "")) || 0;
  const [field, trim] = PLAY_RUG_INKS[Math.floor(playHash(n, 3, 37) * PLAY_RUG_INKS.length)];
  const w = 48, h = 32;
  context.fillStyle = trim;
  context.fillRect(x + 2, y + 3, w - 4, h - 6);
  context.fillStyle = field;
  context.fillRect(x + 4, y + 5, w - 8, h - 10);
  context.fillStyle = trim;
  const kind = Math.floor(playHash(n, 5, 41) * 3);
  if (kind === 0) for (let i = 0; i < 5; i += 1) context.fillRect(x + 9 + i * 7, y + 14, 3, 3);            // a row of dots
  else if (kind === 1) { context.fillRect(x + 8, y + 9, w - 16, 1); context.fillRect(x + 8, y + h - 10, w - 16, 1); }  // bands
  else { context.fillRect(x + 22, y + 9, 4, 4); context.fillRect(x + 18, y + 13, 12, 4); context.fillRect(x + 22, y + 17, 4, 4); }
  for (let i = 0; i < 8; i += 1) { context.fillRect(x + 4 + i * 5, y + 1, 1, 2); context.fillRect(x + 4 + i * 5, y + h - 3, 1, 2); }
}

/* A RIDE NEVER LEFT ON (the user, 2026-11-19: "agent 在play上的形象消失了"): the walker is not drawn while it rides, so a
   ride that was not ended - the view shut on the way, the piece out of sight or laid again when the world was loaded
   again - would hide it for good. Past its time, it is ended here: off at its stop, or by the piece's gate. */
function playRideOverdue(now = performance.now()) {
  const ride = play.ride;
  if (!ride) return;
  const seconds = ride.line ? ride.seconds || 0 : PLAY_PIECE_LAP_S;
  if (now - ride.at < seconds * 1000 + 1500) return;
  play.ride = null;
  let land = null;
  if (ride.line && ride.to) {
    land = ride.line.kind === "ferry" ? [ride.to.x, ride.to.y] : (playActSpotNear(ride.to.x, ride.to.y + 1, 3) || [ride.to.x, ride.to.y + 1]);
  } else if (ride.piece) {
    const item = ride.piece, gate = ((item.spec || {}).entrance || [Math.floor((item.w - 1) / 2)])[0];
    land = playActSpotNear(item.x + gate, item.y + item.h);
  }
  if (land) { play.me.x = land[0] + 0.5; play.me.y = land[1] + 0.6; }
  if (playBlocked(play.me.x, play.me.y)) playUnstuck();
  playWhere();
}
/* The piece being ridden - the same one after the world is loaded again (a new object each load). */
function playRidingPiece(item) {
  const one = play.ride && play.ride.piece;
  return Boolean(one) && (one === item || (one.x === item.x && one.y === item.y && one.w === item.w && one.h === item.h));
}
function playDraw() {
  if (!play.on || play.off || !play.map || !play.ctx) return;
  playRideOverdue();
  playExploreNote();                                       // what is round the walker, explored (playExplored)
  const { ctx, canvas, scale } = play;
  const size = PLAY_TILE * scale;
  // The agent in the middle - or, looked elsewhere on the map (playMiniLook), there till a step is taken.
  const middle = play.lookAt || [play.me.x, play.me.y];
  play.camera.x = middle[0] * size - canvas.width / 2;
  play.camera.y = middle[1] * size - canvas.height / 2;
  ctx.fillStyle = "#1b1d22";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  // Only the blocks in sight - each laid and drawn the first time it comes into sight.
  const chunkSize = PLAY_CHUNK * size;
  const c0 = Math.floor(play.camera.x / chunkSize), c1 = Math.floor((play.camera.x + canvas.width) / chunkSize);
  const r0 = Math.floor(play.camera.y / chunkSize), r1 = Math.floor((play.camera.y + canvas.height) / chunkSize);
  if (scale < 0.5 && !play.miniBase && play.mini) playMiniBase();   // the map put away: its picture made all the same
  const far = scale < 0.5, half = scale < 1, map = play.miniBase;
  playLetGoFar(c0, c1, r0, r1, half);                      // what is far from the view, let go of
  // as many kept as are in sight, the ring round it and the rows ahead (playPrepWanted)
  play.chunksWanted = (c1 - c0 + 3 + PLAY_PREP_AHEAD) * (r1 - r0 + 3 + PLAY_PREP_AHEAD) + 4;
  // THE FRAME'S SHARE OF THE WORK FIRST (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的"): a few
  // milliseconds of laying and painting (playPrepFrame) - what is in sight first, then what it goes towards - and a
  // block made whole drawn in this very frame. Left over: standing, the next frame goes on with it; the last frame of a
  // walk, on once it stops; and between frames while the page is idle (playPrepIdle).
  const moving = playMoving() || (play.lastLook && performance.now() - play.lastLook < 400);
  play.prepList = playPrepWanted(c0, c1, r0, r1, half, moving, far);
  play.prepHalf = half;
  const prep = playPrepFrame(play.prepList, half, moving);
  if (prep.left) {
    if (prep.urgent && !moving) {
      if (!play.prepAsked) { play.prepAsked = true; requestAnimationFrame(() => { play.prepAsked = false; playDraw(); }); }
    } else if (prep.urgent && !play.layLater) play.layLater = setTimeout(() => { play.layLater = null; if (!playRunning) playDraw(); }, 150);
    playPrepIdle();
  }
  if (far && map && map.tiles) {
    // FAR OUT: the map's own picture of the world, at this size - every block of it drawn once already, kept.
    const k = size / PLAY_MINI_PX;
    ctx.imageSmoothingEnabled = k < 1;
    ctx.drawImage(map.shownTiles || map.tiles, Math.round(map.left * size - play.camera.x), Math.round(map.top * size - play.camera.y),
                  map.tiles.width * k, map.tiles.height * k);
    ctx.imageSmoothingEnabled = false;
  } else {
    // NOT YET DRAWN, STOOD IN FOR (the user, 2026-11-20: "移动会卡 ... 复用"): a block whose picture is still being made
    // (playPrepFrame, a little each frame) or read from the store is shown as it was drawn before, else from the map's
    // own picture of it. MOVING, NONE LAID far out (the user, 2026-11-20: "view很大的时候（比如1/2的时候)，拖动还是卡").
    const waiting = [];
    for (let cy = r0; cy <= r1; cy += 1) {
      for (let cx = c0; cx <= c1; cx += 1) {
        const key = playChunkKey(cx, cy, half), x = Math.round(cx * chunkSize - play.camera.x), y = Math.round(cy * chunkSize - play.camera.y);
        if (play.chunks.has(key)) { ctx.drawImage(play.chunks.get(key), x, y, chunkSize, chunkSize); continue; }
        if (far) continue;                                     // far out with no map yet: none laid now
        playChunkFromStore(cx, cy, half);                      // kept from before: read, not laid (async)
        waiting.push([cx, cy, x, y]);
      }
    }
    if (waiting.length) {
      const shown = play.miniBase && (play.miniBase.shownTiles || play.miniBase.tiles);
      for (const [wx, wy, x2, y2] of waiting) {
        // as it was drawn before, till it is drawn again (playChunksClear) - not the dark, not the map's blur
        const before = play.chunksBefore && play.chunksBefore.get(playChunkKey(wx, wy, half));
        if (before) { ctx.drawImage(before, x2, y2, chunkSize, chunkSize); continue; }
        if (shown) {
          const R = PLAY_MINI_PX, side = PLAY_CHUNK * R;
          ctx.imageSmoothingEnabled = true;
          ctx.drawImage(shown, (wx * PLAY_CHUNK - play.miniBase.left) * R, (wy * PLAY_CHUNK - play.miniBase.top) * R, side, side,
                        x2, y2, chunkSize, chunkSize);
          ctx.imageSmoothingEnabled = false;
        }
      }
    }
  }
  // EACH LAYER ON ITS OWN (2026-11-19: one great piece the page could not draw stopped the frame, and the walker was
  // never drawn - "agent 在play上的形象消失了"): a layer that fails is told once and the frame goes on.
  const layer = (name, draw) => {
    ctx.save();
    try { draw(); } catch (err) {
      ctx.restore(); ctx.save();                 // what it left half-set (a turn, a scale) put back
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1;
      play.layerFailed = play.layerFailed || new Set();
      if (!play.layerFailed.has(name)) { play.layerFailed.add(name); console.error(`play: ${name}`, err); playNote(`layer ${name} failed: ${err}`); }
    }
    ctx.restore();
  };
  // WHAT IS OVER WHAT, BY ONE TABLE (the user, 2026-11-21: "以后怎么防止出现这个问题"): every layer drawn in the order of
  // its height (PLAY_LAYERS), the walker put in at its own (playWalkerHeight) - swimming, under the rails and what runs
  // on them; on foot, over them. A layer that is not in the table is not drawn.
  const view = { size, c0, c1, r0, r1, far, scale };
  const walkerAt = playWalkerHeight() ?? PLAY_HEIGHTS.onFoot;   // riding: its mark far out, nothing else
  let walkerDrawn = false;
  for (const one of PLAY_LAYERS) {
    if (!walkerDrawn && one.h > walkerAt) { layer("walker", () => playWalkerDraw(size, scale)); walkerDrawn = true; }
    if (one.near && far) continue;
    if (one.when && !one.when(view)) continue;
    layer(one.name, () => one.draw(view));
  }
  if (!walkerDrawn) layer("walker", () => playWalkerDraw(size, scale));
}

/* HEIGHTS: WHAT IS OVER WHAT, ONE RULE FOR ALL (the user, 2026-11-21: "这种铁轨+水下，人应该在铁轨下" - "以后怎么防止出现这个
   问题" - "都做"). Each layer has its height; drawn lowest first. The walker's height is its own state's: in the water
   under the rails, the trains and the bridges' things; on foot over them; riding, drawn by what it rides. A new layer
   is put in this table with its height (tests/test_play_layers.py holds it to that, and to the order of the heights).
   `near`: not drawn far out; `when`: drawn only when it says. */
const PLAY_HEIGHTS = { ground: 1, built: 2, raised: 3, onFoot: 3.5, overhead: 4, sky: 5, screen: 6 };
const PLAY_LAYERS = [
  // THE GROUND, ITS MOTION AND WHAT LIES ON IT
  { name: "motion", h: 1.0, near: true, draw: (v) => { if (v.scale >= 1) playMotionDraw(v.size, v.c0, v.c1, v.r0, v.r1); else play.motionSeen = false; } },
  { name: "bushes", h: 1.1, near: true, draw: (v) => playBushesDraw(v.size, v.c0, v.c1, v.r0, v.r1, false) },
  { name: "coasters", h: 1.2, near: true, draw: (v) => playCoastersDraw(v.size) },
  { name: "routes", h: 1.3, near: true, draw: (v) => playRoutesDraw(v.size) },   // arrows and numbered signs on the floor
  // WHAT IS BUILT ON IT
  { name: "pieces", h: 2.0, draw: (v) => playPiecesDraw(v.size) },              // great pieces (playPiecePicture)
  { name: "fine things", h: 2.1, near: true, draw: (v) => playFineThingsDraw(v.size) },   // pictures and paintings
  { name: "facades", h: 2.2, draw: (v) => playFacadesDraw(v.size) },
  { name: "keepsakes", h: 2.3, near: true, draw: (v) => playKeepsakesDraw(v.size) },   // each keepsake's gold glow (2026-11-24)
  { name: "unseen keepsakes", h: 2.35, near: true, draw: (v) => playUnseenDraw(v.size) },   // not looked at yet (2026-12-15)
  // RAISED, AND WHAT MOVES: rails over the water, the lines and what runs on them, creatures, portals
  { name: "acts", h: 3.0, when: () => typeof playActDraw === "function", draw: (v) => playActDraw(v.size) },
  { name: "signs", h: 3.2, near: true, draw: (v) => playSignsDraw(v.size) },
  // (the walker on foot: PLAY_HEIGHTS.onFoot)
  // OVER THE WALKER
  { name: "bush over feet", h: 4.0, draw: (v) => playBushesDraw(v.size, v.c0, v.c1, v.r0, v.r1, true) },
  { name: "act over", h: 4.1, when: () => typeof playActOver === "function", draw: (v) => playActOver(v.size) },
  { name: "clouds over", h: 4.5, draw: (v) => playCloudsOverDraw(v.size, v.c0, v.c1, v.r0, v.r1, v.far) },
  // THE FOG OVER WHAT IS NOT EXPLORED (playExplored; the user, 2026-12-15: "类似英雄无敌的阴影"), near and far
  { name: "fog", h: 4.6, draw: (v) => playFogDraw(v.size) },
  // THE SKY OVER IT ALL (play-sky.js); THEN WHAT IS READ ON THE SCREEN, read at night as by day
  { name: "sky", h: 5.0, draw: () => playSkyDraw(play.ctx, play.canvas) },
  { name: "map", h: 6.0, draw: () => playMiniDraw() },
  { name: "said", h: 6.1, when: () => Boolean(play.saidAnchor), draw: () => playSaidDraw(...play.saidAnchor) },
  { name: "banner", h: 6.2, draw: () => playBannerDraw() },
];

/* The walker's height now - null when it rides (what it rides draws it). In the water: just over the ground, under the
   rails and what runs on them; else on foot. */
function playWalkerHeight() {
  if (play.ride) return null;
  if (play.swimming) return PLAY_HEIGHTS.ground + 0.5;
  return PLAY_HEIGHTS.onFoot;
}

/* The walker: zoomed out, a mark where it is; close, the watermelon - walking, jumping, swimming, sitting. */
function playWalkerDraw(size, scale) {
  const { ctx } = play;
  if (scale < 1) {                                             // zoomed out: where the walker is, a mark that can be seen
    const mx = play.me.x * size - play.camera.x, my = play.me.y * size - play.camera.y - size / 2;
    // SMALLER (the user, 2026-11-24: "你现在play的这个显示agent的圆太大了"): about half - a dot with a thin white ring.
    const r = Math.max(3, Math.round(3.5 * (window.devicePixelRatio || 1)));
    ctx.beginPath(); ctx.arc(mx, my, r, 0, Math.PI * 2);
    ctx.fillStyle = "#e5484d"; ctx.fill();
    ctx.lineWidth = Math.max(1, r / 3); ctx.strokeStyle = "#ffffff"; ctx.stroke();
  }
  // The watermelon, the way it goes; a step's frames while it walks, standing when not.
  const sheet = play.sheets.me;
  if (sheet && !play.ride) {
    const walking = play.keys.size > 0;
    const step = walking ? Math.floor(play.me.step * PLAY_STEPS_A_SECOND) % 4 : 0;
    const px = Math.round(play.me.x * size - play.camera.x - size / 2);
    const py = Math.round(play.me.y * size - play.camera.y - size + scale);
    const now = performance.now();
    play.dust = play.dust.filter((one) => now - one.at < PLAY_DUST_MS);
    for (const one of play.dust) {
      const age = (now - one.at) / PLAY_DUST_MS;
      const side = Math.max(1, Math.round(scale * (2.6 - age * 1.4)));
      ctx.fillStyle = `rgba(214, 190, 150, ${(0.75 * (1 - age)).toFixed(2)})`;
      ctx.fillRect(Math.round(one.x * size - play.camera.x + one.drift * age * size * 0.6 - side / 2),
                   Math.round(one.y * size - play.camera.y - age * size * 0.35 - side), side, side);
    }
    // A JUMP: up and down in a curve, its shadow left on the ground, smaller while it is up.
    const up = playJumpHeight();
    const shadow = 1 - up * 0.5;
    ctx.fillStyle = "rgba(0, 0, 0, 0.22)";
    ctx.beginPath();
    ctx.ellipse(px + size / 2, py + size - scale, size * 0.3 * shadow, size * 0.09 * shadow, 0, 0, Math.PI * 2);
    ctx.fill();
    if (play.swimming) {
      // In the water: its top half, bobbing; rings spreading round it.
      const bob = Math.round(Math.sin(now / 300) * scale);
      ctx.drawImage(sheet, step * 16, (PLAY_ME_ROWS[play.me.facing] || 0) * 16, 16, 9, px, py + bob + Math.round(size * 0.25), size, size * 9 / 16);
      for (let k = 0; k < 2; k += 1) {
        const u = ((now / 1200) + k / 2) % 1;
        ctx.strokeStyle = `rgba(255, 255, 255, ${(0.7 * (1 - u)).toFixed(2)})`;
        ctx.lineWidth = Math.max(1, scale * 0.6);
        ctx.beginPath(); ctx.ellipse(px + size / 2, py + size * 0.82, size * (0.35 + u * 0.4), size * (0.1 + u * 0.12), 0, 0, Math.PI * 2); ctx.stroke();
      }
    } else if (play.sit) {
      // Sitting: a little lower, a little squat.
      ctx.drawImage(sheet, 0, (PLAY_ME_ROWS[play.me.facing] || 0) * 16, 16, 16, px, py + Math.round(size * 0.12), size, Math.round(size * 0.88));
    } else {
      ctx.drawImage(sheet, (up > 0 ? 1 : step) * 16, (PLAY_ME_ROWS[play.me.facing] || 0) * 16, 16, 16, px,
                    py - Math.round(up * size * 0.7), size, size);
    }
    play.saidAnchor = [px + size / 2, py - Math.round(up * size * 0.7)];
  }
}

/* SIGNS (the user, 2026-11-17: "你的房间要加上门牌（代表日期，主题什么的），外场建筑，地标性建筑物也要有牌子"): a small
   wooden board by every door - the place's name, the day it was made and its style or kind; at the foot of every open
   place; and at every landmark, with its region's name. Drawn over the ground, crisp at every zoom, only in sight. */
const PLAY_LANDMARK_NAMES = { fountain: "Fountain", statue: "Statue", great_tree: "Great Tree", camp: "Camp", station: "Station",
                              stones: "Standing Stones", pond: "Pond", market: "Market", crystals: "Crystals", giant_pet: "Giant Pet",
                              rocket: "Rocket", ancient_ruins: "Ancient Ruins", mausoleum: "Mausoleum", fair: "Fairground",
                              greenhouse: "Greenhouse", christmas_tree: "Christmas Tree", lantern_gate: "Lantern Gate",
                              giant_heart: "Giant Heart", skyline: "Skyline", castle_keep: "Castle Keep",
                              candy_garden: "Candy Garden", chinese_garden: "Chinese Garden", broken_skyline: "Broken Skyline" };
/* WHEN A PLACE WAS LIVED (the user, 2026-11-17: "日期是这个project是什么时候的"): its own days - a task's, or the days
   drawn - else the days of the growth that made it; its building date apart, in its details only. */
function playLived(zone) {
  if (zone.days && zone.days[0]) return zone.days;
  const growth = (play.world.growths || []).find((one) => one.at === zone.made && one.days);
  return growth ? growth.days : null;
}
function playShort(text, most) {
  text = String(text || "").trim();
  if (text.length <= most) return text;
  const cut = text.slice(0, most);
  const space = cut.lastIndexOf(" ");
  return `${(space > most * 0.5 ? cut.slice(0, space) : cut).replace(/[\s,.;:·-]+$/, "")}…`;
}
/* A land's days: from the first lived of its places to the last; none lived, the days of the growth that opened it. */
function playRegionLived(region) {
  const all = play.world.zones.filter((one) => one.region === region.id).map(playLived).filter(Boolean);
  if (all.length) return [all.map((d) => d[0]).sort()[0], all.map((d) => d[1] || d[0]).sort().slice(-1)[0]];
  const growth = (play.world.growths || []).find((one) => one.at === region.made && one.days);
  return growth ? growth.days : null;
}
function playPeriod(days) {
  if (!days) return "";
  const [a, b] = days;
  if (!b || a === b) return a;
  return `${a} – ${a.slice(0, 4) === b.slice(0, 4) ? b.slice(5) : b}`;
}

/* THE WAY THROUGH, AS IT WAS LIVED (agent/playworld.py routes; the user, 2026-11-20: "agent要在室内和室外都有动线的概念，有
   箭头之类的标志，整体来说，跟着箭头/路牌走能够带user重走user在时序上对这些project的经历"; "包括一个项目内部发生的progress"):
   in each place, arrows on the floor from its door to the things of its work in the order it happened, a numbered
   sign by each; on a project's great ground, arrows from part to part as they began. Between places the road of their
   life and its signposts (play-regions.js playLifeRoad) go on in time. Worked out once for the map, kept. */
function playRouteMarks() {
  const map = play.map;
  if (!map || !play.world) return { arrows: [], stops: [] };
  if (map.routeMarks) return map.routeMarks;
  const marks = { arrows: [], stops: [] };
  map.routeMarks = marks;
  const routes = play.world.routes || {};
  const items = new Map((play.world.items || []).map((one) => [one.id, one]));
  const zones = new Map((map.zones || []).map((z) => [z.zone.id, z]));
  // DENSE AGAIN, EACH WAY ITS OWN COLOUR (the user, 2026-11-20: "道路地上的箭头可以密集一点，并且不同path用不同颜色，
  // 我刚刚说的不密只是说牌子不密"): an arrow every second step, one to a tile - the way that came first keeps it - and
  // each stretch of the road of their life its colour of PLAY_ARROW_COLOURS.
  const taken = new Set();
  let colour = 0;
  const arrow = (x, y, dx, dy, c) => {
    if (taken.has(`${x},${y}`)) return;
    taken.add(`${x},${y}`);
    marks.arrows.push({ x, y, dx, dy, c });
  };
  // ARROWS ON THE ROADS ONLY (the user, 2026-11-21: "屋内的地上的箭头太密了，屋内的就不要箭头好了"; "花园、广场 的箭头
  // 也不要，就保留道路上的箭头就行"): in a room, a garden, a square, on a great ground, the numbered signs alone tell
  // the order - each by the thing (or the part) it numbers.
  for (const [zoneId, stops] of Object.entries(routes.rooms || {})) {
    const z = zones.get(zoneId);
    if (!z) continue;
    const [fx, fy, fw, fh] = playFloorOf(z.zone);
    const solid = new Set();
    for (const one of play.world.items || []) {
      if (one.zone !== zoneId || one.hang || one.on || PLAY_UNDER_KINDS.has(one.kind)) continue;
      const [w, h] = playItemSize(one);
      for (let dx = 0; dx < w; dx += 1) for (let dy = 0; dy < h; dy += 1) solid.add(`${one.x + dx},${one.y + dy}`);
    }
    const free = (x, y) => x >= fx && y >= fy && x < fx + fw && y < fy + fh && !solid.has(`${x},${y}`);
    const beside = (one) => {                                   // where one stands to look at it: a sign only where one can
      const [w, h] = playItemSize(one);
      const ring = [];
      for (let dx = 0; dx < w; dx += 1) ring.push([one.x + dx, one.y + h], [one.x + dx, one.y - 1]);
      for (let dy = 0; dy < h; dy += 1) ring.push([one.x - 1, one.y + dy], [one.x + w, one.y + dy]);
      return ring.find(([x, y]) => free(x, y)) || null;
    };
    stops.forEach((id, n) => {
      const one = items.get(id);
      if (one && beside(one)) marks.stops.push({ x: one.x, y: one.y, n: n + 1, of: stops.length, item: one });
    });
  }
  // OUTSIDE, THE ROAD OF THEIR LIFE (play-regions.js playLifeRoad): arrows all along it, the way time went - on every
  // road however short (the user, 2026-11-20: "不需要等地图够大").
  // ONE ARROW WHERE WAYS MEET (the user, 2026-11-21: "这种小块地里有好多道路标记的看着很杂乱，能合并成一个新颜色的（表示
  // 总体的方向）"): an arrow at most every PLAY_ARROW_APART tiles each way - the roads side by side share it; where
  // more than one stretch passes, one arrow of its own colour (PLAY_ARROW_MERGED) pointing the way they go together
  // (their steps summed; going both ways alike, the later stretch's way).
  const near = [], grid = new Map();
  for (const path of (map.life && map.life.routes) || []) {
    const c = colour++;                                         // each stretch of it its own colour
    for (let k = 2; k < path.length - 2; k += 3) {
      const [x, y] = path[k], [nx, ny] = path[k + 1];
      const dx = Math.sign(nx - x), dy = Math.sign(ny - y);
      const gx = Math.floor(x / 3), gy = Math.floor(y / 3);
      let by = null;
      for (let ox = -1; ox <= 1 && !by; ox += 1) for (let oy = -1; oy <= 1 && !by; oy += 1) {
        by = (grid.get(`${gx + ox},${gy + oy}`) || []).find((one) => Math.max(Math.abs(one.x - x), Math.abs(one.y - y)) <= PLAY_ARROW_APART) || null;
      }
      if (!by) {
        const one = { x, y, dx, dy, c, sx: dx, sy: dy, last: [dx, dy], ways: new Set([c]) };
        near.push(one);
        if (!grid.has(`${gx},${gy}`)) grid.set(`${gx},${gy}`, []);
        grid.get(`${gx},${gy}`).push(one);
        continue;
      }
      by.sx += dx; by.sy += dy; by.last = [dx, dy]; by.ways.add(c);
    }
  }
  for (const one of near) {
    if (one.ways.size > 1) {
      const [dx, dy] = one.sx || one.sy
        ? (Math.abs(one.sx) >= Math.abs(one.sy) ? [Math.sign(one.sx), 0] : [0, Math.sign(one.sy)]) : one.last;
      if (!taken.has(`${one.x},${one.y}`)) { taken.add(`${one.x},${one.y}`); marks.arrows.push({ x: one.x, y: one.y, dx, dy, merged: true }); }
    } else arrow(one.x, one.y, one.dx, one.dy, one.c);
  }
  for (const [groundId, parts] of Object.entries(routes.grounds || {})) {
    if (!map.blocked || !zones.get(groundId)) continue;
    const outs = parts.map((id) => zones.get(id)).filter(Boolean);
    outs.forEach((z, n) => marks.stops.push({ x: z.out[0], y: z.out[1] - 1, n: n + 1, of: outs.length, zone: z.zone }));
  }
  return marks;
}
/* Where more than one way passes: one arrow, white (none of the ways' own colours), the way they go together; no two
   arrows nearer than this many tiles across or down. */
const PLAY_ARROW_MERGED = "rgba(255, 255, 255, 0.95)";
const PLAY_ARROW_APART = 2;
/* The colours of the ways on the ground, one after another - light enough to read on grass, stone and wood. */
const PLAY_ARROW_COLOURS = ["rgba(255, 236, 170, 0.88)", "rgba(140, 210, 255, 0.88)", "rgba(255, 160, 150, 0.88)",
                            "rgba(170, 240, 170, 0.88)", "rgba(215, 180, 255, 0.88)", "rgba(255, 200, 120, 0.88)",
                            "rgba(255, 170, 220, 0.88)", "rgba(120, 230, 220, 0.88)"];
function playRoutesDraw(size) {
  const { arrows, stops } = playRouteMarks();
  if (!arrows.length && !stops.length) return;
  const { ctx, canvas } = play;
  const seen = (x, y) => !(x < -size || y < -size || x > canvas.width + size || y > canvas.height + size);
  ctx.save();
  ctx.fillStyle = "rgba(255, 236, 170, 0.82)";
  ctx.strokeStyle = "rgba(90, 60, 20, 0.55)";
  ctx.lineWidth = Math.max(1, size / 16);
  for (const one of arrows) {                                  // a chevron on the floor, the way to go
    const cx = one.x * size - play.camera.x + size / 2, cy = one.y * size - play.camera.y + size / 2;
    if (!seen(cx, cy)) continue;
    const r = size * 0.28, ang = Math.atan2(one.dy, one.dx);
    ctx.fillStyle = one.merged ? PLAY_ARROW_MERGED : PLAY_ARROW_COLOURS[(one.c || 0) % PLAY_ARROW_COLOURS.length];
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(ang) * r, cy + Math.sin(ang) * r);
    ctx.lineTo(cx + Math.cos(ang + 2.4) * r, cy + Math.sin(ang + 2.4) * r);
    ctx.lineTo(cx + Math.cos(ang + Math.PI) * r * 0.25, cy + Math.sin(ang + Math.PI) * r * 0.25);
    ctx.lineTo(cx + Math.cos(ang - 2.4) * r, cy + Math.sin(ang - 2.4) * r);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }
  const fontPx = Math.max(10, Math.round(size * 0.36));
  ctx.font = `bold ${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const one of stops) {                                   // a small numbered sign by each stop: its place in time
    const cx = one.x * size - play.camera.x + size * 0.15, cy = one.y * size - play.camera.y - size * 0.15;
    if (!seen(cx, cy)) continue;
    const r = fontPx * 0.78;
    ctx.fillStyle = "#7a4e22";
    ctx.fillRect(cx - 1, cy, 2, r * 1.6);                      // its little pole
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = one.n === 1 ? "#f2c94c" : "#fff4d6";
    ctx.fill();
    ctx.strokeStyle = "#7a4e22";
    ctx.lineWidth = Math.max(1.5, fontPx / 8);
    ctx.stroke();
    ctx.fillStyle = "#4a2e10";
    ctx.fillText(String(one.n), cx, cy + 0.5);
  }
  ctx.restore();
}

function playSigns() {
  const index = play.map;
  if (!index || !index.zones) return [];
  if (index.signs) return index.signs;
  const signs = [];
  for (const one of index.zones) {
    const zone = one.zone;
    const at = one.garden ? [zone.x + zone.w / 2, zone.y + 1 + zone.h + 0.9] : [one.door + PLAY_DOOR_W + 1.6, zone.y + 3 + zone.h + 3.2];
    const label = (one) => playWords((one[0].toUpperCase() + one.slice(1)).replace(/_/g, " "));   // "Sea tunnel"
    const kind = zone.style ? label(zone.style) : label(zone.kind);
    // A task's place: its own name always on its sign (the user: a project's room had no sign with the project's name).
    const title = zone.task_title && !String(zone.name || "").toLowerCase().includes(zone.task_title.toLowerCase()) ? zone.task_title : "";
    const lived = playPeriod(playLived(zone));
    signs.push({ at, name: zone.name || zone.kind, under: [lived, kind].filter(Boolean).join(" · "), zone, kind, title,
                 ...(zone.great ? { great: true } : {}) });
  }
  const life = index.life || { posts: [], order: [] };
  for (const post of life.posts) {
    const to = post.to.zone, n = life.order.indexOf(post.to) + 1;
    // TO ANOTHER LAND, BY WHICH LINE AND WHERE TO GET OFF (the user, 2026-11-20: "动线里可以包括交通工具的规划";
    // "指向车站/飞机/轮船要说明去哪下车"): the line that stops in both lands, and its stop by the place.
    const ride = !post.start && post.from && typeof playRideBetween === "function"
      ? playRideBetween(post.from.region, post.to.region) : null;
    const by = ride ? playWords("Take the {0}, get off at {1}").replace("{0}", playWords(playLineWords(ride.line) || ""))
      .replace("{1}", ride.off.name || "") : "";
    signs.push({ at: [post.x + 0.5, post.y + 0.9], post, zone: to, name: post.start ? playWords("Start of your story") : to.name || to.kind,
                 under: post.start ? playPeriod(playLived(to))
                   : [by, `${n} / ${life.order.length} · ${playPeriod(playLived(to))}`].filter(Boolean).join(" · ") });
  }
  for (const mark of index.landmarks || []) {
    signs.push({ at: [mark.cx + 0.5, mark.square[3] - 0.2], name: playWords(PLAY_LANDMARK_NAMES[mark.landmark] || mark.landmark),
                 under: mark.region.name || "", region: mark.region });
  }
  index.signs = signs;
  return signs;
}

/* A GREAT GROUND'S SIGN THE LARGER (the user, 2026-12-02: "如果是大块地的牌子，应该要大一些"): its letters this much
   larger than its parts' and every other place's. */
const PLAY_GREAT_SIGN = 1.5;
function playSignFont(sign, fontPx) {
  return sign && sign.great ? Math.round(fontPx * PLAY_GREAT_SIGN) : fontPx;
}
/* WHERE A SIGN'S BOARD WOULD BE (playSignsDraw, playPostDraw - the same sums): its left, right, top, bottom on the
   screen, before any raising. */
function playSignBox(sign, x, y, size, fontPx) {
  const { ctx } = play;
  ctx.save();
  let box;
  if (sign.post) {
    const px = Math.round(fontPx * 0.72);
    ctx.font = `bold ${px}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const w = Math.min(ctx.measureText(sign.name).width, px * 9.5) + Math.round(px * 0.4) * 2;
    const h = Math.round(px * 1.5), tip = Math.round(h * 0.55), top = y - Math.round(size * 1.35) - Math.round(h * 0.2);
    box = sign.post.dx < 0 ? { left: x - w - tip / 2, right: x + tip / 2, top, bottom: top + h }
      : { left: x - tip / 2, right: x + w + tip, top, bottom: top + h };
  } else {
    fontPx = playSignFont(sign, fontPx);
    ctx.font = `bold ${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const nameW = Math.min(ctx.measureText(sign.name).width, fontPx * 13.5);
    ctx.font = `${Math.round(fontPx * 0.8)}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const underW = sign.under ? ctx.measureText(sign.under).width : 0;
    const pad = Math.round(fontPx * 0.45), w = Math.max(nameW, underW) + pad * 2;
    const h = Math.round(fontPx * (sign.under ? 2.3 : 1.4)) + pad, top = y - h - Math.round(fontPx * 0.6);
    box = { left: x - w / 2, right: x + w / 2, top, bottom: top + h };
  }
  ctx.restore();
  return box;
}
function playPostDraw(sign, x, y, size, fontPx, lift = 0) {
  const { ctx } = play;
  const post = sign.post, u = Math.max(2, Math.round(play.scale * 0.5));
  const px = Math.round(fontPx * 0.72);
  ctx.save();
  ctx.font = `bold ${px}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
  let name = sign.name;
  const most = px * 9;
  if (ctx.measureText(name).width > most) {
    while (name.length > 1 && ctx.measureText(`${name}…`).width > most) name = name.slice(0, -1);
    name = `${name.trimEnd()}…`;
  }
  const textW = ctx.measureText(name).width, pad = Math.round(px * 0.4);
  const h = Math.round(px * 1.5), tip = Math.round(h * 0.55);
  const w = textW + pad * 2;
  const foot = y, top = foot - Math.round(size * 1.35) - lift;
  ctx.fillStyle = "#5c3317";                                     // its post
  ctx.fillRect(x - u, top, u * 2, foot - top);
  // The board: pointing left or right the way the road goes; up or down, a small arrow on it instead.
  const left = post.dx < 0;
  const bx = left ? x - w + tip / 2 : x - tip / 2, by = top - Math.round(h * 0.2);
  ctx.beginPath();
  if (left) { ctx.moveTo(bx - tip, by + h / 2); ctx.lineTo(bx, by); ctx.lineTo(bx + w, by); ctx.lineTo(bx + w, by + h); ctx.lineTo(bx, by + h); }
  else { ctx.moveTo(bx, by); ctx.lineTo(bx + w, by); ctx.lineTo(bx + w + tip, by + h / 2); ctx.lineTo(bx + w, by + h); ctx.lineTo(bx, by + h); }
  ctx.closePath();
  ctx.fillStyle = post.start ? "#d8a24a" : "#c98f4e";
  ctx.fill();
  ctx.lineWidth = u; ctx.strokeStyle = "#3b2414"; ctx.stroke();
  ctx.fillStyle = "#2a170b";
  ctx.textBaseline = "middle";
  let text = name;
  if (post.dy < 0) text = `↑ ${name}`; else if (post.dy > 0) text = `↓ ${name}`;
  ctx.fillText(text, bx + pad - (post.dy ? 0 : 0), by + h / 2 + 1);
  ctx.restore();
}

/* SIGNS IN STYLES (the user, 2026-11-17: "那个牌匾（标志）也有几种style"): a place's own, said by the agent ("sign"); else
   by its building's style or its land - gilt for a mansion, metal for the future, a scroll for magic, stone for ruins,
   red and gold for the New Year, pink for Valentine's, neon at a fair; wood the rest. */
const PLAY_SIGN_STYLES = {
  wood: { post: "#5c3317", edge: "#3b2414", face: "#c98f4e", light: "#e8bf86", ink: "#2a170b", under: "#4a2c14", shape: "rect" },
  stone: { post: "#6b6760", edge: "#3e3c38", face: "#a8a39a", light: "#cdc8be", ink: "#26241f", under: "#3c3934", shape: "arch" },
  metal: { post: "#4a5160", edge: "#1f2430", face: "#3a4252", light: "#6fe3ff", ink: "#e8f6ff", under: "#9fd8ee", shape: "rect", glow: "rgba(111, 227, 255, 0.6)" },
  scroll: { post: "#5c3317", edge: "#6b4a2a", face: "#efe0bb", light: "#fff4d6", ink: "#3b2a14", under: "#5e4628", shape: "scroll" },
  neon: { post: "#333", edge: "#141418", face: "#22202a", light: "#ff5fb0", ink: "#ffe36e", under: "#ff9ed0", shape: "round", glow: "rgba(255, 95, 176, 0.75)" },
  gold: { post: "#5c3317", edge: "#7a5410", face: "#3a2412", light: "#f2c94c", ink: "#f2c94c", under: "#e9d49a", shape: "rect" },
  red: { post: "#5c1a14", edge: "#7a5410", face: "#b8242c", light: "#f2c94c", ink: "#f8d66a", under: "#ffe9b0", shape: "rect" },
  pink: { post: "#b0577f", edge: "#a23e6e", face: "#ffc6dc", light: "#fff0f6", ink: "#7a1f4a", under: "#9a3f68", shape: "round" },
};
const PLAY_SIGN_BY_STYLE = { mansion: "gold", classic: "gold", futuristic: "metal", industrial: "metal", modern: "metal",
                             magic: "scroll", zen: "scroll", ruins: "stone", haunted: "stone", toy: "neon", sky: "pink" };
const PLAY_SIGN_BY_LAND = { newyear: "red", valentine: "pink", funfair: "neon", city: "metal", scifi: "metal", space: "metal",
                            ruins: "stone", graveyard: "stone", halloween: "stone", enchanted: "scroll", skycity: "gold",
                            underwater: "metal", castle: "stone", chinese: "red", toytown: "pink", wasteland: "metal" };
function playSignStyle(sign) {
  const zone = sign.zone, region = (zone && play.map && play.map.byId && play.map.regions[play.map.byId[zone.region]]) || sign.region;
  return (zone && zone.sign) || (zone && PLAY_SIGN_BY_STYLE[zone.style]) || (region && PLAY_SIGN_BY_LAND[region.biome]) || "wood";
}
function playSignPlate(ctx, look, left, top, w, h, u, x, fontPx) {
  ctx.fillStyle = look.post;                                     // its post
  ctx.fillRect(x - u, top + h, u * 2, Math.round(fontPx * 0.6));
  const r = look.shape === "round" ? Math.min(h / 2, fontPx * 0.5) : 0;
  const path = (grow) => {
    const L = left - grow, T = top - grow, W = w + 2 * grow, H = h + 2 * grow;
    ctx.beginPath();
    if (look.shape === "arch") { ctx.moveTo(L, T + H); ctx.lineTo(L, T + H * 0.35); ctx.quadraticCurveTo(L + W / 2, T - H * 0.35, L + W, T + H * 0.35); ctx.lineTo(L + W, T + H); ctx.closePath(); }
    else if (r) { ctx.roundRect ? ctx.roundRect(L, T, W, H, r + grow) : ctx.rect(L, T, W, H); }
    else ctx.rect(L, T, W, H);
  };
  ctx.fillStyle = look.edge; path(u); ctx.fill();
  ctx.fillStyle = look.face; path(0); ctx.fill();
  if (look.shape === "scroll") {                                 // its rolled ends
    ctx.fillStyle = look.edge;
    ctx.fillRect(left - u * 2.5, top - u, u * 2, h + 2 * u);
    ctx.fillRect(left + w + u * 0.5, top - u, u * 2, h + 2 * u);
  }
  ctx.fillStyle = look.light;
  if (look.shape === "rect" || look.shape === "scroll") ctx.fillRect(left, top, w, u);
  if (look.glow) { ctx.strokeStyle = look.light; ctx.lineWidth = Math.max(1, u * 0.6); path(-u * 0.6); ctx.stroke(); }
}

function playSignsDraw(size) {
  const signs = playSigns();
  if (!signs.length) return;
  const { ctx, canvas } = play;
  const baseFont = Math.max(14, Math.round(play.scale * 4.2));  // larger (the user, 2026-11-17: "门牌标志字体大一点")
  let fontPx = baseFont;                                         // each board's own (playSignFont)
  // NONE OVER ANOTHER (the user, 2026-11-19: "你很多门牌都互相遮挡，要用代码防止这个"): each sign's board where it would be
  // drawn, the places' boards first, the nearer first; one that would cover a board already placed raised over it - a
  // post's pole made as much longer - till it is clear.
  // STILL WHILE THE VIEW MOVES (the user, 2026-11-20: "这里四个牌子我移动view的时候会不停闪"): worked out once for the
  // whole world at this size - where each board stands in the world, not on the screen - and kept till the size or the
  // signs change; worked out each frame from the screen, a pixel of rounding or a board coming into sight lifted one
  // and dropped it again, frame after frame.
  const sizeKey = `${size}|${fontPx}`;
  if (!play.signLifts || play.signLifts.key !== sizeKey || play.signLifts.signs !== signs) {
    const placed = [], kept = new Map();
    // a great ground's board placed first: its parts' raised over it, never it over them
    const all = signs.map((sign) => ({ sign, x: Math.round(sign.at[0] * size), y: Math.round(sign.at[1] * size) }))
      .sort((a, b) => (Boolean(a.sign.post) - Boolean(b.sign.post)) || (Boolean(b.sign.great) - Boolean(a.sign.great)) || b.y - a.y);
    for (const one of all) {
      const box = playSignBox(one.sign, one.x, one.y, size, fontPx);
      let lift = 0;
      for (let tries = 0; tries < 12; tries += 1) {
        const hit = placed.find((b) => box.left < b.right + 3 && box.right + 3 > b.left && box.top - lift < b.bottom + 3 && box.bottom - lift + 3 > b.top);
        if (!hit) break;
        lift = Math.ceil(box.bottom - hit.top + 4);
      }
      placed.push({ left: box.left, right: box.right, top: box.top - lift, bottom: box.bottom - lift });
      kept.set(one.sign, lift);
    }
    play.signLifts = { key: sizeKey, signs, lifts: kept };
  }
  const lifts = play.signLifts.lifts;
  const order = signs.map((sign) => ({ sign, x: Math.round(sign.at[0] * size - play.camera.x), y: Math.round(sign.at[1] * size - play.camera.y) }))
    .filter(({ x, y }) => !(x < -200 || x > canvas.width + 200 || y < -60 || y > canvas.height + 60))
    .sort((a, b) => (Boolean(a.sign.post) - Boolean(b.sign.post)) || b.y - a.y);
  for (let { sign, x, y } of order.slice().reverse()) {
    const lift = lifts.get(sign) || 0;
    fontPx = baseFont;
    if (sign.post) { playPostDraw(sign, x, y, size, fontPx, lift); continue; }
    fontPx = playSignFont(sign, baseFont);
    ctx.save();
    ctx.font = `bold ${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const most = fontPx * 13;                                    // a sign's width at the most
    if (ctx.measureText(sign.name).width > most) {
      let cut = sign.name;
      while (cut.length > 1 && ctx.measureText(`${cut}…`).width > most) cut = cut.slice(0, -1);
      sign = { ...sign, name: `${cut.trimEnd()}…` };
    }
    const nameW = ctx.measureText(sign.name).width;
    ctx.font = `${Math.round(fontPx * 0.8)}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const underW = sign.under ? ctx.measureText(sign.under).width : 0;
    const pad = Math.round(fontPx * 0.45), w = Math.max(nameW, underW) + pad * 2;
    const h = Math.round(fontPx * (sign.under ? 2.3 : 1.4)) + pad;
    const left = Math.round(x - w / 2), top = y - h - Math.round(fontPx * 0.6) - lift;
    const u = Math.max(2, Math.round(play.scale * 0.6));
    const look = PLAY_SIGN_STYLES[playSignStyle(sign)] || PLAY_SIGN_STYLES.wood;
    if (lift) { ctx.fillStyle = look.post || "#5c3317"; ctx.fillRect(x - u, top + h, u * 2, lift); }   // raised: on a longer post
    playSignPlate(ctx, look, left, top, w, h, u, x, fontPx);
    ctx.textBaseline = "top";
    ctx.font = `bold ${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    if (look.glow) { ctx.shadowColor = look.glow; ctx.shadowBlur = fontPx * 0.6; }
    ctx.fillStyle = look.ink;
    ctx.fillText(sign.name, left + (w - nameW) / 2, top + pad * 0.8);
    if (sign.under) {
      ctx.font = `${Math.round(fontPx * 0.8)}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
      ctx.fillStyle = look.under;
      ctx.fillText(sign.under, left + (w - underW) / 2, top + pad * 0.8 + fontPx * 1.15);
    }
    ctx.shadowBlur = 0;
    ctx.restore();
  }
}

/* -- a ROOM'S NAME, LARGE, on a wooden sign (the user: "到一个不同的区域要大屏幕显示名字 ... 和星露谷物语的style相似"): its
   words written small and drawn larger without smoothing - pixels as the world's; shown, then gone. -- */
const PLAY_BANNER_MS = 2600, PLAY_BANNER_WORDS_MS = 7000;
function playBannerDraw() {
  const banner = play.banner;
  if (!banner) return;
  const age = performance.now() - banner.at;
  // A land's title stays as long as its words take to read (the user, 2026-11-19: "每个区域的title, 要加上用户心情，和agent
  // 说的话，比如安慰什么的").
  const lasts = banner.feeling || banner.toThem ? PLAY_BANNER_WORDS_MS : PLAY_BANNER_MS;
  if (age > lasts) { play.banner = null; return; }
  const fade = Math.min(1, age / 250, (lasts - age) / 400);
  const { ctx, canvas } = play;
  const unit = Math.max(2, Math.round(play.scale * 0.8));
  if (!banner.words) {
    const small = document.createElement("canvas");
    const write = small.getContext("2d", PLAY_OFF_PAGE);
    const font = `bold 13px "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", system-ui, sans-serif`;
    write.font = font;
    const wide = Math.ceil(write.measureText(banner.name).width) + 2;
    const under = banner.since ? Math.ceil((write.font = `bold 10px Consolas, "Courier New", monospace`, write.measureText(banner.since).width)) : 0;
    small.width = Math.max(wide, under) + 2;
    small.height = banner.since ? 31 : 18;
    write.font = font;
    write.textBaseline = "top";
    write.fillStyle = "#3b2414";
    write.fillText(banner.name, Math.round((small.width - wide) / 2) + 1, 2);
    if (banner.since) {
      write.font = `bold 10px Consolas, "Courier New", monospace`;
      write.fillStyle = "#6b4a2a";
      write.fillText(banner.since, Math.round((small.width - under) / 2), 19);
    }
    // Hard edges: every half-lit pixel made whole or nothing, as a pixel font's.
    const data = write.getImageData(0, 0, small.width, small.height);
    for (let i = 3; i < data.data.length; i += 4) data.data[i] = data.data[i] > 80 ? 255 : 0;
    write.putImageData(data, 0, 0);
    banner.words = small;
  }
  const words = banner.words;
  const w = (words.width + 14) * unit, h = (words.height + 10) * unit;
  const x = Math.round((canvas.width - w) / 2), y = Math.round(canvas.height * 0.16);
  ctx.save();
  ctx.globalAlpha = fade;
  // The sign: a dark edge, a lighter wood rim, the board - square corners notched, as pixel signs are.
  const rect = (fill, inset) => {
    ctx.fillStyle = fill;
    ctx.fillRect(x + inset * unit + unit, y + inset * unit, w - 2 * inset * unit - 2 * unit, h - 2 * inset * unit);
    ctx.fillRect(x + inset * unit, y + inset * unit + unit, w - 2 * inset * unit, h - 2 * inset * unit - 2 * unit);
  };
  rect("#3b2414", 0);
  rect("#c27a3a", 1);
  rect("#8a4f24", 2);
  rect("#f3d7a4", 3);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(words, x + 7 * unit, y + 5 * unit, words.width * unit, words.height * unit);
  if (banner.feeling || banner.toThem) {
    // UNDER IT, HOW THESE DAYS FELT AND WHAT THE AGENT SAYS TO THEM: a card of its own, in the world's own words.
    const px = Math.max(13, Math.round(play.scale * 4));
    ctx.font = `${px}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const most = Math.min(canvas.width * 0.8, px * 26);
    // ITS LINES BROKEN ONCE, NOT EACH FRAME (the user, 2026-11-24: "我现在play, 还是会shift 走的时候，走两步就卡"): measured
    // letter by letter at every frame of its seven seconds, a land's words took 20-40 ms of each frame as one ran into it.
    const fit = `${px}|${most}`;
    if (!banner.card || banner.card.fit !== fit) {
      const wrap = (text) => {
        const out = [];
        let line = "";
        for (const ch of String(text || "")) {
          if (ctx.measureText(line + ch).width > most && line) { out.push(line); line = ""; }
          line += ch;
        }
        if (line) out.push(line);
        return out;
      };
      const lines = [...(banner.feeling ? wrap(banner.feeling).map((one) => ["feeling", one]) : []),
                     ...(banner.toThem ? wrap(banner.toThem).map((one) => ["words", one]) : [])].slice(0, 6);
      banner.card = { fit, rows: lines, wide: Math.max(...lines.map(([, one]) => ctx.measureText(one).width)) };
    }
    const rows = banner.card.rows;
    const cw = banner.card.wide + px * 1.6, ch = rows.length * px * 1.45 + px;
    const cx = Math.round((canvas.width - cw) / 2), cy = y + h + px * 0.6;
    ctx.fillStyle = "rgba(43, 28, 16, 0.82)";
    ctx.fillRect(cx, cy, cw, ch);
    ctx.textBaseline = "top";
    rows.forEach(([kind, one], n) => {
      ctx.fillStyle = kind === "feeling" ? "#f3d7a4" : "#fff6e8";
      ctx.font = `${kind === "feeling" ? "bold " : "italic "}${px}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
      ctx.fillText(one, cx + px * 0.8, cy + px * 0.5 + n * px * 1.45);
    });
  }
  ctx.restore();
}

/* A region's tune outdoors: its own if the agent wrote one, else its land's. Its other sounds come from its things. */
function playRegionSound(region) {
  if (!region) return null;
  // ITS LAST STRETCH'S MUSIC (region.mood_look.music, 2026-12-02: "要的"), else the land's own.
  const look = region.mood_look || {};
  return { id: `region-${region.id}`, kind: region.land.tune || "town", music: look.music || region.music,
           scene: region.scene || "" };
}

/* Words the page's language has for a text of its own (the starting village's name, the hints). */
function playWords(text) {
  const own = playLanguage();
  if (own === "en") return text;                                  // Play in English, whatever the page is in
  if (play.wordsZh && typeof play.wordsZh[text] === "string") return play.wordsZh[text];
  try { return (window.interfaceLanguage && window.interfaceLanguage.lookUp(text)) || text; } catch (_err) { return text; }
}

/* WHAT IS HEARD FROM WHERE THE WALKER IS (play-sound.js playSoundHear): each sound from the things near that make it -
   the nearest of each, fading out by its reach; through a wall (in a room and it outside, or the other way) little. */
const PLAY_ITEM_SOUND = { fireplace: "fire", stove: "fire", fountain: "water", candelabra: "", wall_torch: "fire" };
const PLAY_REACH = { fire: 6, water: 7, birds: 8, crowd: 9 };
function playHeard() {
  const out = { water: 0, fire: 0, birds: 0, crowd: 0 };
  const map = play.map;
  if (!map || !play.world) return out;
  const mx = play.me.x, my = play.me.y, here = play.zone ? play.zone.id : "";
  const hear = (sound, x, y, room) => {
    const d = Math.hypot(x - mx, y - my), reach = PLAY_REACH[sound];
    if (d >= reach) return;
    const through = (room || "") === here ? 1 : 0.15;
    out[sound] = Math.max(out[sound], (1 - d / reach) ** 2 * through);
  };
  for (const item of play.world.items) {
    const sound = PLAY_ITEM_SOUND[item.kind];
    if (sound) hear(sound, item.x + 0.5, item.y + 0.5, item.zone);
  }
  // FROM THE BLOCKS LAID ONLY (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的"): heard four times a second,
  // the nine blocks round the walker were laid here whole - a new block's neighbours in one go on each crossing; now
  // laid a little each frame (playPrepWanted), heard once they are.
  const bx = Math.floor(mx / PLAY_CHUNK), by = Math.floor(my / PLAY_CHUNK);
  for (let cy = by - 1; cy <= by + 1; cy += 1) {
    for (let cx = bx - 1; cx <= bx + 1; cx += 1) {
      const block = map.laid.get(`${cx},${cy}`);
      if (block) for (const one of block.deco) if (one.sound) hear(one.sound, one.x + one.spec[3] / 2, one.y + one.spec[4] / 2, "");
    }
  }
  // Water as it lies - the nearest of it within reach.
  const reach = PLAY_REACH.water;
  for (let y = Math.floor(my - reach); y <= my + reach; y += 1) {
    for (let x = Math.floor(mx - reach); x <= mx + reach; x += 1) {
      const cell = playCellIfLaid(map, x, y);
      if (cell && cell[0].ground[cell[1]].startsWith("water")) hear("water", x + 0.5, y + 0.5, "");
    }
  }
  return out;
}

/* THE STATUS BAR (the user, 2026-11-17: "你的world 要显示，是基于截止到XX日期前的activity画的"; "要有一个状态栏，显示当前
   季节（季节是根据日程发生的季节），然后阴晴圆缺，天气"): what the world is drawn from, up to which day; then the
   game's own: the land the walker is in (no more its moon, 2026-11-23), the weather there, and its hour. */
/* The land the walker is in, in words (the status bar): its name as the world shows it, and its scene - "秋光里的黎明发射场 ·
   发射场" - the scene left out where the name is just it, or where it has none; the house alone, "Home". */
function playSceneWords(scene) {
  const words = String(scene || "").replace(/_/g, " ").trim();
  return words ? playWords(words.charAt(0).toUpperCase() + words.slice(1)) : "";
}
function playLandWords(region, closed) {
  if (closed) return playWords("Home");
  if (!region) return "";
  const name = playWords(String(region.name || "").trim()), scene = playSceneWords(region.scene);
  if (!name) return scene;
  return scene && name !== scene ? `${name} · ${scene}` : name;
}
const PLAY_WEATHER_MARKS = { fair: ["Fair", "☀"], cloudy: ["Cloudy", "☁"], rain: ["Rain", "🌧"], snow: ["Snow", "❄"], fog: ["Fog", "🌫"],
                             storm: ["Thunderstorm", "⛈"], wind: ["Gale", "💨"], sandstorm: ["Sandstorm", "🏜"], tornado: ["Tornado", "🌪"] };
/* Its calls waiting for tokens, in words (playLoadWorld's play.held): "paused - not enough tokens, back about 15:45";
   SAVE - a pace, not a shortage (the user, 2026-11-28: "本周用得偏快，可选功能暂停") - "paused - used fast this week, optional
   features wait", back by its window's reset at the latest. */
const PLAY_USED_FAST = { "5h": "paused - used fast in these 5 hours, optional features wait",
  "7d": "paused - used fast this week, optional features wait", "": "paused - used fast, optional features wait" };
const PLAY_WARNED = { "5h": "paused - Claude says use is high in these 5 hours, optional features wait",
  "7d": "paused - Claude says use is high this week, optional features wait",
  "": "paused - Claude says use is high, optional features wait" };
function playHeldWords(held) {
  const at = new Date((held && held.back) || "");
  const said = held && held.why === "warning" ? PLAY_WARNED : PLAY_USED_FAST;
  const fast = held && held.level === "save" ? playWords(said[held.window] || said[""]) : "";
  if (!held || !held.back || Number.isNaN(at.getTime())) return fast || playWords("paused - not enough tokens");
  const now = new Date();
  const lang = playLanguage() === "zh" ? "zh-CN" : "en";
  const clock = at.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  const when = at.toDateString() === now.toDateString() ? clock
    : at - now < 6 * 86400000 ? `${at.toLocaleDateString(lang, { weekday: "short" })} ${clock}`
      : `${at.toLocaleDateString(lang, { month: "numeric", day: "numeric" })} ${clock}`;
  if (fast) return playWords("{0} - back by {1} at the latest").replace("{0}", fast).replace("{1}", when);
  return playWords("paused - not enough tokens, back about {0}").replace("{0}", when);
}
function playStatus() {
  const note = play.el && play.el.querySelector(".side-play-growing");
  if (!note) return;
  const lines = [];
  if (play.upTo || play.held) {
    lines.push([play.upTo ? playWords("Drawn from your activity up to {0}").replace("{0}", play.upTo) : "",
                play.held ? playHeldWords(play.held) : play.growing ? playWords("adding more...") : ""].filter(Boolean).join(" · "));
  }
  // IN THE GAME NO DATE, NO SEASON (the user, 2026-11-17: "游戏里是没有日期的，季节什么也不会变化，只有天气和白天晚上（并且
  // 游戏里时间是一直会走的，程序没开也会走)"): the land one is in, the weather, and the game's hour - which runs
  // on whether the application is open or not.
  // THE HOUSE ALONE, SAID (the user, 2026-11-19): the world outside comes when the agent knows how their days feel.
  if (play.map && play.map.closed) lines.push(playWords("Only your home for now - the world outside opens once I know how your days feel"));
  // the land as the world laid now has it (its name given when the house's land opened, 2026-11-23) - and where the walker
  // stands if no step has said it yet (THE TIME AND THE WEATHER ALWAYS SAID: the user, 2026-11-23: "之前的时间和天气/夜晚要
  // 留着" - they were said only once a step had set play.region; before it, the moon alone)
  let region = play.region && play.map && (play.map.regions || []).find((one) => one.id === play.region.id) || play.region;
  if (!region && play.map) { try { region = playRegionAt(play.map, play.me.x, play.me.y); } catch (_err) { region = null; } }
  // THE LAND ONE IS IN, NOT THE MOON (the user, 2026-11-23: "你这个月相东西没用，还不如显示当前地形/主题"): its name and its
  // scene (playLandWords); the house alone, "Home". The moon is still drawn in the night sky.
  const land = playLandWords(region, Boolean(play.map && play.map.closed));
  if (land) lines.push(`📍 ${land}`);
  const parts = [];
  {                                                  // the hour always; the weather where there is a land
    const sky = region || {};
    if (region) {
      const [weather, mark] = PLAY_WEATHER_MARKS[playSkyWeather(region)] || PLAY_WEATHER_MARKS.fair;
      parts.push(`${mark} ${playWords(weather)}`);
    }
    const { light, warm } = playSkyDaylight(sky);
    const clock = playGameTime();
    // A PLACE OF ETERNAL NIGHT SAYS SO (the user, 2026-11-21: "你游戏里的14:43，为什么是夜晚"): its light is not the
    // clock's - "Eternal night", not "Night" beside an afternoon hour.
    const fixed = { eternal_night: "Eternal night", eternal_dusk: "Eternal dusk", eternal_spring: "Eternal spring" }[sky.weather];
    const hour = fixed || (light < 0.2 ? "Night" : warm > 0.3 ? (clock.hour < 12 ? "Dawn" : "Dusk") : "Daytime");
    const hh = String(Math.floor(clock.hour)).padStart(2, "0"), mm = String(Math.floor((clock.hour % 1) * 60)).padStart(2, "0");
    parts.push(`${playWords(hour)} ${hh}:${mm}`);
  }
  if (parts.length) lines.push(parts.join(" · "));
  note.innerHTML = lines.map((one) => `<span>${escapeHtml(one)}</span>`).join("<br>");
  note.hidden = false;
}
setInterval(() => { if (play.on) playStatus(); }, 5000);           // the game's clock moves a minute a second

/* A MINIMAP OF THE WHOLE WORLD (the user, 2026-11-17: "要有一个小地图，代表整个区域"): its land by its region's colour,
   its paths, its places and landmarks, dark where nothing is (as the world); the walker a red dot, what is in view a
   white frame. Its picture made once a world; each frame only the dot and the frame. M, or a press, hides it. */
const PLAY_MINI_LAND = { meadow: "#6aa84f", autumn: "#c9733a", enchanted: "#9b5de5", desert: "#d9bb72", seaside: "#e2d29c",
                         forest: "#3f7d3a", highland: "#9aa0a6", snow: "#e8eef5", city: "#9aa3ad", farmland: "#8fbf4f",
                         cavern: "#7a6046", lakeside: "#5fa86b", toytown: "#f6c6d8", castle: "#7f9a5a", chinese: "#5f9a62", wasteland: "#7d7466", underwater: "#2f6f9f", skycity: "#dfeefb",
                         space: "#4a4d5c", scifi: "#7f8ea3", zoo: "#7cb85a", ruins: "#c9b48a", graveyard: "#4c5a46",
                         christmas: "#eef3f8", newyear: "#7fbf5a", halloween: "#7a6a3a", valentine: "#9fd36a", funfair: "#c8c0b0",
                         botanical: "#5fb04a", primeval: "#2f5a2c" };
function playMiniToggle() {
  if (!play.mini) return;
  play.mini.hidden = !play.mini.hidden;
  try { localStorage.setItem("playMini", play.mini.hidden ? "off" : "on"); } catch (_err) { /* this time */ }
  playDraw();
}
/* The view where the map is pressed: its point, as the canvas is drawn whatever its size on the page. */
function playMiniLook(event) {
  if (!play.miniBase || !play.miniBase.back) return;
  play.lastLook = performance.now();                 // looked about on the map: no block laid till it settles (playDraw)
  const box = play.mini.getBoundingClientRect();
  const mx = (event.clientX - box.left) * (play.mini.width / Math.max(1, box.width));
  const my = (event.clientY - box.top) * (play.mini.height / Math.max(1, box.height));
  play.lookAt = play.miniBase.back(mx, my);
  playDraw();
}
/* Whether the view is being moved about on the map now (playMiniLook) - or was, PLAY_MINI_LOOK_REST_MS ago. */
const PLAY_MINI_LOOK_REST_MS = 600;
function playMiniLooking() {
  return Boolean(play.lastLook && performance.now() - play.lastLook < PLAY_MINI_LOOK_REST_MS);
}
function playMiniLarger() {
  if (!play.mini) return;
  const large = !play.mini.classList.contains("large");
  play.mini.classList.toggle("large", large);
  try { localStorage.setItem("playMiniLarge", large ? "on" : "off"); } catch (_err) { /* this time */ }
}
/* THE MINIMAP, THE WORLD ITSELF SEEN FROM HIGH UP (the user, 2026-11-17: "小地图上还要包括具体的景物，而不只是底色（我要从
   小地图看整个地图长什么样，有个美观的效果）"): each block drawn as the walk draws it - its ground, its houses and floors,
   trees, bushes, water, roads and signposts, the things in the yards - shrunk to PLAY_MINI_PX pixels a tile; dark
   where nothing is. Block by block, nearest the walker first, a few at a time; KEPT (the user: "是的小地图可以存起来")
   as a small picture a block with what made it - the regions, the places, landmarks and roads that reach it - and
   drawn again only when that changed. */
const PLAY_MINI_DARK = "#15161a", PLAY_MINI_PX = 4;
// KEPT AS A FILE BESIDE THE WORLD (the user, 2026-11-20: "小地图为什么不是一个存好后面都不update呢，小地图除非是修改了画
// 的内容，不然都不变呀"): each block's picture with what made it, in the world's folder (/api/play/minimap) - no
// browser's few megabytes, where half was let go each time; drawn again only for a block whose own things changed, or
// when its drawing is changed on purpose (PLAY_MINI_KEPT_VERSION, raised by hand) - never because the code was touched.
// 10 (2026-11-24): a land's open side, its roads and the night beyond it laid anew ("阴影区域太大了"; roads of one material).
// 11 (2026-11-24): land borders, one land per tile with a stone seam ("这个地块交界处的混乱要改掉").
// 12 (2026-12-02): a built land's wild sparse, a street's things by a road only, fields, graves, enclosures, groves in
// their own patterns (play-regions.js PLAY_BUILT_WILD, PLAY_LAND_STYLE).
const PLAY_MINI_KEPT_VERSION = 12, PLAY_MINI_KEPT_KEY = "playMiniPictures";
function playMiniKeptVersion() { return String(PLAY_MINI_KEPT_VERSION); }
/* The kept pictures' clouds as read now: one kept before (its clouds read after its block was let go - none) made again. */
const PLAY_MINI_CLOUDS_V = 2;
function playMiniKept() {
  if (play.miniKept) return play.miniKept;
  play.miniKept = new Map();
  play.miniKeptDirty = new Set();
  try { localStorage.removeItem(PLAY_MINI_KEPT_KEY); localStorage.removeItem("playMiniKept"); } catch (_err) { /* gone */ }
  // Read once from the world's folder; the map's drawing waits for it (playMiniBase).
  play.miniKeptReady = (typeof api === "object" && api.get ? api.get("/api/play/minimap") : Promise.resolve(null))
    .then((said) => {
      if (said && String(said.v) === playMiniKeptVersion()) {
        for (const [key, one] of Object.entries(said.blocks || {})) {
          if (!play.miniKept.has(key) && Array.isArray(one)) play.miniKept.set(key, { sig: one[0], url: one[1] });
        }
        if (said.whole && said.whole.url) play.miniWhole = said.whole;
      }
    }).catch(() => {});
  return play.miniKept;
}
function playMiniKeep(mine) {
  const kept = playMiniKept(), dirty = play.miniKeptDirty || new Set();
  const blocks = [...dirty].filter((key) => kept.has(key)).map((key) => [key, kept.get(key).sig, kept.get(key).url]);
  if (!blocks.length || typeof api !== "object" || !api.post) return;
  play.miniKeptDirty = new Set();
  // And the whole map as one picture, with the mark of each block in it - made a file beside the page's thread (toBlob;
  // a 2000-pixel map's PNG on it held the page, 2026-11-20).
  const send = (whole) => api.post("/api/play/minimap", { v: playMiniKeptVersion(), blocks, ...(whole ? { whole } : {}) })
    .catch(() => { for (const [key] of blocks) play.miniKeptDirty.add(key); });   // the next time
  if (!(mine && mine.tiles && mine.sigs && mine.tiles.toBlob)) { send(null); return; }
  const sigs = Object.fromEntries(mine.sigs), box = { left: mine.left, top: mine.top, w: mine.tiles.width, h: mine.tiles.height };
  try {
    mine.tiles.toBlob((blob) => {
      if (!blob) { send(null); return; }
      const reader = new FileReader();
      // ITS CLOUDS WITH IT (the user, 2026-11-23: the sky city's clouds only after zooming out and in): a block put in
      // place from this picture is never laid - its clumps kept beside it, given back when it is put in place.
      const seen = playCloudsSeen();
      const clouds = Object.fromEntries(Object.keys(sigs).filter((key) => seen.has(key)).map((key) => [key, seen.get(key)]));
      reader.onload = () => { const whole = { ...box, sigs, url: String(reader.result || ""), clouds, cv: PLAY_MINI_CLOUDS_V }; play.miniWhole = whole; send(whole); };
      reader.onerror = () => send(null);
      reader.readAsDataURL(blob);
    }, "image/png");
  } catch (_err) { send(null); }
}
/* WHAT MADE A BLOCK'S PICTURE, FOR ALL OF THEM AT ONCE (2026-11-20: worked out block by block - every thing, road tile
   and place of the world looked through again for each - 400 ms a block, the map's seventeen seconds when Play opened):
   the world's things sorted into blocks once; a block's mark the marks of the blocks round it (as far as the land
   reaches, PLAY_LAND_MOST and the margin) and the lands'. Kept with the map's index. */
function playMiniHash(text, h = 2166136261) {
  for (let i = 0; i < text.length; i += 1) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h;
}
/* A LAND AS ITS BLOCKS LOOK, NOT AS IT IS TOLD (the user, 2026-11-24: "现在play 移动屏幕还是会闪烁，而且走路也会一卡一卡的"):
   the mark of every block (playMiniSig - the map's pictures, and the walk's kept in the store, playChunkMark) carried
   the whole of each land, and each time the world grew its days, its feeling, its mood, its music or its weather
   changed - every block of the map drawn again (72 of them, ~300 ms each, the page held for each) and every block
   walked into laid and painted anew. Only what is laid and painted counts now; the words and the time of a land are
   left out (PLAY_LAND_UNSEEN) - a field not named there counts, so a new one is never missed. */
const PLAY_LAND_UNSEEN = new Set(["days", "feeling", "mood", "music", "to_them", "why", "words", "catch", "name", "look",
  "own", "scene", "opened", "made", "animals", "weather"]);
function playLandLooks(region) {
  if (!region || typeof region !== "object") return region;
  return Object.fromEntries(Object.entries(region).filter(([key]) => !PLAY_LAND_UNSEEN.has(key)));
}
function playMiniSig(index, cx, cy) {
  if (!index.miniOwn) {
    const own = new Map(), C = PLAY_CHUNK;
    const put = (bx, by, part) => { const key = `${bx},${by}`; if (!own.has(key)) own.set(key, []); own.get(key).push(part); };
    const over = (r, part) => {
      for (let by = Math.floor(r[1] / C); by <= Math.floor((r[3] - 1) / C); by += 1) {
        for (let bx = Math.floor(r[0] / C); bx <= Math.floor((r[2] - 1) / C); bx += 1) put(bx, by, part);
      }
    };
    for (const one of index.zones) {
      const z = one.zone;
      over(one.rect, `${z.id}:${one.rect.join(",")}:${z.kind}:${z.style || ""}:${z.name || ""}:${z.floor_text || ""}:${z.floor_color || ""}:${(z.days || []).join("")}`);
    }
    for (const one of index.landmarks) over(one.square, `L${one.square.join(",")}`);
    for (const one of play.world.items) put(Math.floor(one.x / C), Math.floor(one.y / C), `i${one.id || ""}${one.kind}${one.x},${one.y}`);
    for (const key of index.paths.keys()) {
      const comma = key.indexOf(",");
      put(Math.floor(+key.slice(0, comma) / C), Math.floor(+key.slice(comma + 1) / C), key);
    }
    for (const post of (index.life && index.life.posts) || []) put(Math.floor(post.x / C), Math.floor(post.y / C), `p${post.x},${post.y}`);
    index.miniOwn = new Map([...own].map(([key, parts]) => [key, playMiniHash(parts.sort().join("|")).toString(36)]));
    index.miniLands = playMiniHash(JSON.stringify((play.world.regions || []).map(playLandLooks))).toString(36);
  }
  const R = Math.ceil((PLAY_LAND_MOST + PLAY_LAY_MARGIN + 2) / PLAY_CHUNK);
  const parts = [index.miniLands];
  for (let by = cy - R; by <= cy + R; by += 1) {
    for (let bx = cx - R; bx <= cx + R; bx += 1) parts.push(index.miniOwn.get(`${bx},${by}`) || "-");
  }
  return playMiniHash(parts.join("|")).toString(36);
}
/* One block, shrunk: the walk's own picture of it (playChunk) and its bushes over it - not kept among the walk's
   blocks once drawn, so the walk's own stay. */
function playMiniShrink(cx, cy) {
  const key = `${cx},${cy}`, R = PLAY_MINI_PX, side = PLAY_CHUNK * R;
  const hadBlock = play.map.laid.has(key);
  // drawn at the map's size in the page's memory (playChunk `mini`): no block drawn whole and read back from the GPU
  const small = playChunk(cx, cy, false, true);
  void side;
  const c = small.getContext("2d", PLAY_OFF_PAGE);
  const block = playBlock(play.map, cx, cy);
  const x0 = cx * PLAY_CHUNK, y0 = cy * PLAY_CHUNK;
  for (const one of block.deco) {                                         // the bushes, drawn each frame on the walk
    if (!one.rustle || one.x < x0 || one.y < y0 || one.x >= x0 + PLAY_CHUNK || one.y >= y0 + PLAY_CHUNK) continue;
    const image = play.sheets[one.spec[0]];
    if (image) c.drawImage(image, one.spec[1] * 17, one.spec[2] * 17, 16, 16, (one.x - x0) * R, (one.y - y0) * R, R, R);
  }
  for (const post of (play.map.life && play.map.life.posts) || []) {     // the signposts, a dot of wood each
    if (post.x < x0 || post.y < y0 || post.x >= x0 + PLAY_CHUNK || post.y >= y0 + PLAY_CHUNK) continue;
    c.fillStyle = post.start ? "#f2c94c" : "#8a5a2b";
    c.fillRect((post.x - x0) * R, (post.y - y0) * R - R, R, R * 2);
  }
  // ITS CLOUDS, WHILE IT IS LAID (the user, 2026-11-22: "天空之城的云朵在view很广的时候，是看不到的，要先放进加载了才能看到"):
  // read after the block was let go, they were none - and kept so with its picture, never seen from far out.
  small.clouds = playCloudClumps(block);
  if (!hadBlock) play.map.laid.delete(key);
  return small;
}
function playMiniBlock(tiles, left, top, cx, cy, done) {
  const key = `${cx},${cy}`, sig = (play.miniBuilding || play.miniBase || {}).sigs?.get(key) || playMiniSig(play.map, cx, cy);
  const kept = playMiniKept(), R = PLAY_MINI_PX;
  const c = tiles.getContext("2d", PLAY_OFF_PAGE);
  const at = [(cx * PLAY_CHUNK - left) * R, (cy * PLAY_CHUNK - top) * R];
  const was = kept.get(key);
  if (was && was.sig === sig && was.url && was.cv === PLAY_MINI_CLOUDS_V) {   // as it was: its kept picture
    if (was.clouds) playCloudsSeen().set(key, was.clouds);
    const image = new Image();
    image.onload = () => { c.drawImage(image, at[0], at[1]); done(); };
    image.onerror = () => { kept.delete(key); playMiniBlock(tiles, left, top, cx, cy, done); };
    image.src = was.url;
    return false;
  }
  const small = playMiniShrink(cx, cy);
  c.drawImage(small, at[0], at[1]);
  kept.delete(key);
  // MADE A FILE OFF THE PAGE'S THREAD (the user, 2026-11-20: "音乐在view最大的时候一卡一卡的"): toDataURL made the PNG on
  // the page's thread, block after block while the map was drawn far out - toBlob makes it beside, and it is kept
  // when ready (playMiniKeep sends what is ready).
  // its clouds kept with its picture (seen from far out: playCloudsOverDraw) - read while it was laid (playMiniShrink)
  const clouds = small.clouds || [];
  playCloudsSeen().set(key, clouds);
  const keep = (url) => { if (url) { kept.set(key, { sig, url, clouds, cv: PLAY_MINI_CLOUDS_V }); (play.miniKeptDirty = play.miniKeptDirty || new Set()).add(key); } };
  try {
    small.toBlob((blob) => {
      playFree(small);                                 // drawn into the map and made a file: freed now
      if (!blob) return;
      const reader = new FileReader();
      reader.onload = () => keep(String(reader.result || ""));
      reader.readAsDataURL(blob);
    }, "image/png");
  } catch (_err) { playFree(small); }
  done();
  return true;
}
/* `behind`: made out of sight and put in place whole once done - the map shown till then as it was (the user,
   2026-11-18: "你现在进入另外一个地块的时候，小地图按理不需要重新refresh" - each part of the world drawn, the map was thrown
   away and drawn again before their eyes); else drawn as it comes (the first time, another area). */
function playMiniBase(behind = false) {
  const index = play.map;
  const rects = [...index.zones.map((one) => one.rect), ...index.landmarks.map((one) => one.square)];
  for (const key of index.paths.keys()) { const [x, y] = key.split(",").map(Number); rects.push([x, y, x + 1, y + 1]); }
  // AS FAR AS THE LAND REACHES (the user, 2026-11-19: "我应该是在一个有树的地方，但是小地图上白框显示这里是黑的"): a cape
  // (PLAY_COAST_FAR) and past it the sea or the land's own grown-shut edge (PLAY_SEA_MOST) - PLAY_LAND_MOST in all;
  // the map stopping at the capes had left the edge's woods dark on it.
  const pad = PLAY_LAND_MOST + 2, R = PLAY_MINI_PX;
  const left = Math.min(...rects.map((r) => r[0])) - pad, top = Math.min(...rects.map((r) => r[1])) - pad;
  const right = Math.max(...rects.map((r) => r[2])) + pad, bottom = Math.max(...rects.map((r) => r[3])) + pad;
  const W = play.mini.width, H = play.mini.height;
  const k = Math.min(W / (right - left), H / (bottom - top));
  const ox = (W - (right - left) * k) / 2, oy = (H - (bottom - top) * k) / 2;
  const at = (x, y) => [ox + (x - left) * k, oy + (y - top) * k];
  const tiles = document.createElement("canvas");                          // the world, PLAY_MINI_PX a tile
  tiles.width = (right - left) * R; tiles.height = (bottom - top) * R;
  const tc = tiles.getContext("2d", PLAY_OFF_PAGE);
  tc.fillStyle = PLAY_MINI_DARK;
  tc.fillRect(0, 0, tiles.width, tiles.height);
  const base = document.createElement("canvas");
  base.width = W; base.height = H;
  // `back`: a point of the map to the world's tiles (a press on it, playMiniLook).
  const mine = { canvas: base, at, k, back: (mx, my) => [left + (mx - ox) / k, top + (my - oy) / k],
                 tiles, left, top, area: play.area };           // the world's picture, for the view far out (playDraw)
  const compose = () => {
    const c = base.getContext("2d", PLAY_OFF_PAGE);
    c.fillStyle = PLAY_MINI_DARK;
    c.fillRect(0, 0, W, H);
    c.imageSmoothingEnabled = true;
    c.imageSmoothingQuality = "high";
    c.drawImage(tiles, ox, oy, (right - left) * k, (bottom - top) * k);
    // NOTHING DRAWN OVER THE GROUNDS (the user, 2026-11-18: "你的小地图，不要标出block, 就正常色块"): the map's own tiles,
    // and the boards with the lands' and the main work's names (playMiniLabels) - no box, no dots, no outline.
    c.fillStyle = "#f2c94c"; c.strokeStyle = "#3b2a10";
    for (const one of index.landmarks) { const [x, y] = at(one.cx, one.cy); c.fillRect(x - 2, y - 2, 4, 4); c.strokeRect(x - 2.5, y - 2.5, 5, 5); }
    playMiniLabels(c, at);
  };
  compose();
  // The blocks to draw: those that touch the world, nearest the walker first.
  const todo = [];
  for (let cy = Math.floor(top / PLAY_CHUNK); cy * PLAY_CHUNK < bottom; cy += 1) {
    for (let cx = Math.floor(left / PLAY_CHUNK); cx * PLAY_CHUNK < right; cx += 1) todo.push([cx, cy]);
  }
  const mx = play.me.x / PLAY_CHUNK, my = play.me.y / PLAY_CHUNK;
  todo.sort((p, q) => Math.hypot(p[0] + 0.5 - mx, p[1] + 0.5 - my) - Math.hypot(q[0] + 0.5 - mx, q[1] + 0.5 - my));
  mine.sigs = new Map(todo.map(([cx, cy]) => [`${cx},${cy}`, playMiniSig(index, cx, cy)]));
  let drawn = 0, waiting = 0, finished = false;
  const shown = () => {
    compose();
    // WHOLE, A COPY OF IT THE GPU'S (2026-11-20, memory with Play open): put on the screen far out and for the blocks
    // not yet laid, the software picture was sent to the GPU again each time it changed; once whole, one copy there.
    if (finished && !mine.shownTiles) {
      try {
        const copy = document.createElement("canvas");
        copy.width = tiles.width; copy.height = tiles.height;
        copy.getContext("2d").drawImage(tiles, 0, 0);
        mine.shownTiles = copy;
      } catch (_err) { /* the software one used */ }
    }
    if (behind && !finished) return;                                       // out of sight till it is whole
    if (behind) {
      if (play.miniBuilding !== mine || play.map !== index) return;
      play.miniBase = mine; play.miniBuilding = null;
    }
    if (play.on) playMiniDraw();
  };
  const step = () => {
    // Another world or another area since: stop - never put in place over the map now walked.
    if ((behind ? play.miniBuilding : play.miniBase) !== mine || play.map !== index) return;
    // NOT WHILE THEY MOVE (the user, 2026-11-20: "移动会卡"): a block of the map is a tenth of a second or more of
    // work - waited on while a key is held, the view moves or a ride runs; a second after, on again.
    // NOR WHILE THE MAP IS LOOKED OVER (the user, 2026-11-24: "现在play 移动屏幕还是会闪烁，而且走路也会一卡一卡的"): the
    // view dragged about on the map (playMiniLook) moves as a walk does - on once it has rested a moment.
    if (playMoving() || playMiniLooking()) { setTimeout(step, 1000); return; }
    const until = performance.now() + 14;
    while (todo.length && performance.now() < until) {
      const [cx, cy] = todo.shift();
      waiting += 1;
      if (playMiniBlock(tiles, left, top, cx, cy, () => { waiting -= 1; if (!todo.length && !waiting && !finished) { finished = true; shown(); if (drawn) setTimeout(() => playMiniKeep(mine), 2000); } })) drawn += 1;   // its last files made beside, then sent
    }
    shown();
    if (todo.length) setTimeout(step, 40);
  };
  if (behind) play.miniBuilding = mine;
  else { play.miniBase = mine; play.miniBuilding = null; }
  // AFTER THE VIEW (the user, 2026-11-18: "world先加载用户旁边的 ... 小地图是一次性画好的"): the walker's own blocks drawn
  // first; the map begun when the page is idle, made once and kept (playMiniKept).
  playMiniKept();
  // THE WHOLE MAP AT ONCE (the user, 2026-11-20: "小地图加载好像还是一块块的，不是一整个load进行吗"): kept as one picture
  // with each block's mark - put in place whole; only the blocks whose marks changed drawn again after.
  const whole = () => {
    const was = play.miniWhole;
    // THE MAP A FEW TILES LARGER OR SMALLER, ITS PICTURE KEPT ALL THE SAME (the user, 2026-11-24: "现在play 移动屏幕还是会
    // 闪烁，而且走路也会一卡一卡的"): a place or a road grown past the map's edge made it a tile wider, and the whole map was
    // drawn again block by block - the kept picture is put where it lies in the new one, and a block kept from it only
    // if its mark is the same and all of it that is in the new map was in the picture (else drawn again).
    if (!was || !was.url || ![was.left, was.top, was.w, was.h].every(Number.isFinite)) return Promise.resolve();
    const dx = (was.left - left) * R, dy = (was.top - top) * R;
    const inside = (cx, cy) => {
      const x0 = Math.max(0, (cx * PLAY_CHUNK - left) * R), y0 = Math.max(0, (cy * PLAY_CHUNK - top) * R);
      const x1 = Math.min(tiles.width, (cx * PLAY_CHUNK - left) * R + PLAY_CHUNK * R);
      const y1 = Math.min(tiles.height, (cy * PLAY_CHUNK - top) * R + PLAY_CHUNK * R);
      return x0 >= dx && y0 >= dy && x1 <= dx + was.w && y1 <= dy + was.h;
    };
    return new Promise((done) => {
      const image = new Image();
      image.onload = () => {
        tiles.getContext("2d", PLAY_OFF_PAGE).drawImage(image, dx, dy);
        for (let k = todo.length - 1; k >= 0; k -= 1) {
          const key = `${todo[k][0]},${todo[k][1]}`;
          // as it was: in the picture - with its clouds (a picture kept before they were kept with it: drawn again once)
          const clouds = was.cv === PLAY_MINI_CLOUDS_V && was.clouds ? was.clouds[key] : undefined;
          if (was.sigs && was.sigs[key] === mine.sigs.get(key) && Array.isArray(clouds) && inside(todo[k][0], todo[k][1])) {
            playCloudsSeen().set(key, clouds);
            todo.splice(k, 1);
          }
        }
        if (!todo.length) { finished = true; shown(); }
        done();
      };
      image.onerror = () => done();
      image.src = was.url;
    });
  };
  const begin = () => Promise.resolve(play.miniKeptReady).then(whole).then(() => { if (todo.length) setTimeout(step, 0); });
  if (typeof requestIdleCallback === "function") setTimeout(() => requestIdleCallback(begin, { timeout: 3000 }), 1200);
  else setTimeout(begin, 1500);
}
/* A GREAT GROUND SEEN ON THE MAP (the user, 2026-11-18: "如果是大的景观，设计要在小地图上看得出来东西"): shrunk to the map
   a project's ground is a smudge, so over it, larger than the map's scale - its edge in its colour, its arranged things
   as dots of their own colours (rows of melons read as rows), its landmark's outline with its emblem, its name. */
const playMiniColours = new Map();
function playMiniColour(item) {
  const key = item.pixels ? `p${item.id}` : item.kind;
  if (playMiniColours.has(key)) return playMiniColours.get(key);
  let colour = "#c9b98f";
  try {
    const [w, h] = PLAY_SIZES[item.kind] || [1, 1];
    const one = document.createElement("canvas");
    one.width = w * 16; one.height = h * 16;
    const c = one.getContext("2d", PLAY_OFF_PAGE);
    playThing(c, { ...item, x: 0, y: 0 }, 0, 0);
    const data = c.getImageData(0, 0, one.width, one.height).data;
    let r = 0, g = 0, b = 0, n = 0;
    for (let i = 0; i < data.length; i += 4) if (data[i + 3] > 128) { r += data[i]; g += data[i + 1]; b += data[i + 2]; n += 1; }
    if (n) colour = `rgb(${Math.round(r / n)}, ${Math.round(g / n)}, ${Math.round(b / n)})`;
    else return colour;                                  // its picture not here yet: asked again next time
  } catch (_err) { return colour; }
  playMiniColours.set(key, colour);
  return colour;
}
function playMiniGrounds(c, at, k) {
  const index = play.map;
  const plots = index.zones.filter((one) => one.zone.plot);
  if (!plots.length) return;
  const zones = new Map(index.zones.map((one) => [one.zone.id, one]));
  c.save();
  for (const one of plots) {
    const plot = one.zone;
    const main = play.world.zones.find((z) => z.task === plot.task && !z.plot && (z.landmark || !z.part_of)) || plot;
    const colour = main.floor_color || "#2f7d3a";
    const [x0, y0] = at(one.rect[0], one.rect[1]), [x1, y1] = at(one.rect[2], one.rect[3]);
    if (x1 - x0 < 6) continue;
    // NO BOX DRAWN ROUND IT (the user, 2026-11-18: "你的小地图，不要标出block, 就正常色块"): its ground as it is.
    // Its things, in their own colours: rows read as rows.
    const dot = Math.max(1.5, k * 0.9);
    for (const item of play.world.items) {
      const z = zones.get(item.zone);
      if (!z || !(z.zone === plot || z.zone.task === plot.task)) continue;
      const [ix, iy] = at(item.x + 0.5, item.y + 0.5);
      if (ix < x0 || ix > x1 || iy < y0 || iy > y1) continue;
      c.fillStyle = playMiniColour(item);
      c.fillRect(ix - dot / 2, iy - dot / 2, dot, dot);
    }
    // Its landmark: the hall, the tower and its dome in outline, its emblem on it - never smaller than reads.
    const hall = main.landmark ? zones.get(main.id) : null;
    if (hall) {
      const [hx0, hy] = at(hall.rect[0], hall.rect[1]), [hx1] = at(hall.rect[2], hall.rect[1]);
      const hw = Math.max(14, hx1 - hx0), cx = (hx0 + hx1) / 2, hh = Math.max(5, hw * 0.22);
      const tw = hw * 0.32, th = hh * 2.2;
      c.fillStyle = "#efe4cc"; c.strokeStyle = "#3b2a10"; c.lineWidth = 1;
      c.fillRect(cx - hw / 2, hy - hh, hw, hh); c.strokeRect(cx - hw / 2 + 0.5, hy - hh + 0.5, hw - 1, hh - 1);
      c.fillRect(cx - tw / 2, hy - hh - th, tw, th); c.strokeRect(cx - tw / 2 + 0.5, hy - hh - th + 0.5, tw - 1, th);
      c.fillStyle = colour; c.beginPath(); c.ellipse(cx, hy - hh - th, tw * 0.62, tw * 0.5, 0, Math.PI, 0); c.fill(); c.stroke();
      const mural = main.mural;
      if (mural && mural.rows && mural.rows.length) {
        const cols = Math.max(...mural.rows.map((r) => r.length));
        const cell = Math.max(0.6, Math.min(tw * 0.9 / cols, th * 0.8 / mural.rows.length));
        const ex = cx - (cols * cell) / 2, ey = hy - hh - th + (th - mural.rows.length * cell) / 2;
        mural.rows.forEach((row, ry) => [...row].forEach((ch, rx) => {
          const fill = ch === "." ? null : mural.palette[Number(ch)];
          if (fill) { c.fillStyle = fill; c.fillRect(ex + rx * cell, ey + ry * cell, cell + 0.2, cell + 0.2); }
        }));
      }
    }
    // Its name, when there is room for it.
    const name = main.floor_text || main.task_title || plot.name || "";
    if (name && x1 - x0 > 36) {
      c.font = 'bold 9px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif';
      c.textBaseline = "bottom"; c.lineWidth = 3; c.strokeStyle = "rgba(0, 0, 0, 0.75)"; c.fillStyle = "#fff";
      c.strokeText(name, x0 + 3, y1 - 2, x1 - x0 - 6); c.fillText(name, x0 + 3, y1 - 2, x1 - x0 - 6);   // narrowed, never cut
    }
  }
  c.restore();
}
/* THE MAIN WORK AT A GLANCE, AND EVERY LAND'S NAME (the user, 2026-11-18: "你的造景我还是很难在小地图上一眼看出哪个是
   personal agent"; a world map with each place's name on a board, for what is meant): the work the user gave the most
   time to - a project's tasks together (world.projects), else a task - its places ringed in glowing gold and its name
   on the largest board, a star before it, over them; each land's name on a small wooden board over its middle. Weighed
   by the minutes kept (world.tasks), or, in a world drawn before they were kept, by the ground its places take. */
function playMainWork(index) {
  const book = play.world.tasks || {};
  const projectOf = new Map();
  for (const p of play.world.projects || []) for (const t of p.tasks || []) projectOf.set(t, p);
  const groups = new Map();
  for (const one of index.zones) {
    const task = one.zone.task;
    if (!task) continue;
    const p = projectOf.get(task), key = p ? `p:${p.id || p.name}` : `t:${task}`;
    if (!groups.has(key)) groups.set(key, { project: p, tasks: new Set(), zones: [], area: 0 });
    const g = groups.get(key);
    g.zones.push(one); g.tasks.add(task); g.area += one.zone.w * one.zone.h;
  }
  const all = [...groups.values()];
  for (const g of all) g.minutes = [...g.tasks].reduce((s, t) => s + (Number(book[t] && book[t].minutes) || 0), 0);
  const byMinutes = all.some((g) => g.minutes > 0);
  const main = all.sort((p, q) => (byMinutes ? q.minutes - p.minutes : q.area - p.area))[0];
  if (!main) return null;
  const biggest = main.zones.slice().sort((p, q) => q.zone.w * q.zone.h - p.zone.w * p.zone.h)[0].zone;
  main.name = (main.project && main.project.name) || biggest.floor_text || biggest.name || biggest.task_title || "";
  return main;
}
function playMiniBoard(c, text, cx, cy, px, gold) {
  // A board: dark wood, a light face, the words on it - narrowed to fit, never cut.
  c.save();
  c.font = `bold ${px}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
  c.textAlign = "center"; c.textBaseline = "middle";
  const most = Math.max(60, c.canvas.width * 0.42);
  const w = Math.min(most, c.measureText(text).width) + px * 1.4, h = px * 1.7;
  const x = Math.max(2, Math.min(c.canvas.width - w - 2, cx - w / 2)), y = Math.max(2, Math.min(c.canvas.height - h - 2, cy - h / 2));
  if (gold) { c.shadowColor = "rgba(255, 213, 74, 0.9)"; c.shadowBlur = px * 0.9; }
  c.fillStyle = gold ? "#6b3f12" : "#5a3a1e";
  c.beginPath(); c.roundRect(x, y, w, h, px * 0.35); c.fill();
  c.shadowBlur = 0;
  c.fillStyle = gold ? "#f6c945" : "#e9d3a8";
  c.beginPath(); c.roundRect(x + px * 0.18, y + px * 0.18, w - px * 0.36, h - px * 0.36, px * 0.25); c.fill();
  c.fillStyle = gold ? "#3b2008" : "#3b2a14";
  c.fillText(text, x + w / 2, y + h / 2 + px * 0.06, w - px * 0.9);
  c.restore();
  return [x, y, x + w, y + h];
}
function playMiniLabels(c, at) {
  const index = play.map, W = c.canvas.width;
  const big = Math.round(Math.max(11, Math.min(26, W / 26))), small = Math.round(Math.max(8, Math.min(17, W / 44)));
  const taken = [];
  const main = playMainWork(index);
  if (main) {
    // Its board over the top of its places - no box drawn round them (the user, 2026-11-18: "你的小地图，不要标出block,
    // 就正常色块").
    let top = Infinity, left = Infinity, right = -Infinity;
    for (const one of main.zones) {
      const [x0, y0] = at(one.rect[0], one.rect[1]), [x1] = at(one.rect[2], one.rect[3]);
      top = Math.min(top, y0); left = Math.min(left, x0); right = Math.max(right, x1);
    }
    if (main.name) taken.push(playMiniBoard(c, `★ ${main.name}`, (left + right) / 2, top - big * 1.3, big, true));
  }
  // Each land's name over its middle - off the main work's board.
  for (const region of index.regions) {
    const mine = index.zones.filter((one) => one.region === region);
    if (!mine.length || !region.name) continue;
    const xs = mine.flatMap((one) => [one.rect[0], one.rect[2]]), ys = mine.flatMap((one) => [one.rect[1], one.rect[3]]);
    let [cx, cy] = at((Math.min(...xs) + Math.max(...xs)) / 2, Math.min(...ys));
    cy -= small * 1.6;
    const box = (y) => [cx - 60, y - small, cx + 60, y + small];
    const hits = (b) => taken.some((t) => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);
    if (hits(box(cy))) cy = at(0, Math.max(...ys))[1] + small * 1.6;      // under its land instead
    taken.push(playMiniBoard(c, playWords(region.name), cx, cy, small, false));
  }
}
function playMiniDraw() {
  if (!play.mini || play.mini.hidden || !play.map) return;
  if (!play.miniBase) playMiniBase();
  const { canvas: base, at, k } = play.miniBase;
  const c = play.mini.getContext("2d");
  c.drawImage(base, 0, 0);
  // THE FOG OVER WHAT IS NOT EXPLORED (playExplored), and the keepsakes explored but not looked at (playKeepsakesSeen) -
  // under the view's frame.
  const fog = playFogMap(play.miniBase), explored = playExplored();
  if (fog) {
    const [fx, fy] = at(play.miniBase.left, play.miniBase.top);
    c.imageSmoothingEnabled = true;
    c.drawImage(fog.canvas, fx, fy, fog.cols * k, fog.rows * k);
  }
  for (const one of playKeepsakesUnseen()) {
    if (explored && !playIsExplored(explored, one.x, one.y)) continue;
    const [qx, qy] = at(one.x + Math.max(1, one.w || 1) / 2, one.y + 0.5);
    c.fillStyle = "rgba(20, 60, 40, 0.9)"; c.fillRect(Math.round(qx) - 3, Math.round(qy) - 3, 6, 6);
    c.fillStyle = `rgb(${PLAY_UNSEEN_MINT.join(", ")})`; c.fillRect(Math.round(qx) - 2, Math.round(qy) - 2, 4, 4);
  }
  const size = PLAY_TILE * play.scale;
  const vw = (play.canvas.width / size) * k, vh = (play.canvas.height / size) * k;
  // WHERE THE AGENT IS, IN YELLOW (the user, 2026-11-18: "agent view用黄色边框，这样可以很清楚的看到agent在哪"): the view
  // round the walker; looked elsewhere on the map (playMiniLook), what is in sight in white besides.
  if (play.lookAt) {
    const [lx, ly] = at(play.camera.x / size, play.camera.y / size);
    c.strokeStyle = "rgba(255, 255, 255, 0.9)"; c.lineWidth = 1;
    c.strokeRect(lx + 0.5, ly + 0.5, vw, vh);
  }
  const [ax, ay] = at(play.me.x - play.canvas.width / size / 2, play.me.y - play.canvas.height / size / 2);
  c.strokeStyle = "#ffd54a"; c.lineWidth = 2;
  c.strokeRect(ax + 1, ay + 1, vw - 1, vh - 1);
  if (typeof playPortals === "function") {
    c.fillStyle = "#6fe3ff";
    for (const one of playPortals()) { const [qx, qy] = at(one.x + 0.5, one.y + 0.5); c.fillRect(Math.round(qx) - 2, Math.round(qy) - 2, 3, 3); }
  }
  const [mx, my] = at(play.me.x, play.me.y);
  c.fillStyle = "#e5484d";
  c.fillRect(Math.round(mx) - 2, Math.round(my) - 2, 4, 4);
}

/* THE BUSHES: drawn each frame from the blocks in sight - one touched sways a moment; the one the walker stands in drawn
   again over its feet (`over`), so it walks in it, not on it. Leaves fly from a touch. */
const PLAY_SWAY_MS = 450, PLAY_LEAF_MS = 600;
function playBushAt(x, y) {
  if (!play.map) return null;
  const tx = Math.floor(x), ty = Math.floor(y);
  const block = playBlock(play.map, Math.floor(tx / PLAY_CHUNK), Math.floor(ty / PLAY_CHUNK));
  return block.bushes.get(`${tx},${ty}`) || null;
}
function playBushesDraw(size, c0, c1, r0, r1, over) {
  const { ctx } = play;
  const now = performance.now();
  const one = (bush, clipTop) => {
    const [sheet, col, row] = bush.spec;
    const image = play.sheets[sheet];
    if (!image) return;
    const age = now - (bush.touchedAt || -1e9);
    const sway = age < PLAY_SWAY_MS ? Math.round(Math.sin(age / 45) * (1 - age / PLAY_SWAY_MS) * play.scale * 1.2) : 0;
    const x = Math.round(bush.x * size - play.camera.x) + sway, y = Math.round(bush.y * size - play.camera.y);
    if (clipTop) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(x - size, y + size * 0.45, size * 3, size);
      ctx.clip();
    }
    ctx.drawImage(image, col * 17, row * 17, 16, 16, x, y, size, size);
    if (clipTop) ctx.restore();
  };
  if (over) {
    const bush = playBushAt(play.me.x, play.me.y);
    if (bush) one(bush, true);
    // Leaves from a touch, falling.
    play.leaves = play.leaves.filter((leaf) => now - leaf.at < PLAY_LEAF_MS);
    for (const leaf of play.leaves) {
      const t = (now - leaf.at) / PLAY_LEAF_MS;
      const s = Math.max(1, Math.round(play.scale * (1.4 - t)));
      ctx.fillStyle = `rgba(92, 150, 64, ${(1 - t).toFixed(2)})`;
      ctx.fillRect(Math.round((leaf.x + leaf.dx * t) * size - play.camera.x), Math.round((leaf.y + leaf.dy * t + 1.2 * t * t) * size - play.camera.y), s, s);
    }
    return;
  }
  // ONLY ON BLOCKS LAID (the user, 2026-11-24: "走路会一卡一卡的"): a block come into sight was laid here whole, in the
  // frame, for its bushes - now laid a little each frame (playPrepFrame), its bushes drawn once it is
  for (let cy = r0; cy <= r1; cy += 1) {
    for (let cx = c0; cx <= c1; cx += 1) {
      const block = play.map.laid.get(`${cx},${cy}`);
      if (!block) continue;
      for (const bush of block.bushes.values()) {
        if (Math.floor(bush.x / PLAY_CHUNK) === cx && Math.floor(bush.y / PLAY_CHUNK) === cy) one(bush, false);
      }
    }
  }
}

/* A PLACE KNOWN AT A GLANCE (the user, 2026-11-17: "整个房间一看就知道是那个project的"): on its floor, under its things -
   its logo laid as a mosaic, a picture the agent drew, its name spelled in large pixel letters - each fitted to the
   floor, in the middle, a step in from its walls. */
function playFloorArt(context, zone, x0, y0) {
  if (!zone.floor_text && !zone.floor_picture_url && !zone.mural) return;
  const [fx, fy, fw, fh] = playFloorOf(zone);
  if (fx + fw < x0 - 2 || fx > x0 + PLAY_CHUNK || fy - 4 > y0 + PLAY_CHUNK || fy + fh < y0) return;
  let left, top, w, h;
  if (zone.art_on === "wall" && !PLAY_OUTDOOR[zone.kind] && (zone.form || "closed") !== "pavilion") {
    // ON ITS WALL (the user: "比如刷墙"): painted along the face of its back wall, two tiles high.
    left = (zone.x + 1.5 - x0) * 16; top = (zone.y + 1 - y0) * 16; w = (zone.w - 1) * 16; h = 32;
  } else {
    // ON ITS FLOOR, A THIRD OF IT AT MOST, in its upper part - its sign stands at its foot.
    const aw = Math.max(2, Math.round((fw - 2) * 0.6)), ah = Math.max(2, Math.min(fh - 4, Math.round(((fw - 2) * (fh - 2)) / 3 / aw)));
    left = (fx + 1 + ((fw - 2) - aw) / 2 - x0) * 16; top = (fy + 1 - y0) * 16; w = aw * 16; h = ah * 16;
  }
  if (w < 32 || h < 24) return;
  context.save();
  context.beginPath();
  context.rect(left, top, w, h);
  context.clip();
  context.imageSmoothingEnabled = false;
  const parts = [zone.floor_picture_url ? "picture" : "", zone.mural ? "mural" : "", zone.floor_text ? "text" : ""].filter(Boolean);
  const bandH = h / parts.length;
  parts.forEach((part, n) => {
    const bx = left, by = top + n * bandH, bw = w, bh = bandH;
    if (part === "picture") {
      const image = play.pictures.get(zone.floor_picture_url);
      if (image && image.complete && image.naturalWidth) {
        // A mosaic: the logo made small, then laid large - square pixels, a little faded into the floor.
        const s = Math.min(bw / image.naturalWidth, bh / image.naturalHeight) * 0.9;
        const dw = Math.round(image.naturalWidth * s), dh = Math.round(image.naturalHeight * s);
        // IN PIXELS, AS EVERY PICTURE ON THE MAP (the user, 2026-11-19: "在地图上所有图片尽可能是像素风"): its own
        // palette (playFinePixel), not a picture merely made small.
        // ONCE (2026-11-20, "复用"): made again for every block drawn - 98 times on a short walk, 40 ms each.
        play.floorPixels = play.floorPixels || new Map();
        const pixelKey = `${zone.floor_picture_url}|${dw}x${dh}`;
        const small = play.floorPixels.get(pixelKey) || playFinePixel(image, Math.max(1, Math.round(dw / 4)), Math.max(1, Math.round(dh / 4)),
                                    { outline: false, colours: 16 });
        play.floorPixels.set(pixelKey, small);
        context.globalAlpha = 0.85;
        context.drawImage(small, Math.round(bx + (bw - dw) / 2), Math.round(by + (bh - dh) / 2), dw, dh);
        context.globalAlpha = 1;
      } else if ((play.chunkIncomplete = true) && !play.pictures.has(zone.floor_picture_url)) {
        const one = new Image();
        play.pictures.set(zone.floor_picture_url, one);
        one.onload = () => { playChunksClear(); playDraw(); };
        one.src = zone.floor_picture_url;
      }
    } else if (part === "mural") {
      const rows = zone.mural.rows, cols = Math.max(...rows.map((r) => r.length));
      const cell = Math.max(2, Math.floor(Math.min(bw / cols, bh / rows.length)));
      const mx = Math.round(bx + (bw - cols * cell) / 2), my = Math.round(by + (bh - rows.length * cell) / 2);
      context.globalAlpha = 0.9;
      rows.forEach((row, ry) => [...row].forEach((ch, rx) => {
        if (ch === ".") return;
        const colour = zone.mural.palette[Number(ch)];
        if (!colour) return;
        context.fillStyle = colour;
        context.fillRect(mx + rx * cell, my + ry * cell, cell, cell);
      }));
      context.globalAlpha = 1;
    } else {
      // Its name in pixel letters: written small, hardened, laid large.
      const small = document.createElement("canvas");
      const write = small.getContext("2d", PLAY_OFF_PAGE);
      write.font = "bold 12px Consolas, 'Courier New', monospace";
      const tw = Math.ceil(write.measureText(zone.floor_text).width) + 2;
      small.width = tw; small.height = 14;
      write.font = "bold 12px Consolas, 'Courier New', monospace";
      write.textBaseline = "top";
      write.fillStyle = zone.floor_color || "#7a4fa0";
      write.fillText(zone.floor_text, 1, 1);
      const data = write.getImageData(0, 0, small.width, small.height);
      for (let i = 3; i < data.data.length; i += 4) data.data[i] = data.data[i] > 110 ? 230 : 0;
      write.putImageData(data, 0, 0);
      const s = Math.max(1, Math.floor(Math.min(bw / small.width, bh / small.height)));
      context.drawImage(small, Math.round(bx + (bw - small.width * s) / 2), Math.round(by + (bh - small.height * s) / 2),
                        small.width * s, small.height * s);
    }
  });
  context.restore();
}

/* -- walked ------------------------------------------------------------------------------------------------------- */
function playBlocked(x, y) {
  const map = play.map;
  // Its feet only (a step's worth): it brushes past what stands by a road, as one does ("刚刚走的时候卡住了").
  const probe = [[x - 0.28, y - 0.12], [x + 0.28, y - 0.12], [x - 0.28, y], [x + 0.28, y]];
  return probe.some(([px, py]) => {
    const [block, i] = playCell(map, Math.floor(px), Math.floor(py));
    if (block.none[i]) {
      play.atEdge = true;                        // the world's end, not a thing in the way
      return true;
    }
    // WATER IS SWUM IN (the user, 2026-11-17: "水里可以钓鱼，游泳之类"): not in the way - a fall's rock is.
    const piece = String(block.ground[i] || "");
    if (piece.startsWith("water") && !piece.startsWith("waterFall")) return false;
    return Boolean(block.solid[i]);
  });
}

/* THE WORLD'S EDGE SPEAKS (the user, 2026-11-17: "世界边缘是黑色，如果走过去会显示会话（类似未来会有什么呢之类的)"): walked
   into, the watermelon wonders what lies beyond - the part of their life not lived yet. One line, not again for a while. */
const PLAY_EDGE_LINES = [
  "What's out there? It isn't drawn yet - it will be, as you live it.",
  "Beyond here is the part of your life that hasn't happened yet.",
  "Nothing here yet. I wonder what you'll do next.",
  "The map ends here - for now. Let's see where you take it.",
  "Whatever you do next, I'll build it right here.",
];
const PLAY_EDGE_EVERY_MS = 9000;
function playEdgeSay() {
  const now = performance.now();
  if (play.said || now - (play.edgeSaidAt || 0) < PLAY_EDGE_EVERY_MS) return;
  play.edgeSaidAt = now;
  play.edgeLine = ((play.edgeLine ?? -1) + 1) % PLAY_EDGE_LINES.length;
  const text = playWords(PLAY_EDGE_LINES[play.edgeLine]);
  play.said = { text, at: now, until: now + playSayFor(text), x: play.me.x, y: play.me.y };
}

function playStep(seconds) {
  if (!play.map) return false;                                 // still loading: the keys held wait for it
  if (play.ride) return false;                                // riding: the vehicle moves it (play-act.js)
  if (play.sit && play.keys.size) {
    // A STEP: STOOD UP WHERE IT STOOD BEFORE (the user, 2026-11-18: "你现在椅子sit之后不能起身了" - sat on the seat, it
    // was in the seat's own tile, which stands in the way, and every step from it met the seat): back where it sat
    // down from, then on - or, that taken since, to free ground near.
    const was = play.sit;
    play.sit = null;
    play.me.x = was.fromX;
    play.me.y = was.fromY;
    if (playBlocked(play.me.x, play.me.y)) playUnstuck();
  }
  if (play.sit) return false;
  if (play.fish && play.keys.size) play.fish = null;           // walked off: the line reeled in
  let dx = 0, dy = 0;
  if (play.keys.has("left")) dx -= 1;
  if (play.keys.has("right")) dx += 1;
  if (play.keys.has("up")) dy -= 1;
  if (play.keys.has("down")) dy += 1;
  if (!dx && !dy) return false;
  const length = Math.hypot(dx, dy);
  // RUNNING with Shift held (the user, 2026-11-17: "按住shift可以加速跑步（或者用更酷的方式跑）"): faster, its steps
  // quicker, and a puff of dust left behind now and then.
  const running = play.running;
  const inBush = Boolean(playBushAt(play.me.x, play.me.y));
  play.swimming = typeof playActWater === "function" && playActWater(play.me.x, play.me.y - 0.1);
  const far = PLAY_SPEED * (running ? PLAY_RUN : 1) * (inBush ? 0.7 : 1) * (play.swimming ? 0.55 : 1) * Math.min(seconds, 0.05);
  const nx = play.me.x + (dx / length) * far, ny = play.me.y + (dy / length) * far;
  play.atEdge = false;
  if (!playBlocked(nx, play.me.y)) play.me.x = nx;      // along a wall, not stopped by it
  if (!playBlocked(play.me.x, ny)) play.me.y = ny;
  if (play.atEdge) playEdgeSay();
  // A bush stepped into: it sways, leaves fly, it rustles.
  const bush = playBushAt(play.me.x, play.me.y);
  if (bush && bush !== play.touched) {
    play.touched = bush;
    bush.touchedAt = performance.now();
    for (let n = 0; n < 4; n += 1) {
      play.leaves.push({ x: bush.x + 0.5, y: bush.y + 0.4, at: bush.touchedAt, dx: (Math.random() - 0.5) * 1.6, dy: -0.4 - Math.random() * 0.6 });
    }
    playSoundRustle();
    playSfx("cloth", 0.18);
  } else if (!bush) play.touched = null;
  play.me.facing = Math.abs(dx) >= Math.abs(dy) && dx ? (dx < 0 ? "left" : "right") : (dy < 0 ? "up" : "down");
  const before = Math.floor(play.me.step * PLAY_STEPS_A_SECOND);
  play.me.step += seconds * (running ? 1.7 : 1);
  if (running && performance.now() - (play.dustAt || 0) > 70) {
    play.dustAt = performance.now();
    play.dust.push({ x: play.me.x - (dx / length) * 0.25, y: play.me.y - 0.05, at: play.dustAt, drift: Math.random() - 0.5 });
  }
  // A footstep at each step's landing (frames 1 and 3), by what is underfoot.
  const frame = Math.floor(play.me.step * PLAY_STEPS_A_SECOND);
  if (frame !== before && frame % 2 === 1) {
    const [block, i] = playCell(play.map, Math.floor(play.me.x), Math.floor(play.me.y));
    // What is underfoot: a rug lying there, else the ground (snowy in a snowy land or an eternal winter).
    const tx = Math.floor(play.me.x), ty = Math.floor(play.me.y);
    const rug = play.world.items.some((one) => one.kind === "rug" && tx >= one.x && tx < one.x + 3 && ty >= one.y && ty < one.y + 2);
    const region = play.region || {};
    const snowy = region.biome === "snow" || region.weather === "eternal_winter";
    playSoundStep(rug ? "rug" : playMaterialOf(block.ground[i], snowy));
  }
  playWhere();
  if (performance.now() - (play.keptAt || 0) > 2000) { play.keptAt = performance.now(); playKeepWhere(); }
  return true;
}

/* The room it is in (its name shown when it changes) and the thing nearest (its card). */
/* THE FIRST STEP OUTSIDE (the user, 2026-11-19: "等有足够数据（心情）再设置初始外景，第一次走出"): the land the feeling of their
   days made, named on the sign as they step out of the house - once, for this world. */
function playFirstOutside(region) {
  const key = `playOutside:${play.world && play.world.born}`;
  try {
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, "1");
  } catch (_err) { return; }
  play.banner = { name: playWords(region.name || ""), since: playWords("The world outside, for the first time"),
                  at: performance.now(), words: null, region: true };
  playSoundChime();
}
/* NEAR A PLACE, ITS MUSIC; OUT IN THE LAND, THE LAND'S (the user, 2026-11-19: "其实不应该有公共区域，所有位置的音乐就是他
   最近的主题区域的音乐"; then "户外也可以有自己的音乐"): just outside a place - PLAY_PLACE_HEARD tiles of it - the
   place's own music still; farther out, the land's own (its feeling's music, else its scene's, play-sound.js
   PLAY_SCENE_TUNES). What is heard is kept till another is nearer by PLAY_HEARD_MARGIN tiles, so it does not flicker on
   a boundary. */
const PLAY_HEARD_MARGIN = 2, PLAY_PLACE_HEARD = 4;
function playNearestZone(x, y, within = Infinity) {
  let best = null, bestD = Infinity, held = null, heldD = Infinity;
  for (const one of (play.world && play.world.zones) || []) {
    if (one.plot) continue;
    const [fx, fy, fw, fh] = playFloorOf(one);
    const d = Math.hypot(Math.max(fx - x, 0, x - (fx + fw)), Math.max(fy - y, 0, y - (fy + fh)));
    if (d < bestD) { best = one; bestD = d; }
    if (one.id === play.heardId) { held = one; heldD = d; }
  }
  const [one, d] = held && heldD <= bestD + PLAY_HEARD_MARGIN ? [held, heldD] : [best, bestD];
  return one && d <= within + (one.id === play.heardId ? PLAY_HEARD_MARGIN : 0) ? one : null;
}
function playOutsideHeard(x, y) {
  const region = (play.map && playRegionAt(play.map, x, y)) || play.region;
  return playNearestZone(x, y, PLAY_PLACE_HEARD) || playRegionSound(region) || playNearestZone(x, y);
}
/* THE MUSIC HEARD HERE (not playHeard - the sounds of things near, above - whose name this once took, leaving the
   fire, the water and the birds silent): the place walked in, else what is heard outside. */
function playMusicHeard(x = play.me.x, y = play.me.y) {
  return play.zone || playOutsideHeard(x, y);
}
function playWhere() {
  const tx = play.me.x, ty = play.me.y;
  // THE INNERMOST PLACE (the user, 2026-11-20: "这个房间里的东西好像没法交互" - a hall standing on a project's great
  // ground was taken for the ground, the first place found, and only the ground's own things could be looked at): of
  // the places this tile is in, the smallest.
  let zone = null, zoneArea = Infinity;
  for (const one of play.world.zones) {
    const [fx, fy, fw, fh] = playFloorOf(one);
    if (tx >= fx && tx < fx + fw && ty >= fy && ty < fy + fh && fw * fh < zoneArea) { zone = one; zoneArea = fw * fh; }
  }
  // THE REGION ENTERED (play-regions.js): its name on the sign, a chime - not where the walk began.
  const region = playRegionAt(play.map, tx, ty);
  // THE LOOK WHERE THE WALKER IS (play-regions.js playLookAt; the user, 2026-12-03): the sky's leaning, what drifts, the
  // lamps and the music - the stretch of the place nearest; its music changed, heard as it would be on coming outside.
  const lookHere = region && typeof playLookAt === "function" ? playLookAt(region, tx, ty) : null;
  const looked = Boolean(region && lookHere && region.mood_look !== lookHere);
  if (looked) region.mood_look = lookHere;
  const entered = Boolean(region && (!play.region || region.id !== play.region.id));
  if (looked && !entered && !zone) playSoundRoom(playOutsideHeard(tx, ty));
  if (region && (!play.region || region.id !== play.region.id)) {
    const first = !play.region;
    play.region = region;
    playStatus();
    if (!first) {
      play.banner = { name: playWords(region.name || ""), since: playPeriod(playRegionLived(region)), at: performance.now(),
                      words: null, region: true, feeling: region.feeling || "", toThem: region.to_them || "" };
      playSoundChime();
    }
    if (!zone) playSoundRoom(playOutsideHeard(tx, ty));
  }
  if (!zone && play.zone && region && region.opened && !(play.map && play.map.closed)) playFirstOutside(region);
  if ((zone && zone.id) !== (play.zone && play.zone.id)) {
    const wasIn = play.zone && !PLAY_OUTDOOR[play.zone.kind], nowIn = zone && !PLAY_OUTDOOR[zone.kind];
    if (wasIn !== nowIn && (wasIn || nowIn)) playSfx(nowIn ? "door-open" : "door-close", 0.35);
    play.zone = zone;
    playSoundRoom(playMusicHeard(tx, ty));
    if (zone && !(play.banner && play.banner.region && performance.now() - play.banner.at < 1200)) {
      // When it was lived, not when it was built (the user, 2026-11-17: "这个时间也是event时间，而不是make 时间").
      play.banner = { name: zone.name || zone.kind, since: playPeriod(playLived(zone)),
                      at: performance.now(), words: null };
    }
  }
  if (!zone) {                                       // outside: a place's music near it, the land's farther out
    const heard = playOutsideHeard(tx, ty);
    if (heard && heard.id !== play.heardId) { play.heardId = heard.id; playSoundRoom(heard); }
  } else play.heardId = zone.id;
  let near = null, best = 1.6;
  // NOT THROUGH A WALL (the user, 2026-11-17: "除了窗户，在房屋外面不能触发某个内部设施的介绍"): a thing in a building is
  // known from inside its room; from outside, only its windows. An open place has no walls.
  const here = play.zone ? play.zone.id : "";
  const kinds = play.zoneKinds || (play.zoneKinds = Object.fromEntries(play.world.zones.map((one) => [one.id, one.kind])));
  // EACH THING WITHIN REACH, Q FOR THE NEXT (the user, 2026-11-21: "钢琴下面的椅子，我好像是访问不到的" - a candle on a
  // desk, a seat walled in by the next row: within reach, never the nearest): the nearest first; Q (or Tab) the next of
  // them, round again - till the walker steps where others are within reach.
  const reach = [];
  for (const item of play.world.items) {
    if (item.zone !== here && item.kind !== "window" && !PLAY_OUTDOOR[kinds[item.zone]]) continue;
    const [iw, ih] = playItemSize(item);
    const cx = Math.max(item.x, Math.min(tx, item.x + iw)), cy = Math.max(item.y, Math.min(ty, item.y + ih));
    const d = Math.hypot(tx - cx, ty - cy);
    if (d < best && (item.why || item.name || item.picture_url)) reach.push([d, item]);
  }
  reach.sort((a, b) => a[0] - b[0]);
  // A STOP FIRST, THEN THE THINGS (the user, 2026-11-21: "这个好像是个可以坐的地方，但是很难点到" - at a station's door its
  // building was within reach, so the ride was offered only from one narrow spot): a portal or a stop near is what E
  // takes first; Q goes on to the things beside it.
  const stopNear = typeof playActNear === "function" ? playActNear(tx, ty) : null;
  // A SIGN NEAR (the user: "每个房间或者外景的标牌都要有交互"): its place told - and IN THE TURN TOO, after the things (the user,
  // 2026-11-21: "这个补栏的牧场的牌子读不到了" - with things within reach, a sign was never offered, Q or not).
  let signNear = null, bestSign = 1.6;
  for (const sign of playSigns()) {
    const d = Math.hypot(tx - sign.at[0], ty - (sign.at[1] - 0.4));
    if (d < bestSign) { bestSign = d; signNear = sign; }
  }
  const reachIds = (stopNear ? `stop:${stopNear.at.join(",")},` : "") + reach.map(([, one]) => one.id).sort().join(",")
    + (signNear ? `,sign:${signNear.at.join(",")}` : "");
  // ONLY ONCE Q IS PRESSED (the user, 2026-11-21: "那个黄框，只在按Q选择的时候才会弹出"): the outline shown from Q until
  // what is within reach changes (play-act.js playNearMarkDraw).
  if (reachIds !== play.reachIds) { play.reachIds = reachIds; play.nearTurn = 0; play.nearMarked = false; }
  play.reach = [...(stopNear ? [stopNear] : []), ...reach.map(([, one]) => one), ...(signNear ? [signNear] : [])];
  if (play.reach.length) near = play.reach[(play.nearTurn || 0) % play.reach.length];
  if (near !== play.near) { play.near = near; playCard(); if (near) playSoundNear(); }
}

/* A THING'S CARD: its picture, its name, when it was made, why - the agent's own words - and from what. Text set to the
   card's left, each part on its own line (the user: "图片的font什么要修改align"). */
/* A SIGN'S CARD: what the place is, as a whole - its name and its task's, when it was made and how it grew, why the agent
   made it, what the task was, how many things it holds; for a landmark, its land and why it is so. */
function playSignCard(sign) {
  if ((sign.portal || sign.stop) && typeof playActCard === "function") return playActCard(sign);
  if (sign.post) {
    const life = play.map.life, to = sign.post.to.zone, from = sign.post.from && sign.post.from.zone;
    const n = life.order.indexOf(sign.post.to) + 1;
    const lines = [`${playWords("This way")}: ${to.name || to.kind} · ${playPeriod(playLived(to))}`,
                   from ? `${playWords("From")}: ${from.name || from.kind}` : "",
                   `${playWords("Step")} ${n} / ${life.order.length}`];
    return `<div class="side-play-card-words"><strong class="chat-message">${escapeHtml(sign.post.start ? playWords("Start of your story") : `→ ${to.name || to.kind}`)}</strong>
      ${lines.filter(Boolean).map((one) => `<span class="side-play-card-when">${escapeHtml(one)}</span>`).join("")}
      ${to.why ? `<p class="chat-message">${escapeHtml(playShort(to.why, 160))}</p>` : ""}</div>`;
  }
  if (sign.region) {
    const r = sign.region;
    return `<div class="side-play-card-words"><strong class="chat-message">${escapeHtml(sign.name)} · ${escapeHtml(r.name || "")}</strong>
      <span class="side-play-card-when">${escapeHtml(playPeriod(playRegionLived(r)))}</span>
      ${r.why ? `<p class="chat-message">${escapeHtml(r.why)}</p>` : ""}</div>`;
  }
  const zone = sign.zone;
  const things = play.world.items.filter((one) => one.zone === zone.id).length;
  const grown = (zone.grown || []).slice(-3).map((one) => `${String(one.at || "").slice(0, 10)} ${one.what || ""}`);
  const lived = playPeriod(playLived(zone));
  const lines = [[lived, zone.task_title ? `${playWords("Task")}: ${playShort(zone.task_title, 48)}` : ""].filter(Boolean).join(" · "),
                 zone.between_names && zone.between_names.length ? `${playWords("Between")}: ${zone.between_names.join(" · ")}` : "",
                 zone.goes_on_names && zone.goes_on_names.length ? `${playWords("Goes on from")}: ${zone.goes_on_names.join(" → ")}` : "",
                 zone.town_names && zone.town_names.length ? `${playWords("Town of")}: ${zone.town_names.join(" · ")}` : "",
                 zone.concept && zone.concept.idea ? `${playWords("The idea")}: ${zone.concept.idea}` : "",
                 zone.rooms && zone.rooms.length ? `${playWords("Rooms")}: ${zone.rooms.map((one) => one.name).join(" · ")}` : "",
                 zone.group_titles && zone.group_titles.length ? `${playWords("Small tasks")}: ${zone.group_titles.map((one) => playShort(one, 28)).join(" · ")}` : "",
                 `${sign.kind} · ${things} ${playWords(things === 1 ? "thing" : "things")}`];
  const built = `${playWords("Built")} ${String(zone.made || "").slice(0, 10)}`;
  return `<div class="side-play-card-words"><strong class="chat-message">${escapeHtml(zone.name || zone.kind)}</strong>
    ${lines.filter(Boolean).map((one) => `<span class="side-play-card-when">${escapeHtml(one)}</span>`).join("")}
    ${zone.why ? `<p class="chat-message">${escapeHtml(zone.why)}</p>` : ""}
    ${""/* ITS MUSES IN THE BACK (the user, 2026-11-20: "那些诗,音乐之类的素材不要显示，这些放在后台就行"): what its place was
         designed from stays with it, not on its card (playMuseCard). */}
    ${playGreatCard(zone)}
    ${""/* NOT THE AGENT'S OWN NOTE OF THE TASK (the user, 2026-11-20: "这里这串英文是什么"): its summary is the agent's, in
         English and cut short - the place's own words (its why) say it. */}
    <p class="side-play-card-from chat-message">${escapeHtml(built)}${grown.length ? escapeHtml(` · ${playWords("Grown")}: ${grown.join("; ")}`) : ""}</p></div>`;
}

/* ITS MUSES (agent/playmuse.py; the user, 2026-11-18: "让agent用诗歌，音乐，绘画，视频各找一个符合她意境的内容"): the poem,
   the music and the painting its place was designed from - what was found, by its link (no video since 2026-11-22). */
function playMuseCard(zone) {
  const m = zone.muse;
  if (!m) return "";
  const link = (one) => one && one.url ? ` <a href="${escapeHtml(one.url)}" target="_blank" rel="noopener">${escapeHtml(playWords("open"))}</a>` : "";
  const who = (one) => [one.title, one.by, one.year].filter(Boolean).join(" · ");
  const rows = [];
  if (m.poem) rows.push(`<b>${escapeHtml(playWords("Poem"))}:</b> ${escapeHtml(who(m.poem))}${link(m.poem)}${(m.poem.lines || []).length ? `<br><i>${m.poem.lines.map(escapeHtml).join("<br>")}</i>` : ""}`);
  if (m.music) rows.push(`<b>${escapeHtml(playWords("Music"))}:</b> ${escapeHtml(who(m.music))}${link(m.music)}`);
  if (m.painting) rows.push(`<b>${escapeHtml(playWords("Painting"))}:</b> ${escapeHtml(who(m.painting))}${link(m.painting)}`);
  if (m.design) rows.push(`<b>${escapeHtml(playWords("What they asked of it"))}:</b> ${escapeHtml(m.design)}`);
  return rows.length ? `<p class="side-play-card-from chat-message">${rows.join("<br>")}</p>` : "";
}
/* A THING OF A GREAT GROUND (agent/playworld.py _lay_great): the stage it shows - how far that stage is, what it made -
   and, a featured step, why it stood out (the user: "progress (第一阶段成果，第二阶段成果)"; "featured step"). */
function playGreatThingCard(item) {
  const zone = play.world.zones.find((one) => one.id === item.zone);
  const kept = zone && zone.great && (play.world.great || {})[zone.great];
  const rows = [];
  if (kept && item.stage) {
    const stage = (kept.stages || []).find((one) => one.n === item.stage);
    if (stage) {
      rows.push(`<b>${escapeHtml(playWords("Stage"))} ${stage.n}:</b> ${escapeHtml(stage.title || "")} · ${stage.done}/${stage.of}`
        + (stage.result ? `<br>${escapeHtml(playWords("What it made"))}: ${escapeHtml(stage.result)}` : ""));
    }
  }
  if (item.featured !== undefined) rows.push(`<b>${escapeHtml(playWords("A step that stood out"))}</b>${item.featured ? `: ${escapeHtml(item.featured)}` : ""}`);
  return rows.length ? `<p class="side-play-card-from chat-message">${rows.join("<br>")}</p>` : "";
}
/* A GREAT GROUND'S OWN CARD: its idea, the places it draws from, its stages one by one. */
function playGreatCard(zone) {
  const kept = zone && zone.great && (play.world.great || {})[zone.great];
  if (!kept) return "";
  const rows = [];
  if ((kept.references || []).length) {
    rows.push(`<b>${escapeHtml(playWords("Drawn from"))}:</b> ${kept.references.map((one) => escapeHtml(one.name)
      + (/^https?:\/\//.test(one.url || "") ? ` <a href="${escapeHtml(one.url)}" target="_blank" rel="noopener">${escapeHtml(playWords("open"))}</a>` : "")).join(" · ")}`);
  }
  for (const stage of kept.stages || []) {
    rows.push(`${escapeHtml(playWords("Stage"))} ${stage.n}: ${escapeHtml(stage.title || "")} · ${stage.done}/${stage.of}`);
  }
  return rows.length ? `<p class="side-play-card-from chat-message">${rows.join("<br>")}</p>` : "";
}
/* THE WORLD THEN (agent/playworld.py _place_news; the user, 2026-11-19: "在你做这个project的时候，世界上发生了什么大事"):
   the headlines of the days this work was done, in the language shown, each with where it was reported. */
function playNewsCard(item) {
  const news = Array.isArray(item.news) ? item.news : [];
  if (!news.length) return "";
  const said = String(item.news_text || "").split(" · ");
  const rows = news.map((one, n) => {
    const text = said.length === news.length ? said[n] : `${String(one.date || "").slice(5)} ${one.headline || ""}`;
    const link = /^https?:\/\//.test(one.url || "") ? ` <a href="${escapeHtml(one.url)}" target="_blank" rel="noopener">${escapeHtml(playWords("source"))}</a>` : "";
    return `${escapeHtml(text)}${link}`;
  });
  return `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("The world then"))}:</b><br>${rows.join("<br>")}</p>`;
}
/* A CARD OF THE WORK, AS ITS THING SAYS IT (the user, 2026-11-19: "每个card都要有一个（或者多个item)代表"). */
// A to-do's two states of its own besides (agent/playtrees.py: the trees from the project pictures, 2026-11-22).
const PLAY_CARD_STATUS = { open: "Open", working: "Under way", done: "Done", set_aside: "Set aside", waiting: "Waiting", unconfirmed: "Unconfirmed" };
function playCard() {
  const card = play.el.querySelector(".side-play-card");
  const item = play.near;
  if (!item) { card.hidden = true; return; }
  if (item.at) { card.innerHTML = playSignCard(item); card.hidden = false; playCardAboveHint(card); return; }   // a sign, not a thing
  if (item.keepsake) playKeepsakeSeen(item);                 // its card shown: looked at (playKeepsakesSeen)
  const made = String(item.made || "").slice(0, 10);
  // ITS REAL PICTURE, IN ITS CARD (the user, 2026-11-19: "item会和截图connect起来"; "图片用户可以点击，显示原图"): its
  // screenshot, or the picture it shows - pressed, the original whole, in its own box (sideLarger).
  // The original itself, sharp in the card and when opened (the user, 2026-11-19: "你的图片放大之后清晰度要高"; "加载原图").
  const real = item.original_url || item.shot_url || item.picture_url;
  card.innerHTML = `${real ? `<img class="side-play-card-real" src="${escapeHtml(real)}" alt="${escapeHtml(item.shot_what || "")}"
    title="${escapeHtml(playWords("Open the original"))}" style="cursor: zoom-in">` : ""}
    <div class="side-play-card-words">
      <strong class="chat-message">${escapeHtml(item.name || item.kind)}</strong>
      <span class="side-play-card-when">${escapeHtml(playPeriod(item.days) || "")}</span>
      ${item.keepsake ? playKeepsakeCard(item) : ""}
      ${item.group ? `<span class="side-play-card-when">${escapeHtml(`${playWords("One of")} ${play.world.items.filter((one) => one.group === item.group).length}`)}</span>` : ""}
      ${item.why && !item.keepsake ? `<p class="chat-message side-play-card-said">${escapeHtml(item.why)}</p>` : ""}
      ${(item.poem || []).length ? `<p class="chat-message"><i>${item.poem.map(escapeHtml).join("<br>")}</i></p>` : ""}
      ${playNewsCard(item)}
      ${playGreatThingCard(item)}
      ${item.kind === "widget" ? `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("How far it has come"))}:</b> ${playWidgetStage(item) < 0 ? escapeHtml(playWords("Set aside")) : `${playWidgetStage(item) + 1}/${PLAY_WIDGETS[item.widget] || 4} · ${Math.round(100 * playWidgetProgress(item).share)}%`}</p>` : ""}
      ${item.card_title ? `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("Its work"))}:</b> ${escapeHtml(item.card_title)}
        · ${escapeHtml(playWords(PLAY_CARD_STATUS[item.card_status] || "Open"))}${item.card_statement ? `<br>${escapeHtml(playWords("Done when"))}: ${escapeHtml(item.card_statement)}` : ""}</p>` : ""}
      ${item.task_note ? `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("Its task"))}:</b> ${escapeHtml(item.task_note)}</p>` : ""}
      ${item.fun_fact ? `<p class="side-play-card-from chat-message"><b>${escapeHtml(playWords("Fun fact"))}:</b> ${escapeHtml(item.fun_fact)}</p>` : ""}
      ${item.from ? `<p class="side-play-card-from chat-message">${escapeHtml(item.from)}</p>` : ""}
      <p class="side-play-card-from chat-message">${escapeHtml(`${playWords("Built")} ${made}`)}</p>
    </div>`;
  const shown = card.querySelector(".side-play-card-real");
  if (shown && typeof sideLarger === "function") {
    shown.addEventListener("click", () => sideLarger(item.original_url || real || shown.getAttribute("src")));
  }
  card.hidden = false;
  playCardAboveHint(card);
}
/* THE CARD ABOVE THE KEYS' HINT, NEVER OVER IT (the user, 2026-11-24: "这个字不要cover下面的提示语"): in a narrow panel the
   hint wraps to two lines and grew up under the card's fixed bottom - the card now stands just above it, however tall. */
function playCardAboveHint(card) {
  const hint = play.el && play.el.querySelector(".side-play-hint");
  const tall = hint && !hint.hidden ? hint.offsetHeight : 0;
  card.style.bottom = tall ? `${8 + tall + 6}px` : "";
}

/* THE GREAT ROLLER COASTER (the user, 2026-11-17: "过山车可以有超大的（另外你看看过山车大亨里的场景和过山车元素）"): after
   RollerCoaster Tycoon's - its pictures not taken, its kinds of thing drawn here. Its track runs round its ground, high
   over it: a station, a lift hill with its chain, a first drop, hills, a vertical loop, the brakes home - red steel rails
   on ties, steel supports down to the ground (the higher, the longer), its shadow on the grass. As large as its ground (a
   large task's is large). A train of cars runs round it, slow up the lift, fast down the drops. The track drawn once a
   coaster into a picture of its own; each frame, that picture and the train. */
const PLAY_COASTER_STEP = 0.25, PLAY_COASTER_LAP_S = 26;
function playCoasterPath(zone) {
  const [fx, fy, fw, fh] = playFloorOf(zone);
  const L = fx + 0.5, T = fy + 0.5, R = fx + fw - 0.5, B = fy + fh - 0.5, r = Math.min(1.5, (fw - 1) / 2, (fh - 1) / 2);
  // Round the edge, from the station at its foot's left: right along the foot, up the right, left along the top, down the left.
  const legs = [[[L + r, B], [R - r, B]], [[R, B - r], [R, T + r]], [[R - r, T], [L + r, T]], [[L, T + r], [L, B - r]]];
  const corners = [[R - r, B - r, Math.PI / 2, 0], [R - r, T + r, 0, -Math.PI / 2], [L + r, T + r, -Math.PI / 2, -Math.PI], [L + r, B - r, Math.PI, Math.PI / 2]];
  const pts = [];
  legs.forEach(([[ax, ay], [bx, by]], n) => {
    const len = Math.hypot(bx - ax, by - ay), steps = Math.max(1, Math.round(len / PLAY_COASTER_STEP));
    for (let i = 0; i < steps; i += 1) pts.push([ax + (bx - ax) * i / steps, ay + (by - ay) * i / steps]);
    const [cx, cy, a0, a1] = corners[n], arc = Math.max(1, Math.round(r * Math.PI / 2 / PLAY_COASTER_STEP));
    for (let i = 0; i < arc; i += 1) { const a = a0 + (a1 - a0) * i / arc; pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); }
  });
  const n = pts.length, top = Math.min(7, 1.6 + (fw + fh) / 9);
  // How high each point is, in tiles: the station, the lift, the drop, hills less and less, the brakes.
  const height = (u) => {
    if (u < 0.07) return 0.35;
    if (u < 0.3) return 0.35 + (top - 0.35) * (u - 0.07) / 0.23;
    if (u < 0.38) return top - (top - 0.6) * Math.sin((u - 0.3) / 0.08 * Math.PI / 2);
    if (u < 0.86) { const v = (u - 0.38) / 0.48; return 0.6 + top * 0.55 * (1 - v * 0.6) * Math.abs(Math.sin(v * Math.PI * 3)); }
    return 0.6 - 0.25 * (u - 0.86) / 0.14;
  };
  const path = pts.map(([x, y], i) => ({ x, y, h: height(i / n), lift: i / n >= 0.07 && i / n < 0.3 }));
  // The loop: on the top's middle, where the hills run.
  const loopAt = path.reduce((best, p, i) => (Math.abs(p.y - T) < 0.01 && Math.abs(p.x - (L + R) / 2) < Math.abs(path[best].x - (L + R) / 2) ? i : best), 0);
  return { path, top, loopAt, loopR: Math.max(1.5, Math.min(3.2, fh / 5)), floor: [fx, fy, fw, fh] };
}
function playCoasterPicture(zone) {
  play.coasters = play.coasters || new Map();
  const key = `${zone.id}:${zone.x},${zone.y},${zone.w},${zone.h}`;
  if (play.coasters.has(key)) return play.coasters.get(key);
  const route = playCoasterPath(zone), T = PLAY_TILE;
  const [fx, fy, fw, fh] = route.floor, up = Math.ceil(route.top + route.loopR * 2 + 1.5);
  const canvas = document.createElement("canvas");
  canvas.width = (fw + 2) * T; canvas.height = (fh + 2 + up) * T;
  const c = canvas.getContext("2d", PLAY_OFF_PAGE);
  const ox = (1 - fx) * T, oy = (up + 1 - fy) * T;            // world tile -> this picture's pixel
  const at = (p, lift = 0) => [p.x * T + ox, (p.y - p.h - lift) * T + oy];
  const path = route.path, n = path.length;
  // Its shadow on the ground.
  c.strokeStyle = "rgba(0, 0, 0, 0.18)"; c.lineWidth = 6; c.beginPath();
  path.forEach((p, i) => { const x = p.x * T + ox, y = p.y * T + oy + 3; if (i) c.lineTo(x, y); else c.moveTo(x, y); });
  c.closePath(); c.stroke();
  // Supports: steel posts down to the ground, braced when tall.
  for (let i = 0; i < n; i += 4) {
    const p = path[i], [x, y] = at(p), gy = p.y * T + oy + 2;
    c.fillStyle = "#6e7480"; c.fillRect(Math.round(x) - 1, Math.round(y) + 3, 2, Math.max(0, gy - y - 3));
    c.fillStyle = "#a9b0bc"; c.fillRect(Math.round(x) - 1, Math.round(y) + 3, 1, Math.max(0, gy - y - 3));
    if (p.h > 2.2) { c.strokeStyle = "#7d8490"; c.lineWidth = 1; c.beginPath(); c.moveTo(x - 4, gy); c.lineTo(x, y + T * 0.8); c.lineTo(x + 4, gy); c.stroke(); }
  }
  // The track: ties, then two red rails, a light edge on each; the lift's chain down its middle.
  const side = (i) => { const a = at(path[(i + n - 1) % n]), b = at(path[(i + 1) % n]); const dx = b[0] - a[0], dy = b[1] - a[1], d = Math.hypot(dx, dy) || 1; return [-dy / d, dx / d]; };
  c.strokeStyle = "#5b3a24"; c.lineWidth = 2;
  for (let i = 0; i < n; i += 1) {
    const [x, y] = at(path[i]), [sx, sy] = side(i);
    c.beginPath(); c.moveTo(x - sx * 4, y - sy * 4); c.lineTo(x + sx * 4, y + sy * 4); c.stroke();
  }
  for (const [off, colour, width] of [[-3, "#8e1b22", 2.4], [3, "#8e1b22", 2.4], [-3, "#e2453f", 1.2], [3, "#e2453f", 1.2]]) {
    c.strokeStyle = colour; c.lineWidth = width; c.beginPath();
    for (let i = 0; i <= n; i += 1) { const [x, y] = at(path[i % n]), [sx, sy] = side(i % n); const px = x + sx * off, py = y + sy * off; if (i) c.lineTo(px, py); else c.moveTo(px, py); }
    c.stroke();
  }
  c.fillStyle = "#2b2b33";
  for (let i = 0; i < n; i += 1) if (path[i].lift && i % 2 === 0) { const [x, y] = at(path[i]); c.fillRect(Math.round(x) - 1, Math.round(y) - 1, 2, 2); }
  // The vertical loop, standing on the track at the top's middle.
  const lp = path[route.loopAt], [lx, ly] = at(lp), LR = route.loopR * T;
  c.strokeStyle = "#7d8490"; c.lineWidth = 2;
  c.beginPath(); c.moveTo(lx - LR * 0.7, ly); c.lineTo(lx, ly - LR * 2); c.lineTo(lx + LR * 0.7, ly); c.stroke();
  for (const [dr, colour, width] of [[-3, "#8e1b22", 2.4], [3, "#8e1b22", 2.4], [-3, "#e2453f", 1.2], [3, "#e2453f", 1.2]]) {
    c.strokeStyle = colour; c.lineWidth = width; c.beginPath();
    c.ellipse(lx, ly - LR, LR * 0.62 + dr * 0.4, LR + dr * 0.4, 0, 0, Math.PI * 2); c.stroke();
  }
  // The station, at the start.
  const station = PLAY_SCENERY.coasterStation, sheet = station && play.sheets[station[0]];
  if (sheet) {
    const p = path[1], [x, y] = at(p);
    c.drawImage(sheet, station[1] * 17, station[2] * 17, station[3] * 17 - 1, station[4] * 17 - 1, x - T * 0.5, y - T * 1.6, station[3] * T, station[4] * T);
  }
  const made = { canvas, ox, oy, route };
  play.coasters.set(key, made);
  return made;
}
/* A BUILDING'S FACE, BY ITS STYLE (the user, 2026-11-17: "摩天大楼 ... 学校教学楼，实验室，办公场所，公寓"): a skyscraper's
   tower rises behind its rooms, floor on floor of glass; an office's lower, a block of flats in brick with balconies; a
   school a clock tower and a flag; a lab a white dome with its aerial. Lit windows by night. */
const PLAY_FACADES = { skyscraper: { floors: 9, glass: true }, office: { floors: 5, glass: true }, apartment: { floors: 4, glass: false } };
function playFacadesDraw(size) {
  const { ctx, canvas } = play;
  const night = typeof playSkyDaylight === "function" && play.region ? (playSkyDaylight(play.region) || {}).light < 0.55 : false;
  for (const zone of play.world.zones) {
    if (zone.landmark) { playLandmarkDraw(zone, size, night); continue; }
    const style = zone.style;
    if (!PLAY_FACADES[style] && style !== "school" && style !== "laboratory") continue;
    if (zone.shape && zone.shape.kind && zone.shape.kind !== "rect" && !PLAY_OUTDOOR[zone.kind]) continue;   // a room of its own outline: no square front over it
    const left = zone.x * size - play.camera.x, top = zone.y * size - play.camera.y, w = (zone.w + 2) * size;
    if (left > canvas.width || left + w < 0 || top - 10 * size > canvas.height || top + 4 * size < 0) continue;
    ctx.save();
    if (PLAY_FACADES[style]) {
      const look = PLAY_FACADES[style], floors = Math.min(look.floors, 3 + Math.round(zone.w / 3)), floorH = size * 0.9;
      const tw = w * (style === "skyscraper" ? 0.7 : 0.9), tx = left + (w - tw) / 2, ty = top - floors * floorH;
      ctx.fillStyle = look.glass ? "#3c6a9c" : "#9a5a44";
      ctx.fillRect(tx, ty, tw, floors * floorH + size * 0.2);
      ctx.fillStyle = look.glass ? "#5e8fc4" : "#b8735a";
      ctx.fillRect(tx, ty, tw * 0.12, floors * floorH);                  // its lit edge
      for (let f = 0; f < floors; f += 1) {
        for (let k = 0; k < Math.floor(tw / (size * 0.45)); k += 1) {
          const lit = night && playHash(zone.x + k, zone.y + f, 71) < 0.45;
          ctx.fillStyle = lit ? "#ffe08a" : (look.glass ? "#9fd0f2" : "#e9d7b8");
          ctx.fillRect(tx + size * 0.15 + k * size * 0.45, ty + f * floorH + size * 0.18, size * 0.25, size * 0.42);
        }
        if (style === "apartment") { ctx.fillStyle = "#6b4a36"; ctx.fillRect(tx, ty + f * floorH + floorH - size * 0.12, tw, size * 0.1); }
      }
      ctx.fillStyle = "#6b7280"; ctx.fillRect(tx - size * 0.1, ty - size * 0.25, tw + size * 0.2, size * 0.25);   // its roof
      if (style === "skyscraper") {
        ctx.fillRect(tx + tw / 2 - 1, ty - size * 1.2, 2, size);
        ctx.fillStyle = (performance.now() / 600) % 2 < 1 ? "#ff4d4d" : "#7a1f1f"; ctx.fillRect(tx + tw / 2 - 2, ty - size * 1.3, 4, 4);
      }
    } else if (style === "school") {
      const cx = left + w / 2, ty = top - size * 2.6;
      ctx.fillStyle = "#b04a3a"; ctx.fillRect(cx - size * 0.7, ty, size * 1.4, size * 2.7);
      ctx.fillStyle = "#7a2f25"; ctx.beginPath(); ctx.moveTo(cx - size * 0.9, ty); ctx.lineTo(cx, ty - size * 0.8); ctx.lineTo(cx + size * 0.9, ty); ctx.fill();
      ctx.fillStyle = "#f6f1e4"; ctx.beginPath(); ctx.arc(cx, ty + size * 0.6, size * 0.38, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = "#2a1f1a"; ctx.lineWidth = Math.max(1, size / 14);
      ctx.beginPath(); ctx.moveTo(cx, ty + size * 0.6); ctx.lineTo(cx, ty + size * 0.36); ctx.moveTo(cx, ty + size * 0.6); ctx.lineTo(cx + size * 0.18, ty + size * 0.66); ctx.stroke();
      ctx.fillStyle = "#555"; ctx.fillRect(left + w - size * 0.6, top - size * 2.2, 2, size * 2.2);         // its flag
      ctx.fillStyle = "#d33"; ctx.fillRect(left + w - size * 0.6 + 2, top - size * 2.2, size * 0.6, size * 0.4);
    } else {
      const cx = left + w / 2, ty = top - size * 0.4;
      ctx.fillStyle = "#e8ecef"; ctx.beginPath(); ctx.ellipse(cx, ty, size * 1.4, size * 1.1, 0, Math.PI, 0); ctx.fill();
      ctx.fillStyle = "#c9d1d8"; ctx.fillRect(cx - size * 0.15, ty - size * 1.1, size * 0.3, size * 1.1);
      ctx.fillStyle = "#56c2e6"; ctx.fillRect(cx - size * 0.1, ty - size * 1.1, size * 0.2, size * 0.5);
      ctx.strokeStyle = "#7d8490"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cx + size, ty - size * 0.3); ctx.lineTo(cx + size * 1.4, ty - size * 1.8); ctx.stroke();
      ctx.fillStyle = "#e5484d"; ctx.fillRect(cx + size * 1.4 - 2, ty - size * 1.9, 4, 4);
    }
    ctx.restore();
  }
}

/* A DISTRICT'S LANDMARK (the user, 2026-11-18: "我如何形成大的地标性建筑"): behind its main place a great building in the
   project's own colour - a broad hall, a tower rising from it, a dome and a spire; its name on a banner, its emblem (the
   picture drawn for it) over the door; lit windows by night. Seen from far off. */
function playLandmarkDraw(zone, size, night) {
  const { ctx, canvas } = play;
  const left = zone.x * size - play.camera.x, base = zone.y * size - play.camera.y, w = (zone.w + 2) * size;
  if (left > canvas.width || left + w < 0 || base - 14 * size > canvas.height || base + 2 * size < 0) return;
  const colour = zone.floor_color || "#2f7d3a";
  ctx.save();
  // The hall: as wide as the place, three floors.
  const hallH = size * 3.2, hallTop = base - hallH;
  ctx.fillStyle = "#e9dcc2"; ctx.fillRect(left + size * 0.5, hallTop, w - size, hallH);
  ctx.fillStyle = colour; ctx.fillRect(left + size * 0.3, hallTop - size * 0.4, w - size * 0.6, size * 0.45);
  for (let k = 0; k < Math.floor((w - size) / (size * 1.1)); k += 1) {             // its columns, its windows
    const x = left + size * 0.9 + k * size * 1.1;
    ctx.fillStyle = "#cbbd9f"; ctx.fillRect(x, hallTop + size * 0.2, size * 0.18, hallH - size * 0.2);
    ctx.fillStyle = night && playHash(zone.x + k, zone.y, 73) < 0.6 ? "#ffe08a" : "#7aa6c9";
    ctx.fillRect(x + size * 0.32, hallTop + size * 0.5, size * 0.45, size * 0.7);
    ctx.fillRect(x + size * 0.32, hallTop + size * 1.7, size * 0.45, size * 0.7);
  }
  // The tower in its middle, a dome and a spire on it.
  const tw = Math.min(w * 0.3, size * 6), tx = left + (w - tw) / 2, towerH = size * 6.5, towerTop = hallTop - towerH;
  ctx.fillStyle = "#efe4cc"; ctx.fillRect(tx, towerTop, tw, towerH);
  ctx.fillStyle = "#d8c9a8"; ctx.fillRect(tx + tw * 0.78, towerTop, tw * 0.22, towerH);
  for (let f = 0; f < 5; f += 1) {
    ctx.fillStyle = night && playHash(zone.x, zone.y + f, 79) < 0.7 ? "#ffe08a" : "#7aa6c9";
    ctx.fillRect(tx + tw * 0.3, towerTop + size * (0.5 + f * 1.2), tw * 0.4, size * 0.6);
  }
  ctx.fillStyle = colour;
  ctx.beginPath(); ctx.ellipse(tx + tw / 2, towerTop, tw * 0.62, tw * 0.5, 0, Math.PI, 0); ctx.fill();
  ctx.fillStyle = "#f2c94c"; ctx.fillRect(tx + tw / 2 - 1.5, towerTop - tw * 0.5 - size * 1.4, 3, size * 1.4);
  ctx.beginPath(); ctx.arc(tx + tw / 2, towerTop - tw * 0.5 - size * 1.45, size * 0.18, 0, Math.PI * 2); ctx.fill();
  // Its emblem, the picture drawn for it, over the tower's face; its name on a banner across the hall.
  if (zone.mural && zone.mural.rows && zone.mural.rows.length) {
    const rows = zone.mural.rows, cols = Math.max(...rows.map((r) => r.length));
    const cell = Math.max(1, Math.floor(Math.min(tw * 0.8 / cols, size * 2.2 / rows.length)));
    const ex = tx + (tw - cols * cell) / 2, ey = towerTop + size * 0.2;
    rows.forEach((row, ry) => [...row].forEach((ch, rx) => {
      const c = ch === "." ? null : zone.mural.palette[Number(ch)];
      if (c) { ctx.fillStyle = c; ctx.fillRect(ex + rx * cell, ey + ry * cell, cell, cell); }
    }));
  }
  const name = zone.floor_text || zone.task_title || zone.name || "";
  if (name) {
    const fontPx = Math.max(10, Math.round(size * 0.5));
    ctx.font = `bold ${fontPx}px "Microsoft YaHei", "PingFang SC", system-ui, sans-serif`;
    const nw = Math.min(w - size, ctx.measureText(name).width + size);
    ctx.fillStyle = colour; ctx.fillRect(left + (w - nw) / 2, hallTop - size * 1.1, nw, size * 0.7);
    ctx.fillStyle = "#fff"; ctx.textBaseline = "middle";
    ctx.fillText(name, left + (w - nw) / 2 + size * 0.5, hallTop - size * 0.75, nw - size);
  }
  ctx.restore();
}

/* GREAT PIECES (agent/playpieces.py; the user, 2026-11-19: "用类似过山车的构筑方法做"; "允许交互"): each built as the
   roller coaster is - its kit's parts assembled into one picture, drawn once and kept, over the world (so a tall one
   is never cut at a block's edge); its moving parts each frame. As much of it built as its work has come
   (playWidgetProgress): a tower up to there and the rest scaffolding, a track laid so far, a field ripening. A track
   ridden, a stack climbed; anything else looked at. */
const PLAY_PIECE_UP = 12, PLAY_PIECE_LAP_S = 14;
const PLAY_PIECE_UP_SVG = 12;            // agent/playpieces.py UP_TILES: the air a drawn piece rises in

function playPieceBuilt(item) {
  const { share, aside } = playWidgetProgress(item);
  return aside ? 0.3 : item.card || item.stage ? Math.max(0.15, share) : 1;
}
function playPieceTrack(item) {
  // Its path: a closed curve through its points (Catmull-Rom), each point's height from the element it is in.
  const spec = item.spec || {}, pts = spec.points || [], n = pts.length;
  const heights = pts.map(() => 0.3);
  for (const e of spec.elements || []) for (let i = e.at; i < n; i += 1) heights[i] = e.kind === "station" ? 0.3 : e.height;
  const out = [];
  for (let i = 0; i < n; i += 1) {
    const p0 = pts[(i - 1 + n) % n], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[(i + 2) % n];
    const h1 = heights[i], h2 = heights[(i + 1) % n];
    for (let s = 0; s < 8; s += 1) {
      const t = s / 8, t2 = t * t, t3 = t2 * t;
      const f = (a, b, c, d) => 0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3);
      out.push({ x: item.x + f(p0[0], p1[0], p2[0], p3[0]), y: item.y + f(p0[1], p1[1], p2[1], p3[1]),
                 h: h1 + (h2 - h1) * (3 * t2 - 2 * t3), kind: ((spec.elements || []).filter((e) => e.at <= i).pop() || {}).kind });
    }
  }
  return out;
}
function playPiecePicture(item) {
  play.pieces = play.pieces || new Map();
  const built = playPieceBuilt(item);
  const key = `${item.id}:${item.x},${item.y}:${Math.round(built * 20)}:${JSON.stringify(item.spec || {}).length}`;
  if (play.pieces.has(key)) return play.pieces.get(key);
  const T = PLAY_TILE, w = item.w, h = item.h, spec = item.spec || {};
  const x0 = item.x - 1, y0 = item.y - 1 - PLAY_PIECE_UP;
  const canvas = document.createElement("canvas");
  canvas.width = (w + 2) * T; canvas.height = (h + 2 + PLAY_PIECE_UP) * T;
  const c = canvas.getContext("2d", PLAY_OFF_PAGE);
  const px = (x) => (x - x0) * T, py = (y, up = 0) => (y - up - y0) * T;
  c.fillStyle = "rgba(0, 0, 0, 0.16)";                                   // its shadow on its ground
  c.beginPath(); c.ellipse(px(item.x + w / 2), py(item.y + h * 0.6), w * T * 0.5, h * T * 0.42, 0, 0, Math.PI * 2); c.fill();
  const scaffold = (x, top, width, bottom) => {
    c.strokeStyle = "#a07a45"; c.lineWidth = 1;
    for (let k = x; k <= x + width + 0.01; k += 0.5) { c.beginPath(); c.moveTo(k, bottom); c.lineTo(k, top); c.stroke(); }
    for (let k = bottom; k >= top; k -= T / 2) { c.beginPath(); c.moveTo(x, k); c.lineTo(x + width, k); c.stroke(); }
  };
  let path = null;
  if (item.kit === "track") {
    path = playPieceTrack(item);
    const n = path.length, laid = Math.max(2, Math.floor(n * built));
    c.strokeStyle = "rgba(0, 0, 0, 0.18)"; c.lineWidth = 5; c.beginPath();
    path.forEach((p, i) => (i ? c.lineTo(px(p.x), py(p.y) + 3) : c.moveTo(px(p.x), py(p.y) + 3))); c.closePath(); c.stroke();
    for (let i = 0; i < n; i += 3) {                                     // supports down to the ground
      const p = path[i];
      if (p.h < 0.6) continue;
      c.fillStyle = i < laid ? "#7d8490" : "rgba(125, 132, 144, 0.35)";
      c.fillRect(Math.round(px(p.x)) - 1, py(p.y, p.h) + 3, 2, Math.max(0, py(p.y) - py(p.y, p.h) - 3));
    }
    const colour = /^#[0-9a-f]{6}$/i.test(spec.colour || "") ? spec.colour : "#d9382f";
    c.lineCap = "round";
    for (const [part, style, width] of [[0, colour, 3.2], [1, "rgba(255,255,255,0.35)", 1]]) {
      c.strokeStyle = style; c.lineWidth = width; c.beginPath();
      for (let i = 0; i <= laid; i += 1) { const p = path[i % n]; if (i) c.lineTo(px(p.x), py(p.y, p.h)); else c.moveTo(px(p.x), py(p.y, p.h)); }
      c.stroke(); void part;
    }
    if (laid < n) {                                                      // still to lay: its line drawn faint
      c.setLineDash([3, 3]); c.strokeStyle = "rgba(255, 255, 255, 0.5)"; c.lineWidth = 1; c.beginPath();
      for (let i = laid; i <= n; i += 1) { const p = path[i % n]; if (i > laid) c.lineTo(px(p.x), py(p.y, p.h)); else c.moveTo(px(p.x), py(p.y, p.h)); }
      c.stroke(); c.setLineDash([]);
    }
    for (const p of path.filter((one, i) => i < laid && one.kind === "loop" && i % 8 === 4)) {   // its loops, standing up
      c.strokeStyle = colour; c.lineWidth = 3; c.beginPath(); c.arc(px(p.x), py(p.y, p.h) - T * 1.1, T * 1.1, 0, Math.PI * 2); c.stroke();
    }
    const st = path[0];                                                  // its station
    c.fillStyle = "#c9a46a"; c.fillRect(px(st.x) - T, py(st.y) - T * 0.6, T * 2, T * 0.8);
    c.fillStyle = "#8a4f24"; c.fillRect(px(st.x) - T * 1.1, py(st.y) - T * 0.9, T * 2.2, T * 0.35);
  } else if (item.kit === "stack") {
    const segs = spec.segments || [], total = segs.reduce((s, one) => s + one.height, 0) || 1;
    let up = 0;
    const bottom = py(item.y + h - 0.3);
    for (const one of segs) {
      const sw = one.width * w * T, sx = px(item.x + w / 2) - sw / 2, sh = one.height * T;
      const done = (up + one.height) / total <= built + 1e-6, top = bottom - (up + one.height) * T;
      c.globalAlpha = done ? 1 : 0.25;
      c.fillStyle = one.colour; c.strokeStyle = "rgba(0, 0, 0, 0.45)"; c.lineWidth = 1;
      if (["spire", "roof", "nozzle"].includes(one.kind)) {
        c.beginPath();
        if (one.kind === "nozzle") { c.moveTo(sx + sw * 0.2, top); c.lineTo(sx + sw * 0.8, top); c.lineTo(sx + sw, top + sh); c.lineTo(sx, top + sh); }
        else { c.moveTo(sx, top + sh); c.lineTo(sx + sw / 2, top); c.lineTo(sx + sw, top + sh); }
        c.closePath(); c.fill(); c.stroke();
      } else if (one.kind === "dome") {
        c.beginPath(); c.ellipse(sx + sw / 2, top + sh, sw / 2, sh, 0, Math.PI, 0); c.fill(); c.stroke();
      } else {
        c.fillRect(sx, top, sw, sh); c.strokeRect(sx + 0.5, top + 0.5, sw - 1, sh - 1);
        c.fillStyle = "rgba(255, 255, 255, 0.18)"; c.fillRect(sx, top, sw * 0.25, sh);          // its lit side
        if (one.kind === "windows" || one.kind === "body") {
          c.fillStyle = "#cfe8f5";
          for (let wy = top + 3; wy < top + sh - 4; wy += 7) for (let wx = sx + 3; wx < sx + sw - 4; wx += 6) c.fillRect(wx, wy, 3, 4);
        }
        if (one.kind === "clock") { c.fillStyle = "#f7f4ec"; c.beginPath(); c.arc(sx + sw / 2, top + sh / 2, Math.min(sw, sh) * 0.3, 0, Math.PI * 2); c.fill(); }
        if (one.kind === "balcony" || one.kind === "battlement") { c.fillStyle = one.colour; for (let wx = sx - 2; wx < sx + sw + 2; wx += 4) c.fillRect(wx, top - 3, 2, 3); }
        if (one.kind === "fins") { c.fillStyle = one.colour; c.beginPath(); c.moveTo(sx, top); c.lineTo(sx - sw * 0.35, top + sh); c.lineTo(sx, top + sh); c.fill(); c.beginPath(); c.moveTo(sx + sw, top); c.lineTo(sx + sw * 1.35, top + sh); c.lineTo(sx + sw, top + sh); c.fill(); }
        if (one.kind === "antenna") { c.fillStyle = "#555"; c.fillRect(sx + sw / 2 - 1, top - T * 0.8, 2, T * 0.8); }
        if (one.kind === "lantern") { c.fillStyle = "rgba(255, 230, 140, 0.9)"; c.fillRect(sx + 2, top + 2, sw - 4, sh - 4); }
      }
      c.globalAlpha = 1;
      if (!done) scaffold(sx - 2, top, sw + 4, top + sh);
      up += one.height;
    }
    if (spec.door) { c.fillStyle = "#4a3424"; c.fillRect(px(item.x + w / 2) - T * 0.3, bottom - T * 0.8, T * 0.6, T * 0.8); }
  } else if (item.kit === "field") {
    const rows = spec.rows || 2, cols = spec.cols || 2, cw = w / cols, ch = h / rows;
    if (spec.fence) { c.strokeStyle = spec.fence; c.lineWidth = 2; c.strokeRect(px(item.x) + 1, py(item.y) + 1, w * T - 2, h * T - 2); }
    const [ww, wh] = PLAY_WIDGET_SIZES[spec.widget] || (String(spec.widget || "").startsWith("field_") ? [3, 2] : [2, 2]);
    const stage = { kind: "widget", widget: spec.widget, card: item.card, stage: item.stage, zone: item.zone };
    for (let r = 0; r < rows; r += 1) for (let k = 0; k < cols; k += 1) {
      c.save();
      c.translate(px(item.x + k * cw) + 1, py(item.y + r * ch) + 1);
      c.scale(Math.min(1, (cw * T - 2) / (ww * T)), Math.min(1, (ch * T - 2) / (wh * T)));
      playWidgetDraw(c, stage, 0, 0);
      c.restore();
    }
  } else if (item.kit === "water") {
    const colour = /^#[0-9a-f]{6}$/i.test(spec.colour || "") ? spec.colour : "#3e8fc9";
    const shape = { kind: spec.outline || "blob", seed: 2 };
    for (let y = item.y; y < item.y + h; y += 1) for (let x = item.x; x < item.x + w; x += 1) {
      if (!playShapeHas(shape, [item.x, item.y, w, h], x, y)) continue;
      c.fillStyle = colour; c.fillRect(px(x), py(y), T, T);
      c.fillStyle = "rgba(255, 255, 255, 0.12)"; if ((x + y) % 3 === 0) c.fillRect(px(x) + 3, py(y) + 6, 6, 1);
    }
    for (let k = 0; k < (spec.bridges || 0); k += 1) {
      const bx = item.x + Math.round((k + 1) * w / ((spec.bridges || 0) + 1));
      c.fillStyle = "#8b5a2b"; c.fillRect(px(bx), py(item.y), T, h * T);
      c.fillStyle = "#5c3c22"; c.fillRect(px(bx), py(item.y), 2, h * T); c.fillRect(px(bx) + T - 2, py(item.y), 2, h * T);
    }
    if (spec.fountain) { c.fillStyle = "#c8ccd2"; c.beginPath(); c.arc(px(item.x + w / 2), py(item.y + h / 2), T * 0.6, 0, Math.PI * 2); c.fill(); }
  } else if (item.kit === "composite") {
    const shapes = spec.shapes || [], shown = Math.max(1, Math.ceil(shapes.length * built));
    shapes.forEach((one, n) => {
      if (one.moves && one.moves !== "none") return;                    // its moving parts: each frame
      playPieceShape(c, one, px(item.x + one.x), py(item.y + one.y + 1, one.up), n < shown);
    });
    if (shown < shapes.length) {
      const tall = Math.max(...shapes.map((one) => one.h + one.up));
      scaffold(px(item.x), py(item.y + h, tall), w * T, py(item.y + h));
    }
  }
  const made = { canvas, x0, y0, path };
  play.pieces.set(key, made);
  if (play.pieces.size > 40) play.pieces.delete(play.pieces.keys().next().value);
  return made;
}
function playPieceShape(c, one, x, bottom, solid) {
  const T = PLAY_TILE, w = one.w * T, h = one.h * T, top = bottom - h;
  c.globalAlpha = solid ? 1 : 0.25;
  c.fillStyle = one.colour; c.strokeStyle = "rgba(0, 0, 0, 0.45)"; c.lineWidth = 1;
  if (one.kind === "circle") { c.beginPath(); c.ellipse(x + w / 2, top + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2); c.fill(); c.stroke(); }
  else if (one.kind === "triangle") { c.beginPath(); c.moveTo(x, bottom); c.lineTo(x + w / 2, top); c.lineTo(x + w, bottom); c.closePath(); c.fill(); c.stroke(); }
  else if (one.kind === "cylinder") {
    c.fillRect(x, top + 3, w, h - 3); c.strokeRect(x + 0.5, top + 3.5, w - 1, h - 4);
    c.beginPath(); c.ellipse(x + w / 2, top + 3, w / 2, 3, 0, 0, Math.PI * 2); c.fill(); c.stroke();
    c.fillStyle = "rgba(255, 255, 255, 0.18)"; c.fillRect(x, top + 3, w * 0.25, h - 3);
  } else { c.fillRect(x, top, w, h); c.strokeRect(x + 0.5, top + 0.5, w - 1, h - 1); c.fillStyle = "rgba(255, 255, 255, 0.18)"; c.fillRect(x, top, w * 0.25, h); }
  c.globalAlpha = 1;
}
function playPieceInView(item) {
  const size = PLAY_TILE * play.scale, canvas = play.canvas;
  const x = (item.x - 1) * size - play.camera.x, y = (item.y - 1 - PLAY_PIECE_UP) * size - play.camera.y;
  const w = item.w > 0 ? item.w : 1, h = item.h > 0 ? item.h : 1;
  return !(x > canvas.width || y > canvas.height || x + (w + 2) * size < 0 || y + (h + 2 + PLAY_PIECE_UP) * size < 0);
}
/* FINE PIXELS (the user, 2026-11-19: "怎么让图片更精细，而不是像素块 ... 有一个图片后在像素块里尽可能复制图片"; style A): a
   picture - a great piece's own drawing, a picture of the user's made large, a painting - copied into pixels four times
   finer than the world's (each tile 64 x 64): drawn at that size, its colours brought to a palette of its own (median
   cut, PLAY_FINE_COLOURS), its edges given a dark outline one pixel wide - pixel art still, the world's own look, with
   sixteen times the detail. Drawn over the world at the screen's own size, never through a tile of 16. */
// TWO FINE PIXELS A WORLD PIXEL (the user, 2026-11-20: 2 GB with Play open - the great pieces' pictures, 183 of them,
// 277 MB at four): pixel pictures still, a quarter of the memory.
const PLAY_FINE = 2, PLAY_FINE_COLOURS = 24;
// great pieces' pictures kept made (each with its moving parts) - a world's 183 are ~8 MB: far out every one is in
// sight, and 24 made them again and again (2026-11-20); let go of by time unseen (playLetGoFar), this the most
const PLAY_PIECES_KEPT = 400;
/* THE FINE PIXELS' OWN SUMS, on a picture's pixels (RGBA, W x H) in place: its palette from a sample of its pixels
   (PLAY_FINE_SAMPLES at most - never all of them sorted, which held the page), or the one given; each pixel its
   nearest; a stone's grey; the dark outline. Its palette. */
const PLAY_FINE_SAMPLES = 20000;
function playFineQuantize(px, W, H, options = {}) {
  const n = W * H;
  // Its palette: the colours of its opaque pixels, cut in halves by their widest channel till there are enough.
  const colours = [];
  const step = Math.max(1, Math.floor(n / PLAY_FINE_SAMPLES));
  for (let i = 0; i < n; i += step) {
    if (px[i * 4 + 3] < 128) continue;
    colours.push([px[i * 4], px[i * 4 + 1], px[i * 4 + 2]]);
  }
  let boxes = options.palette ? [] : colours.length ? [colours] : [];
  while (boxes.length < (options.colours || PLAY_FINE_COLOURS)) {
    let pick = -1, wide = 0, channel = 0;
    boxes.forEach((box, b) => {
      if (box.length < 2) return;
      for (let k = 0; k < 3; k += 1) {
        let lo = 255, hi = 0;
        for (const one of box) { if (one[k] < lo) lo = one[k]; if (one[k] > hi) hi = one[k]; }
        if (hi - lo > wide) { wide = hi - lo; pick = b; channel = k; }
      }
    });
    if (pick < 0 || wide < 6) break;
    const box = boxes[pick].sort((a, b) => a[channel] - b[channel]);
    boxes.splice(pick, 1, box.slice(0, box.length >> 1), box.slice(box.length >> 1));
  }
  const palette = options.palette || boxes.map((box) => [0, 1, 2].map((k) => Math.round(box.reduce((s, one) => s + one[k], 0) / box.length)));
  const nearest = new Map();
  const near = (r, g, b) => {
    const key = (r >> 2) << 12 | (g >> 2) << 6 | (b >> 2);
    if (nearest.has(key)) return nearest.get(key);
    let best = palette[0] || [r, g, b], far = Infinity;
    for (const one of palette) { const d = (one[0] - r) ** 2 + (one[1] - g) ** 2 + (one[2] - b) ** 2; if (d < far) { far = d; best = one; } }
    nearest.set(key, best);
    return best;
  };
  const solid = new Uint8Array(n);
  for (let i = 0; i < n; i += 1) {
    if (px[i * 4 + 3] < 128) { px[i * 4 + 3] = 0; continue; }
    const [r, g, b] = near(px[i * 4], px[i * 4 + 1], px[i * 4 + 2]);
    px[i * 4] = r; px[i * 4 + 1] = g; px[i * 4 + 2] = b; px[i * 4 + 3] = 255; solid[i] = 1;
  }
  if (options.stone) {                                       // a statue: its picture in stone
    for (let i = 0; i < n; i += 1) if (solid[i]) { const v = Math.round(0.3 * px[i * 4] + 0.59 * px[i * 4 + 1] + 0.11 * px[i * 4 + 2]); px[i * 4] = v + 6; px[i * 4 + 1] = v + 4; px[i * 4 + 2] = v; }
  }
  if (options.outline !== false) {                           // a dark line round it, one pixel
    for (let i = 0; i < n; i += 1) {
      if (solid[i]) continue;
      const x = i % W, y = (i / W) | 0;
      const by = [[1, 0], [-1, 0], [0, 1], [0, -1]].find(([dx, dy]) => { const j = (y + dy) * W + x + dx; return x + dx >= 0 && x + dx < W && y + dy >= 0 && j < n && solid[j]; });
      if (!by) continue;
      const j = (y + by[1]) * W + x + by[0];
      px[i * 4] = px[j * 4] * 0.35; px[i * 4 + 1] = px[j * 4 + 1] * 0.35; px[i * 4 + 2] = px[j * 4 + 2] * 0.4; px[i * 4 + 3] = 255;
    }
  }
  return palette;
}
function playFinePixel(source, width, height, options = {}) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width)); canvas.height = Math.max(1, Math.round(height));
  const c = canvas.getContext("2d", PLAY_OFF_PAGE);
  c.imageSmoothingEnabled = true; c.imageSmoothingQuality = "high";
  if (options.fit) {                                         // a picture of the user's: its middle, filling the frame
    const sw = source.naturalWidth || source.width, sh = source.naturalHeight || source.height;
    const k = Math.max(canvas.width / sw, canvas.height / sh), dw = sw * k, dh = sh * k;
    c.drawImage(source, (canvas.width - dw) / 2, (canvas.height - dh) / 2, dw, dh);
  } else c.drawImage(source, 0, 0, canvas.width, canvas.height);
  let data;
  try { data = c.getImageData(0, 0, canvas.width, canvas.height); } catch (_err) { return canvas; }
  canvas.palette = playFineQuantize(data.data, canvas.width, canvas.height, options);
  c.putImageData(data, 0, 0);
  // DRAWN EVERY FRAME FROM THE GPU (2026-11-20): its colours worked out here, in software; then copied once to a
  // canvas of the GPU's - a software one is sent to it again at each frame it is drawn.
  // CROPPED TO WHAT IT HOLDS, WHEN ASKED (a great piece's moving part: the whole piece's size, nearly all of it clear -
  // 2026-11-20, memory): its box of pixels kept, where it sits said (ox, oy, in fine pixels).
  let bx = 0, by = 0, bw = canvas.width, bh = canvas.height;
  if (options.crop) {
    let x0 = canvas.width, y0 = canvas.height, x1 = -1, y1 = -1;
    const px = data.data;
    for (let y = 0; y < canvas.height; y += 1) {
      for (let x = 0; x < canvas.width; x += 1) {
        if (px[(y * canvas.width + x) * 4 + 3] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      }
    }
    if (x1 < 0) { bw = 1; bh = 1; } else { bx = x0; by = y0; bw = x1 - x0 + 1; bh = y1 - y0 + 1; }
  }
  const shown = document.createElement("canvas");
  shown.width = bw; shown.height = bh;
  shown.getContext("2d").drawImage(canvas, bx, by, bw, bh, 0, 0, bw, bh);
  shown.ox = bx; shown.oy = by;
  shown.palette = canvas.palette;
  // ITS TWIN IN THE PAGE'S MEMORY, FOR WHAT IS DRAWN THERE (the user, 2026-11-24: "现在play 移动屏幕还是会闪烁，而且走路也会
  // 一卡一卡的"): a map block is drawn in the page's memory (playChunk `mini`), and each of these the GPU's that went into
  // it - a room's floor or wall tile - was read back from the GPU when the block was finished: 150-600 ms a block, a
  // block at a time, the page held again and again while the map was drawn anew. The small ones (a tile, a little
  // picture) keep a copy of their pixels here from the start (`soft`); a larger one is copied once, the first time
  // the map needs it (playSoftOf).
  if (bw * bh <= PLAY_SOFT_TWIN_MOST) {
    const soft = document.createElement("canvas");
    soft.width = bw; soft.height = bh;
    soft.getContext("2d", PLAY_OFF_PAGE).drawImage(canvas, bx, by, bw, bh, 0, 0, bw, bh);
    shown.soft = soft;
  } else shown.fine = true;
  canvas.width = 0; canvas.height = 0;                 // the working copy freed now
  return shown;
}
/* WHAT THE PAGE'S OWN MEMORY DRAWS FROM (playFinePixel's `soft`): a picture the GPU holds, its twin here - made once,
   the first time, for a large one; anything else as it is. */
const PLAY_SOFT_TWIN_MOST = 64 * 64;
function playSoftOf(source) {
  if (!source || typeof source !== "object") return source;
  if (source.soft) return source.soft;
  if (source.fine && source.width && source.height && typeof HTMLCanvasElement !== "undefined" && source instanceof HTMLCanvasElement) {
    const soft = document.createElement("canvas");
    soft.width = source.width; soft.height = source.height;
    soft.getContext("2d", PLAY_OFF_PAGE).drawImage(source, 0, 0);      // read back once, kept
    source.soft = soft;
    return soft;
  }
  return source;
}
/* A context of the page's memory that draws from the twins only (a map block, playChunk `mini`): its drawImage
   given the twin of what it is asked to draw - every way into it, the tiles', the things', the floors' art. */
function playSoftContext(context) {
  const draw = context.drawImage;
  context.drawImage = function (source, ...rest) { return draw.call(this, playSoftOf(source), ...rest); };
  return context;
}
/* A PICTURE (SVG) INTO AN IMAGE: when it is ready, `done(image)`. */
/* ONE HEAVY PICTURE AT A TIME (the user, 2026-11-20: "音乐在view最大的时候一卡一卡的"): what a drawing does once it is
   in - turned to fine pixels, ~100 ms - waits its turn, one in each idle moment (at most half a second late): several
   come in together far out, and run back to back they held the page long enough for the music to stumble. */
const playImageJobs = [];
let playImageJobAsked = false;
function playOneAtATime(job) {
  playImageJobs.push(job);
  if (playImageJobAsked) return;
  playImageJobAsked = true;
  const run = () => {
    playImageJobAsked = false;
    const next = playImageJobs.shift();
    if (next) { try { next(); } catch (err) { console.error("play picture", err); } }
    if (playImageJobs.length) {
      playImageJobAsked = true;
      if (typeof requestIdleCallback === "function") requestIdleCallback(run, { timeout: 500 }); else setTimeout(run, 16);
    }
  };
  if (typeof requestIdleCallback === "function") requestIdleCallback(run, { timeout: 500 }); else setTimeout(run, 16);
}
function playSvgImage(svg, done) {
  const image = new Image();
  image.onload = () => playOneAtATime(() => done(image));
  image.onerror = () => done(null);
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}
/* A DRAWN PIECE (agent/playpieces.py read_svg): its picture as far as its work has come - the groups of the stages to
   come faint, scaffolding over them - its moving parts apart, each its own fine picture; its track's points. Made once
   for each stage it reaches, kept; null while it is being made. */
let playSvgPieceNow = false;
function playSvgPieceLater(item) {
  play.svgPiecesWaiting = play.svgPiecesWaiting || new Map();
  play.svgPiecesWaiting.set(item.id, item);
  if (play.svgPieceIdle || typeof requestIdleCallback !== "function") return;
  play.svgPieceIdle = true;
  const next = (deadline) => {
    play.svgPieceIdle = false;
    const waiting = play.svgPiecesWaiting;
    if (!play.on || play.off || !waiting || !waiting.size) return;
    // NONE MADE WHILE THE VIEW MOVES (2026-11-20, "拖动wasd还是很卡"): a picture made is ~100 ms of the page when
    // it comes in - made once it stands still, and drawn from then
    if (playMoving() || (play.lastLook && performance.now() - play.lastLook < 400)) {
      play.svgPieceIdle = true;
      setTimeout(() => requestIdleCallback(next, { timeout: 1500 }), 400);
      return;
    }
    // as many as the idle moment holds, at least one; those no longer in sight dropped (asked again when they are)
    do {
      const [id, one] = waiting.entries().next().value;
      waiting.delete(id);
      if (!playPieceInView(one)) continue;
      playSvgPieceNow = true;
      try { playSvgPiece(one); } catch (_err) { /* not drawn */ } finally { playSvgPieceNow = false; }
    } while (waiting.size && deadline.timeRemaining() > 12);
    if (waiting.size) { play.svgPieceIdle = true; requestIdleCallback(next, { timeout: 1500 }); }
  };
  requestIdleCallback(next, { timeout: 1500 });
}
function playSvgPiece(item) {
  play.svgPieces = play.svgPieces || new Map();
  const spec = item.spec || {}, built = playPieceBuilt(item);
  const shown = spec.stages ? Math.max(1, Math.ceil(spec.stages * built - 1e-6)) : 99;
  const key = `${item.id}:${shown}:${spec.svg.length}`;
  if (play.svgPieces.has(key)) {
    const made = play.svgPieces.get(key);
    if (made) made.seenAt = performance.now();        // drawn now: kept (playLetGoFar)
    return made;
  }
  // ZOOMED OUT, MADE WHILE IDLE, ONE AT A TIME (the user, 2026-11-20: "你把view放到最广，拖动wasd还是很卡"): out there
  // every great piece of the world comes into sight at once, and each was made in the frame that first saw it - all
  // of them read from their drawings and turned to pixels together held the page for minutes. Out at less than
  // a tile's size, one not made yet is not drawn; it is made the next idle moment, and drawn from then.
  if (play.scale < 1 && !playSvgPieceNow) {
    playSvgPieceLater(item);
    return null;
  }
  play.svgPieces.set(key, null);
  const W = item.w * 16, H = (item.h + (PLAY_PIECE_UP_SVG)) * 16;
  let doc;
  try { doc = new DOMParser().parseFromString(spec.svg, "image/svg+xml"); } catch (_err) { return null; }
  const root = doc.documentElement;
  const moving = [];
  for (const one of Array.from(root.querySelectorAll(".spin, .blink, .smoke"))) {
    const kind = ["spin", "blink", "smoke"].find((k) => one.classList.contains(k));
    moving.push({ kind, cx: Number(one.getAttribute("data-cx")) || 0, cy: Number(one.getAttribute("data-cy")) || 0, xml: new XMLSerializer().serializeToString(one) });
    one.remove();
  }
  let unbuilt = false;
  const ghosts = [];                                          // what is still to come, drawn alone for its scaffold
  for (const one of Array.from(root.querySelectorAll("[data-stage]"))) {
    if (Number(one.getAttribute("data-stage")) > shown) {
      ghosts.push(new XMLSerializer().serializeToString(one));
      one.setAttribute("opacity", "0.22");
      unbuilt = true;
    }
  }
  // Its track: the points along it, in tiles of the world - sampled where the page can measure a path.
  let track = null;
  const path = root.querySelector("#track");
  if (path) {
    try {
      const holder = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      holder.setAttribute("style", "position:absolute;width:0;height:0;overflow:hidden");
      const copy = document.createElementNS("http://www.w3.org/2000/svg", "path");
      copy.setAttribute("d", path.getAttribute("d") || "");
      holder.appendChild(copy); document.body.appendChild(holder);
      const length = copy.getTotalLength();
      track = [];
      for (let k = 0; k < 240; k += 1) { const p = copy.getPointAtLength(length * k / 240); track.push({ x: item.x + p.x / 16, y: item.y - PLAY_PIECE_UP_SVG + p.y / 16 }); }
      holder.remove();
    } catch (_err) { track = null; }
  }
  const text = new XMLSerializer().serializeToString(root);
  const made = { canvas: null, moving: [], track, unbuilt };
  play.svgPieces.set(key, made);
  // MADE ONCE, KEPT AS A PICTURE (the user, 2026-11-20: "他们生成一次之后就保存成素材不就好了吗"): a piece's pictures - itself,
  // its scaffold, its moving parts - kept in the page's store as they were made, by what made them (its drawing, how
  // far built, the code that turns a drawing to pixels); read back the next time, not made again.
  const storeKey = `piece|${item.id}|${shown}`, mark = playPieceMark(spec, shown);
  playPieceFromStore(storeKey, mark, made).then((found) => {
    if (found) { if (play.on) playDraw(); return; }
    playSvgPieceMake(item, made, text, ghosts, moving, W, H, unbuilt, () => playPieceKeep(storeKey, mark, made));
  });
  if (play.svgPieces.size > PLAY_PIECES_KEPT) {         // the longest unseen let go of - its pictures freed now
    const oldest = play.svgPieces.keys().next().value;
    playFree(play.svgPieces.get(oldest));
    play.svgPieces.delete(oldest);
  }
  return made;
}
/* A piece's mark in the store: its drawing, how far it is built, and the code that makes its pixels. */
let playPieceCodePrint = null;
function playPieceMark(spec, shown) {
  if (!playPieceCodePrint) {
    const code = [playSvgPiece, playSvgPieceMake, playFinePixel, typeof playFineQuantize === "function" ? playFineQuantize : null]
      .filter(Boolean).map((one) => one.toString()).join("");
    playPieceCodePrint = `${PLAY_FINE}.${PLAY_FINE_COLOURS}.${playMiniHash(code).toString(36)}`;
  }
  return `${PLAY_CHUNK_KEPT_VERSION}|${playPieceCodePrint}|${shown}|${spec.svg.length}.${playMiniHash(spec.svg).toString(36)}`;
}
/* Its pictures read from the store into `made` - true when they were there. */
function playPieceFromStore(storeKey, mark, made) {
  return playChunkDb().then((db) => {
    if (!db) return null;
    return new Promise((done) => {
      const read = db.transaction("blocks").objectStore("blocks").get(storeKey);
      read.onsuccess = () => done(read.result && read.result.mark === mark && read.result.blobs ? read.result : null);
      read.onerror = () => done(null);
    });
  }).then(async (kept) => {
    if (!kept) return false;
    const pictures = await Promise.all(kept.blobs.map((blob) => createImageBitmap(blob)));
    made.canvas = pictures[0];
    const parts = (kept.meta && kept.meta.moving) || [];
    made.moving = parts.map((one, i) => ({ ...one, canvas: pictures[i + 1] })).filter((one) => one.canvas);
    made.fromStore = true;
    return true;
  }).catch(() => false);
}
/* All its pictures made: kept, off the page's thread (the keeping worker). */
function playPieceKeep(storeKey, mark, made) {
  const worker = playKeeper();
  if (!worker || !made.canvas) return;
  const pictures = [made.canvas, ...made.moving.map((one) => one.canvas)];
  Promise.all(pictures.map((one) => createImageBitmap(one))).then((bitmaps) => {
    const meta = { moving: made.moving.map((one) => ({ kind: one.kind, cx: one.cx, cy: one.cy, ox: one.canvas.ox || 0, oy: one.canvas.oy || 0 })) };
    worker.postMessage({ key: storeKey, mark, bitmaps, meta }, bitmaps);
  }).catch(() => {});
}
/* A piece's pictures made from its drawing: itself, its scaffold, its moving parts; `done` once all are made. */
function playSvgPieceMake(item, made, text, ghosts, moving, W, H, unbuilt, done) {
  let waiting = 1 + (unbuilt && ghosts.length ? 1 : 0) + moving.length;
  const one_done = () => { waiting -= 1; if (waiting === 0 && done) done(); };
  playSvgImage(text, (image) => {
    if (!image) return;
    made.canvas = playFinePixel(image, W * PLAY_FINE, H * PLAY_FINE);
    // WHAT IS STILL TO COME, UNDER ITS OWN SCAFFOLD (the user, 2026-11-20: "这个控件为什么有这种栅栏" - a net was laid over
    // the whole picture and the air above it): poles and boards only where the unbuilt parts are, each band of the
    // picture from the top of what is to come there down to its foot.
    if (unbuilt && ghosts.length) {
      const alone = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">${ghosts.join("")}</svg>`;
      playSvgImage(alone, (ghost) => {
        if (!ghost || !made.canvas) return;
        const cw = made.canvas.width, ch = made.canvas.height, s = PLAY_FINE * 16;
        const look = document.createElement("canvas");
        look.width = cw; look.height = ch;
        const lc = look.getContext("2d", PLAY_OFF_PAGE);
        lc.drawImage(ghost, 0, 0, cw, ch);
        let pixels = null;
        try { pixels = lc.getImageData(0, 0, cw, ch).data; } catch (_err) { pixels = null; }
        if (!pixels) return;
        const c = made.canvas.getContext("2d", PLAY_OFF_PAGE);
        // LIGHT, NOT A NET (the user, 2026-11-20: "这个控件为什么有这种栅栏"): a pole a tile apart, a board every two tiles,
        // half seen - the piece shows through.
        c.strokeStyle = "rgba(160, 122, 69, 0.5)"; c.lineWidth = PLAY_FINE;
        const band = Math.max(1, Math.round(s));
        for (let x0 = 0; x0 < cw; x0 += band) {
          let top = -1, bottom = -1;
          for (let y = 0; y < ch; y += 2) {
            for (let x = x0; x < Math.min(cw, x0 + band); x += 2) {
              if (pixels[(y * cw + x) * 4 + 3] > 24) { if (top < 0) top = y; bottom = y; break; }
            }
          }
          if (top < 0 || bottom - top < band / 2) continue;
          const px = x0 + band / 2;
          c.beginPath(); c.moveTo(px, top); c.lineTo(px, bottom); c.stroke();          // a pole
          for (let y = top + band; y < bottom; y += band * 2) {                         // its boards across this band
            c.beginPath(); c.moveTo(x0, y); c.lineTo(Math.min(cw, x0 + band), y); c.stroke();
          }
        }
        if (play.on) playDraw();
        one_done();
      });
    }
    if (play.on) playDraw();
    // its moving parts after it: they take its colours (palette)
    for (const one of moving) {
      const alone = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">${one.xml}</svg>`;
      playSvgImage(alone, (part) => {
        if (part) made.moving.push({ kind: one.kind, cx: one.cx, cy: one.cy, canvas: playFinePixel(part, W * PLAY_FINE, H * PLAY_FINE, { palette: made.canvas && made.canvas.palette, crop: true }) });
        one_done();
      });
    }
    one_done();
  });
}
/* FINE THINGS OVER THE WORLD (the user, 2026-11-19: "用户的图片也可以放大变成一个Item"): a picture of the user's in its
   frame, on a statue, a banner or a poster, and a painting the agent drew (its "svg") - each copied into fine pixels
   where its picture shows (the same places playPictureThing and playThing give them), at the screen's own size. */
const PLAY_FINE_AREAS = { frame: [5, 6, 22, 20], statue_of: [2, 4, 12, 18], banner: [3, 5, 10, 14], poster: [3, 4, 26, 24] };
function playFineThing(item) {
  play.fineThings = play.fineThings || new Map();
  const scale = playItemScale(item), [iw, ih] = playItemSize(item);
  const madeSvg = !item.svg && play.made && ((play.made.items || {})[item.kind] || {}).svg;
  if (madeSvg) item = { ...item, svg: madeSvg };
  const area = item.svg ? [0, 0, iw * 16 / scale, ih * 16 / scale] : PLAY_FINE_AREAS[item.kind];
  if (!area) return null;
  const key = `${item.id}:${item.picture_url || ""}:${(item.svg || "").length}:${scale}`;
  if (play.fineThings.has(key)) return play.fineThings.get(key);
  const made = { area, scale, canvas: null };
  const finish = (image) => {
    if (!image) return;
    made.canvas = playFinePixel(image, area[2] * scale * PLAY_FINE, area[3] * scale * PLAY_FINE,
                                { fit: !item.svg, stone: item.kind === "statue_of", outline: Boolean(item.svg) });
    if (play.on) playDraw();
  };
  if (item.svg) { play.fineThings.set(key, made); playSvgImage(item.svg, finish); return made; }
  const picture = item.picture_url && play.pictures.get(item.picture_url);
  if (!(picture && picture.complete && picture.naturalWidth)) return null;      // its picture not here yet
  play.fineThings.set(key, made);
  finish(picture);
  if (play.fineThings.size > 120) play.fineThings.delete(play.fineThings.keys().next().value);
  return made;
}
function playFineThingsDraw(size) {
  const { ctx, canvas } = play;
  const u = size / 16;
  for (const item of (play.world && play.world.items) || []) {
    const madeThing = play.made && (play.made.items || {})[item.kind];
    if (!(item.svg || madeThing)) continue;        // their pictures: in the card only, never on the map
    const sx = item.x * size - play.camera.x, sy = (item.y - (item.hang ? 0.5 : item.on ? 0.31 : 0)) * size - play.camera.y;
    const [iw, ih] = playItemSize(item);
    if (sx > canvas.width || sy > canvas.height || sx + iw * size < 0 || sy + ih * size < 0) continue;
    const made = playFineThing(item);
    if (!made || !made.canvas) continue;
    const [ax, ay, aw, ah] = made.area, k = made.scale;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(made.canvas, Math.round(sx + ax * u * k), Math.round(sy + ay * u * k), aw * u * k, ah * u * k);
    ctx.restore();
  }
}
/* A DRAWN PIECE OVER THE WORLD: its fine picture at the screen's size, its moving parts turning, blinking, smoking; a
   ride's cars round its track, the walker in the first when it is ridden. */
function playSvgPieceDraw(item, size, now) {
  const made = playSvgPiece(item);
  if (!made || !made.canvas) return;
  const { ctx } = play;
  const sx = item.x * size - play.camera.x, sy = (item.y - PLAY_PIECE_UP_SVG) * size - play.camera.y;
  const w = item.w * size, h = (item.h + PLAY_PIECE_UP_SVG) * size, k = size / (16 * PLAY_FINE);
  ctx.save();
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(made.canvas, Math.round(sx), Math.round(sy), w, h);
  for (const one of made.moving) {
    ctx.save();
    if (one.kind === "spin") {
      const cx = sx + one.cx / 16 * size, cy = sy + one.cy / 16 * size;
      ctx.translate(cx, cy); ctx.rotate(now / 700); ctx.translate(-cx, -cy);
    } else if (one.kind === "blink") ctx.globalAlpha = Math.sin(now / 300) > 0 ? 1 : 0.25;
    // its own box only, where it sits in the piece (playFinePixel crop)
    const part = one.canvas;
    const ox = part.ox || one.ox || 0, oy = part.oy || one.oy || 0;     // a canvas says it; a picture from the store, its entry
    ctx.drawImage(part, Math.round(sx + ox * k), Math.round(sy + oy * k), part.width * k, part.height * k);
    ctx.restore();
    if (one.kind === "smoke") {
      for (let s = 0; s < 4; s += 1) {
        const u = ((now / 1600) + s / 4) % 1, x = sx + one.cx / 16 * size, y = sy + one.cy / 16 * size;
        ctx.fillStyle = `rgba(225, 225, 225, ${(0.6 * (1 - u)).toFixed(2)})`;
        ctx.beginPath(); ctx.arc(x + Math.sin(u * 6) * size * 0.2, y - u * size * 1.6, size * (0.15 + u * 0.3), 0, Math.PI * 2); ctx.fill();
      }
    }
  }
  if (made.track && playPieceBuilt(item) >= 1) {
    const path = made.track, n = path.length, riding = playRidingPiece(item);
    const lap = riding ? Math.min(0.999, (now - play.ride.at) / 1000 / PLAY_PIECE_LAP_S) : (now / 1000 / PLAY_PIECE_LAP_S) % 1;
    const lead = Math.floor(lap * n) % n;
    for (let j = 0; j < 4; j += 1) {
      const p = path[(lead - j * 5 + n * 4) % n], q = path[(lead - j * 5 + 1 + n * 4) % n];
      const px = p.x * size - play.camera.x, py = p.y * size - play.camera.y;
      ctx.save(); ctx.translate(px, py); ctx.rotate(Math.atan2(q.y - p.y, q.x - p.x));
      ctx.fillStyle = "#d9382f"; ctx.fillRect(-size * 0.32, -size * 0.28, size * 0.64, size * 0.36);
      ctx.fillStyle = "#222"; ctx.fillRect(-size * 0.28, size * 0.06, size * 0.56, size * 0.07);
      ctx.restore();
      if (riding && j === 0) {
        // WHERE IT IS, THE VIEW WITH IT (the user, 2026-11-20: "有些交通工具，agent坐上去了之后，没有自动追踪agent的位置"):
        // the walker is in the first car - the view follows it round, as on the boats and the lines.
        play.me.x = p.x; play.me.y = p.y;
        if (typeof playActMeOn === "function") playActMeOn(px, py - size * 0.2, size);
      }
    }
    if (riding && now - play.ride.at > PLAY_PIECE_LAP_S * 1000) {
      play.ride = null;
      const gate = (item.spec.entrance || [Math.floor((item.w - 1) / 2)])[0];
      const spot = playActSpotNear(item.x + gate, item.y + item.h);
      if (spot) { play.me.x = spot[0] + 0.5; play.me.y = spot[1] + 0.6; }
      playWhere();
    }
  }
  ctx.restore();
  void k;
}
/* BOATS ON A PIECE'S WATER (agent/playpieces.py boats_of; the user, 2026-11-20: "另外有天鹅游船之类的控件"): its boats -
   swans, ducks, rowing boats, pedalos, gondolas, sails, lotus boats, a dragon boat - round an oval on its water, one
   behind another; ridden (E), the walker in the first, one round, then off at the bank. */
function playBoatsDraw(item, size, now) {
  const spec = item.spec || {}, count = Math.max(0, Math.min(6, spec.boats || 0));
  if (!count) return;
  const { ctx } = play;
  const cx = (item.x + item.w / 2) * size - play.camera.x, cy = (item.y + item.h * 0.62) * size - play.camera.y;
  const rx = item.w * size * 0.3, ry = item.h * size * 0.2;
  const riding = playRidingPiece(item) && play.ride && play.ride.boat;
  const lap = riding ? Math.min(0.999, (now - play.ride.at) / 1000 / PLAY_PIECE_LAP_S) : (now / 1000 / (PLAY_PIECE_LAP_S * 1.6)) % 1;
  for (let b = 0; b < count; b += 1) {
    const a = (lap - b / count) * Math.PI * 2;
    const x = cx + Math.cos(a) * rx, y = cy + Math.sin(a) * ry, facing = -Math.sin(a) >= 0 ? 1 : -1;
    playBoatDraw(ctx, spec.boat || "rowboat", x, y, size, facing);
    if (riding && b === 0) {
      play.me.x = x / size + play.camera.x / size; play.me.y = y / size + play.camera.y / size;
      if (typeof playActMeOn === "function") playActMeOn(x, y - size * 0.25, size);
    }
  }
  if (riding && now - play.ride.at > PLAY_PIECE_LAP_S * 1000) {          // round once: off at the bank
    play.ride = null;
    const spot = playActSpotNear(Math.round(item.x + item.w / 2), Math.round(item.y + item.h));
    if (spot) { play.me.x = spot[0] + 0.5; play.me.y = spot[1] + 0.6; }
    playWhere();
  }
}
function playBoatDraw(ctx, look, x, y, size, facing) {
  const s = size / 16;
  ctx.save(); ctx.translate(Math.round(x), Math.round(y)); ctx.scale(facing * s, s);
  const blob = (colour, cx, cy, rx, ry) => { ctx.fillStyle = colour; ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2); ctx.fill(); };
  if (look === "swan" || look === "duck") {
    const body = look === "swan" ? "#f7f6f2" : "#f2c94c", beak = "#f08a24";
    blob("rgba(40,90,140,0.35)", 0, 3, 10, 2.5);                                  // its ripple
    blob(body, -1, 0, 9, 4.5);
    ctx.fillStyle = body; ctx.fillRect(5, -9, 2.6, 9);                             // its neck
    blob(body, 6.5, -9, 3, 2.4);                                                   // its head
    ctx.fillStyle = beak; ctx.fillRect(9, -9.6, 3, 1.6);
    ctx.fillStyle = "#222"; ctx.fillRect(7, -10, 1, 1);
    ctx.fillStyle = look === "swan" ? "#d9d6cc" : "#e0a82e"; ctx.fillRect(-8, -3, 8, 2);   // its wing
  } else if (look === "lotus") {
    blob("rgba(40,90,140,0.35)", 0, 3, 10, 2.5);
    for (let i = -3; i <= 3; i += 1) blob(i % 2 ? "#f4a7c0" : "#e86f9a", i * 2.4, -1 - (3 - Math.abs(i)), 2.4, 4);
    blob("#7cc46a", 0, 2, 9, 2);
  } else if (look === "dragon") {
    blob("rgba(40,90,140,0.35)", 0, 3, 12, 2.5);
    ctx.fillStyle = "#c0392b"; ctx.fillRect(-11, -2, 20, 4);
    ctx.fillStyle = "#f2c94c"; ctx.fillRect(-11, -2, 20, 1);
    ctx.fillStyle = "#c0392b"; ctx.fillRect(8, -8, 3, 7);                          // its dragon head
    ctx.fillStyle = "#f2c94c"; ctx.fillRect(10, -8, 3, 2); ctx.fillRect(-12, -5, 2, 4);   // its tail
  } else if (look === "gondola") {
    blob("rgba(40,90,140,0.35)", 0, 3, 11, 2.5);
    ctx.fillStyle = "#1f1f24"; ctx.beginPath(); ctx.moveTo(-11, -4); ctx.quadraticCurveTo(0, 4, 11, -4); ctx.lineTo(9, 1); ctx.lineTo(-9, 1); ctx.fill();
    ctx.fillStyle = "#c9a227"; ctx.fillRect(9, -6, 2, 3);
    ctx.fillStyle = "#8b5a2b"; ctx.fillRect(-6, -14, 1, 15);                       // its oar
  } else {
    blob("rgba(40,90,140,0.35)", 0, 3, 10, 2.5);
    const hull = look === "pedalo" ? "#3e8fc9" : look === "sailboat" ? "#f7f4ec" : "#8b5a2b";
    ctx.fillStyle = hull; ctx.beginPath(); ctx.moveTo(-9, -2); ctx.lineTo(9, -2); ctx.lineTo(6, 2); ctx.lineTo(-6, 2); ctx.fill();
    if (look === "sailboat") {
      ctx.fillStyle = "#8b5a2b"; ctx.fillRect(0, -14, 1, 12);
      ctx.fillStyle = "#f7f4ec"; ctx.beginPath(); ctx.moveTo(1, -14); ctx.lineTo(8, -3); ctx.lineTo(1, -3); ctx.fill();
    } else if (look === "pedalo") {
      ctx.fillStyle = "#f7f4ec"; ctx.fillRect(-4, -6, 7, 4);                       // its little canopy
      blob("#f2c94c", 6, -1, 2.5, 2.5);                                            // its paddle wheel
    }
  }
  ctx.restore();
}
function playPieceMoves(item) {
  if ((item.spec || {}).boats) return true;                                       // its boats always go round
  if (item.spec && item.spec.svg) return Boolean(item.spec.moving) || (item.spec.track && playPieceBuilt(item) >= 1);
  return (item.kit === "track" && playPieceBuilt(item) >= 1)
    || (item.kit === "composite" && ((item.spec || {}).shapes || []).some((one) => one.moves && one.moves !== "none"))
    || (item.kit === "water" && (item.spec || {}).boats);
}
/* A GREAT PIECE'S GROUND, SEEN (the user, 2026-11-21: "有的地方block有的地方没有，看不清区别"): the tiles it stands in the
   way on, a shadow under it with an edge - the same as play-regions.js lays them; its way in, if its picture drew one,
   a light mat with a step up. A piece half built (its picture faint) shows its ground all the same. */
function playPieceGroundDraw(item, size) {
  if (!(item.w > 0 && item.h > 0)) return;
  const { ctx } = play;
  const x = item.x * size - play.camera.x, y = item.y * size - play.camera.y;
  const way = (item.spec && item.spec.entrance) || null;
  ctx.save();
  ctx.fillStyle = "rgba(40, 30, 20, 0.16)";
  ctx.fillRect(Math.round(x), Math.round(y), item.w * size, item.h * size);
  ctx.strokeStyle = "rgba(40, 30, 20, 0.38)";
  ctx.lineWidth = Math.max(1, size / 16);
  ctx.setLineDash([Math.max(2, size / 6), Math.max(2, size / 8)]);
  ctx.strokeRect(Math.round(x) + 0.5, Math.round(y) + 0.5, item.w * size - 1, item.h * size - 1);
  if (way) {
    const wx = x + way[0] * size, wy = y + (item.h - 1) * size, ww = (way[way.length - 1] - way[0] + 1) * size;
    ctx.setLineDash([]);
    ctx.fillStyle = "rgba(255, 236, 170, 0.55)";
    ctx.fillRect(Math.round(wx), Math.round(wy), ww, size);
    ctx.strokeStyle = "rgba(150, 110, 40, 0.7)";
    ctx.strokeRect(Math.round(wx) + 0.5, Math.round(wy) + 0.5, ww - 1, size - 1);
    ctx.fillStyle = "rgba(150, 110, 40, 0.85)";             // a step up: the way in
    const cx = wx + ww / 2, cy = wy + size / 2, r = size * 0.22;
    ctx.beginPath(); ctx.moveTo(cx, cy - r); ctx.lineTo(cx + r, cy + r * 0.6); ctx.lineTo(cx - r, cy + r * 0.6); ctx.closePath(); ctx.fill();
  }
  ctx.restore();
}
function playPiecesDraw(size) {
  const { ctx } = play;
  const k = size / PLAY_TILE, now = performance.now();
  // THE WAYS TO THE OTHER MAPS (play-act.js playCrossings): drawn as great pieces are, kept as they are
  if (typeof playCrossings === "function") for (const one of playCrossings()) if (playPieceInView(one)) playSvgPieceDraw(one, size, now);
  for (const item of (play.world && play.world.items) || []) {
    if (item.kind !== "piece" || !playPieceInView(item)) continue;
    if (!item.spec || !(item.w > 0 && item.h > 0)) {
      // NOT DESIGNED YET (agent/playworld.py _finish_pieces designs it as the world grows): its scaffold on its tile.
      const x = item.x * size - play.camera.x, y = item.y * size - play.camera.y;
      ctx.strokeStyle = "#a07a45"; ctx.lineWidth = Math.max(1, k);
      ctx.strokeRect(Math.round(x + k), Math.round(y - size * 0.5), size - 2 * k, size * 1.5 - k);
      ctx.beginPath(); ctx.moveTo(x + k, y - size * 0.5); ctx.lineTo(x + size - k, y + size - k);
      ctx.moveTo(x + size - k, y - size * 0.5); ctx.lineTo(x + k, y + size - k); ctx.stroke();
      continue;
    }
    playPieceGroundDraw(item, size);                           // under it: the ground it stands on, its way in
    if (item.spec && item.spec.svg) { playSvgPieceDraw(item, size, now); playBoatsDraw(item, size, now); continue; }   // drawn first, built after its picture
    const made = playPiecePicture(item);
    const sx = made.x0 * size - play.camera.x, sy = made.y0 * size - play.camera.y;
    ctx.drawImage(made.canvas, Math.round(sx), Math.round(sy), made.canvas.width * k, made.canvas.height * k);
    const at = (x, y, up = 0) => [(x - made.x0) * size + sx, (y - up - made.y0) * size + sy];
    if (item.kit === "track" && made.path && playPieceBuilt(item) >= 1) {
      // its cars, round and round - slow up high, fast where it is low; the walker in the first when riding it
      const path = made.path, n = path.length, cars = Math.max(1, Math.min(6, (item.spec || {}).cars || 3));
      const riding = playRidingPiece(item);
      const lap = riding ? Math.min(0.999, (now - play.ride.at) / 1000 / PLAY_PIECE_LAP_S) : (now / 1000 / PLAY_PIECE_LAP_S) % 1;
      const lead = Math.floor(lap * n) % n;
      for (let j = 0; j < cars; j += 1) {
        const i = (lead - j * 3 + n * 4) % n, p = path[i], q = path[(i + 1) % n];
        const [px, py] = at(p.x, p.y, p.h), [qx, qy] = at(q.x, q.y, q.h);
        ctx.save(); ctx.translate(px, py); ctx.rotate(Math.atan2(qy - py, qx - px));
        ctx.fillStyle = (item.spec || {}).colour || "#d9382f"; ctx.fillRect(-size * 0.35, -size * 0.3, size * 0.7, size * 0.4);
        ctx.fillStyle = "#222"; ctx.fillRect(-size * 0.3, size * 0.08, size * 0.6, size * 0.08);
        ctx.restore();
        if (riding && j === 0) {
          play.me.x = p.x; play.me.y = p.y;
          if (typeof playActMeOn === "function") playActMeOn(px, py - size * 0.2, size);
        }
      }
      if (riding && now - play.ride.at > PLAY_PIECE_LAP_S * 1000) {      // round once: off at its station
        play.ride = null;
        const st = path[0], spot = playActSpotNear(Math.round(st.x), Math.round(item.y + item.h));
        if (spot) { play.me.x = spot[0] + 0.5; play.me.y = spot[1] + 0.6; }
        playWhere();
      }
    }
    if (item.kit === "composite") {
      for (const one of ((item.spec || {}).shapes || []).filter((s) => s.moves && s.moves !== "none")) {
        const [x, y] = at(item.x + one.x, item.y + one.y + 1, one.up);
        ctx.save();
        if (one.moves === "spin") {
          ctx.translate(x + one.w * size / 2, y - one.h * size / 2); ctx.rotate(now / 600);
          ctx.scale(k, k); playPieceShape(ctx, { ...one }, -one.w * PLAY_TILE / 2, one.h * PLAY_TILE / 2, true);
        } else {
          ctx.translate(x, y); ctx.scale(k, k);
          if (one.moves === "blink") ctx.globalAlpha = 0.4 + 0.6 * (Math.sin(now / 300) > 0 ? 1 : 0);
          playPieceShape(ctx, one, 0, 0, true);
          if (one.moves === "smoke") for (let s = 0; s < 4; s += 1) {
            const u = ((now / 1600) + s / 4) % 1;
            ctx.fillStyle = `rgba(220, 220, 220, ${(0.6 * (1 - u)).toFixed(2)})`;
            ctx.beginPath(); ctx.arc(one.w * PLAY_TILE / 2 + Math.sin(u * 6) * 3, -one.h * PLAY_TILE - u * 24, 3 + u * 5, 0, Math.PI * 2); ctx.fill();
          }
        }
        ctx.restore();
      }
    }
    if (item.kit === "water") playBoatsDraw(item, size, now);
  }
}
/* PRESSED E BY ONE: a track ridden round once from its station, a stack climbed - the view from its top a moment. */
function playPieceAct(item) {
  // ON ITS BOATS (2026-11-20: "天鹅游船"): round its water once.
  if ((item.spec || {}).boats && !play.ride) {
    play.lookAt = null;                        // the view on the walker again: it follows the ride (2026-11-20)
    play.ride = { piece: item, at: performance.now(), boat: true };
    playSfx("door-close", 0.2);
    playRun();
    return true;
  }
  // An SVG piece is ridden only along a track its picture has (nothing else carries the walker round).
  const rides = item.spec && item.spec.svg ? item.interact === "ride" && Boolean((playSvgPiece(item) || {}).track) : item.kit === "track";
  const climbs = item.spec && item.spec.svg ? item.interact === "climb" : item.kit === "stack";
  if (rides && playPieceBuilt(item) >= 1) {
    play.lookAt = null;                        // the view on the walker again: it follows the ride (2026-11-20)
    play.ride = { piece: item, at: performance.now() };
    playSfx("door-close", 0.3);
    playRun();
    return true;
  }
  if (climbs && !play.climbing) {
    play.climbing = true;
    const before = play.zoom;                  // back to it after - however far the world drawn let it go out (2026-11-23)
    playZoom(-2);
    play.banner = { name: playWords("From the top of") + " " + (item.name || ""), since: "", at: performance.now(), words: null };
    setTimeout(() => { play.climbing = false; play.zoom = before; playFit(); playZoomKeep(); }, 5000);
    return true;
  }
  return false;
}
function playCoastersDraw(size) {
  const { ctx, canvas } = play;
  const k = size / PLAY_TILE;
  for (const zone of play.world.zones) {
    if (zone.kind !== "roller_coaster") continue;
    const made = playCoasterPicture(zone);
    const x = -made.ox * k - play.camera.x, y = -made.oy * k - play.camera.y;
    if (x > canvas.width || y > canvas.height || x + made.canvas.width * k < 0 || y + made.canvas.height * k < 0) continue;
    ctx.drawImage(made.canvas, Math.round(x), Math.round(y), made.canvas.width * k, made.canvas.height * k);
    // Its train: five cars, round and round - slow up the lift, fast where it is low.
    const path = made.route.path, n = path.length, car = PLAY_SCENERY.coasterCar, sheet = car && play.sheets[car[0]];
    if (!sheet) continue;
    const lap = (performance.now() / 1000 / PLAY_COASTER_LAP_S) % 1;
    const ease = (u) => (u < 0.07 ? u * 0.6 : u < 0.3 ? 0.042 + (u - 0.07) * 1.6 : 0.41 + (u - 0.3) * (0.59 / 0.7));
    const lead = Math.floor(ease(lap) * n) % n;
    for (let j = 0; j < 5; j += 1) {
      const i = (lead - j * 3 + n * 4) % n, p = path[i], q = path[(i + 1) % n];
      const px = (p.x * PLAY_TILE + made.ox) * k + x, py = ((p.y - p.h) * PLAY_TILE + made.oy) * k + y;
      const qx = (q.x * PLAY_TILE + made.ox) * k + x, qy = ((q.y - q.h) * PLAY_TILE + made.oy) * k + y;
      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(Math.atan2(qy - py, qx - px));
      ctx.drawImage(sheet, car[1] * 17, car[2] * 17, 16, 16, -size * 0.4, -size * 0.5, size * 0.8, size * 0.8);
      ctx.restore();
    }
  }
}

/* THE FRAMES RUN ONLY WHILE SOMETHING MOVES - a key held, a sign showing; still, nothing is drawn. */
/* THE WORLD'S DRAWING PAUSED, IN THE DEBUGGER'S BUILD (the user, 2026-11-20: "debugger 版的代码，play加一个暂停框，是暂停
   drawing"): asked when the view is made - shown only where the desktop says it can - and `paused` given, made so. */
async function playPaused(paused) {
  let said = null;
  try { said = await api.post("/api/play/pause", paused === undefined ? {} : { paused }); } catch (_err) { said = null; }
  const button = play.el && play.el.querySelector("[data-play-pause]");
  if (!button || !said) return;
  button.hidden = !said.can;
  const on = Boolean(said.paused);
  button.setAttribute("aria-pressed", String(on));
  button.textContent = on ? "▶" : "⏸";
  const words = playWords(on ? "Resume drawing" : "Pause drawing");
  button.title = words;
  button.setAttribute("aria-label", words);
}
let playRunning = false;

/* THE LAND MOVING (the user, 2026-11-20: "你那个水，包括河流和海水，能不能用动画做出流动感"; "天空的场景，云也会飘动（争取每个
   场景都有一些地形运动的元素）"; "低帧率就行"; "所有动画都是只在play打开"; "只有视野内的才画流动"): ONLY WHAT IS IN SIGHT -
   light running down a river, waves glinting on the sea, clouds drifting over a land in the sky, stars twinkling in
   space, bubbles rising under the sea, and each other land its own drift (leaves, snow, sand, fireflies, pollen,
   steam). While nothing else moves it is drawn PLAY_MOTION_FPS times a second, and only while Play is open. */
const PLAY_MOTION_FPS = 6;
const PLAY_MOTES = {
  autumn: { colour: "#d9822b", fall: 1, size: 0.12 }, halloween: { colour: "#c0621d", fall: 1, size: 0.12 },
  snow: { colour: "#ffffff", fall: 1, size: 0.09 }, christmas: { colour: "#ffffff", fall: 1, size: 0.09 },
  desert: { colour: "#e9d2a0", fall: 0, size: 0.07, wind: 1 }, primeval: { colour: "#c7e86a", fall: -0.2, size: 0.06 },
  enchanted: { colour: "#fff6a0", fall: -0.3, size: 0.07, glow: true }, graveyard: { colour: "#b8ffcf", fall: -0.3, size: 0.06, glow: true },
  meadow: { colour: "#fff2b0", fall: -0.1, size: 0.05 }, botanical: { colour: "#ffd1e8", fall: 0.3, size: 0.07 },
  valentine: { colour: "#ff9ec0", fall: 0.4, size: 0.08 }, forest: { colour: "#b6e388", fall: 0.4, size: 0.07 },
  farmland: { colour: "#f4dd8a", fall: 0, size: 0.05, wind: 1 }, city: { colour: "rgba(235,235,240,0.7)", fall: -0.6, size: 0.12 },
  scifi: { colour: "#8fe9ff", fall: -0.4, size: 0.05, glow: true }, ruins: { colour: "rgba(220,220,220,0.6)", fall: 0, size: 0.1, wind: 1 },
  highland: { colour: "rgba(240,240,245,0.7)", fall: 0, size: 0.1, wind: 1 }, cavern: { colour: "#9fd8ff", fall: 0.6, size: 0.05 },
  funfair: { colour: "#ff6fae", fall: 0.5, size: 0.07 }, newyear: { colour: "#ffd34d", fall: 0.5, size: 0.07, glow: true },
  // Three themes more (2026-11-21): petals over old China, sweets' sparkle over the toy town, dust on the castle's wind.
  chinese: { colour: "#ffc8d8", fall: 0.4, size: 0.08, wind: 1 }, toytown: { colour: "#ffffff", fall: 0.3, size: 0.06 },
  castle: { colour: "rgba(230,225,210,0.6)", fall: 0, size: 0.08, wind: 1 },
  wasteland: { colour: "rgba(200,185,160,0.6)", fall: 0, size: 0.08, wind: 1 },          // dust on the wind
};
/* WHAT DRIFTS IN A LAND'S AIR AS ITS LAST STRETCH FELT (region.mood_look.drift, 2026-12-02): in place of its land's own;
   "none" nothing. */
const PLAY_MOOD_MOTES = {
  leaves: { colour: "#d9822b", fall: 1, size: 0.12 }, snow: { colour: "#ffffff", fall: 1, size: 0.09 },
  petals: { colour: "#ffc8d8", fall: 0.4, size: 0.08, wind: 1 }, fireflies: { colour: "#fff6a0", fall: -0.3, size: 0.07, glow: true },
  pollen: { colour: "#fff2b0", fall: -0.1, size: 0.05 }, sparks: { colour: "#ffd34d", fall: -0.5, size: 0.06, glow: true },
  dust: { colour: "rgba(220,220,220,0.6)", fall: 0, size: 0.1, wind: 1 },
};
function playMoteOf(region) {
  const drift = ((region && region.mood_look) || {}).drift;
  if (drift === "none") return null;
  return PLAY_MOOD_MOTES[drift] || PLAY_MOTES[(region && region.biome) || ""] || null;
}
function playMotionDraw(size, c0, c1, r0, r1) {
  const map = play.map;
  if (!map || !play.on) return;
  const { ctx, canvas } = play;
  const now = performance.now() / 1000;
  const x0 = Math.floor(play.camera.x / size), y0 = Math.floor(play.camera.y / size);
  const x1 = Math.ceil((play.camera.x + canvas.width) / size), y1 = Math.ceil((play.camera.y + canvas.height) / size);
  const sx = (x) => x * size - play.camera.x, sy = (y) => y * size - play.camera.y;
  play.motionSeen = false;
  ctx.save();
  // ONLY WHERE ITS BLOCK IS LAID: the motion lays nothing - a block read from the store is laid a little each frame
  // (playPrepFrame), and its water moves from then. ITS BLOCK FOUND ONCE A ROW OF IT (the user, 2026-11-24: "走路会一卡
  // 一卡的"): each tile asked its block anew (playCellIfLaid - two names made, the kept order touched) was ~8 ms of a
  // frame a tile's size out; now the block it is in, kept while the tiles stay in it.
  let lastCx = NaN, lastCy = NaN, lastBlock = null;
  const groundIfLaid = (x, y) => {
    const cx = Math.floor(x / PLAY_CHUNK), cy = Math.floor(y / PLAY_CHUNK);
    if (cx !== lastCx || cy !== lastCy) { lastCx = cx; lastCy = cy; lastBlock = map.laid ? map.laid.get(`${cx},${cy}`) || null : null; }
    return lastBlock ? String(lastBlock.ground[(y - lastBlock.y0) * lastBlock.W + (x - lastBlock.x0)] || "") : null;
  };
  // The water and the dark, tile by tile in sight - each row's block found as the row crosses into it.
  for (let y = y0; y < y1; y += 1) {
    const by = Math.floor(y / PLAY_CHUNK);
    let rowBlock = null, rowCx = NaN, rowAt = 0;
    for (let x = x0; x < x1; x += 1) {
      const bx = Math.floor(x / PLAY_CHUNK);
      if (bx !== rowCx) {
        rowCx = bx;
        rowBlock = (map.laid && map.laid.get(`${bx},${by}`)) || null;
        if (rowBlock) rowAt = (y - rowBlock.y0) * rowBlock.W - rowBlock.x0;
      }
      if (!rowBlock) continue;
      const piece = rowBlock.ground[rowAt + x] || "";
      const first = piece.charCodeAt(0);                           // only water ("w", "seaDeep") and space ("v") move
      if (first !== 119 && first !== 115 && first !== 118) continue;
      const h = playHash(x, y, 71);
      // WATER THAT MOVES, NOT BLINKS (the user, 2026-11-20: "你现在水的效果太不好了，要不改成时不时出现的浪花 ... 这个横向移动
      // 的效果还行（但是不够明显）时隐时现的完全不行"): on a river or a lake, streaks of light running on, steady and
      // plain; on the sea, now and then a crest of foam that rises, drifts along and sinks over seconds; at the shore,
      // foam lapping in and out.
      const wet = piece.startsWith("water") && !piece.startsWith("waterFall") || piece.startsWith("seaDeep");
      if (piece.startsWith("waterFresh")) {
        play.motionSeen = true;
        if (h < 0.4) {
          const u = (now * 0.55 + h * 7) % 1;                        // across the tile, then on to the next
          ctx.fillStyle = "rgba(235, 255, 248, 0.75)";
          ctx.fillRect(sx(x) + (u - 0.2) * size, sy(y) + size * (0.2 + 0.6 * playHash(x, y, 72)), size * 0.45, Math.max(2, size * 0.09));
        }
      } else if (wet) {
        play.motionSeen = true;
        // a crest now and then: each tile its own slow cycle, out for its first part, drifting the length of it
        const period = 7 + 6 * playHash(x, y, 76), phase = ((now + h * 40) % period) / period;
        if (h < 0.3 && phase < 0.45) {
          const life = phase / 0.45, rise = Math.sin(life * Math.PI);
          const fx = sx(x) + (life * 1.4 - 0.2) * size, fy = sy(y) + size * (0.25 + 0.5 * playHash(x, y, 73));
          ctx.fillStyle = `rgba(255, 255, 255, ${(0.85 * rise).toFixed(2)})`;
          ctx.fillRect(fx, fy, size * (0.35 + 0.35 * rise), Math.max(2, size * 0.1));
          ctx.fillRect(fx + size * 0.12, fy - Math.max(1, size * 0.07), size * 0.22 * rise, Math.max(1, size * 0.07));
        }
        // at the shore: foam lapping where the water meets the land
        let shoreSide = null;
        for (const [dx, dy] of [[0, -1], [0, 1], [-1, 0], [1, 0]]) {
          const next = groundIfLaid(x + dx, y + dy) || "";
          if (next && !next.startsWith("water") && !next.startsWith("seaDeep") && !next.startsWith("void") && next !== "none") { shoreSide = [dx, dy]; break; }
        }
        if (shoreSide) {
          const lap = 0.5 + 0.5 * Math.sin(now * 1.3 + h * 6);
          ctx.fillStyle = `rgba(255, 255, 255, ${(0.45 + 0.35 * lap).toFixed(2)})`;
          const reach = size * (0.12 + 0.18 * lap), thick = Math.max(2, size * 0.1);
          if (shoreSide[1] === -1) ctx.fillRect(sx(x), sy(y) + reach - thick, size, thick);
          else if (shoreSide[1] === 1) ctx.fillRect(sx(x), sy(y) + size - reach, size, thick);
          else if (shoreSide[0] === -1) ctx.fillRect(sx(x) + reach - thick, sy(y), thick, size);
          else ctx.fillRect(sx(x) + size - reach, sy(y), thick, size);
        }
      } else if (piece === "voidSpace") {                        // space: its stars twinkling
        play.motionSeen = true;
        if (h < 0.06) {
          const a = 0.35 + 0.65 * Math.abs(Math.sin(now * (1 + h * 10) + h * 20));
          ctx.fillStyle = `rgba(255, 255, 230, ${a.toFixed(2)})`;
          ctx.fillRect(sx(x) + size * playHash(x, y, 74), sy(y) + size * playHash(x, y, 75), Math.max(1, size * 0.08), Math.max(1, size * 0.08));
        }
      }
    }
  }
  // EACH DRIFT WHERE IT IS IN THE WORLD (the user, 2026-11-20: "你这些云是根据view算的（包括飞鸟也是）我移动view 云也会跟着
  // 移"): the world in squares, a few things in each at a place of their own, drifting within it - over the land it is
  // over, in that land's way (clouds over a city in the sky, bubbles under the sea, each other land its motes); the
  // view moving never carries them with it.
  // each drift's land found once for its tile (2026-11-24, "走路会一卡一卡的": ~200 asked anew each frame)
  const lands = map.motionLands = map.motionLands || new Map();
  if (lands.size > 20000) lands.clear();
  const biomeAt = (x, y) => {
    try {
      const at = `${Math.floor(x)},${Math.floor(y)}`;
      let a = lands.get(at);
      if (a === undefined) { a = playWhose(map, Math.floor(x), Math.floor(y)).a; lands.set(at, a); }
      play.motionRegion = map.regions[a];                    // the land itself, for its drift (playMoteOf)
      return map.regions[a].biome || "";
    } catch (_err) { return ""; }
  };
  const wrap = (v, P) => ((v % P) + P) % P;
  const squares = (P, count, each) => {
    for (let gy = Math.floor(y0 / P) - 1; gy <= Math.floor(y1 / P); gy += 1) {
      for (let gx = Math.floor(x0 / P) - 1; gx <= Math.floor(x1 / P); gx += 1) {
        for (let k = 0; k < count; k += 1) {
          const ax = playHash(gx, gy, 500 + k) * P, ay = playHash(gx, gy, 600 + k) * P;   // its own place, still
          each(gx * P, gy * P, ax, ay, k, biomeAt(gx * P + ax, gy * P + ay));
        }
      }
    }
  };
  squares(36, 3, (X, Y, ax, ay, k, biome) => {                     // clouds drifting over a city in the sky
    if (biome !== "skycity") return;
    play.motionSeen = true;
    const cx = X + wrap(ax + now * (0.25 + 0.05 * k), 36), cy = Y + ay;
    ctx.fillStyle = "rgba(255, 255, 255, 0.55)";
    for (const [dx, dy, r] of [[0, 0, 1.1], [0.9, -0.3, 0.9], [1.8, 0, 1.0], [0.9, 0.35, 0.8]]) {
      ctx.beginPath(); ctx.ellipse(sx(cx + dx), sy(cy + dy), size * r, size * r * 0.55, 0, 0, Math.PI * 2); ctx.fill();
    }
  });
  squares(14, 5, (X, Y, ax, ay, k, biome) => {                     // bubbles rising under the sea
    if (biome !== "underwater") return;
    play.motionSeen = true;
    const bx = X + ax + Math.sin(now * 2 + k) * 0.3, by = Y + wrap(ay - now * (0.6 + (k % 5) * 0.12), 14);
    ctx.strokeStyle = "rgba(220, 245, 255, 0.7)"; ctx.lineWidth = Math.max(1, size / 20);
    ctx.beginPath(); ctx.arc(sx(bx), sy(by), size * (0.08 + (k % 3) * 0.04), 0, Math.PI * 2); ctx.stroke();
  });
  squares(20, 12, (X, Y, ax, ay, k, biome) => {                    // each other land its own drift
    const m = playMoteOf(play.motionRegion && play.motionRegion.biome === biome ? play.motionRegion : { biome });
    if (!m) return;
    play.motionSeen = true;
    const speed = 0.4 + (k % 7) * 0.08;
    const mx = X + wrap(ax + (m.wind ? now * 1.2 * speed : Math.sin(now * 0.7 + k) * 0.6), 20);
    const my = Y + wrap(ay + now * m.fall * speed, 20);
    ctx.fillStyle = m.colour;
    if (m.glow) ctx.globalAlpha = 0.4 + 0.6 * Math.abs(Math.sin(now * 2 + k));
    ctx.fillRect(sx(mx), sy(my), Math.max(1, size * m.size), Math.max(1, size * m.size));
    ctx.globalAlpha = 1;
  });
  ctx.restore();
}
/* While nothing else moves, the land still moves - a few frames a second, only with Play open and something moving in
   sight (playMotionDraw says so). */
function playMotionTick() {
  if (!play.on) { play.motionTimer = null; return; }
  if (!playRunning && play.motionSeen !== false && document.visibilityState !== "hidden") playDraw();
  play.motionTimer = setTimeout(playMotionTick, 1000 / PLAY_MOTION_FPS);
}
function playRun() {
  if (playRunning || !play.on) return;
  playRunning = true;
  play.last = performance.now();
  // NEVER LEFT THINKING IT RUNS (the user, 2026-11-18: "刚打开的时候没有焦点（可能是还没load完), 不能运动"): a key
  // pressed while the world was still loading threw in the step, no next frame came, and playRunning stayed true -
  // no key could start it again. A frame that throws now stops the run, and the next key starts it afresh.
  const tick = (now) => {
    if (!play.on) { playRunning = false; return; }
    try {
      const seconds = (now - play.last) / 1000;
      play.last = now;
      const moved = playStep(seconds);
      if (play.spaceHeld && playJumpHeight() === 0) playJump();      // held: landed, up again
      const panning = new Set([...(play.pan || []), ...(play.edgePan || [])]);   // W A S D, and the pointer at an edge
      if (panning.size && play.lookAt) {                              // W A S D held: the view moves on
        // FASTER WITH SHIFT (the user, 2026-11-20: "wasd 移动view的时候按住shift也可以加速"), as walking runs with it; and
        // zoomed out, as fast across the screen as close up.
        const speed = PLAY_PAN_SPEED * (play.running ? PLAY_PAN_FAST : 1) * (play.scale < 1 ? 1 / play.scale : 1);
        for (const way of panning) {
          play.lookAt[0] += PLAY_PAN[way][0] * speed * seconds;
          play.lookAt[1] += PLAY_PAN[way][1] * speed * seconds;
        }
      }
      const busy = play.banner || play.spaceHeld || (play.pan && play.pan.size) || (play.edgePan && play.edgePan.size) || playJumpHeight() > 0 || (play.said && performance.now() < play.said.until) || play.dust.length
        || play.leaves.length || (play.touched && performance.now() - play.touched.touchedAt < PLAY_SWAY_MS);
      const drawing = performance.now();
      if (moved || busy) playDraw();
      const took = performance.now() - drawing;
      if (took > PLAY_SLOW_FRAME_MS) { playNote(`a slow frame: ${Math.round(took)}ms`); playLaterNote(`a slow frame: ${Math.round(took)}ms`); }
      if (moved || busy || play.keys.size) requestAnimationFrame(tick);
      else { playDraw(); playRunning = false; }
    } catch (err) {
      playRunning = false;
      console.error("play frame", err);
      playNote(`a frame failed: ${String((err && err.message) || err).slice(0, 160)}`);
    }
  };
  requestAnimationFrame(tick);
}

// THE ARROWS WALK, WASD LOOKS ROUND (the user, 2026-11-20: "wasd改成控制view框移动，上下左右改成agent移动"): the view moved
// away from the walker while W A S D are held; a step with the arrows brings it back.
const PLAY_KEYS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
const PLAY_EDGE_PAN_PX = 28;                 // how near a side the pointer moves the view
/* A ONE-WAY ARROW, POINTING WHERE THE VIEW GOES (the user, 2026-11-22: "是指移动方向的箭头，不是双向箭头"): drawn once a way,
   white with a dark edge, its point the pointer's hot spot; the system's two-way arrow only where a drawn one is not taken. */
const PLAY_EDGE_ANGLE = { e: 0, se: 45, s: 90, sw: 135, w: 180, nw: 225, n: 270, ne: 315 };
const playEdgeCursors = {};
function playEdgeCursor(way) {
  if (playEdgeCursors[way]) return playEdgeCursors[way];
  const angle = PLAY_EDGE_ANGLE[way] || 0;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32"><g transform="rotate(${angle} 16 16)">`
    + `<path d="M29 16 L17 5 L17 11 L4 11 L4 21 L17 21 L17 27 Z" fill="#ffffff" stroke="#1d1d1d" stroke-width="2" stroke-linejoin="round"/></g></svg>`;
  const rad = angle * Math.PI / 180;
  const hx = Math.round(16 + Math.cos(rad) * 13), hy = Math.round(16 + Math.sin(rad) * 13);
  playEdgeCursors[way] = `url("data:image/svg+xml,${encodeURIComponent(svg)}") ${hx} ${hy}, ${way}-resize`;
  return playEdgeCursors[way];
}
const PLAY_PAN_KEYS = { a: "left", A: "left", d: "right", D: "right", w: "up", W: "up", s: "down", S: "down" };
const PLAY_PAN_SPEED = 14;                   // tiles a second
const PLAY_PAN_FAST = 3;                     // as many times faster, Shift held
const PLAY_PAN = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
window.addEventListener("keydown", (event) => {
  if (!play.on || play.off || event.altKey || event.metaKey) return;
  play.running = event.shiftKey;
  const typing = document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  if (!event.repeat && !playFirst.sent) {
    const was = [play.me.x, play.me.y];
    playNote(`key ${event.key}; keys at ${playNoteKeys()}; world ${play.map ? "laid" : "not yet"}; typing=${Boolean(typing)}`);
    setTimeout(() => playNote(`  after ${event.key}: moved ${Math.hypot(play.me.x - was[0], play.me.y - was[1]).toFixed(2)}, running=${playRunning}, sit=${Boolean(play.sit)}, ride=${Boolean(play.ride)}, menu=${Boolean(play.menu)}`), 400);
  }
  if (!typing && ["+", "=", "-", "_", "0"].includes(event.key)) {
    event.preventDefault();
    event.stopPropagation();                   // the world zoomed, not the panel
    playZoom(event.key === "0" ? 0 : ["+", "="].includes(event.key) ? 1 : -1);
    return;
  }
  if (event.ctrlKey) return;
  if (!typing && event.key === " ") {
    event.preventDefault();
    // HELD, IT JUMPS AGAIN AND AGAIN (the user, 2026-11-20: "我要的就是按住就连跳，你一直没实现" - walking or standing): a
    // jump now, and each time it lands while the key is still down, another (playRun's frames).
    play.spaceHeld = true;
    playJump();
    return;
  }
  if (!typing && ["m", "M"].includes(event.key)) {
    event.preventDefault();
    if (!event.repeat) playMiniToggle();
    return;
  }
  if (!typing && ["e", "E", "Enter"].includes(event.key)) {
    event.preventDefault();
    if (!event.repeat) playLook();
    return;
  }
  if (!typing && ["q", "Q", "Tab"].includes(event.key) && play.reach && play.reach.length > 1) {
    event.preventDefault();                    // the next thing within reach (playWhere)
    if (!event.repeat) { play.nearTurn = (play.nearTurn || 0) + 1; play.nearMarked = true; playWhere(); playDraw(); }
    return;
  }
  const pan = PLAY_PAN_KEYS[event.key];
  if (pan && !typing && !event.ctrlKey) {
    event.preventDefault();
    play.pan = play.pan || new Set();
    if (!play.lookAt) play.lookAt = [play.me.x, play.me.y];
    play.pan.add(pan);
    playRun();
    return;
  }
  const way = PLAY_KEYS[event.key];
  if (!way || typing) return;
  event.preventDefault();
  play.lookAt = null;                          // a step: the view back on the walker (playMiniLook)
  play.keys.add(way);
  playRun();
});
window.addEventListener("keyup", (event) => {
  if (event.key === " ") play.spaceHeld = false;
  play.running = event.shiftKey;
  const way = PLAY_KEYS[event.key];
  if (way) play.keys.delete(way);
  const pan = PLAY_PAN_KEYS[event.key];
  if (pan && play.pan) play.pan.delete(pan);
});
window.addEventListener("blur", () => { play.keys.clear(); if (play.pan) play.pan.clear(); play.running = false; play.spaceHeld = false; });
window.addEventListener("pagehide", () => { if (play.on) playKeepWhere(); });
document.addEventListener("visibilitychange", () => { if (document.hidden) play.keys.clear(); });
window.addEventListener("resize", () => { if (play.on) { playPlace(); playFit(); } });
