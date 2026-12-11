/* THE WORLD'S REGIONS, DRAWN (agent/playregions.py says what they are; the user, 2026-11-17: "每个人的世界 ... 一眼看上去就很
   不同"; "当模型对用户数据比较多之后，可以用不同风格的模板 ... 几个不同风格的中间用比较smooth的连接，确保衔接不要突兀 ... 布局，style,
   内容主题，都有不同的setting").

   Each region's six settings, each drawn its own way here, and any combination works:
     biome        its ground, its water, what grows on it, and the path's stones
     layout       its roads (and its river, or its islands)
     palette      its light - a colour the tiles are multiplied by and a wash laid over them
     architecture what its walls are made of (the tile set's four: sandstone, stone, marble, timber)
     theme        what stands beside its roads
     landmark     the one big thing in its middle cell, on a paved square
   BETWEEN TWO REGIONS the ground is one region's or the other's by a chance that moves from one to the other across
   the band between them, and the light changes there smoothly; a road joins each region to the one it came from.
   Everything is chosen from the place itself (a hash of where it is), so the same world is drawn the same each time. */

/* [sheet, column, row] of ground; a piece name -> its tile. */
const PLAY_MORE_GROUND = {
  none: ["#1b1d22"],
  // A toy town's (Kenney's Tiny Town): bright grass, a sandy path, a cobbled street.
  // The void of a land beyond its edge: the deep sea, the open sky, space (its stars drawn by play.js).
  voidSea: ["#0b2a4a"], voidSky: ["#a9dcf7"], voidSpace: ["#06070d"],
  // A glass dome's wall between two lands (agent/playmuse.py JOINS "glass"): under the sea, in space.
  glassDome: ["#cfeaf5", "#b7dcee"],
  // Snow, lava, cloud: made of colour.
  snow: ["#eef3f8"], snow2: ["#e3eaf2"], lava: ["#e8590c"], lava2: ["#f59f00"], cloud: ["#eef5fc"], cloud2: ["#e2eef9"],
  cracked: ["rpg", 16, 19], cracked2: ["rpg", 17, 20],
  toyGrass: ["town", 0, 0], toyGrass2: ["town", 1, 0], toyGrass3: ["town", 2, 0], toyPath: ["town", 1, 2], toyStone: ["town", 7, 3],
  // A toy town in pink and white (2026-11-21): pink ground with white flowers, white ground, white and pink paving; old
  // China's flagstones, grey and mossy.
  toyPink: ["drawn", 114, 0], toyPink2: ["drawn", 115, 0], toyWhite: ["drawn", 116, 0], toyWhitePath: ["drawn", 117, 0],
  toyWhiteStone: ["drawn", 118, 0], flagstone: ["drawn", 119, 0], flagstone2: ["drawn", 120, 0],
  // A waterfall (Kenney's cave set): its lip, its falling water and its foam, three wide.
  seaRockGround: ["rpg", 7, 1],
  tunnelGlass: ["drawn", 10, 0], coasterTrack: ["drawn", 11, 0], coasterTrackV: ["drawn", 12, 0],
  waterFallTL: ["cave", 0, 14], waterFallT: ["cave", 1, 14], waterFallTR: ["cave", 2, 14], waterFallL: ["cave", 0, 15],
  waterFallM: ["cave", 1, 15], waterFallR: ["cave", 2, 15], waterFallBL: ["cave", 0, 17], waterFallB: ["cave", 1, 17],
  waterFallBR: ["cave", 2, 17],
  sand: ["rpg", 8, 0], sand2: ["rpg", 8, 1], dirt: ["rpg", 6, 0], dirt2: ["rpg", 6, 1], rock: ["rpg", 7, 0],
  rock2: ["rpg", 7, 1], cobble: ["rpg", 9, 0], cobble2: ["rpg", 9, 1], autumn: ["rpg", 0, 18], autumn2: ["rpg", 1, 19],
  magic: ["rpg", 0, 21], magic2: ["rpg", 1, 22], water: ["rpg", 0, 0], water2: ["rpg", 1, 0], bridge: ["rpg", 5, 2],
  // FRESH WATER, NOT THE SEA'S (the user, 2026-11-20: "你的内陆湖的河流颜色和海水可以不一样 ... 不然区分不出来"): a river, a
  // lake, a pond - the same water, washed green and clear (play.js playTile).
  waterFresh: ["rpg", 0, 0], waterFresh2: ["rpg", 1, 0],
  paving: ["rpg", 7, 2], cityGrass: ["city", 0, 24], cityGrass2: ["city", 1, 24], pavement: ["city", 2, 24],
  pavement2: ["city", 3, 24], asphalt: ["#3f4046"], caveFloor: ["cave", 16, 12], caveFloor2: ["cave", 17, 13],
  caveGrey: ["cave", 16, 10], caveSand: ["cave", 16, 14], field: ["city", 4, 24],
};
/* [sheet, column, row, width, height] of what stands about. */
const PLAY_SCENERY = {
  // THE HARVEST AND THE ROBOTS (produce.png, scripts/play_produce_sheet.py - the user, 2026-11-18: "你的西瓜什么太不像了，
  // 水果/植物的图库重新找，另外加上机器人主题的"): each crop picked and at each stage of its plant, fruits and vegetables,
  // fifty robots.
  turnipPicked: ["produce", 0, 0, 1, 1], turnipRipe: ["produce", 1, 0, 1, 1], turnipGrowing: ["produce", 2, 0, 1, 1], turnipYoung: ["produce", 3, 0, 1, 1], turnipSprout: ["produce", 4, 0, 1, 1], turnipSeeded: ["produce", 5, 0, 1, 1],
  rosePicked: ["produce", 6, 0, 1, 1], roseRipe: ["produce", 7, 0, 1, 1], roseGrowing: ["produce", 8, 0, 1, 1], roseYoung: ["produce", 9, 0, 1, 1], roseSprout: ["produce", 10, 0, 1, 1], roseSeeded: ["produce", 11, 0, 1, 1],
  cucumberPicked: ["produce", 0, 1, 1, 1], cucumberRipe: ["produce", 1, 1, 1, 1], cucumberGrowing: ["produce", 2, 1, 1, 1], cucumberYoung: ["produce", 3, 1, 1, 1], cucumberSprout: ["produce", 4, 1, 1, 1], cucumberSeeded: ["produce", 5, 1, 1, 1],
  tulipPicked: ["produce", 6, 1, 1, 1], tulipRipe: ["produce", 7, 1, 1, 1], tulipGrowing: ["produce", 8, 1, 1, 1], tulipYoung: ["produce", 9, 1, 1, 1], tulipSprout: ["produce", 10, 1, 1, 1], tulipSeeded: ["produce", 11, 1, 1, 1],
  tomatoPicked: ["produce", 0, 2, 1, 1], tomatoRipe: ["produce", 1, 2, 1, 1], tomatoGrowing: ["produce", 2, 2, 1, 1], tomatoYoung: ["produce", 3, 2, 1, 1], tomatoSprout: ["produce", 4, 2, 1, 1], tomatoSeeded: ["produce", 5, 2, 1, 1],
  melonPicked: ["produce", 6, 2, 1, 1], melonRipe: ["produce", 7, 2, 1, 1], melonGrowing: ["produce", 8, 2, 1, 1], melonYoung: ["produce", 9, 2, 1, 1], melonSprout: ["produce", 10, 2, 1, 1], melonSeeded: ["produce", 11, 2, 1, 1],
  eggplantPicked: ["produce", 0, 3, 1, 1], eggplantRipe: ["produce", 1, 3, 1, 1], eggplantGrowing: ["produce", 2, 3, 1, 1], eggplantYoung: ["produce", 3, 3, 1, 1], eggplantSprout: ["produce", 4, 3, 1, 1], eggplantSeeded: ["produce", 5, 3, 1, 1],
  lemonPicked: ["produce", 6, 3, 1, 1], lemonRipe: ["produce", 7, 3, 1, 1], lemonGrowing: ["produce", 8, 3, 1, 1], lemonYoung: ["produce", 9, 3, 1, 1], lemonSprout: ["produce", 10, 3, 1, 1], lemonSeeded: ["produce", 11, 3, 1, 1],
  pineapplePicked: ["produce", 0, 4, 1, 1], pineappleRipe: ["produce", 1, 4, 1, 1], pineappleGrowing: ["produce", 2, 4, 1, 1], pineappleYoung: ["produce", 3, 4, 1, 1], pineappleSprout: ["produce", 4, 4, 1, 1], pineappleSeeded: ["produce", 5, 4, 1, 1],
  ricePicked: ["produce", 6, 4, 1, 1], riceRipe: ["produce", 7, 4, 1, 1], riceGrowing: ["produce", 8, 4, 1, 1], riceYoung: ["produce", 9, 4, 1, 1], riceSprout: ["produce", 10, 4, 1, 1], riceSeeded: ["produce", 11, 4, 1, 1],
  wheatPicked: ["produce", 0, 5, 1, 1], wheatRipe: ["produce", 1, 5, 1, 1], wheatGrowing: ["produce", 2, 5, 1, 1], wheatYoung: ["produce", 3, 5, 1, 1], wheatSprout: ["produce", 4, 5, 1, 1], wheatSeeded: ["produce", 5, 5, 1, 1],
  grapesPicked: ["produce", 6, 5, 1, 1], grapesRipe: ["produce", 7, 5, 1, 1], grapesGrowing: ["produce", 8, 5, 1, 1], grapesYoung: ["produce", 9, 5, 1, 1], grapesSprout: ["produce", 10, 5, 1, 1], grapesSeeded: ["produce", 11, 5, 1, 1],
  strawberryPicked: ["produce", 0, 6, 1, 1], strawberryRipe: ["produce", 1, 6, 1, 1], strawberryGrowing: ["produce", 2, 6, 1, 1], strawberryYoung: ["produce", 3, 6, 1, 1], strawberrySprout: ["produce", 4, 6, 1, 1], strawberrySeeded: ["produce", 5, 6, 1, 1],
  cassavaPicked: ["produce", 6, 6, 1, 1], cassavaRipe: ["produce", 7, 6, 1, 1], cassavaGrowing: ["produce", 8, 6, 1, 1], cassavaYoung: ["produce", 9, 6, 1, 1], cassavaSprout: ["produce", 10, 6, 1, 1], cassavaSeeded: ["produce", 11, 6, 1, 1],
  potatoPicked: ["produce", 0, 7, 1, 1], potatoRipe: ["produce", 1, 7, 1, 1], potatoGrowing: ["produce", 2, 7, 1, 1], potatoYoung: ["produce", 3, 7, 1, 1], potatoSprout: ["produce", 4, 7, 1, 1], potatoSeeded: ["produce", 5, 7, 1, 1],
  coffeePicked: ["produce", 6, 7, 1, 1], coffeeRipe: ["produce", 7, 7, 1, 1], coffeeGrowing: ["produce", 8, 7, 1, 1], coffeeYoung: ["produce", 9, 7, 1, 1], coffeeSprout: ["produce", 10, 7, 1, 1], coffeeSeeded: ["produce", 11, 7, 1, 1],
  orangePicked: ["produce", 0, 8, 1, 1], orangeRipe: ["produce", 1, 8, 1, 1], orangeGrowing: ["produce", 2, 8, 1, 1], orangeYoung: ["produce", 3, 8, 1, 1], orangeSprout: ["produce", 4, 8, 1, 1], orangeSeeded: ["produce", 5, 8, 1, 1],
  avocadoPicked: ["produce", 6, 8, 1, 1], avocadoRipe: ["produce", 7, 8, 1, 1], avocadoGrowing: ["produce", 8, 8, 1, 1], avocadoYoung: ["produce", 9, 8, 1, 1], avocadoSprout: ["produce", 10, 8, 1, 1], avocadoSeeded: ["produce", 11, 8, 1, 1],
  cornPicked: ["produce", 0, 9, 1, 1], cornRipe: ["produce", 1, 9, 1, 1], cornGrowing: ["produce", 2, 9, 1, 1], cornYoung: ["produce", 3, 9, 1, 1], cornSprout: ["produce", 4, 9, 1, 1], cornSeeded: ["produce", 5, 9, 1, 1],
  sunflowerPicked: ["produce", 6, 9, 1, 1], sunflowerRipe: ["produce", 7, 9, 1, 1], sunflowerGrowing: ["produce", 8, 9, 1, 1], sunflowerYoung: ["produce", 9, 9, 1, 1], sunflowerSprout: ["produce", 10, 9, 1, 1], sunflowerSeeded: ["produce", 11, 9, 1, 1],
  grapesBunch: ["produce", 0, 10, 1, 1], mango: ["produce", 1, 10, 1, 1], orangeFruit2: ["produce", 2, 10, 1, 1], plum: ["produce", 3, 10, 1, 1], pineappleFruit: ["produce", 4, 10, 1, 1], raspberry: ["produce", 5, 10, 1, 1],
  pear: ["produce", 6, 10, 1, 1], cantaloupe: ["produce", 7, 10, 1, 1], blueberry: ["produce", 8, 10, 1, 1], lime: ["produce", 9, 10, 1, 1], broccoli: ["produce", 10, 10, 1, 1], carrotRoot: ["produce", 11, 10, 1, 1],
  pumpkinWhole: ["produce", 0, 11, 1, 1], cornCob: ["produce", 1, 11, 1, 1], mushroomCap: ["produce", 2, 11, 1, 1], garlic: ["produce", 3, 11, 1, 1], peaPod: ["produce", 4, 11, 1, 1], cabbageHead: ["produce", 5, 11, 1, 1],
  turnipRoot: ["produce", 6, 11, 1, 1], bellPepper: ["produce", 7, 11, 1, 1], redOnion: ["produce", 8, 11, 1, 1], gourd: ["produce", 9, 11, 1, 1], strawberryFruit: ["produce", 10, 11, 1, 1], sweetPotato: ["produce", 11, 11, 1, 1],
  tomatoFruit: ["produce", 0, 12, 1, 1], lemonFruit: ["produce", 1, 12, 1, 1], greenApple: ["produce", 2, 12, 1, 1], redApple: ["produce", 3, 12, 1, 1], banana: ["produce", 4, 12, 1, 1], chili: ["produce", 5, 12, 1, 1],
  cherries: ["produce", 6, 12, 1, 1], watermelon: ["produce", 7, 12, 1, 1], metalBot1: ["produce", 0, 13, 1, 1], metalBot2: ["produce", 1, 13, 1, 1], metalBot3: ["produce", 2, 13, 1, 1], metalBot4: ["produce", 3, 13, 1, 1],
  metalBot5: ["produce", 4, 13, 1, 1], metalBot6: ["produce", 5, 13, 1, 1], metalBot7: ["produce", 6, 13, 1, 1], metalBot8: ["produce", 7, 13, 1, 1], metalBot9: ["produce", 8, 13, 1, 1], metalBot10: ["produce", 9, 13, 1, 1],
  metalBot11: ["produce", 10, 13, 1, 1], metalBot12: ["produce", 11, 13, 1, 1], metalBot13: ["produce", 0, 14, 1, 1], metalBot14: ["produce", 1, 14, 1, 1], metalBot15: ["produce", 2, 14, 1, 1], metalBot16: ["produce", 3, 14, 1, 1],
  metalBot17: ["produce", 4, 14, 1, 1], metalBot18: ["produce", 5, 14, 1, 1], metalBot19: ["produce", 6, 14, 1, 1], metalBot20: ["produce", 7, 14, 1, 1], metalBot21: ["produce", 8, 14, 1, 1], metalBot22: ["produce", 9, 14, 1, 1],
  metalBot23: ["produce", 10, 14, 1, 1], metalBot24: ["produce", 11, 14, 1, 1], metalBot25: ["produce", 0, 15, 1, 1], metalBot26: ["produce", 1, 15, 1, 1], metalBot27: ["produce", 2, 15, 1, 1], metalBot28: ["produce", 3, 15, 1, 1],
  metalBot29: ["produce", 4, 15, 1, 1], metalBot30: ["produce", 5, 15, 1, 1], metalBot31: ["produce", 6, 15, 1, 1], metalBot32: ["produce", 7, 15, 1, 1], metalBot33: ["produce", 8, 15, 1, 1], metalBot34: ["produce", 9, 15, 1, 1],
  metalBot35: ["produce", 10, 15, 1, 1], metalBot36: ["produce", 11, 15, 1, 1], metalBot37: ["produce", 0, 16, 1, 1], metalBot38: ["produce", 1, 16, 1, 1], metalBot39: ["produce", 2, 16, 1, 1], metalBot40: ["produce", 3, 16, 1, 1],
  metalBot41: ["produce", 4, 16, 1, 1], metalBot42: ["produce", 5, 16, 1, 1], metalBot43: ["produce", 6, 16, 1, 1], metalBot44: ["produce", 7, 16, 1, 1], metalBot45: ["produce", 8, 16, 1, 1], metalBot46: ["produce", 9, 16, 1, 1],
  metalBot47: ["produce", 10, 16, 1, 1], metalBot48: ["produce", 11, 16, 1, 1], metalBot49: ["produce", 0, 17, 1, 1], metalBot50: ["produce", 1, 17, 1, 1],
  roundTree: ["rpg", 13, 10, 1, 1], smallTree: ["rpg", 13, 9, 1, 1], autumnTree: ["rpg", 14, 10, 1, 1],
  autumnSmall: ["rpg", 14, 9, 1, 1], darkTree: ["rpg", 15, 10, 1, 1], pine: ["rpg", 16, 10, 1, 1],
  autumnPine: ["rpg", 17, 10, 1, 1], darkPine: ["rpg", 18, 10, 1, 1], smallPine: ["rpg", 16, 9, 1, 1],
  bush: ["rpg", 19, 9, 1, 1], orangeBush: ["rpg", 20, 9, 1, 1], greenBush: ["rpg", 21, 9, 1, 1],
  cactus: ["rpg", 22, 9, 1, 1], cactusSmall: ["rpg", 22, 10, 1, 1], fruitTree: ["rpg", 23, 10, 1, 2],
  berryBush: ["rpg", 24, 10, 1, 1], flowerBush: ["rpg", 25, 10, 1, 1], orangeFruit: ["rpg", 26, 10, 1, 1],
  deadTree: ["rpg", 27, 9, 1, 1], blueFlower: ["rpg", 28, 9, 1, 1], redFlower: ["rpg", 29, 9, 1, 1],
  purpleFlower: ["rpg", 30, 9, 1, 1], whiteFlower: ["rpg", 31, 9, 1, 1], mushroom: ["rpg", 48, 3, 1, 1],
  mushroom2: ["rpg", 48, 5, 1, 1], brownRock: ["rpg", 54, 19, 1, 1], brownRock2: ["rpg", 55, 20, 1, 1],
  greyRock: ["rpg", 54, 21, 1, 1], greyRock2: ["rpg", 55, 21, 1, 1], mossRock: ["rpg", 54, 22, 1, 1],
  seaRock: ["rpg", 56, 21, 1, 1], cityTree: ["city", 31, 12, 1, 1], cityTree2: ["city", 33, 12, 1, 1],
  hydrant: ["city", 15, 14, 1, 1], bin: ["city", 15, 13, 1, 1], mailbox: ["city", 12, 16, 1, 1],
  caveRock: ["cave", 0, 0, 1, 1], caveRock2: ["cave", 4, 1, 1, 1], caveRock3: ["cave", 5, 1, 1, 1],
  ore: ["cave", 14, 12, 1, 1], ore2: ["cave", 15, 12, 1, 1], ore3: ["cave", 15, 13, 1, 1], caveShroom: ["cave", 1, 3, 1, 1],
  signpost: ["rpg", 19, 0, 1, 1], signpost2: ["rpg", 20, 0, 1, 1], barrel: ["rpg", 23, 0, 1, 1], barrel2: ["rpg", 24, 0, 1, 1],
  crate: ["rpg", 25, 0, 1, 1], anvil: ["rpg", 15, 0, 1, 1], lamp: ["rpg", 15, 7, 1, 1], torch: ["rpg", 17, 7, 1, 1],
  bench: ["rpg", 18, 4, 1, 1], pennant: ["rpg", 53, 0, 1, 1], shield: ["rpg", 51, 0, 1, 1], gold: ["rpg", 41, 11, 1, 1],
  rail: ["rpg", 44, 18, 1, 1], fence: ["rpg", 47, 23, 1, 1], fence2: ["rpg", 48, 23, 1, 1], scroll: ["rpg", 43, 15, 1, 1],
  campfire: ["rpg", 14, 8, 1, 1], tentGreen: ["rpg", 46, 10, 2, 2], tentWhite: ["rpg", 48, 10, 2, 2],
  statue: ["rpg", 50, 10, 1, 2], fountain: ["city", 26, 4, 3, 3], pondBig: ["rpg", 2, 0, 3, 3], stall: ["city", 34, 15, 1, 1],
  stall2: ["city", 35, 15, 1, 1], crystal: ["cave", 14, 11, 1, 1], streetLamp: ["urban", 7, 6, 1, 2],
  gasLamp: ["urban", 0, 6, 1, 2], torchPost: ["rpg", 17, 7, 1, 1], brazier: ["rpg", 14, 8, 1, 1],
  // Tiny Creatures (CC0): a zoo's animals, a sea's fish, pets, robots; Tiny Farm's; Pixel Shmup's ships (CC0).
  lion: ["creatures", 6, 15, 1, 1], tiger: ["creatures", 7, 15, 1, 1], elephant: ["creatures", 8, 15, 1, 1],
  giraffe: ["creatures", 9, 15, 1, 1], zebra: ["creatures", 5, 15, 1, 1], bear: ["creatures", 3, 16, 1, 1],
  polarBear: ["creatures", 4, 16, 1, 1], gorilla: ["creatures", 5, 16, 1, 1], monkey: ["creatures", 7, 16, 1, 1],
  rhino: ["creatures", 0, 17, 1, 1], hippo: ["creatures", 1, 17, 1, 1], camel: ["creatures", 9, 12, 1, 1],
  croc: ["creatures", 8, 14, 1, 1], turtle: ["creatures", 9, 14, 1, 1], owl: ["creatures", 1, 13, 1, 1], eagle: ["creatures", 4, 13, 1, 1],
  shark: ["creatures", 2, 17, 1, 1], dolphin: ["creatures", 3, 17, 1, 1], orca: ["creatures", 4, 17, 1, 1],
  fish1: ["creatures", 0, 6, 1, 1], fish2: ["creatures", 1, 6, 1, 1], fish3: ["creatures", 3, 6, 1, 1], fish4: ["creatures", 4, 6, 1, 1],
  smallFish: ["creatures", 0, 7, 1, 1], cat: ["creatures", 4, 9, 1, 1], dog: ["creatures", 9, 16, 1, 1], rabbit: ["creatures", 7, 17, 1, 1],
  squirrel: ["creatures", 5, 17, 1, 1], chicken: ["creatures", 0, 15, 1, 1], cow: ["creatures", 1, 15, 1, 1], sheep: ["creatures", 3, 15, 1, 1],
  goat: ["creatures", 2, 15, 1, 1], robot1: ["creatures", 0, 8, 1, 1], robot2: ["creatures", 1, 8, 1, 1], robot3: ["creatures", 2, 8, 1, 1],
  wisp: ["creatures", 9, 8, 1, 1], sunflower: ["farm", 11, 6, 1, 1], pumpkinCrate: ["farm", 11, 0, 1, 1],
  pillar: ["rpg", 13, 19, 1, 2], brokenPillar: ["rpg", 14, 19, 1, 2], greyPillar: ["rpg", 20, 19, 1, 2],
  ship: ["ships", 0, 0, 2, 2], ship2: ["ships", 2, 0, 2, 2], ship3: ["ships", 4, 0, 2, 2], deer: ["creatures", 1, 16, 1, 1],
  giantCat: ["creatures", 4, 9, 3, 3, true], giantDog: ["creatures", 9, 16, 3, 3, true],
  // Redrawn and new (2026-11-17, "你做好点"): the app's own (drawn), fish (sea), Valentine's and a jack-o'-lantern
  // (love), a graveyard in colour (yard) - sources in play/ASSETS.txt.
  lantern: ["drawn", 0, 0, 1, 1],
  firecrackers: ["drawn", 1, 0, 1, 1],
  fuSign: ["drawn", 2, 0, 1, 1],
  redEnvelope: ["drawn", 3, 0, 1, 1],
  balloons: ["drawn", 4, 0, 1, 1],
  queueRail: ["drawn", 5, 0, 1, 1],
  jellyfish: ["drawn", 6, 0, 1, 1],
  coral: ["drawn", 7, 0, 1, 1],
  anemone: ["drawn", 8, 0, 1, 1],
  bubbles: ["drawn", 9, 0, 1, 1],
  coasterCar: ["drawn", 13, 0, 1, 1],
  sparkle: ["drawn", 14, 0, 1, 1],
  seaweed: ["drawn", 15, 0, 1, 2],
  lanternString: ["drawn", 16, 0, 2, 1],
  bunting: ["drawn", 18, 0, 2, 1],
  fishTank: ["drawn", 20, 0, 2, 1],
  bigFishTank: ["drawn", 22, 0, 4, 2],
  coupletDoor: ["drawn", 26, 0, 2, 2],
  firework: ["drawn", 28, 0, 2, 2],
  lionHead: ["drawn", 30, 0, 2, 2],
  plumTree: ["drawn", 32, 0, 2, 2],
  ticketBooth: ["drawn", 34, 0, 2, 2],
  iceCreamStand: ["drawn", 36, 0, 2, 2],
  hotDogStand: ["drawn", 38, 0, 2, 2],
  candyStand: ["drawn", 40, 0, 2, 2],
  coasterStation: ["drawn", 42, 0, 4, 2],
  circusTent: ["drawn", 46, 0, 3, 3],
  heartArch: ["drawn", 49, 0, 3, 3],
  swingShip: ["drawn", 52, 0, 4, 3],
  carousel: ["drawn", 56, 0, 4, 4],
  dropTower: ["drawn", 60, 0, 2, 5],
  ferrisWheel: ["drawn", 62, 0, 5, 5],
  clownfish: ["sea", 0, 0, 1, 1],
  clownfish2: ["sea", 1, 0, 1, 1],
  butterflyfish2: ["sea", 2, 0, 1, 1],
  butterflyfish3: ["sea", 3, 0, 1, 1],
  yellowTang: ["sea", 4, 0, 1, 1],
  blueTang: ["sea", 5, 0, 1, 1],
  moorishIdol: ["sea", 6, 0, 1, 1],
  angelfish: ["sea", 7, 0, 2, 2],
  angelfish2: ["sea", 9, 0, 2, 1],
  parrotfish: ["sea", 11, 0, 2, 1],
  parrotfish2: ["sea", 13, 0, 2, 1],
  koi: ["sea", 15, 0, 2, 1],
  wrasse: ["sea", 17, 0, 1, 1],
  redSnapper: ["sea", 18, 0, 2, 1],
  triggerfish: ["sea", 20, 0, 1, 1],
  boxfish: ["sea", 21, 0, 1, 1],
  grouper: ["sea", 22, 0, 2, 1],
  redHeart: ["love", 0, 0, 1, 1],
  pinkHeart: ["love", 1, 0, 1, 1],
  goldHeart: ["love", 2, 0, 1, 1],
  blueHeart: ["love", 3, 0, 1, 1],
  rose: ["love", 4, 0, 1, 1],
  roseVine: ["love", 5, 0, 1, 1],
  lovePotion: ["love", 6, 0, 1, 1],
  loveLetter: ["love", 7, 0, 1, 1],
  bow: ["love", 8, 0, 1, 1],
  jackOLantern: ["love", 9, 0, 1, 1],
  runeStone: ["yard", 0, 0, 1, 1],
  runeStone2: ["yard", 1, 0, 1, 1],
  runeStone3: ["yard", 2, 0, 1, 1],
  greyStone: ["yard", 3, 0, 1, 1],
  greyStone2: ["yard", 4, 0, 1, 1],
  greyStone3: ["yard", 5, 0, 1, 1],
  mossRock2: ["yard", 6, 0, 1, 1],
  mossRock3: ["yard", 7, 0, 1, 1],
  greyBoulder: ["yard", 8, 0, 1, 1],
  greyBoulder2: ["yard", 9, 0, 1, 1],
  graveTall: ["yard", 10, 0, 1, 1],
  graveUrn: ["yard", 11, 0, 1, 2],
  graveBlock: ["yard", 12, 0, 1, 1],
  graveBlock2: ["yard", 13, 0, 1, 1],
  graveBlock3: ["yard", 14, 0, 1, 1],
  graveBlock4: ["yard", 15, 0, 1, 1],
  graveSquare: ["yard", 16, 0, 1, 1],
  graveSquare2: ["yard", 17, 0, 1, 1],
  graveSquare3: ["yard", 18, 0, 1, 1],
  graveSquare4: ["yard", 19, 0, 1, 1],
  graveSlab: ["yard", 20, 0, 1, 1],
  goldBush: ["yard", 21, 0, 1, 2],
  paleBush: ["yard", 22, 0, 1, 1],
  wreath: ["yard", 23, 0, 1, 1],
  wreath2: ["yard", 24, 0, 1, 1],
  wreath3: ["yard", 25, 0, 1, 1],
  graveCandles: ["yard", 26, 0, 1, 2],
  graveCandle: ["yard", 27, 0, 1, 1],
  graveCandle2: ["yard", 28, 0, 1, 1],
  redCandle: ["yard", 29, 0, 1, 1],
  redCandle2: ["yard", 30, 0, 1, 1],
  ropePost: ["yard", 31, 0, 1, 1],
  fern: ["yard", 32, 0, 1, 3],
  tallFern: ["yard", 33, 0, 1, 3],
  gloomTree: ["yard", 34, 0, 1, 2],
  gloomTree2: ["yard", 35, 0, 1, 2],
  gloomTree3: ["yard", 36, 0, 1, 2],
  gloomTree4: ["yard", 37, 0, 1, 2],
  gloomTree5: ["yard", 38, 0, 1, 2],
  gloomTree6: ["yard", 39, 0, 1, 2],
  gloomTree7: ["yard", 40, 0, 1, 2],
  gloomTree8: ["yard", 41, 0, 1, 2],
  heart: ["love", 1, 0, 1, 1],
  roses: ["love", 4, 0, 1, 1],
  giantHeart: ["love", 0, 0, 3, 3, true],
  giantJackOLantern: ["love", 10, 0, 3, 3, true],
  // Where people work, learn and live; a city's towers.
  whiteboard: ["drawn", 89, 0, 2, 1],
  schoolDesk: ["drawn", 91, 0, 1, 1],
  labBench: ["drawn", 92, 0, 2, 1],
  microscope: ["drawn", 94, 0, 1, 1],
  computer: ["drawn", 95, 0, 1, 1],
  cubicle: ["drawn", 96, 0, 2, 2],
  waterCooler: ["drawn", 98, 0, 1, 2],
  printer: ["drawn", 99, 0, 1, 1],
  lockers: ["drawn", 100, 0, 2, 2],
  bunkBed: ["drawn", 102, 0, 2, 2],
  kitchenette: ["drawn", 104, 0, 2, 1],
  serverRack: ["drawn", 106, 0, 1, 2],
  towerGlass: ["drawn", 107, 0, 2, 5],
  towerBrick: ["drawn", 109, 0, 2, 4],
  towerTall: ["drawn", 111, 0, 3, 6],
  // THREE THEMES MORE (the user, 2026-11-21: "城堡/塔楼（中世纪风）； 玩具城（粉色，白色主题）； 中国风（木质建筑/中式庭院/竹林)"):
  // castles and towers,
  castleTower: ["drawn", 121, 0, 2, 4], castleWall: ["drawn", 123, 0, 2, 2], castleGate: ["drawn", 125, 0, 3, 3],
  bannerPole: ["drawn", 128, 0, 1, 2], knightStatue: ["drawn", 129, 0, 1, 2], stoneWell: ["drawn", 130, 0, 1, 2],
  trainingDummy: ["drawn", 131, 0, 1, 2], weaponRack: ["drawn", 132, 0, 1, 1], haystack: ["drawn", 133, 0, 1, 1],
  horse: ["drawn", 134, 0, 1, 1], carriage: ["drawn", 135, 0, 2, 1],
  // a toy town in pink and white,
  pinkTree: ["drawn", 137, 0, 2, 2], candyCane: ["drawn", 139, 0, 1, 2], lollipop: ["drawn", 140, 0, 1, 2],
  toyBlocks: ["drawn", 141, 0, 1, 1], teddyBear: ["drawn", 142, 0, 1, 1], toySoldier: ["drawn", 143, 0, 1, 2],
  cupcake: ["drawn", 144, 0, 1, 1], whiteFence: ["drawn", 145, 0, 1, 1], toyEngine: ["drawn", 146, 0, 1, 1],
  toyCar: ["drawn", 147, 0, 1, 1],
  // old China: bamboo, a courtyard's wood and tile.
  bamboo: ["drawn", 148, 0, 1, 2], bambooGrove: ["drawn", 149, 0, 2, 2], pagoda: ["drawn", 151, 0, 2, 4],
  pavilion: ["drawn", 153, 0, 3, 3], moonGate: ["drawn", 156, 0, 3, 3], stoneLantern: ["drawn", 159, 0, 1, 2],
  scholarRock: ["drawn", 160, 0, 1, 2], willow: ["drawn", 161, 0, 2, 3], paifang: ["drawn", 163, 0, 3, 3],
  bonsai: ["drawn", 166, 0, 1, 1], dragonBoat: ["drawn", 167, 0, 2, 1], rickshaw: ["drawn", 169, 0, 1, 1],
  // Travel (play-act.js): its vehicles and stops.
  trainEngine: ["drawn", 67, 0, 2, 1],
  trainCarriage: ["drawn", 69, 0, 2, 1],
  trainStation: ["drawn", 71, 0, 3, 2],
  ferry: ["drawn", 74, 0, 3, 2],
  pier: ["drawn", 77, 0, 2, 1],
  airplane: ["drawn", 79, 0, 3, 3],
  helipad: ["drawn", 82, 0, 2, 2],
  airship: ["drawn", 84, 0, 3, 2],
  skyDock: ["drawn", 87, 0, 2, 2],
  // A graveyard's and a haunted house's (haunted graveyard tileset, 1-Bit Graveyard Pack - CC0); festivals' (Holiday
  // Expansion Set, Chinese Icons - CC0); the app's own drawn (scripts/play_drawn_sprites.py); a botanic garden's (Tiny
  // Farm - CC0).
  hauntedStone: ["grave", 0, 0, 1, 1],
  hauntedCross: ["grave", 1, 0, 1, 1],
  hauntedTree: ["grave", 2, 0, 1, 2],
  hauntedTree2: ["grave", 3, 0, 1, 2],
  hauntedVine: ["grave", 4, 0, 1, 2],
  hauntedLamp: ["grave", 5, 0, 1, 2],
  ironFence: ["grave", 6, 0, 2, 2],
  hauntedMist: ["grave", 8, 0, 2, 1],
  candle: ["grave", 10, 0, 1, 1],
  candles: ["grave", 11, 0, 1, 1],
  graveStatue: ["grave", 12, 0, 1, 1],
  graveStatue2: ["grave", 13, 0, 1, 1],
  graveStatue3: ["grave", 14, 0, 1, 1],
  deadWeed: ["grave", 15, 0, 1, 1],
  deadWeed2: ["grave", 16, 0, 1, 1],
  graveRocks: ["grave", 17, 0, 1, 1],
  coffin: ["grave", 18, 0, 2, 2],
  vault: ["grave", 20, 0, 2, 2],
  vault2: ["grave", 22, 0, 2, 2],
  cypress: ["grave", 24, 0, 2, 2],
  mausoleum: ["grave", 26, 0, 4, 4],
  mausoleum2: ["grave", 30, 0, 4, 4],
  angelStatue: ["grave", 34, 0, 4, 4],
  skullStatue: ["grave", 38, 0, 4, 4],
  present: ["festive", 0, 0, 1, 1],
  present2: ["festive", 1, 0, 1, 1],
  present3: ["festive", 2, 0, 1, 1],
  present4: ["festive", 3, 0, 1, 1],
  xmasTree: ["festive", 4, 0, 1, 1],
  xmasTree2: ["festive", 5, 0, 1, 1],
  sleigh: ["festive", 6, 0, 2, 1],
  reindeer: ["festive", 8, 0, 1, 1],
  campfire: ["festive", 9, 0, 1, 1],
  santa: ["festive", 10, 0, 1, 1],
  goldIngot: ["festive", 11, 0, 1, 1],
  scroll: ["festive", 12, 0, 1, 1],
  peach: ["festive", 13, 0, 1, 1],
  blossom: ["festive", 14, 0, 1, 1],
  panda: ["festive", 15, 0, 1, 1],
  yinYang: ["festive", 16, 0, 1, 1],
  pumpkin: ["festive", 17, 0, 1, 1],
  pumpkin2: ["festive", 18, 0, 1, 1],
  pumpkin3: ["festive", 19, 0, 1, 1],
  giantXmasTree: ["festive", 4, 0, 3, 3, true],
  greenhouse: ["farm", 9, 7, 3, 4],
  barn: ["farm", 6, 7, 3, 4],
  cabbage: ["farm", 6, 4, 1, 1],
  tomato: ["farm", 8, 3, 1, 1],
  corn: ["farm", 8, 2, 1, 1],
  carrot: ["farm", 8, 0, 1, 1],
  turnip: ["farm", 8, 1, 1, 1],
  wheat: ["farm", 6, 5, 1, 1],
  seedling: ["farm", 7, 6, 1, 1],
  wateringCan: ["farm", 0, 7, 1, 1],
  hayBale: ["farm", 0, 8, 1, 1],
  // Kenney's Tiny Town, RPG Urban Pack and Tiny Dungeon (CC0).
  // The tall trees two tiles high, crown over trunk (the user, 2026-11-17: "这种树是不是也是没下好的" - one
  // tile of each was cut, the top or the bottom); the small ones whole in one.
  townPine: ["town", 4, 0, 1, 2], townAutumnPine: ["town", 3, 0, 1, 2], townBush: ["town", 5, 0, 1, 1], townTree: ["town", 4, 2, 1, 1],
  townAutumnTree: ["town", 3, 2, 1, 1], townSmallTree: ["town", 4, 2, 1, 1], townMushrooms: ["town", 5, 2, 1, 1],
  townSprout: ["town", 5, 1, 1, 1], beehive: ["town", 10, 7, 1, 1], sign: ["town", 11, 6, 1, 1], log: ["town", 10, 8, 1, 1],
  pot: ["town", 11, 8, 1, 1], target: ["town", 11, 7, 1, 1], uBench: ["urban", 0, 10, 1, 1], parkBench: ["urban", 3, 14, 1, 1],
  uTrash: ["urban", 9, 9, 1, 1], uTrash2: ["urban", 10, 10, 1, 1], uHydrant: ["urban", 8, 10, 1, 1], uMailbox: ["urban", 8, 11, 1, 1],
  planter: ["urban", 6, 10, 1, 1], planter2: ["urban", 7, 10, 1, 1], uTreeSmall: ["urban", 22, 9, 1, 1],
  uTreeSmall2: ["urban", 22, 10, 1, 1], uAutumnSmall: ["urban", 22, 13, 1, 1], uTree: ["urban", 16, 8, 1, 2],
  uAutumnTree: ["urban", 16, 11, 1, 2], barrier: ["urban", 5, 8, 1, 1], dBarrel: ["dungeon", 6, 5, 1, 1],
  parasol: ["city", 34, 14, 1, 1], parasol2: ["city", 35, 14, 1, 1],
};
/* THE LANDS: ground (a few, by chance), its path and street, what grows (and how thick), water (how much). */
const PLAY_BIOMES = {
  meadow: { ground: ["grass", "grass2", "grass2", "grass2"], path: ["dirt", "dirt2"], street: "cobble",
            grows: ["roundTree", "smallTree", "bush", "redFlower", "whiteFlower", "blueFlower", "greenBush", "townTree", "townBush",
                    "townSmallTree", "townSprout", "townMushrooms"], thick: 0.07, water: 0.04,
            tune: "garden", ambience: "birds" },
  autumn: { ground: ["autumn", "autumn2", "autumn2", "dirt"], path: ["dirt", "dirt2"], street: "cobble",
            grows: ["autumnTree", "autumnSmall", "autumnPine", "orangeBush", "brownRock", "townAutumnPine", "townAutumnTree",
                    "uAutumnSmall", "uAutumnTree"], thick: 0.09, water: 0.03,
            tune: "home", ambience: "wind" },
  enchanted: { ground: ["magic", "magic2", "magic2", "grass2"], path: ["cobble", "cobble2"], street: "paving",
               grows: ["darkPine", "darkTree", "mushroom", "mushroom2", "purpleFlower", "crystal", "townMushrooms"], thick: 0.09, water: 0.05,
               tune: "library", ambience: "none" },
  desert: { ground: ["sand", "sand2", "sand2", "rock"], path: ["rock", "rock2"], street: "paving",
            grows: ["cactus", "cactusSmall", "brownRock", "brownRock2", "deadTree"], thick: 0.035, water: 0.0,
            tune: "station", ambience: "wind" },
  seaside: { ground: ["sand", "sand2", "grass2", "grass2"], path: ["bridge"], street: "paving",
             grows: ["smallTree", "seaRock", "greyRock", "greenBush"], thick: 0.03, water: 0.42,
             tune: "cafe", ambience: "water" },
  forest: { ground: ["grass2", "grass", "grass", "dirt2"], path: ["dirt", "dirt2"], street: "cobble",
            grows: ["pine", "darkPine", "darkTree", "smallPine", "roundTree", "mushroom", "bush", "townPine", "uTree", "townTree"],
            thick: 0.22, water: 0.03,
            tune: "study", ambience: "birds" },
  highland: { ground: ["rock", "rock2", "grass2", "grass2"], path: ["cobble", "cobble2"], street: "paving",
              grows: ["greyRock", "greyRock2", "mossRock", "darkPine", "smallPine"], thick: 0.08, water: 0.02,
              tune: "library", ambience: "wind" },
  snow: { ground: ["rock2", "rock", "rock2", "rock2"], path: ["cobble"], street: "paving",
          grows: ["darkPine", "pine", "smallPine", "greyRock"], thick: 0.08, water: 0.03, wash: [255, 255, 255, 0.38],
          tune: "snow", ambience: "wind" },
  city: { ground: ["pavement", "pavement2", "cityGrass", "cityGrass2"], path: ["asphalt"], street: "asphalt",
          grows: ["cityTree", "cityTree2", "hydrant", "bin", "mailbox", "uTreeSmall", "uTreeSmall2", "uTrash", "uHydrant", "uMailbox",
                  "planter", "uTree"], thick: 0.04, water: 0.0,
          tune: "city", ambience: "crowd" },
  farmland: { ground: ["grass", "grass2", "field", "field"], path: ["dirt", "dirt2"], street: "dirt",
              grows: ["berryBush", "orangeFruit", "flowerBush", "fence", "fence2", "beehive", "log", "townSprout", "pot", "sign"],
              thick: 0.1, water: 0.02,
              tune: "garden", ambience: "birds" },
  cavern: { ground: ["caveFloor", "caveFloor2", "caveGrey", "caveGrey"], path: ["caveSand"], street: "caveSand",
            grows: ["caveRock", "caveRock2", "caveRock3", "ore", "ore2", "ore3", "caveShroom"], thick: 0.1, water: 0.05,
            tune: "cavern", ambience: "water" },
  // PINK AND WHITE (the user, 2026-11-21: "玩具城（粉色，白色主题）"): pink ground and white, white paving, pink trees,
  // sweets, toys, a white fence.
  toytown: { square: "toyWhite", ground: ["toyPink", "toyPink2", "toyWhite", "toyPink"], path: ["toyWhitePath"], street: "toyWhiteStone",
             grows: ["pinkTree", "pinkTree", "lollipop", "candyCane", "cupcake", "toyBlocks", "teddyBear", "toySoldier",
                     "whiteFence", "balloons", "pinkHeart", "whiteFlower"], thick: 0.1, water: 0.02,
             wash: [255, 200, 225, 0.06], tune: "garden", ambience: "birds" },
  // CASTLES AND TOWERS (2026-11-21, "中世纪风"): green ground and cobbles, banners, a well, hay, the training yard.
  castle: { square: "cobble2", ground: ["grass2", "grass", "cobble2", "grass2"], path: ["cobble", "cobble2"], street: "cobble",
            grows: ["bannerPole", "haystack", "stoneWell", "trainingDummy", "weaponRack", "knightStatue", "greyRock",
                    "darkPine", "townTree", "bush", "log", "horse"], thick: 0.08, water: 0.03, tune: "library", ambience: "wind" },
  // OLD CHINA (2026-11-21, "木质建筑/中式庭院/竹林"): grass and flagstones, bamboo, willows, stone lanterns, scholars' rocks.
  chinese: { square: "flagstone", ground: ["grass2", "grass", "flagstone2", "grass2"], path: ["flagstone"], street: "flagstone",
             grows: ["bamboo", "bamboo", "bambooGrove", "willow", "plumTree", "stoneLantern", "scholarRock", "bonsai",
                     "blossom", "pine", "panda", "lantern"], thick: 0.14, water: 0.06, tune: "garden", ambience: "birds" },
  // THE ABANDONED CITY (the user, 2026-11-21: "废弃都市主题"): cracked paving and old asphalt, dead weeds through it, rusted
  // fences, crates, a car left where it stopped, dead trees, broken columns; a dusty wash.
  wasteland: { square: "cracked2", ground: ["cracked", "pavement2", "cracked2", "dirt2"], path: ["asphalt"], street: "asphalt",
               grows: ["deadWeed", "deadWeed2", "deadTree", "brokenPillar", "greyRock", "brownRock", "crate", "uTrash",
                       "ironFence", "hauntedVine", "toyCar", "bush"], thick: 0.1, water: 0.02, wash: [110, 95, 70, 0.12],
               tune: "cavern", ambience: "wind" },
  underwater: { ground: ["sand", "sand2", "sand2", "seaRockGround"], path: ["paving"], street: "paving",
                grows: ["clownfish", "butterflyfish2", "yellowTang", "blueTang", "moorishIdol", "angelfish", "parrotfish",
                        "wrasse", "koi", "shark", "dolphin", "turtle", "coral", "anemone", "seaweed", "jellyfish", "bubbles",
                        "seaRock", "orca"], thick: 0.1, water: 0.0, wash: [30, 110, 200, 0.32], void: "voidSea",
                tune: "study", ambience: "water" },
  skycity: { ground: ["cloud", "cloud2", "cloud", "cloud2"], path: ["paving"], street: "paving",
             grows: ["whiteFlower", "blueFlower", "townTree", "pennant", "statue", "sparkle", "eagle"], thick: 0.06, water: 0.0,
             void: "voidSky", tune: "screening", ambience: "none" },
  space: { ground: ["rock2", "rock", "rock2", "caveGrey"], path: ["asphalt"], street: "asphalt",
           grows: ["sparkle", "greyRock", "greyRock2", "crystal", "ore", "robot1", "robot2", "robot3", "wisp"], thick: 0.06,
           water: 0.0, wash: [20, 20, 50, 0.3], void: "voidSpace", tune: "cavern", ambience: "none" },
  scifi: { ground: ["pavement", "pavement2", "pavement", "asphalt"], path: ["asphalt"], street: "asphalt",
           grows: ["robot1", "robot2", "robot3", "wisp", "uTrash", "uHydrant", "planter", "uTreeSmall"], thick: 0.06, water: 0.0,
           wash: [60, 160, 220, 0.12], tune: "city", ambience: "crowd" },
  zoo: { ground: ["grass", "grass2", "grass", "dirt"], path: ["dirt", "dirt2"], street: "cobble",
         grows: ["lion", "tiger", "elephant", "giraffe", "zebra", "bear", "polarBear", "gorilla", "monkey", "rhino", "hippo",
                 "camel", "croc", "turtle", "owl", "fence", "fence2", "townTree", "bush"], thick: 0.1, water: 0.04,
         tune: "station", ambience: "birds" },
  primeval: { ground: ["grass2", "grass2", "dirt2", "grass2"], path: ["dirt", "dirt2"], street: "dirt",
              grows: ["gloomTree", "gloomTree2", "gloomTree3", "gloomTree4", "gloomTree5", "gloomTree8", "darkTree", "darkPine",
                      "pine", "fern", "tallFern", "hauntedVine", "mossRock2", "mossRock3", "mossRock", "townMushrooms", "greenBush",
                      "goldBush", "paleBush", "owl", "deer", "bear", "gloomTree6", "gloomTree7", "fern", "tallFern"],
              thick: 0.3, dense: true, water: 0.05, wash: [10, 60, 30, 0.22],
              tune: "garden", ambience: "birds" },
  graveyard: { ground: ["grass2", "dirt2", "grass2", "cracked2"], path: ["dirt", "dirt2"], street: "cobble",
               grows: ["graveBlock", "graveBlock2", "graveBlock3", "graveBlock4", "graveSquare", "graveSquare2", "graveTall",
                       "runeStone", "greyStone3", "hauntedCross", "hauntedTree", "hauntedTree2", "gloomTree5", "gloomTree7",
                       "wreath", "wreath2", "graveCandles", "graveCandle", "redCandle", "fern", "mossRock2", "hauntedMist"], thick: 0.11, water: 0.0, wash: [60, 40, 90, 0.3], tune: "cavern", ambience: "wind" },
  christmas: { ground: ["snow", "snow2", "snow", "snow2"], path: ["cobble", "cobble2"], street: "cobble",
               grows: ["xmasTree", "xmasTree2", "pine", "darkPine", "present", "present2", "present3", "present4", "reindeer",
                       "campfire", "townPine"], thick: 0.08, water: 0.0, tune: "home", ambience: "wind" },
  newyear: { ground: ["grass", "grass2", "grass", "paving"], path: ["paving"], street: "paving",
             grows: ["lantern", "lantern", "lanternString", "firecrackers", "fuSign", "redEnvelope", "plumTree", "blossom",
                     "goldIngot", "scroll", "peach", "panda", "redFlower", "townTree", "firework"], thick: 0.08, water: 0.03, wash: [230, 60, 50, 0.06], tune: "town", ambience: "crowd" },
  halloween: { ground: ["grass2", "dirt", "grass2", "dirt2"], path: ["dirt", "dirt2"], street: "cobble",
               grows: ["jackOLantern", "jackOLantern", "pumpkin", "pumpkin2", "graveCandle", "redCandle", "hauntedTree",
                       "gloomTree6", "deadTree", "graveTall", "townAutumnTree", "wreath3"], thick: 0.1, water: 0.0, wash: [120, 60, 20, 0.18], tune: "cavern",
               ambience: "wind" },
  valentine: { ground: ["grass", "grass", "grass2", "grass"], path: ["paving"], street: "paving",
               grows: ["redHeart", "pinkHeart", "rose", "roseVine", "loveLetter", "bow", "redFlower", "whiteFlower", "flowerBush",
                       "balloons", "bench", "townTree"],
               thick: 0.09, water: 0.04, wash: [255, 120, 170, 0.12], tune: "garden", ambience: "birds" },
  funfair: { ground: ["paving", "cobble", "paving", "grass"], path: ["paving"], street: "paving",
             grows: ["balloons", "bunting", "queueRail", "bench", "streetLamp", "redFlower", "planter", "uTrash", "flowerBush"], thick: 0.06,
             water: 0.0, tune: "city", ambience: "crowd" },
  botanical: { ground: ["grass", "grass2", "grass", "grass2"], path: ["dirt", "dirt2"], street: "cobble",
               grows: ["sunflower", "cabbage", "tomato", "corn", "carrot", "turnip", "seedling", "flowerBush", "redFlower",
                       "whiteFlower", "blueFlower", "fruitTree", "roundTree", "planter", "pot", "wateringCan"], thick: 0.12,
               water: 0.05, tune: "garden", ambience: "birds" },
  ruins: { ground: ["sand", "cracked", "sand2", "cracked2"], path: ["cobble", "cobble2"], street: "paving",
           grows: ["pillar", "brokenPillar", "greyPillar", "statue", "deadTree", "greyRock", "mossRock", "brownRock", "cactusSmall"],
           thick: 0.08, water: 0.0, tune: "library", ambience: "wind" },
  lakeside: { ground: ["grass", "grass2", "grass2", "grass2"], path: ["dirt", "dirt2"], street: "bridge",
              grows: ["roundTree", "smallTree", "greenBush", "whiteFlower", "blueFlower"], thick: 0.06, water: 0.22,
              tune: "garden", ambience: "water" },
};
/* THE LIGHT: multiplied by (r, g, b), then washed over (r, g, b, a). */
const PLAY_PALETTES = {
  day: [[255, 255, 255], [0, 0, 0, 0]], dawn: [[255, 226, 214], [255, 170, 150, 0.1]],
  dusk: [[255, 196, 160], [120, 60, 120, 0.12]], night: [[120, 140, 210], [10, 20, 60, 0.22]],
  spring: [[240, 255, 240], [255, 210, 230, 0.1]], summer: [[255, 250, 220], [255, 230, 120, 0.08]],
  autumn: [[255, 222, 180], [200, 110, 40, 0.08]], winter: [[220, 236, 255], [235, 245, 255, 0.18]],
  pastel: [[255, 255, 255], [255, 240, 250, 0.28]], sepia: [[240, 214, 170], [110, 80, 40, 0.12]],
  misty: [[225, 230, 235], [230, 235, 240, 0.3]],
};
/* A LAND THAT STAYS, LOOKING AS ITS LAST STRETCH FELT (the user, 2026-12-02: "地形不换，但这块地的天气、季节、光线随每段时间
   的心情变化"; agent/playmuse.py read_sky - region.mood_look): the stretch's light in place of the land's own, and its
   season's tint half over it - the land, its places and its things as they are. */
function playPaletteOf(region, given) {
  const look = given || (region && (region.latest_look || region.mood_look)) || {};
  const base = PLAY_PALETTES[look.light] || PLAY_PALETTES[region && region.palette] || PLAY_PALETTES.day;
  const season = PLAY_PALETTES[look.season];
  if (!season || look.season === (region && region.palette)) return base;
  const tint = base[0].map((v, k) => v * (255 + season[0][k]) / 510);
  const wash = base[1][3] >= season[1][3] * 0.5 ? base[1] : [...season[1].slice(0, 3), season[1][3] * 0.5];
  return [tint, wash];
}
/* EACH PLACE IN THE LOOK OF ITS OWN DAYS (the user, 2026-12-03: "心情是不同地的景色不同" - "可以"): a land's stretches
   (region.mood_looks, agent/playworld.py _mood_looks), each place lit by the stretch its days fall in - the nearest
   stretch when they fall in none - kept as the land's spots; the land's last stretch kept apart (latest_look). */
function playStretchLookOf(looks, lived) {
  const day = (text) => Date.parse(`${String(text || "").slice(0, 10)}T00:00:00Z`);
  const mid = (day(lived[0]) + day(lived[1] || lived[0])) / 2;
  if (!Number.isFinite(mid)) return null;
  let best = null, bestD = Infinity;
  for (const one of looks) {
    const a = day(one.since), b = day(one.until);
    if (!Number.isFinite(a) || !Number.isFinite(b) || !one.sky) continue;
    const d = mid < a ? a - mid : mid >= b ? mid - b + 1 : 0;
    if (d < bestD) { best = one.sky; bestD = d; }
  }
  return best;
}
function playStretchSpotsLay(world, zones) {
  for (const z of zones) {
    const region = z.region;
    if (!region.latest_look && region.mood_look) region.latest_look = region.mood_look;
    const looks = region.mood_looks;
    if (!looks || !looks.length) continue;
    const lived = playLivedOf(world, z.zone);
    const look = lived && playStretchLookOf(looks, lived);
    if (!look) continue;
    (region.spots = region.spots || []).push({ x: (z.rect[0] + z.rect[2]) / 2, y: (z.rect[1] + z.rect[3]) / 2, look });
  }
}
/* THE NEAREST THREE PLACES' LIGHT, BLENDED BY HOW NEAR (a stretch's look runs into the next across the ground between
   them); a land with no place of known days - its last stretch's, as before. */
function playPaletteAt(region, x, y) {
  const spots = region && region.spots;
  if (!spots || !spots.length) return playPaletteOf(region);
  const near = [];
  for (const spot of spots) {
    const d = Math.hypot(spot.x - x, spot.y - y);
    if (near.length < 3) { near.push([d, spot]); near.sort((p, q) => p[0] - q[0]); } else if (d < near[2][0]) {
      near[2] = [d, spot]; near.sort((p, q) => p[0] - q[0]);
    }
  }
  const tint = [0, 0, 0], wash = [0, 0, 0, 0];
  let whole = 0;
  for (const [d, spot] of near) {
    const w = 1 / ((d + 6) * (d + 6));
    const p = spot.palette || (spot.palette = playPaletteOf(region, spot.look));
    for (let k = 0; k < 3; k += 1) tint[k] += p[0][k] * w;
    for (let k = 0; k < 4; k += 1) wash[k] += p[1][k] * w;
    whole += w;
  }
  return [tint.map((v) => v / whole), wash.map((v) => v / whole)];
}
/* THE LOOK WHERE THE WALKER IS - its sky's leaning, what drifts, its lamps, its music: the nearest place's stretch,
   else the land's last. */
function playLookAt(region, x, y) {
  const spots = region && region.spots;
  if (!spots || !spots.length) return region ? (region.latest_look || region.mood_look) : null;
  let best = spots[0], bestD = Infinity;
  for (const spot of spots) {
    const d = Math.hypot(spot.x - x, spot.y - y);
    if (d < bestD) { best = spot; bestD = d; }
  }
  return best.look;
}
/* What the walls are made of: the tile set's columns moved over to the next material. */
const PLAY_ARCH_SHIFT = { sandstone: 0, stone: 7, marble: 14, timber: 21 };
const PLAY_WALL_PIECES = new Set(["wallTL", "wallT", "wallTR", "wallSide", "faceHi", "faceLo", "wallBL", "wallBR",
                                  "outHiL", "outHiR", "outLoL", "outLoR", "doorL", "doorR"]);
/* What stands beside its roads, by theme. */
const PLAY_THEMES = {
  scholar: ["lamp", "bench", "scroll", "signpost", "parkBench"], maker: ["barrel", "crate", "anvil", "barrel2", "log", "dBarrel"],
  traveller: ["signpost", "signpost2", "rail", "barrel", "sign", "log"], carer: ["redFlower", "whiteFlower", "blueFlower", "flowerBush", "planter"],
  performer: ["torch", "pennant", "shield", "lamp"], athlete: ["fence", "fence2", "pennant", "bench", "target"],
  dreamer: ["crystal", "mushroom", "purpleFlower", "lamp"], explorer: ["brownRock", "deadTree", "signpost", "rail"],
  merchant: ["crate", "barrel", "gold", "barrel2", "planter2", "dBarrel"], quiet: ["bush", "bench", "greenBush", "parkBench"],
};
/* THE LANDMARK in a region's middle: [what, x, y] from the square's middle. */
const PLAY_LANDMARKS = {
  fountain: [["fountain", -1, -1], ["bench", -3, 2], ["bench", 3, 2], ["lamp", -3, -2], ["lamp", 3, -2]],
  statue: [["statue", 0, -1], ["redFlower", -1, 1], ["redFlower", 1, 1], ["lamp", -2, 0], ["lamp", 2, 0]],
  great_tree: [["roundTree", 0, 0], ["roundTree", -1, 0], ["roundTree", 1, 0], ["darkTree", 0, -1], ["darkTree", -1, -1],
               ["darkTree", 1, -1], ["whiteFlower", -2, 1], ["whiteFlower", 2, 1], ["bench", 0, 2]],
  camp: [["tentGreen", -3, -2], ["tentWhite", 2, -2], ["campfire", 0, 0], ["barrel", -2, 1], ["crate", 2, 1]],
  station: [["rail", -4, 0], ["rail", -3, 0], ["rail", -2, 0], ["rail", -1, 0], ["rail", 0, 0], ["rail", 1, 0], ["rail", 2, 0],
            ["rail", 3, 0], ["rail", 4, 0], ["bench", -2, 2], ["bench", 2, 2], ["lamp", 0, 2], ["signpost", 4, -2]],
  stones: [["greyRock", 0, -2], ["greyRock2", 2, -1], ["greyRock", 2, 1], ["greyRock2", 0, 2], ["greyRock", -2, 1],
           ["greyRock2", -2, -1], ["crystal", 0, 0]],
  pond: [["pondBig", -1, -1], ["blueFlower", -3, 0], ["whiteFlower", 3, 0], ["bench", 0, 3]],
  market: [["stall", -3, -1], ["parasol", -3, -2], ["stall2", -1, -1], ["parasol2", -1, -2], ["stall", 1, -1], ["parasol", 1, -2],
           ["stall2", 3, -1], ["parasol2", 3, -2], ["crate", -2, 2], ["barrel", 2, 2], ["gold", 0, 2]],
  crystals: [["crystal", 0, 0], ["ore", -1, -1], ["ore2", 1, -1], ["ore3", -1, 1], ["crystal", 1, 1], ["caveRock", -2, 0],
             ["caveRock2", 2, 0]],
  // A giant pet (the user: "巨大猫猫狗狗"), a rocket on its pad, the ruins of something old.
  mausoleum: [["mausoleum", -2, -4], ["angelStatue", -7, -4], ["skullStatue", 3, -4], ["hauntedStone", -4, 1],
              ["hauntedCross", 3, 1], ["candle", -1, 1], ["candle", 2, 1]],
  fair: [["ferrisWheel", -9, -6], ["carousel", -3, -5], ["circusTent", 2, -5], ["ticketBooth", -1, 0], ["iceCreamStand", 3, 0],
         ["hotDogStand", -6, 0], ["balloons", 6, -1], ["queueRail", -3, 1], ["queueRail", -2, 1]],
  greenhouse: [["greenhouse", -1, -4], ["sunflower", -3, -1], ["sunflower", 3, -1], ["planter", -3, 1], ["planter", 3, 1]],
  christmas_tree: [["giantXmasTree", -1, -3], ["present", -2, 1], ["present2", 2, 1], ["present3", 0, 1], ["reindeer", 3, -1],
                   ["sleigh", -5, -1]],
  lantern_gate: [["coupletDoor", -1, -3], ["lanternString", -4, -4], ["lanternString", 2, -4], ["lionHead", -5, -1],
                 ["plumTree", 3, -2], ["firecrackers", -2, 0], ["fuSign", 1, 0], ["firework", -1, -6], ["redEnvelope", 2, 0]],
  giant_heart: [["heartArch", -1, -4], ["giantHeart", -6, -3], ["rose", -3, 1], ["rose", 3, 1], ["bench", -1, 1],
                ["balloons", 4, -1], ["lovePotion", 2, 1], ["loveLetter", -2, 1]],
  skyline: [["towerTall", -7, -8], ["towerGlass", -3, -7], ["towerBrick", 0, -6], ["towerGlass", 3, -7], ["towerTall", 6, -8],
            ["uTree", -5, -1], ["uTree", 5, -1], ["uTreeSmall", -1, -1], ["planter", 2, -1], ["bench", -2, 1],
            ["streetLamp", -5, 1], ["streetLamp", 5, 1]],
  giant_pet: [["giantCat", -4, -2], ["giantDog", 1, -2], ["bench", -1, 2], ["redFlower", -3, 2], ["whiteFlower", 3, 2]],
  rocket: [["ship2", -1, -2], ["barrier", -3, 1], ["barrier", 2, 1], ["streetLamp", -3, -1], ["streetLamp", 3, -1]],
  ancient_ruins: [["pillar", -4, -3], ["brokenPillar", -2, -3], ["pillar", 2, -3], ["brokenPillar", 4, -3], ["statue", 0, -2],
                  ["greyRock", -3, 1], ["mossRock", 3, 1]],
  // Three themes more (2026-11-21): a castle's gate between its towers; a candy garden; a Chinese garden.
  castle_keep: [["castleTower", -7, -5], ["castleWall", -5, -3], ["castleGate", -2, -4], ["castleWall", 1, -3],
                ["castleTower", 3, -5], ["bannerPole", -3, 0], ["bannerPole", 2, 0], ["knightStatue", -6, 0], ["knightStatue", 5, 0]],
  candy_garden: [["pinkTree", -6, -3], ["lollipop", -3, -2], ["candyCane", -1, -2], ["lollipop", 1, -2], ["pinkTree", 3, -3],
                 ["teddyBear", -2, 0], ["toyBlocks", 0, 0], ["cupcake", 2, 0], ["whiteFence", -4, 1], ["whiteFence", 4, 1]],
  chinese_garden: [["pagoda", -7, -5], ["moonGate", -3, -3], ["pavilion", 2, -3], ["willow", 6, -4], ["scholarRock", -4, 0],
                   ["stoneLantern", 1, 0], ["bambooGrove", 5, 0], ["bonsai", -1, 1]],
  // The abandoned city's: its towers left standing among broken columns, a dead tree, a car where it stopped.
  broken_skyline: [["towerTall", -7, -6], ["towerBrick", -3, -5], ["towerGlass", 2, -6], ["brokenPillar", -5, 0],
                   ["deadTree", 5, -2], ["toyCar", -1, 1], ["ironFence", 3, 1], ["hauntedVine", -2, -1]],
};
/* HOW FAR TWO LANDS' LIGHT MIXES EACH SIDE OF THEIR BORDER (the user, 2026-11-24: "这个地块交界处的混乱要改掉"): their
   light only, a tile or two either side - the ground itself is one land's or the other's (playLaySteps). It was 20: a
   wash of one land laid half way over the other's ground ten tiles deep, the tiles there looking half seen through. */
const PLAY_SPAN = 5, PLAY_BAND = 14, PLAY_BLEND = 4;
/* A DOOR TWO TILES WIDE (the user, 2026-11-17: "你现在房间的门都太小了，弄大点") - agent/playworld.py DOOR_W the same. */
const PLAY_DOOR_W = 2;
/* WHAT MAKES A SOUND of what stands about (play.js playHeard): a fire, water, a crowd; a tree, one in a few, a bird. */
const PLAY_SCENERY_SOUND = { campfire: "fire", fountain: "water", pondBig: "water", stall: "crowd", stall2: "crowd" };
const PLAY_BIRD_TREES = new Set(["roundTree", "smallTree", "autumnTree", "autumnSmall", "darkTree", "pine", "autumnPine",
                                 "darkPine", "fruitTree", "cityTree", "cityTree2"]);
/* WALKED THROUGH, NOT AROUND: what is small enough to step over (the user, 2026-11-17: "刚刚走的时候卡住了"). */
/* BUSHES, WALKED THROUGH (the user, 2026-11-17: "那些灌木丛，能不能变成我走过会有触碰的感觉（并且有音效）"): not in the
   way - each rustles as it is touched (play.js), drawn apart from its block so it can sway. */
const PLAY_RUSTLE = new Set(["bush", "greenBush", "orangeBush", "berryBush", "flowerBush", "orangeFruit"]);
/* How many of the things that would stand in the way by the roads and over the lived land are left out (play-regions.js
   claim; the user, 2026-11-23: "要少点block move的东西"). */
const PLAY_FEWER_IN_WAY = 0.5;
const PLAY_UNDERFOOT = new Set([...PLAY_RUSTLE, "fern", "tallFern", "goldBush", "paleBush", "seaweed", "townMushrooms", "townSprout", "fish1", "fish2", "fish3", "fish4", "smallFish",
                                "sparkle", "wisp", "blueFlower", "redFlower", "purpleFlower", "whiteFlower", "mushroom", "mushroom2",
                                "caveShroom", "ore", "ore2", "ore3", "crystal", "gold", "scroll", "rail", "campfire", "parasol",
                                "parasol2"]);
/* WALKED THROUGH, THOUGH THEY STAND UP (the user, 2026-11-24: "你现在挡路体积的东西太多了，你的灯什么可以变成不挡路"): every
   light (lamps, gas lamps, torches, braziers, stone lanterns, candles, lanterns, strings of lanterns - a room's lamp
   too) and the small things by a road (benches, bins, hydrants, planters, signs, pennants, banner poles) - drawn as
   before, never in the way. They are
   not stepped over (PLAY_UNDERFOOT): they grow as often and as far apart as before. Trees, rocks, barrels, crates,
   fences, statues, buildings and the rooms' furniture still stand in the way. */
const PLAY_WALK_THROUGH = new Set(["lamp", "streetLamp", "gasLamp", "torch", "torchPost", "brazier", "stoneLantern", "candle", "lantern",
                                   "lanternString", "bench", "parkBench", "bin", "hydrant", "planter", "planter2", "signpost",
                                   "signpost2", "sign", "pennant", "bannerPole"]);

/* A number in [0, 1) from a place - the same each time. */
function playHash(x, y, salt = 0) {
  let n = (x * 374761393 + y * 668265263 + salt * 1442695041) | 0;
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
}
/* Smooth noise: a hash at every eighth tile, blended between - lakes and coasts, not speckles. */
function playNoise(x, y, salt, step = 8) {
  const gx = Math.floor(x / step), gy = Math.floor(y / step), fx = x / step - gx, fy = y / step - gy;
  const s = (t) => t * t * (3 - 2 * t);
  const a = playHash(gx, gy, salt), b = playHash(gx + 1, gy, salt), c = playHash(gx, gy + 1, salt), d = playHash(gx + 1, gy + 1, salt);
  return (a + (b - a) * s(fx)) + ((c + (d - c) * s(fx)) - (a + (b - a) * s(fx))) * s(fy);
}

/* NO STILL ANIMALS IN THE FIELDS (the user, 2026-11-18: "所以这里这么多动物只是固定的吗"; "要是动画item放上去不动，那你还是别放
   会动的item"; "围栏里的狮虎和海底的鱼 ... 这些不要移除"; "这些你可以把它们变成动的画"): the pets and the animals of the
   fields and woods - cats, dogs, rabbits, squirrels, hens, cows, sheep, goats, deer, owls, eagles - where a land lays
   one it lives: it walks about there (play-act.js playResidents), never a still picture. A zoo's beasts in their pens,
   the sea's fish, the statues, the robots, a wisp stay as they were. */
const PLAY_ANIMALS_A_BLOCK = 2;                 // a land's own animals in a block (PLAY_CHUNK x PLAY_CHUNK tiles), at most
const PLAY_FIELD_ANIMALS = new Set(["cat", "dog", "rabbit", "squirrel", "chicken", "cow", "sheep", "goat", "deer", "owl", "eagle"]);
function playAlive(name) {
  return PLAY_FIELD_ANIMALS.has(name);
}
function playRegionRect(region) {
  // A great project's district over several region cells (agent/playregions.py spread_of): theirs and the bands between.
  const half = Math.floor(PLAY_SPAN / 2), [sx, sy] = region.spread || [1, 1];
  return [region.ox - half * PLAY_CELL[0], region.oy - half * PLAY_CELL[1],
          region.ox + (half + 1) * PLAY_CELL[0] + (sx - 1) * (PLAY_SPAN * PLAY_CELL[0] + PLAY_BAND),
          region.oy + (half + 1) * PLAY_CELL[1] + (sy - 1) * (PLAY_SPAN * PLAY_CELL[1] + PLAY_BAND)];
}
function playRectDistance(rect, x, y) {
  const dx = Math.max(rect[0] - x, 0, x - (rect[2] - 1)), dy = Math.max(rect[1] - y, 0, y - (rect[3] - 1));
  return Math.hypot(dx, dy);
}
function playRegions(world) {
  const regions = (world.regions && world.regions.length) ? world.regions
    : [{ id: "r1", starter: true, name: "Starting Village", ox: 0, oy: 0, biome: "meadow", layout: "village", palette: "day",
         architecture: "sandstone", theme: "quiet", landmark: "" }];
  return regions.map((one) => ({ ...one, rect: playRegionRect(one), land: PLAY_BIOMES[one.biome] || PLAY_BIOMES.meadow }));
}

/* THE WORLD LAID A BLOCK AT A TIME, ONLY WHERE THE WALKER IS (the user, 2026-11-17: "出于优化需要，你不要一次性load整个
   世界，用户走到哪里load附近的内容就行了"). What the world is - its regions, rooms, things, landmarks, the roads between -
   is a small index made once; its tiles are worked out a block of 32 by 32 at a time, when that block is first drawn or
   walked near, and the longest unvisited let go of. Every tile is decided by where it is and the world's index alone -
   never by which block was laid first - so a world is the same however it is walked: what grows stands where a hash
   says, and where none nearer has a stronger claim (a solid thing alone, so there is always a way round it). */
const PLAY_LAY_MARGIN = 4;                // tiles worked round a block, for what depends on its neighbours
const PLAY_LAID_MOST = 96;                // blocks kept laid

/* PATHS, NOT A GRID; DARK WHERE NOTHING IS (the user, 2026-11-17: "你不要这种网状的，你找一下过山车大亨等游戏大家的layout
   设计"; "也看看比如冒险岛的场景layout设计"; "整体地图要像英雄无敌的战争迷雾一样，没有生成的地方就是黑的").

   As a theme park's: each region has a heart - its landmark, or the village's home - and every place is joined to the
   rest by a path that finds its own way round the buildings, winding as the region's layout has it, sharing a path
   already there where it can; the paths make a tree, one more joining it into a loop so few ways end. As a town's hub:
   each region joined to the one it was opened from, heart to heart. Land only round what is there - the places, the
   paths, the landmarks - its edge wavering; past it, dark. Islands: a little land round each place, water between,
   the paths over it as boardwalks. Worked out once for the world (a few routes); the tiles are laid block by block. */
const PLAY_WOBBLE = { grid: 0, village: 2.2, scattered: 3.4, plaza: 1.2, river: 1.6, islands: 1.4 };
const PLAY_LAND_MOST = 44;                 // how far the land and its sea may reach from what is there

/* The way from one tile to another, round what stands in the way: cheapest by its tiles' costs (A*). */
const PLAY_ROAD_BESIDE = 4;     // the cost of a tile beside a road, not on it: a way kept on it, or off it by a tile
/* THE WAYS FOUND BEFORE, USED AGAIN (the user, 2026-11-20: "4个都做" - the layout reused): the same world laid again
   asks the same routes in the same order; each is kept by what it was asked (its ends, its bends, its salt, how much
   was laid when it was asked) and given back, not searched again. Kept with the world's mark in the page's store
   (play.js playRouteMemoReady); another world, or another drawing of it, has another mark. */
let playRouteMemo = null;
function playRoute(blocked, from, to, wobble, salt, paths) {
  const memo = playRouteMemo;
  const key = memo ? `${from[0]},${from[1]}>${to[0]},${to[1]}|${wobble}|${salt}|${blocked && blocked.size}|${paths ? paths.size : -1}` : "";
  if (memo && memo.routes.has(key)) return memo.routes.get(key).map((one) => one.slice());
  const found = playRouteFind(blocked, from, to, wobble, salt, paths);
  if (memo) { memo.routes.set(key, found.map((one) => one.slice())); memo.added += 1; }
  return found;
}
function playRouteFind(blocked, from, to, wobble, salt, paths) {
  // FAST (2026-11-18: one route took 15.8 s of a 17 s layout): what is in the way and what each step costs read once
  // into arrays over the route's box; each tile expanded once; a goal walled in ends the search when the box is done.
  const pad = 14;
  const minX = Math.min(from[0], to[0]) - pad, minY = Math.min(from[1], to[1]) - pad;
  const W = Math.abs(from[0] - to[0]) + 2 * pad + 1, H = Math.abs(from[1] - to[1]) + 2 * pad + 1;
  const index = (x, y) => (x - minX) + (y - minY) * W;
  const N = W * H;
  const cost = new Float32Array(N), wall = new Uint8Array(N);
  for (let y = 0; y < H; y += 1) {
    for (let x = 0; x < W; x += 1) {
      const key = `${minX + x},${minY + y}`, i = x + y * W;
      wall[i] = blocked.has(key) ? 1 : 0;
      // ONE ROAD OR TWO, NEVER TWO GLUED (the user, 2026-11-20: "路都黏在一块了 ... 几条路放一起就和一条路一样"): a road
      // there is taken (cheap); the tiles just beside one cost more (PLAY_ROAD_BESIDE) - a new way runs on the road or a
      // tile of land away from it, and meets it only to join it.
      cost[i] = paths && paths.has(key) ? 0.35
        : 1 + wobble * playNoise(minX + x, minY + y, salt, 5) + (paths && paths.beside && paths.beside.has(key) ? PLAY_ROAD_BESIDE : 0);
    }
  }
  const goal = index(to[0], to[1]), start = index(from[0], from[1]);
  if (goal >= 0 && goal < N) wall[goal] = 0;
  const g = new Float32Array(N).fill(Infinity), came = new Int32Array(N).fill(-1), done = new Uint8Array(N);
  const heapF = [], heapI = [];
  const push = (f, i) => {
    let n = heapF.length; heapF.push(f); heapI.push(i);
    while (n > 0) { const q = (n - 1) >> 1; if (heapF[q] <= heapF[n]) break; [heapF[q], heapF[n]] = [heapF[n], heapF[q]]; [heapI[q], heapI[n]] = [heapI[n], heapI[q]]; n = q; }
  };
  const pop = () => {
    const top = heapI[0], lastF = heapF.pop(), lastI = heapI.pop();
    if (heapF.length) {
      heapF[0] = lastF; heapI[0] = lastI;
      let n = 0;
      for (;;) {
        const l = 2 * n + 1, r = l + 1; let m = n;
        if (l < heapF.length && heapF[l] < heapF[m]) m = l;
        if (r < heapF.length && heapF[r] < heapF[m]) m = r;
        if (m === n) break;
        [heapF[m], heapF[n]] = [heapF[n], heapF[m]]; [heapI[m], heapI[n]] = [heapI[n], heapI[m]]; n = m;
      }
    }
    return top;
  };
  g[start] = 0;
  push(0, start);
  while (heapF.length) {
    const i = pop();
    if (done[i]) continue;
    done[i] = 1;
    if (i === goal) break;
    const x = i % W, y = (i - x) / W;
    for (let k = 0; k < 4; k += 1) {
      const nx = x + (k === 0 ? 1 : k === 1 ? -1 : 0), ny = y + (k === 2 ? 1 : k === 3 ? -1 : 0);
      if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
      const j = nx + ny * W;
      if (wall[j] || done[j]) continue;
      const gj = g[i] + cost[j];
      if (gj < g[j]) {
        g[j] = gj;
        came[j] = i;
        push(gj + 0.35 * (Math.abs(minX + nx - to[0]) + Math.abs(minY + ny - to[1])), j);
      }
    }
  }
  if (came[goal] < 0 && goal !== start) return [];
  const out = [];
  for (let i = goal; i >= 0; i = came[i]) { out.push([minX + (i % W), minY + Math.floor(i / W)]); if (i === start) break; }
  return out.reverse();
}

/* A LANDMARK WHERE IT BELONGS (agent/playregions.py LANDMARK_LANDS): a skyline in a city, not on a lakeshore - one that
   does not fit its land stands as a fountain. */
const PLAY_LANDMARK_LANDS = { skyline: ["city", "scifi", "space", "skycity"], rocket: ["space", "scifi", "city"],
                              mausoleum: ["graveyard", "halloween", "ruins"], christmas_tree: ["christmas", "snow"],
                              lantern_gate: ["newyear"], giant_heart: ["valentine"], fair: ["funfair", "toytown", "city"],
                              castle_keep: ["castle"], candy_garden: ["toytown"], chinese_garden: ["chinese", "newyear"],
                              broken_skyline: ["wasteland"] };
function playLandmarkOf(region) {
  const lands = PLAY_LANDMARK_LANDS[region.landmark];
  return !lands || lands.includes(region.biome) ? region.landmark : "fountain";
}

/* ONE AREA AT A TIME (the user, 2026-11-18: "一个区域必须传送到下一个区域这样每次都只用加载一个区域的地图"): an area's regions,
   their places and their things - the rest of the world is not laid at all; its gates go to the others. */
function playAreaOf(region) { return (region && region.area) || "a1"; }
function playAreas(world) { return [...new Set((world.regions || []).map(playAreaOf))]; }
function playAreaWorld(world, area) {
  if (!world.regions || playAreas(world).length < 2) return world;
  const regions = world.regions.filter((one) => playAreaOf(one) === area);
  const ids = new Set(regions.map((one) => one.id));
  const zones = world.zones.filter((one) => ids.has(one.region || "r1"));
  const zoneIds = new Set(zones.map((one) => one.id));
  return { ...world, regions, zones, items: world.items.filter((one) => zoneIds.has(one.zone)) };
}

/* ONE ROAD, ONE STUFF FROM END TO END (the user, 2026-11-24: "你这个道路design, 为什么会出现本来黄的，突然黑的这种不协调的道路
   设计" - a straight road two tiles wide went paving, asphalt, paving, asphalt in blocks of a few tiles): a road laid
   without a material of its own (the way between two lands, the road of their life) was painted tile by tile in the
   path of whichever land the ground under it was - and where two lands meet their border winds (playWhoseWinding), so
   the road crossing it flipped from one land's path to the other's and back. What it is made of is decided once, for
   the whole road: its own material if it was made of one, else the way of its own land (the land it was laid for -
   the new land a way between two leads to, the place's a road of their life leads to): a street in a grid, a boardwalk
   round islands, else the land's path (its few pieces, dirt and dirt2, by chance, as before). */
function playRoadPieces(region, material) {
  if (material) return [material];
  const layout = (region && region.layout) || "village", land = (region && region.land) || {};
  if (layout === "grid" && land.street) return [land.street];
  if (layout === "islands") return ["bridge"];
  return Array.isArray(land.path) && land.path.length ? land.path.slice() : ["dirt"];
}
/* WHERE TWO ROADS SHARE A TILE (a crossing, a join, a stretch run together): the wider road's - it goes on whole over
   the narrower, which meets it and ends there; of two as wide, the one laid there first. Never the two by turns. */
function playRoadTileTake(paths, key, road) {
  const had = paths.get(key);
  if (!had) { paths.set(key, road); return true; }
  if ((road.w || 1) > (had.w || 1)) paths.set(key, road);
  return false;
}
function playLay(world, area) {
  world = playAreaWorld(world, area || (typeof play !== "undefined" && play.area) || "a1");
  const regions = playRegions(world);
  const byId = Object.fromEntries(regions.map((one, n) => [one.id, n]));
  const regionOf = (zone) => regions[byId[zone.region]] || regions[0];
  // What stands in the way of a path: every building, every open place (a path comes to its edge).
  const blocked = new Set();
  const zones = world.zones.map((zone) => {
    const region = regionOf(zone);
    let rect, out;
    if (PLAY_OUTDOOR[zone.kind]) {
      const [fx, fy, fw, fh] = playFloorOf(zone);
      rect = [fx - 1, fy - 1, fx + fw + 1, fy + fh + 1];
      out = [fx + Math.floor(fw / 2), fy + fh + 1];
    } else {
      const yb = zone.y + 3 + zone.h;
      rect = [zone.x, zone.y, zone.x + zone.w + 2, yb + 3];
      out = [playDoor(zone)[0], yb + 3];
    }
    // A project's plot is open ground: the roads run across it.
    if (!zone.plot) for (let y = rect[1]; y < rect[3]; y += 1) for (let x = rect[0]; x < rect[2]; x += 1) blocked.add(`${x},${y}`);
    return { zone, region, garden: Boolean(PLAY_OUTDOOR[zone.kind]), door: playDoor(zone)[0], rect, out };
  });
  playStretchSpotsLay(world, zones);               // each place in the look of its own days
  // NO ROAD THROUGH WHAT STANDS IN THE WAY (the user, 2026-11-26: "道路上是不存在挡路的东西的（不能block movement)"): the
  // things standing on a plot's open ground - the roads run across it - are gone round, as a building is.
  const plots = new Set(world.zones.filter((zone) => zone.plot).map((zone) => zone.id));
  for (const item of world.items || []) {
    if (!plots.has(item.zone) || playRoadPassesOver(item)) continue;
    const [iw, ih] = item.kind === "piece" ? [item.w || 1, item.h || 1] : playItemSize(item);
    for (let dy = 0; dy < ih; dy += 1) for (let dx = 0; dx < iw; dx += 1) blocked.add(`${item.x + dx},${item.y + dy}`);
  }
  const landmarks = regions.filter((region) => !region.starter && PLAY_LANDMARKS[region.landmark]).map((region) => {
    const cx = region.ox + Math.floor(PLAY_CELL[0] / 2) - 1, cy = region.oy + Math.floor(PLAY_CELL[1] / 2) - 1;
    return { region, cx, cy, landmark: playLandmarkOf(region), square: [cx - 6, cy - 4, cx + 7, region.oy + PLAY_CELL[1] - 1],
             paving: region.land.square || (region.land.street === "asphalt" ? "pavement" : "paving") };
  });
  // And a landmark's scenery that stands in the way (step 6): gone round too.
  for (const mark of landmarks) {
    for (const [name, dx, dy] of PLAY_LANDMARKS[mark.landmark] || []) {
      const spec = PLAY_SCENERY[name];
      if (!spec || PLAY_UNDERFOOT.has(name) || PLAY_WALK_THROUGH.has(name)) continue;
      for (let ty = 0; ty < spec[4]; ty += 1) for (let tx = 0; tx < spec[3]; tx += 1) {
        if (playTileDrawn(spec, tx, ty)) blocked.add(`${mark.cx + dx + tx},${mark.cy + dy + ty}`);
      }
    }
  }
  // Each region's heart: its landmark's square (just below it), or its first place's door.
  const hearts = regions.map((region) => {
    const mark = landmarks.find((one) => one.region === region);
    if (mark) return [mark.cx, mark.square[3]];
    const first = zones.find((one) => one.region === region);
    return first ? first.out : [region.ox + Math.floor(PLAY_CELL[0] / 2), region.oy + PLAY_CELL[1] - 1];
  });
  const paths = new Map();             // "x,y" -> its road: { region: n, wide, w, material, pieces }
  const planRoads = ((world.transport || {}).roads || []).filter((one) => one && one.from && one.to);
  const planned = new Set(planRoads.flatMap((one) => [byId[one.from], byId[one.to]]).filter((n) => typeof n === "number"));
  const doorways = new Set();
  // ITS WAYS AS DESIGNED (the user, 2026-11-19: "道路的材质，和宽度（允许多格道路），弯曲程度都是设计的一部分"): each
  // as wide as it was made (one to three tiles), of what it was made of.
  const lay = (route, n, wide, material) => {
    const w = wide === true ? 2 : Math.max(1, Math.min(3, Number(wide) || 1));
    // What it is made of, once for the whole road (playRoadPieces) - one record for every tile of it.
    const road = { region: n, wide: w > 1, w, material: material || "",
                   pieces: playRoadPieces(regions[n], material) };
    for (const [x, y] of route) {
      // ON A ROAD ALREADY, NOT WIDENED (the user, 2026-11-20, a jagged strip of earth beside an asphalt road: "这样是怎么
      // 回事"): a way running along a road takes it as it is - its own width laid beside it was that strip; a wider way
      // its stuff over it (playRoadTileTake).
      if (paths.has(`${x},${y}`)) { playRoadTileTake(paths, `${x},${y}`, road); continue; }
      for (let dy = 0; dy < w; dy += 1) {
        for (let dx = 0; dx < w; dx += 1) {
          const key = `${x + dx},${y + dy}`;
          if ((dx || dy) && blocked.has(key)) continue;
          if (playRoadTileTake(paths, key, road)) {
            const bx = x + dx, by = y + dy;                    // its sides, for the next way to keep off (playRoute)
            paths.beside = paths.beside || new Set();
            for (const side of [`${bx + 1},${by}`, `${bx - 1},${by}`, `${bx},${by + 1}`, `${bx},${by - 1}`]) paths.beside.add(side);
          }
        }
      }
    }
  };
  regions.forEach((region, n) => {
    const layout = region.layout || "village";
    const wobble = PLAY_WOBBLE[layout] ?? 2;
    const stops = [{ at: hearts[n], zone: null }, ...zones.filter((one) => one.region === region).map((one) => ({ at: one.out, zone: one.zone }))]
      .filter((one, k, all) => all.findIndex((other) => other.at[0] === one.at[0] && other.at[1] === one.at[1]) === k);
    const nodes = stops.map((one) => one.at);
    // A tree joining them, nearest first (Prim), then one more edge for a loop.
    const inTree = [0], edges = [];
    const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
    while (inTree.length < nodes.length) {
      let best = null;
      for (const a of inTree) for (let b = 0; b < nodes.length; b += 1) {
        if (inTree.includes(b)) continue;
        const d = dist(nodes[a], nodes[b]);
        if (!best || d < best[0]) best = [d, a, b];
      }
      edges.push([best[1], best[2]]);
      inTree.push(best[2]);
    }
    if (nodes.length >= 4) {
      let loop = null;
      for (let a = 0; a < nodes.length; a += 1) for (let b = a + 1; b < nodes.length; b += 1) {
        if (edges.some(([p, q]) => (p === a && q === b) || (p === b && q === a))) continue;
        const d = dist(nodes[a], nodes[b]);
        if (!loop || d < loop[0]) loop = [d, a, b];
      }
      if (loop) edges.push([loop[1], loop[2]]);
    }
    edges.sort((p, q) => dist(nodes[p[0]], nodes[p[1]]) - dist(nodes[q[0]], nodes[q[1]]));
    for (const [a, b] of edges) {
      // The way to a place as it was designed (its "road"), else its land's, else its layout's.
      const way = (stops[b].zone && stops[b].zone.road) || region.road || {};
      const bend = Number.isFinite(way.curve) ? way.curve * 4 : wobble;
      const route = playRoute(blocked, nodes[b], nodes[a], bend, 71 + n, paths);
      route.slice(0, 3).forEach(([x, y]) => doorways.add(`${x},${y}`));     // the way from a door: kept clear
      lay(route, n, way.width || (layout === "plaza" || a === 0 ? 2 : 1), way.material);
    }
    // Joined to the region it was opened from, heart to heart - a wide way: unless the roads between the lands were
    // planned (below), or as the one way to a land no planned road reaches.
    const from = region.from ? byId[region.from] : undefined;
    if (typeof from === "number" && from !== n && !planned.has(n)) lay(playRoute(blocked, hearts[from], hearts[n], wobble, 97 + n, paths), n, true);
  });
  // THE ROADS BETWEEN THE LANDS, PLANNED AS ONE WITH THE TRANSPORT (agent/playmuse.py read_transport; the user,
  // 2026-11-19: "场景之间的道路和交通工具一样设计，是整体规划"): each as wide, as winding and of what it was planned.
  planRoads.forEach((one, k) => {
    const a = byId[one.from], b = byId[one.to];
    if (typeof a !== "number" || typeof b !== "number") return;
    const bend = Number.isFinite(one.curve) ? one.curve * 4 : 2;
    lay(playRoute(blocked, hearts[a], hearts[b], bend, 131 + k, paths), b, one.width || 2, one.material);
  });
  // THE ROAD OF THEIR LIFE: each place joined to those it follows in time, its signposts along the way.
  const life = playLifeRoad(world, zones, regions, byId, hearts, blocked, paths, doorways, lay);
  // The paths by block, for laying a block quickly.
  const pathBlocks = new Map();
  for (const [key, one] of paths) {
    const [x, y] = key.split(",").map(Number);
    const bk = `${Math.floor(x / PLAY_CHUNK)},${Math.floor(y / PLAY_CHUNK)}`;
    if (!pathBlocks.has(bk)) pathBlocks.set(bk, []);
    pathBlocks.get(bk).push([x, y, one]);
  }
  // LANDS JOINED BY THEIR DAYS (agent/playworld.py: a commute where two lands' tasks shared many days) are one shore;
  // the rest, a strait between (playLandReach).
  const joined = new Set();
  for (const one of world.commutes || []) {
    const p = byId[one.from], q = byId[one.to];
    if (typeof p === "number" && typeof q === "number") joined.add(`${Math.min(p, q)},${Math.max(p, q)}`);
  }
  // HOW EACH TWO LANDS MEET, AS THE AGENT JUDGED THEIR SCENES (agent/playmuse.py JOINS; the user, 2026-11-20: "不同主题
  // 之间的交通连接和衔接隔断也要model根据场景适配性判断"): one shore, or what lies between - water, the void, cloud, a
  // cliff, a wall, glass. What it did not say: as their days joined them.
  const meet = new Map();
  for (const one of (world.transport && world.transport.joins) || []) {
    const p = byId[one.from], q = byId[one.to];
    if (typeof p !== "number" || typeof q !== "number") continue;
    const key = `${Math.min(p, q)},${Math.max(p, q)}`;
    if (one.how === "one_shore") joined.add(key);
    else { joined.delete(key); meet.set(key, one.how); }
  }
  // ONLY THE HOUSE, TILL THE WORLD OUTSIDE IS MADE (the user, 2026-11-19: "不要从起始村，从一个起始房子，是看不到外面的那种"):
  // the first land closed (agent/playworld.py) - nothing laid round the house till the feeling of their days opens it.
  const closed = regions.length === 1 && Boolean(regions[0].closed);
  return { regions, byId, zones, landmarks: closed ? [] : landmarks, items: world.items, laid: new Map(), paths, pathBlocks,
           doorways, hearts, life, blocked, joined, meet, closed };
}

/* THE ORDER OF THEIR LIFE - the same rule as agent/playplaces.py life_road: each place on the road by when it began,
   following those that had ended before it began; begun while another went on, it follows what that one followed (a
   fork); begun after several ended, it follows all that ended lately (the branches joined). */
const PLAY_LIFE_JOIN_DAYS = 21, PLAY_LIFE_NATURAL = new Set(["lake", "waterfall", "plaza", "grove", "meadow", "mountain", "volcano", "peak"]);
function playLivedOf(world, zone) {
  if (zone.days && zone.days[0]) return [zone.days[0], zone.days[1] || zone.days[0]];
  const growth = (world.growths || []).find((one) => one.at === zone.made && one.days);
  return growth ? growth.days : null;
}
function playLifeOf(world, zones) {
  const day = (text) => Math.floor(Date.parse(`${text}T00:00:00Z`) / 86400000);
  const mains = [];
  for (const one of zones) {
    const zone = one.zone, days = playLivedOf(world, zone);
    // (a room's annex, beside it, is no step of its own: the road of their life as it was - 2026-11-22)
    if (!days || zone.grounds_of || zone.between || zone.annex_of || PLAY_LIFE_NATURAL.has(zone.kind)) continue;
    const a = day(days[0]), b = day(days[1]);
    if (Number.isFinite(a) && Number.isFinite(b)) mains.push([a, b, zone.id, one]);
  }
  mains.sort((p, q) => p[0] - q[0] || p[1] - q[1] || (p[2] < q[2] ? -1 : p[2] > q[2] ? 1 : 0));
  const follows = new Map(), hasNext = new Set(), done = [];
  for (const [a, b, id, one] of mains) {
    const before = done.filter((x) => x[1] < a);
    if (!before.length) follows.set(id, []);
    else {
      const latest = Math.max(...before.map((x) => x[1]));
      let ends = before.filter((x) => !hasNext.has(x[2]) && x[1] >= latest - PLAY_LIFE_JOIN_DAYS).map((x) => x[2]);
      if (!ends.length) ends = [before.reduce((p, q) => (q[1] > p[1] ? q : p))[2]];
      follows.set(id, ends);
      ends.forEach((x) => hasNext.add(x));
    }
    done.push([a, b, id, one]);
  }
  return { order: mains.map((x) => x[3]), follows };
}

/* The road laid between them, wide, and its signposts: one a little way along each stretch and one every
   PLAY_POST_EVERY tiles, beside the road, its arrow the way the road goes on, naming the place it goes to; the first
   ("Start of your story") where it begins. */
// DENSER, AND ON EVERY ROAD HOWEVER SHORT (the user, 2026-11-20: "交通的动线箭头/路牌设计不需要等地图够大，没有更新限制"): a
// signpost every PLAY_POST_EVERY tiles, one by each place it leads to (its number in time), arrows all along (play.js).
// SPARSER (the user, 2026-11-20: "路牌太多了 ... 可以稀疏一点"): the post by the place a road leads to first, then one
// every PLAY_POST_EVERY tiles only on a long road, none within PLAY_POST_APART tiles of another.
const PLAY_POST_EVERY = 24, PLAY_POST_APART = 10;
// ONE BOARD FOR A PLACE IN A STRETCH (the user, 2026-11-20: two "Bellwether牧屋" boards a few steps apart - "我说的路牌是
// 指 bellwether 那个牌子"): no post naming a place within PLAY_POST_SAME_APART tiles of another naming it - roads from
// two places to one each put theirs by it.
const PLAY_POST_SAME_APART = 32;
function playLifeRoad(world, zones, regions, byId, hearts, blocked, paths, doorways, lay) {
  const { order, follows } = playLifeOf(world, zones);
  const posts = [], routes = [], byId2 = new Map(order.map((one) => [one.zone.id, one]));
  if (order.length < 2) return { order, follows, posts, routes };
  const taken = new Set(), named = [];
  const postBeside = (route, k, to, from) => {
    const [x, y] = route[k], ahead = route[Math.min(route.length - 1, k + 3)];
    const dx = Math.sign(ahead[0] - x), dy = Math.sign(ahead[1] - y);
    for (const [px, py] of [[x - dy, y + dx], [x + dy, y - dx], [x - dy * 2, y + dx * 2]]) {
      const key = `${px},${py}`;
      if (blocked.has(key) || paths.has(key) || doorways.has(key) || taken.has(key)) continue;
      if ([...taken].some((one) => { const [qx, qy] = one.split(",").map(Number); return Math.abs(qx - px) + Math.abs(qy - py) < PLAY_POST_APART; })) return;
      if (named.some((one) => one.to === to && Math.abs(one.x - px) + Math.abs(one.y - py) < PLAY_POST_SAME_APART)) return;
      named.push({ x: px, y: py, to });
      taken.add(key);
      posts.push({ x: px, y: py, dx: dx || 0, dy: dx ? 0 : dy, to, from });
      return;
    }
  };
  const regionN = (one) => (typeof byId[one.zone.region] === "number" ? byId[one.zone.region] : 0);
  // Where it begins: from the first's region's heart to each beginning (more than one begun at once: a fork there).
  const roots = order.filter((one) => !(follows.get(one.zone.id) || []).length);
  const start = hearts[regionN(roots[0])];
  for (const one of roots) {
    if (one.region.apart) continue;                                // a land apart: reached by its portal alone
    const route = playRoute(blocked, start, one.out, 1, 131, paths);
    lay(route, regionN(one), true);
    routes.push(route);
    if (route.length > 4) postBeside(route, route.length - 3, one, null);         // by the place it leads to
    else if (route.length > 2) postBeside(route, Math.min(2, route.length - 1), one, null);
  }
  posts.push({ x: start[0] + 2, y: start[1], dx: 0, dy: 0, start: true, to: roots[0], from: null });
  taken.add(`${start[0] + 2},${start[1]}`);
  for (const one of order) {
    for (const id of follows.get(one.zone.id) || []) {
      const from = byId2.get(id);
      if (!from || from.region.apart || one.region.apart) continue;
      const route = playRoute(blocked, from.out, one.out, 1, 151, paths);
      route.slice(0, 3).forEach(([x, y]) => doorways.add(`${x},${y}`));
      route.slice(-3).forEach(([x, y]) => doorways.add(`${x},${y}`));
      lay(route, regionN(one), true);
      routes.push(route);
      if (route.length < 8) { if (route.length > 1) postBeside(route, Math.floor(route.length / 2), one, from); continue; }
      postBeside(route, route.length - 3, one, from);                              // by the place it leads to
      for (let k = 12; k < route.length - 12; k += PLAY_POST_EVERY) postBeside(route, k, one, from);
    }
  }
  return { order, follows, posts, routes };
}

/* Whose ground a tile is - the nearest region, the second nearest, how far into the band between. */
/* A WINDING BORDER BETWEEN TWO LANDS (the user, 2026-11-20: "两个地块的衔接很生硬，不应该有这种竖直的切割"): whose a tile is,
   asked at a point pushed about by noise at two sizes - the line between two lands bends and wanders, never ruled. */
const PLAY_BORDER_WANDER = 7;
function playWhoseWinding(index, x, y) {
  const wx = (playNoise(x, y, 81, 14) - 0.5) * 2 * PLAY_BORDER_WANDER + (playNoise(x, y, 83, 5) - 0.5) * 3;
  const wy = (playNoise(x, y, 82, 14) - 0.5) * 2 * PLAY_BORDER_WANDER + (playNoise(x, y, 84, 5) - 0.5) * 3;
  return playWhose(index, x + wx, y + wy);
}
/* THE SEAM WHERE TWO LANDS MEET (the user, 2026-11-24: "这个地块交界处的混乱要改掉"): where their grounds differ - grass
   against a sky's cloud, sand against a forest's floor - a line of stones a tile wide along the border, laid on the
   later land's side (playLaySteps 1b): a kerb, deliberate, opaque, walked over. Two lands of one ground (grass and
   grass): none, the border only where their light and what grows change. */
const PLAY_LAND_SEAM = ["cobble", "cobble2"];
function playLandSeam(p, q) {
  const kind = (region) => String(((region && region.land && region.land.ground) || [""])[0]).replace(/\d+$/, "");
  return Boolean(p && q && p !== q && kind(p) !== kind(q));
}
function playWhose(index, x, y) {
  const regions = index.regions;
  let a = 0, da = Infinity, b = -1, db = Infinity;
  for (let n = 0; n < regions.length; n += 1) {
    const d = playRectDistance(regions[n].rect, x, y);
    if (d < da) { b = a; db = da; a = n; da = d; } else if (d < db) { b = n; db = d; }
  }
  const t = b < 0 ? 1 : Math.min(1, (db - da) / PLAY_BLEND);
  return { a, b, toB: b < 0 ? 0 : 0.5 * (1 - t), gap: b < 0 ? Infinity : db - da };
}

/* THE LAND'S OWN SHAPE (the user, 2026-11-18: "你现在layout还不是很行，没有脱离矩形" - a world map of islands, capes and
   bays for a picture of what is meant): the land reaches past what is there by a coast of its own - hugging the places
   in one stretch, out in a long cape or a broad headland in the next, by noise at three sizes - and past the coast, the
   sea, then the dark. Two lands not joined by their days (world.commutes) have a strait between them, the road over it
   a bridge; two that are, one shore. Far out on a cape, away from every place, the land grows wild: a forest close, or,
   in the hills and the snow, a mountain's rock. */
const PLAY_COAST_NEAR = 3, PLAY_COAST_FAR = 24;    // how far the land reaches past what is there: least, at a cape most
const PLAY_SEA_MOST = 18;                           // the water between two lands, among islands; past it, the dark
const PLAY_SHALLOW = 3;                             // the sea's light water near the shore; deeper past it
const PLAY_EDGE_SHUT = 2;                           // a dry land's edge: grown shut this many tiles before the dark
/* NOT SO MUCH ROUND A LAND BEFORE THE DARK (the user, 2026-11-24: "你现在这个地块是不是阴影区域太大了" - at night a small lit
   land, then a great dim band round it, then the dark): past its coast a land's sea and its own edge went on
   PLAY_SEA_MOST (18) tiles, and a land of the sky's (or the sea floor's, or space's) open void on with no end at all -
   as far as the map was drawn, a great square of it, dim under the night. On its open side now PLAY_OPEN_MOST tiles of
   it - the sea's shallows and deep, the edge's walked ground and its thicket, the sky's near clouds - then the dark.
   Among a land of islands the water between them still PLAY_SEA_MOST; a strait between two lands lies within the open
   band (playLaySteps), measured as before - never grown shut, never the dark. */
const PLAY_OPEN_MOST = 10;
function playOutMost(region, strait) {
  return strait || ((region && region.layout) || "") === "islands" ? PLAY_SEA_MOST : PLAY_OPEN_MOST;
}
const PLAY_WILD_FROM = 6;                           // this far from every place, the land is wild
const PLAY_WILD = {
  highland: { ground: ["rock", "rock2"], grows: ["greyRock", "greyRock2", "mossRock", "darkPine", "smallPine"], thick: 0.32 },
  snow: { ground: ["snow", "snow2"], grows: ["darkPine", "pine", "smallPine", "greyRock"], thick: 0.3 },
  desert: { ground: ["sand", "sand2"], grows: ["cactus", "cactusSmall", "brownRock", "brownRock2"], thick: 0.12 },
};
/* A BUILT LAND'S WILD (the user, 2026-12-02: "可以的"): far from every place a few things of its own, never denser - its
   own ground and edge as they were (PLAY_WILD is a natural land's: its ground, its edge, denser the further). */
const PLAY_BUILT_WILD = {
  scifi: { grows: ["greyRock", "greyRock2", "wisp", "sparkle", "uTreeSmall"], thick: 0.03 },
  city: { grows: ["cityTree", "cityTree2", "uTreeSmall", "uTree", "greyRock"], thick: 0.03 },
  space: { grows: ["greyRock", "greyRock2", "crystal", "sparkle"], thick: 0.04 },
  funfair: { grows: ["redFlower", "flowerBush", "balloons"], thick: 0.03 },
  toytown: { grows: ["lollipop", "whiteFlower", "balloons"], thick: 0.03 },
  newyear: { grows: ["blossom", "peach", "redFlower"], thick: 0.03 },
  valentine: { grows: ["rose", "redFlower", "whiteFlower", "townTree"], thick: 0.03 },
  skycity: { grows: ["whiteFlower", "sparkle", "statue"], thick: 0.03 },
};
/* A street's things (the user, 2026-12-02): stood only beside a road - a festival's lanterns too. */
const PLAY_STREET_THINGS = new Set(["hydrant", "uHydrant", "bin", "uTrash", "mailbox", "uMailbox", "planter", "bench",
                                    "queueRail", "streetLamp", "lantern"]);
/* EACH LAND ITS OWN WAY OF GROWING (the user, 2026-12-02: "每个不同的地形有不同的风格，有的是野外变密的，有的是随机出现的，
   有的是有特殊规则的"). A natural land (a forest, a mountain, snow, a desert...) as it was - thicker the further from every
   place (PLAY_WILD, else its own); a built one sparse alike everywhere (PLAY_BUILT_WILD); these in their own patterns:
   "patches" - the land in cells of `cell` tiles, `share` of them holding one patch each, round and ragged, of one group:
     `kinds` at `fill`; `rows` - every other row (a field, a bed); `grid` - every other tile of every other row (graves);
     `ring` - a fence or a colonnade round its edge, an opening on one side, `ringFill` of it standing; `middle` - one
     thing at its heart;
   "between" - what grows between the patches, `thick` - `denser` the further from every place (a wood round it). */
const PLAY_LAND_STYLE = {
  // fields in rows, a log, a hive, a sign between
  farmland: { patches: { cell: 8, share: 0.55, groups: [{ kinds: ["berryBush"], fill: 0.7, rows: true },
    { kinds: ["orangeFruit"], fill: 0.7, rows: true }, { kinds: ["flowerBush"], fill: 0.6, rows: true },
    { kinds: ["townSprout"], fill: 0.8, rows: true }] },
    between: { grows: ["log", "beehive", "sign", "pot", "fence", "fence2"], thick: 0.015 } },
  // beds of one plant each, round flower beds, a tree or a watering can between
  botanical: { patches: { cell: 7, share: 0.5, groups: [{ kinds: ["sunflower"], fill: 0.75, rows: true },
    { kinds: ["cabbage"], fill: 0.75, rows: true }, { kinds: ["tomato"], fill: 0.75, rows: true },
    { kinds: ["corn"], fill: 0.75, rows: true }, { kinds: ["carrot", "turnip"], fill: 0.75, rows: true },
    { kinds: ["redFlower", "whiteFlower", "blueFlower", "flowerBush"], fill: 0.55 }] },
    between: { grows: ["roundTree", "fruitTree", "pot", "wateringCan"], thick: 0.02 } },
  // plots of graves in rows and columns, groves of dead trees, a candle or a wreath between
  graveyard: { patches: { cell: 9, share: 0.5, groups: [
    { kinds: ["graveBlock", "graveBlock2", "graveBlock3", "graveBlock4", "graveSquare", "graveSquare2", "graveTall", "runeStone"],
      fill: 0.8, grid: true },
    { kinds: ["graveBlock", "graveBlock2", "graveTall", "hauntedCross", "greyStone3"], fill: 0.75, grid: true },
    { kinds: ["hauntedTree", "hauntedTree2", "gloomTree5", "gloomTree7"], fill: 0.35 }] },
    between: { grows: ["mossRock2", "graveCandle", "redCandle", "wreath", "wreath2", "hauntedCross"], thick: 0.02 } },
  // enclosures: a few of one animal each, a fence round, its gate on one side
  zoo: { patches: { cell: 10, share: 0.45, groups: ["lion", "tiger", "elephant", "giraffe", "zebra", "bear", "polarBear",
    "gorilla", "monkey", "rhino", "hippo", "camel", "croc", "turtle"].map((one) => ({ kinds: [one], fill: 0.06,
      ring: ["fence", "fence2"], ringFill: 1 })) },
    between: { grows: ["townTree", "bush", "owl"], thick: 0.03 } },
  // what is left of buildings: a broken colonnade round, a fallen piece within, rock and dead trees about - thicker far
  ruins: { patches: { cell: 9, share: 0.35, groups: [
    { kinds: ["brokenPillar", "greyRock"], fill: 0.04, ring: ["pillar", "brokenPillar", "greyPillar"], ringFill: 0.55 },
    { kinds: ["brokenPillar", "greyRock"], fill: 0.05, ring: ["pillar", "brokenPillar", "greyPillar"], ringFill: 0.45, middle: "statue" }] },
    between: { grows: ["greyRock", "mossRock", "brownRock", "deadTree", "cactusSmall"], thick: 0.02, denser: true } },
  // a training yard, a stable, a well with a statue - a wood round it all, thicker far
  castle: { patches: { cell: 10, share: 0.3, groups: [{ kinds: ["trainingDummy", "weaponRack"], fill: 0.3 },
    { kinds: ["haystack", "horse"], fill: 0.3 }, { kinds: ["bannerPole", "knightStatue"], fill: 0.06, middle: "stoneWell" }] },
    between: { grows: ["darkPine", "townTree", "bush", "greyRock", "log"], thick: 0.03, denser: true } },
  // bamboo groves, blossom orchards, a scholar's rock and a bonsai - lanterns by the roads
  chinese: { patches: { cell: 8, share: 0.4, groups: [{ kinds: ["bamboo"], fill: 0.55 }, { kinds: ["blossom"], fill: 0.35 },
    { kinds: ["scholarRock", "bonsai", "stoneLantern"], fill: 0.12 }] },
    between: { grows: ["pine", "blossom", "panda"], thick: 0.02 } },
  // a snowy wood, thicker far; here and there a tree with presents round it, reindeer
  christmas: { patches: { cell: 9, share: 0.2, groups: [{ kinds: ["present", "present2", "present3", "present4"], fill: 0.15,
    middle: "xmasTree" }, { kinds: ["reindeer"], fill: 0.08, middle: "campfire" }] },
    between: { grows: ["xmasTree", "xmasTree2", "pine", "darkPine", "townPine"], thick: 0.04, denser: true } },
  // a haunted wood, thicker far; pumpkin patches in rows, a few graves with candles
  halloween: { patches: { cell: 8, share: 0.35, groups: [{ kinds: ["pumpkin", "pumpkin2", "jackOLantern"], fill: 0.55, rows: true },
    { kinds: ["graveTall", "graveCandle", "redCandle"], fill: 0.2, grid: true }] },
    between: { grows: ["hauntedTree", "gloomTree6", "deadTree", "townAutumnTree"], thick: 0.035, denser: true } },
  // scrub everywhere alike, never thicker; heaps of junk here and there
  wasteland: { patches: { cell: 10, share: 0.25, groups: [{ kinds: ["crate", "toyCar", "brokenPillar", "greyRock"], fill: 0.5 }] },
    between: { grows: ["deadWeed", "deadWeed2", "deadTree", "greyRock", "brownRock", "bush"], thick: 0.06 } },
};
/* What grows at x, y on a land of its own way (PLAY_LAND_STYLE): "" for nothing. `far`: how far from every place. */
function playStyledThing(style, x, y, far) {
  const p = style.patches;
  if (p) {
    const cx = Math.floor(x / p.cell), cy = Math.floor(y / p.cell);
    if (playHash(cx, cy, 131) < p.share) {
      const g = p.groups[Math.floor(playHash(cx, cy, 137) * p.groups.length) % p.groups.length];
      const mx = (cx + 0.3 + playHash(cx, cy, 139) * 0.4) * p.cell, my = (cy + 0.3 + playHash(cx, cy, 149) * 0.4) * p.cell;
      const r = p.cell * (0.3 + playHash(cx, cy, 151) * 0.12);
      const dx = x + 0.5 - mx, dy = (y + 0.5 - my) * 1.15, d = Math.hypot(dx, dy);
      const edge = g.ring ? r : r * (0.85 + 0.3 * playHash(x, y, 157));      // a fence round it even; else ragged
      if (d <= edge) {
        if (g.middle && x === Math.floor(mx) && y === Math.floor(my)) return g.middle;
        if (g.ring && d > r - 1) {                                            // its edge: the fence, an opening on one side
          const gate = playHash(cx, cy, 173) * 2 * Math.PI;
          const off = Math.abs(((Math.atan2(dy, dx) - gate + 3 * Math.PI) % (2 * Math.PI)) - Math.PI);
          if (off < 0.45 || playHash(x, y, 179) >= (g.ringFill || 1)) return "";
          return g.ring[Math.floor(playHash(x, y, 181) * g.ring.length) % g.ring.length];
        }
        const row = (((y - cy * p.cell) % 2) + 2) % 2, col = (((x - cx * p.cell) % 2) + 2) % 2;
        if ((g.rows || g.grid) && row) return "";
        if (g.grid && col) return "";
        if (playHash(x, y, 163) < g.fill) return g.kinds[Math.floor(playHash(x, y, 167) * g.kinds.length) % g.kinds.length];
        return "";
      }
    }
  }
  const b = style.between;
  if (!b) return "";
  const thick = b.denser && far >= PLAY_WILD_FROM ? b.thick * Math.min(4, 1 + (far - PLAY_WILD_FROM + 1) * 0.6) : b.thick;
  return playHash(x, y, 19) < thick ? b.grows[Math.floor(playHash(x, y, 23) * b.grows.length) % b.grows.length] : "";
}
const PLAY_SHORE = { snow: "snow", city: "paving", desert: "sand2" };
/* EACH LAND ITS OWN EDGE (the user, 2026-11-19: "每个场景应该都有自己的外围地形"; agent/playmuse.py SCENE_LIFE): what a
   land runs out in, chosen by the agent of its scene's own - its ground, what grows thick on it; not to be walked. */
const PLAY_EDGES = {
  thicket: { ground: ["grass2", "dirt2"], grows: ["darkPine", "pine", "darkTree", "bush", "smallPine"], thick: 0.75 },
  jungle: { ground: ["grass2", "grass"], grows: ["tallFern", "fern", "darkTree", "roundTree", "bush"], thick: 0.85 },
  snowdrift: { ground: ["snow", "snow2"], grows: ["darkPine", "pine", "greyRock"], thick: 0.4 },
  icecliff: { ground: ["snow2", "rock2"], grows: ["greyRock", "greyBoulder", "darkPine"], thick: 0.55 },
  dunes: { ground: ["sand", "sand2"], grows: ["cactus", "cactusSmall", "brownRock"], thick: 0.2 },
  mesa: { ground: ["sand2", "rock"], grows: ["brownRock", "brownRock2", "cactus"], thick: 0.45 },
  lava: { ground: ["lava", "lava2", "caveGrey"], grows: ["greyRock"], thick: 0.15 },
  ashrock: { ground: ["caveGrey", "rock2"], grows: ["greyRock", "deadTree"], thick: 0.45 },
  cliffs: { ground: ["rock", "rock2"], grows: ["greyRock", "mossRock", "smallPine"], thick: 0.5 },
  moor: { ground: ["grass2", "dirt2"], grows: ["greyRock", "mossRock", "bush"], thick: 0.3 },
  rubble: { ground: ["cracked", "stone"], grows: ["greyStone", "greyBoulder", "mossRock2"], thick: 0.45 },
  graves: { ground: ["grass2", "dirt2"], grows: ["graveTall", "deadTree", "gloomTree", "ironFence"], thick: 0.5 },
  hedges: { ground: ["grass", "grass2"], grows: ["bush", "greenBush", "flowerBush", "roundTree"], thick: 0.7 },
  orchard: { ground: ["grass", "grass2"], grows: ["plumTree", "blossom", "roundTree", "peach"], thick: 0.55 },
  fields: { ground: ["grass2", "dirt2"], grows: ["wheat", "corn", "hayBale", "cabbage"], thick: 0.6 },
  autumnwood: { ground: ["grass2", "dirt2"], grows: ["autumnPine", "autumnSmall", "townAutumnTree", "uAutumnTree"], thick: 0.7 },
  mushroomwood: { ground: ["grass2", "dirt2"], grows: ["mushroom2", "purpleFlower", "gloomTree", "mushroom"], thick: 0.6 },
  citywall: { ground: ["paving", "pavement2"], grows: ["townPine", "uTreeSmall2", "hydrant", "uTrash", "planter"], thick: 0.35 },
  industrial: { ground: ["pavement2", "paving", "cracked"], grows: ["crate", "uTrash", "hydrant"], thick: 0.3 },   // not flat asphalt
  caverock: { ground: ["caveGrey", "caveSand"], grows: ["caveRock", "ore", "greyRock"], thick: 0.55 },
  toyland: { ground: ["toyPink", "toyWhite"], grows: ["balloons", "pinkTree", "lollipop", "whiteFence"], thick: 0.3 },
  // Three themes more (2026-11-21): a castle's ramparts, a bamboo thicket.
  ramparts: { ground: ["cobble", "grass2"], grows: ["castleWall", "bannerPole", "greyRock"], thick: 0.3 },
  bamboo: { ground: ["grass2", "flagstone2"], grows: ["bamboo", "bambooGrove", "bamboo"], thick: 0.6 },
  winterwood: { ground: ["snow", "snow2"], grows: ["xmasTree", "pine", "darkPine"], thick: 0.55 },
  lanterns: { ground: ["paving", "cobble"], grows: ["lantern", "lanternString", "plumTree"], thick: 0.25 },
  hearts: { ground: ["grass", "grass2"], grows: ["rose", "roseVine", "redHeart", "plumTree"], thick: 0.45 },
  reeds: { ground: ["grass2", "dirt2"], grows: ["fern", "tallFern", "bush", "mossRock"], thick: 0.5 },
  // Under the sea, in the sky, in space (the user, 2026-11-20: "区块和特色装饰").
  coralreef: { ground: ["sand2", "seaRockGround"], grows: ["coral", "anemone", "seaweed", "bubbles", "clownfish"], thick: 0.55 },
  kelp: { ground: ["sand", "sand2"], grows: ["seaweed", "seaweed", "bubbles", "jellyfish", "seaweed"], thick: 0.65 },
  cloudbank: { ground: ["cloud", "cloud2"], grows: ["sparkle", "pennant", "whiteFlower", "blueFlower"], thick: 0.22 },
  starfield: { ground: ["caveGrey", "rock2"], grows: ["crystal", "sparkle", "ore", "greyRock", "greyRock2"], thick: 0.35 },
};
/* OUTLINES OF ANY SHAPE (agent/playshapes.py - the same points and sums; the user, 2026-11-19: "每个区域都可以选其他形状，
   比如五角星，三角形，圆形等"): each a polygon filling the box from -1 to 1, y down; "circle" the round one. */
const PLAY_SHAPE_POLYS = {
  triangle: [[0.0, -1.0], [1.0, 1.0], [-1.0, 1.0]],
  star: [[0.0, -1.0], [0.2781, -0.2969], [1.0, -0.2361], [0.45, 0.2593], [0.618, 1.0], [0.0, 0.6031], [-0.618, 1.0], [-0.45, 0.2593], [-1.0, -0.2361], [-0.2781, -0.2969]],
  star6: [[0.0, -1.0], [0.3349, -0.5023], [1.0, -0.5], [0.6697, 0.0], [1.0, 0.5], [0.3349, 0.5023], [0.0, 1.0], [-0.3349, 0.5023], [-1.0, 0.5], [-0.6697, 0.0], [-1.0, -0.5], [-0.3349, -0.5023]],
  diamond: [[0.0, -1.0], [1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]],
  pentagon: [[0.0, -1.0], [1.0, -0.2361], [0.618, 1.0], [-0.618, 1.0], [-1.0, -0.2361]],
  octagon: [[0.4142, -1.0], [1.0, -0.4142], [1.0, 0.4142], [0.4142, 1.0], [-0.4142, 1.0], [-1.0, 0.4142], [-1.0, -0.4142], [-0.4142, -1.0]],
  heart: [[0.0, -0.5275], [0.0074, -0.5804], [0.056, -0.7157], [0.1715, -0.8742], [0.3536, -0.9863], [0.5748, -1.0], [0.7886, -0.8996], [0.9435, -0.7053], [1.0, -0.4581], [0.9435, -0.1988], [0.7886, 0.0479], [0.5748, 0.2754], [0.3536, 0.4866], [0.1715, 0.681], [0.056, 0.8459], [0.0074, 0.9593], [0.0, 1.0], [-0.0074, 0.9593], [-0.056, 0.8459], [-0.1715, 0.681], [-0.3536, 0.4866], [-0.5748, 0.2754], [-0.7886, 0.0479], [-0.9435, -0.1988], [-1.0, -0.4581], [-0.9435, -0.7053], [-0.7886, -0.8996], [-0.5748, -1.0], [-0.3536, -0.9863], [-0.1715, -0.8742], [-0.056, -0.7157], [-0.0074, -0.5804]],
  cross: [[-0.34, -1.0], [0.34, -1.0], [0.34, -0.34], [1.0, -0.34], [1.0, 0.34], [0.34, 0.34], [0.34, 1.0], [-0.34, 1.0], [-0.34, 0.34], [-1.0, 0.34], [-1.0, -0.34], [-0.34, -0.34]],
  trapezoid: [[-0.55, -1.0], [0.55, -1.0], [1.0, 1.0], [-1.0, 1.0]]
};
/* Whether (u, v) of the box is inside this outline; null when it is not one of these. */
function playShapeHasPoly(kind, u, v) {
  if (kind === "circle") return u * u + v * v <= 1.0;
  const points = PLAY_SHAPE_POLYS[kind];
  if (!points) return null;
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    if ((yi > v) !== (yj > v) && u < (xj - xi) * (v - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
/* How far this outline reaches from the middle at `angle`, in half-widths; null when it is not one of these. */
function playShapeReach(kind, angle) {
  if (kind === "circle") return 1.0;
  const points = PLAY_SHAPE_POLYS[kind];
  if (!points) return null;
  const dx = Math.cos(angle), dy = Math.sin(angle);
  let best = 0;
  for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    const ex = xj - xi, ey = yj - yi, den = dx * ey - dy * ex;
    if (Math.abs(den) > 1e-9) {
      const along = (xi * ey - yi * ex) / den, on = (xi * dy - yi * dx) / den;
      if (along > 0 && on >= 0 && on <= 1) best = Math.max(best, along);
    }
  }
  return best || 0.05;
}
/* A LAND OF ITS OWN OUTLINE (agent/playplaces.py shape_limit, CHOSEN_REACH): how far outside it a tile is, in tiles -
   nought or less inside. null for a land without one (its coast by what stands there, playLandReach). */
const PLAY_CHOSEN_REACH = 1.08;
function playLandShapeOut(region, x, y) {
  // A LAND IS NEVER A RULED FIGURE (the user, 2026-11-20: "你的主题地块一定是不规则的，正六边形都是建筑什么用的"): its coast
  // its own, natural - a land given an outline before keeps its natural one now; the outlines are for buildings.
  if (region && region.shape) return null;
  const reach0 = region && region.shape ? playShapeReach(String(region.shape), 0) : null;
  if (reach0 === null) return null;
  const r = region.rect, b = [r[0] + 1, r[1] + 1, r[2] - 1, r[3] - 1];   // agent/playplaces.py bounds
  const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2, ax = (b[2] - b[0]) / 2, ay = (b[3] - b[1]) / 2;
  const dx = (x + 0.5 - cx) / ax, dy = (y + 0.5 - cy) / ay;
  const limit = PLAY_CHOSEN_REACH * playShapeReach(String(region.shape), Math.atan2(dy, dx));
  return (Math.hypot(dx, dy) / limit - 1) * Math.min(ax, ay) * limit;
}
/* A ROOM UNDER A ROOF OF ITS OWN OUTLINE (agent/playworld.py shaped_room - the same tiles): its outline in its floor,
   a way up from its door to it; its walls the outline's edge. {inside, rim, floor} as sets of "x,y". */
function playShapedRoom(zone, door) {
  const [left, top, w, h] = playFloorOf(zone);
  const inside = new Set();
  for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
    if (playShapeHas(zone.shape, [left, top, w, h], x, y)) inside.add(`${x},${y}`);
  }
  const way = new Set();                                     // the way in, up from the door into the outline
  for (let x = door; x < door + PLAY_DOOR_W; x += 1) {
    for (let y = top + h - 1; y >= top; y -= 1) { way.add(`${x},${y}`); if (inside.has(`${x},${y}`)) break; }
  }
  for (const key of way) inside.add(key);
  const rim = new Set(), floor = new Set();
  for (const key of inside) {
    const [x, y] = key.split(",").map(Number);
    const edge = [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([dx, dy]) => !inside.has(`${x + dx},${y + dy}`)
      && x + dx >= left && x + dx < left + w && y + dy >= top && y + dy < top + h);
    // How open, as any house (agent/playworld.py shaped_room): a pavilion no wall; open in front or round a court,
    // its back half walled and its front half open; closed, walled all round.
    const form = zone.form || "closed";
    const walled = form !== "pavilion" && !((form === "open_front" || form === "u_court") && 2 * (y - top) >= h);
    if (edge && !way.has(key) && walled) rim.add(key); else floor.add(key);
  }
  return { inside, rim, floor, box: [left, top, w, h] };
}
/* WHETHER A TILE IS IN A SHAPE (agent/playgreat.py shape_has - the same sums, so the page lays what was designed):
   `box` its left, top, width, height. A great ground grown where it stands (2026-12-02): its outline reckoned over its
   own "box" as it was laid - past it only an open-ended one (PLAY_OPEN_ENDED) goes on - and each lobe it grew by
   ("added", [left, top, width, height]) a blob of its own box. */
const PLAY_OPEN_ENDED = ["rect", "band", "parallelogram"];   // agent/playgreat.py OPEN_ENDED
function playShapeHas(shape, box, x, y) {
  let [left, top, w, h] = box;
  if (!(x >= left && x < left + w && y >= top && y < top + h)) return false;
  const kind = String((shape && shape.kind) || "rect");
  const seed = (Number((shape && shape.seed) || 0)) % 6.283;
  const added = (shape && shape.added) || [];
  for (let i = 0; i < added.length; i += 1) {
    const a = added[i];
    if (x >= a[0] && x < a[0] + a[2] && y >= a[1] && y < a[1] + a[3] && (a[2] < 3 || a[3] < 3
      || playBlobHas((x + 0.5 - a[0]) / a[2] * 2 - 1, (y + 0.5 - a[1]) / a[3] * 2 - 1, (seed + 1.7 * (i + 1)) % 6.283))) return true;
  }
  if (shape && shape.box) {
    [left, top, w, h] = shape.box;
    if (!(x >= left && x < left + w && y >= top && y < top + h) && !PLAY_OPEN_ENDED.includes(kind)) return false;
  }
  if (kind === "rect" || w < 3 || h < 3) return true;
  const u = (x + 0.5 - left) / w * 2 - 1, v = (y + 0.5 - top) / h * 2 - 1, d = u * u + v * v;
  const polygon = playShapeHasPoly(kind, u, v);
  if (polygon !== null) return polygon;                     // a star, a triangle, a heart... (PLAY_SHAPE_POLYS)
  if (kind === "ellipse") return d <= 1.0;
  if (kind === "ring") return d >= 0.16 && d <= 1.0;
  if (kind === "hexagon") return Math.abs(u) <= 1.0 - 0.5 * Math.abs(v);
  if (kind === "parallelogram") return Math.abs(u + 0.35 * v) <= 0.65;
  if (kind === "band") return Math.abs(u - 0.6 * v) <= 0.55;
  if (kind === "l_shape") {
    const corner = Math.floor(seed * 4 / 6.283) % 4;
    const su = [1, -1, -1, 1][corner], sv = [-1, -1, 1, 1][corner];
    return !(u * su > 0.15 && v * sv > 0.15);
  }
  if (kind === "blob") return playBlobHas(u, v, seed);
  return true;
}
/* A free, natural outline (agent/playgreat.py _blob_has - the same sums): u, v from -1 to 1 across its box. */
function playBlobHas(u, v, seed) {
  const angle = Math.atan2(v, u);
  const reach = 0.88 + 0.08 * Math.sin(3 * angle + seed) + 0.06 * Math.sin(5 * angle + 2 * seed) + 0.04 * Math.sin(7 * angle + 3 * seed);
  return Math.sqrt(u * u + v * v) <= reach;
}
/* What stands in the way here, of the land's own (its edge kind's): a tree, a rock, a cactus - one a tile wide, not one
   stepped over. "" when the land has none. */
/* ONLY WHAT TRULY STANDS IN THE WAY (the user, 2026-11-24: "你的play怎么会有红灯笼这么密做装饰的情况"): never a light, a
   sign or a bench (PLAY_WALK_THROUGH - walked through, so a wall of them is only a crowd of decorations) - a tree, a rock,
   a fence. An edge kind with none of its own (lanterns, a cloud bank) takes its land's wild, else its land's own. */
function playStandingOf(region, x, y) {
  const edge = playEdgeOf(region, x, y);
  const barrier = (list) => (list || []).filter((one) => !PLAY_UNDERFOOT.has(one) && !PLAY_WALK_THROUGH.has(one)
    && PLAY_SCENERY[one] && PLAY_SCENERY[one][3] === 1 && PLAY_SCENERY[one][4] <= 2);
  let standing = barrier(edge.grows);
  if (!standing.length) standing = barrier((PLAY_WILD[region.biome] || {}).grows);
  if (!standing.length) standing = barrier((region.land || {}).grows);
  return standing.length ? standing[Math.floor(playHash(x, y, 23) * standing.length) % standing.length] : "";
}
/* A land's edge here: one of the kinds chosen for it, by where it is - else its own wild, else its own ground. */
// A LAND IN THE SKY WHITE TO ITS EDGE (the user, 2026-11-21: "天空之城的地要不不要有黑的吧，都改成白色边缘（比如白色雕塑扶手之
// 类）"): its edge land cloud-white whatever was chosen - white flowers, a statue, a pennant - never grey rock.
const PLAY_SKY_EDGE = { ground: ["cloud", "cloud2"], grows: ["whiteFlower", "sparkle", "statue", "pennant"], thick: 0.15 };
function playEdgeOf(region, x, y) {
  if (region.land && region.land.void === "voidSky") return PLAY_SKY_EDGE;
  const kinds = (region.edges || []).filter((one) => PLAY_EDGES[one]);
  if (kinds.length) return PLAY_EDGES[kinds[Math.floor(playNoise(x, y, 77, 9) * kinds.length) % kinds.length]];
  const wild = PLAY_WILD[region.biome];
  return wild || { ground: region.land.ground, grows: region.land.grows, thick: Math.max(0.3, region.land.thick * 2) };
}
/* A PICTURE'S TRANSPARENT CORNERS NEVER WALLS (the user, 2026-11-19: "你要防止未来出现这个情况呀" - a ferris wheel, a
   landmark, a great tree standing over several tiles, its corners empty): whether a tile of a picture shows something
   - enough of its pixels drawn - worked out once from its sheet. A sheet not yet loaded, or a picture drawn large
   from one tile: every tile counts. */
const PLAY_DRAWN_TILES = new Map();
const PLAY_DRAWN_LEAST = 12;                 // pixels of the 256 of a tile, for it to count as drawn
function playTileDrawn(spec, dx, dy) {
  if (!Array.isArray(spec) || spec[5] || (spec[3] === 1 && spec[4] === 1)) return true;
  const key = spec.slice(0, 5).join(",");
  let mask = PLAY_DRAWN_TILES.get(key);
  if (mask === undefined) {
    mask = null;
    try {
      const sheet = typeof play !== "undefined" && play.sheets && play.sheets[spec[0]];
      if (sheet && sheet.complete && sheet.naturalWidth && typeof document !== "undefined") {
        const w = spec[3], h = spec[4], canvas = document.createElement("canvas");
        canvas.width = w * 16; canvas.height = h * 16;
        const c = canvas.getContext("2d", { willReadFrequently: true });
        for (let ty = 0; ty < h; ty += 1) {
          for (let tx = 0; tx < w; tx += 1) c.drawImage(sheet, (spec[1] + tx) * 17, (spec[2] + ty) * 17, 16, 16, tx * 16, ty * 16, 16, 16);
        }
        const data = c.getImageData(0, 0, canvas.width, canvas.height).data;
        mask = [];
        for (let ty = 0; ty < h; ty += 1) {
          for (let tx = 0; tx < w; tx += 1) {
            let drawn = 0;
            for (let py = 0; py < 16; py += 1) for (let px = 0; px < 16; px += 1) {
              if (data[(((ty * 16 + py) * canvas.width) + tx * 16 + px) * 4 + 3] > 40) drawn += 1;
            }
            mask.push(drawn >= PLAY_DRAWN_LEAST);
          }
        }
      }
    } catch (_err) { mask = null; }
    if (mask) PLAY_DRAWN_TILES.set(key, mask);       // not loaded yet: asked again next time
  }
  return !mask || Boolean(mask[dy * spec[3] + dx]);
}
/* GROUND THAT SHOWS IT STANDS IN THE WAY: a wall, its face and its door posts, water and the falls, lava, the dark. */
const PLAY_SOLID_GROUND = /^(wall|face|out|door|water|sea|lava|none|void|tunnelGlass)/;
function playSolidSeen(piece) {
  return PLAY_SOLID_GROUND.test(String(piece || ""));
}
/* A LAND WITH WATER ROUND IT: islands, a coast, a lake's shores, the sea floor - the rest end in their own edge. */
const PLAY_WET_BIOMES = new Set(["seaside", "lakeside", "underwater"]);
function playWetLand(region) {
  if (Array.isArray(region.edges) && region.edges.length) return region.edges.includes("sea");
  return (region.layout || "") === "islands" || PLAY_WET_BIOMES.has(region.biome || "");
}
const PLAY_MORE_SEA = { seaDeep: ["#2d6fb0"], seaDeep2: ["#2b6aa9"] };
Object.assign(PLAY_MORE_GROUND, PLAY_MORE_SEA);
function playLandReach(x, y, islands) {
  const big = playNoise(x, y, 41, 22), mid = playNoise(x, y, 45, 9), small = playNoise(x, y, 47, 4);
  if (islands) return 2 + small * 2 + mid;
  const cape = Math.max(0, big - 0.36) / 0.64;              // nought where the coast hugs; one at a cape's end
  return PLAY_COAST_NEAR + cape * cape * (PLAY_COAST_FAR - PLAY_COAST_NEAR) + (mid - 0.5) * 5 + (small - 0.5) * 2;
}

/* How far each tile of an area is from what is there (a place, a path, a landmark's square) - a step at a time, up to
   PLAY_LAND_MOST + 1; and whether what is nearest is a place on an island. */
function playReach(index, x0, y0, W) {
  const P = PLAY_LAND_MOST + 1, X0 = x0 - P, Y0 = y0 - P, WW = W + 2 * P;
  const dist = new Uint8Array(WW * WW).fill(255);
  const queue = [];
  const seed = (x, y) => {
    if (x < X0 || y < Y0 || x >= X0 + WW || y >= Y0 + WW) return;
    const i = (y - Y0) * WW + (x - X0);
    if (dist[i]) { dist[i] = 0; queue.push(i); }
  };
  const area = [X0, Y0, X0 + WW, Y0 + WW];
  for (const one of index.zones) {
    if (!intersects(one.rect, ...area)) continue;
    for (let y = Math.max(one.rect[1], Y0); y < Math.min(one.rect[3], Y0 + WW); y += 1) {
      for (let x = Math.max(one.rect[0], X0); x < Math.min(one.rect[2], X0 + WW); x += 1) seed(x, y);
    }
  }
  for (const mark of index.landmarks) {
    const s = mark.square;
    if (!intersects(s, ...area)) continue;
    for (let y = Math.max(s[1], Y0); y < Math.min(s[3], Y0 + WW); y += 1) for (let x = Math.max(s[0], X0); x < Math.min(s[2], X0 + WW); x += 1) seed(x, y);
  }
  const bx0 = Math.floor(X0 / PLAY_CHUNK), by0 = Math.floor(Y0 / PLAY_CHUNK);
  const bx1 = Math.floor((X0 + WW) / PLAY_CHUNK), by1 = Math.floor((Y0 + WW) / PLAY_CHUNK);
  const islandPaths = [];
  for (let by = by0; by <= by1; by += 1) {
    for (let bx = bx0; bx <= bx1; bx += 1) {
      for (const [x, y, one] of index.pathBlocks.get(`${bx},${by}`) || []) {
        if ((index.regions[one.region].layout || "") === "islands") islandPaths.push([x, y]);   // boardwalks: no land
        else seed(x, y);
      }
    }
  }
  for (let head = 0; head < queue.length; head += 1) {
    const i = queue[head], d = dist[i];
    if (d >= P) continue;
    const x = i % WW, y = Math.floor(i / WW);
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]]) {
      const nx = x + dx, ny = y + dy;
      if (nx < 0 || ny < 0 || nx >= WW || ny >= WW) continue;
      const j = ny * WW + nx;
      if (dist[j] > d + 1) { dist[j] = d + 1; queue.push(j); }
    }
  }
  return (x, y) => {
    const i = (y - Y0) * WW + (x - X0);
    return i >= 0 && i < dist.length ? dist[i] : 255;
  };
}

/* THE WALLS INSIDE A BUILDING LARGER THAN A CELL - the same rule as agent/playplaces.py inner_walls: one down it a third
   across, one across it half way down, doorways two wide. */
function playInnerWalls(zone) {
  const out = new Set();
  if (PLAY_OUTDOOR[zone.kind]) return out;
  const left = zone.x + 1, top = zone.y + 3, w = zone.w, h = zone.h;
  const fl = Math.floor;
  if (w > 16) {
    const vx = left + fl(w / 3);
    const gaps = h > 10 ? [top + fl(h / 4), top + fl(h / 4) + 1, top + fl(3 * h / 4), top + fl(3 * h / 4) + 1]
      : [top + fl(h / 2) - 1, top + fl(h / 2)];
    for (let y = top; y < top + h; y += 1) if (!gaps.includes(y)) out.add(`${vx},${y}`);
  }
  if (h > 10) {
    const hy = top + fl(h / 2);
    const gaps = [left + fl(w / 6), left + fl(w / 6) + 1, left + fl(2 * w / 3), left + fl(2 * w / 3) + 1, left + fl(w / 2), left + fl(w / 2) + 1];
    for (let x = left; x < left + w; x += 1) if (!gaps.includes(x)) out.add(`${x},${hy}`);
  }
  return out;
}

/* What stands in a building's yard, by the kind of place it is. */
const PLAY_YARDS = {
  home: ["redFlower", "whiteFlower", "bush", "flowerBush", "bench", "streetLamp", "berryBush", "planter", "townSprout", "pot",
         "cat", "dog", "rabbit"],
  futuristic: ["robot1", "robot2", "robot3", "streetLamp", "uTrash", "wisp"],
  skyscraper: ["streetLamp", "uTrash", "bench", "planter", "uTreeSmall"], office: ["streetLamp", "bench", "planter", "uTrash"],
  apartment: ["bench", "planter", "bush", "cat", "streetLamp"], school: ["bench", "flowerBush", "uTreeSmall", "streetLamp"],
  laboratory: ["streetLamp", "planter", "bench", "robot3"],
  haunted: ["hauntedStone", "hauntedTree", "cypress", "candle", "deadWeed", "hauntedLamp", "pumpkin"],
  ruins: ["brokenPillar", "greyRock", "mossRock", "deadTree", "statue"], sky: ["whiteFlower", "blueFlower", "sparkle", "pennant"],
  study: ["bench", "streetLamp", "bush", "signpost", "blueFlower", "parkBench"],
  library: ["bench", "streetLamp", "bush", "scroll", "whiteFlower", "parkBench"],
  screening: ["streetLamp", "bench", "pennant", "bush", "uTrash"], cafe: ["barrel", "crate", "bench", "redFlower", "barrel2", "planter2", "parkBench"],
  studio: ["barrel", "crate", "anvil", "bush", "barrel2", "log", "dBarrel"],
  magic: ["crystal", "mushroom", "purpleFlower", "torchPost", "townMushrooms", "mushroom2"],
  toy: ["target", "planter", "planter2", "townSprout", "townMushrooms", "beehive"],
  station: ["bench", "signpost", "streetLamp", "barrel", "uBench", "uTrash", "uMailbox"],
};
/* The yard a tile is in: two or three tiles out from a building - its kind's things - else none. */
function playYardOf(index, x, y) {
  for (const one of index.zones) {
    if (one.garden) continue;
    const r = one.rect;
    const d = Math.max(r[0] - x, x - (r[2] - 1), r[1] - y, y - (r[3] - 1));
    if (d >= 2 && d <= 3) return PLAY_YARDS[one.zone.style] || PLAY_YARDS[one.zone.kind] || PLAY_YARDS.home;
  }
  return null;
}

/* A NATURAL PLACE'S OWN TILES - the same rule as agent/playplaces.py natural_blocked: "x,y" -> [piece, solid].
   A lake: water in an ellipse, an islet in its middle (a tree on it), a wooden bridge to it; a waterfall: rock above,
   three wide falls, a pool below; a grove: trees close, a way through its middle; a meadow: flowers underfoot. */
function playNatural(zone) {
  const out = new Map();
  const left = zone.x, top = zone.y + 1, w = zone.w, h = zone.h;
  if (zone.kind === "lake") {
    const cx = left + w / 2, cy = top + h / 2, rx = w / 2 - 1, ry = h / 2 - 1;
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      const dx = (x + 0.5 - cx) / rx, dy = (y + 0.5 - cy) / ry;
      const islet = ((x + 0.5 - cx) / (rx * 0.3)) ** 2 + ((y + 0.5 - cy) / (ry * 0.3)) ** 2 <= 1;
      const bridge = x === Math.floor(cx) && y + 0.5 > cy;
      if (dx * dx + dy * dy > 1) continue;
      if (islet) out.set(`${x},${y}`, [x === Math.floor(cx) && y === Math.floor(cy) ? "grass" : "grass2", false]);
      else if (bridge) out.set(`${x},${y}`, ["bridge", false]);
      else out.set(`${x},${y}`, [playHash(x, y, 5) < 0.5 ? "waterFresh" : "waterFresh2", true]);
    }
  } else if (zone.kind === "waterfall") {
    const cx = left + Math.floor(w / 2);
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      const cliff = y < top + 2;
      const falls = x >= cx - 1 && x <= cx + 1 && y < top + h - 3;
      const pool = y >= top + h - 4 && ((x + 0.5 - (left + w / 2)) / (w / 3)) ** 2 + ((y + 0.5 - (top + h - 2)) / 2) ** 2 <= 1;
      if (falls) {
        const col = x === cx - 1 ? "L" : x === cx + 1 ? "R" : "";
        const part = y === top ? `waterFallT${col}` : y === top + h - 4 ? `waterFallB${col}` : `waterFall${col || "M"}`;
        out.set(`${x},${y}`, [part === "waterFallT" ? "waterFallT" : part, true]);
      } else if (cliff) out.set(`${x},${y}`, [y === top ? "faceHi~stone" : "faceLo~stone", true]);
      else if (pool) out.set(`${x},${y}`, [playHash(x, y, 5) < 0.5 ? "waterFresh" : "waterFresh2", true]);
    }
  } else if (zone.kind === "sea_tunnel") {
    // A glass way through the sea: water on both sides (fish about it, as its things), the way across its middle.
    const mid = top + Math.floor(h / 2);
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      const way = y === mid || y === mid - 1;
      out.set(`${x},${y}`, way ? ["tunnelGlass", false] : ["water", true]);
    }
  } else if (zone.kind === "roller_coaster") {
    // Its track round the edge (drawn high over it each frame - play.js playCoasterDraw): the ground under it not walked
    // on, but for its way in at the middle of its foot, under the track; the middle, grass, to walk about in.
    const gate = left + Math.floor(w / 2) - 1;
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      const edge = y === top || y === top + h - 1 || x === left || x === left + w - 1;
      if (!edge) continue;
      const way = y === top + h - 1 && (x === gate || x === gate + 1);
      out.set(`${x},${y}`, way ? ["paving", false] : ["grass2", true]);
    }
  } else if (zone.kind === "mountain" || zone.kind === "volcano" || zone.kind === "peak") {
    const cx = left + w / 2, cy = top + h / 2;
    const rx = zone.kind === "peak" ? Math.max(1.5, w / 4) : w / 2 - 0.5, ry = h / 2 - 0.5;
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      const d = ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2;
      if (d > 1) continue;
      const high = (y + 0.5 - top) / h;                       // 0 at its top
      let piece = playHash(x, y, 7) < 0.5 ? "rock" : "rock2";
      if (zone.kind === "volcano" && d < 0.3) piece = playHash(x, y, 9) < 0.6 ? "lava" : "lava2";
      else if (zone.kind === "volcano" && d < 0.45) piece = "caveGrey";
      else if (zone.kind !== "volcano" && high < (zone.kind === "peak" ? 0.3 : 0.38)) piece = playHash(x, y, 11) < 0.6 ? "snow" : "snow2";
      out.set(`${x},${y}`, [piece, true]);
    }
  } else if (zone.kind === "meadow") {
    for (let y = top; y < top + h; y += 1) for (let x = left; x < left + w; x += 1) {
      if (playHash(x, y, 101) < 0.45) out.set(`${x},${y}`, ["flowers", false]);
    }
  }
  return out;
}

/* A REGION'S STREET LIGHTS (the user, 2026-11-17: "路灯除了灯之外还有火把什么可以选"): the agent's choice for the region
   (agent/playregions.py LIGHTS), else its land's. */
const PLAY_LIGHT_SPRITES = { lamp: "streetLamp", gaslamp: "gasLamp", torch: "torchPost", brazier: "brazier", stone: "stoneLantern" };
const PLAY_LAND_LIGHTS = { castle: "brazier", chinese: "stone", wasteland: "brazier", primeval: "torch", graveyard: "torch", christmas: "gaslamp", newyear: "lamp", halloween: "torch",
                           valentine: "gaslamp", funfair: "lamp", botanical: "gaslamp", underwater: "torch", skycity: "lamp", space: "lamp", scifi: "lamp", zoo: "gaslamp",
                           ruins: "brazier", toytown: "gaslamp", city: "lamp", meadow: "gaslamp", farmland: "gaslamp", lakeside: "gaslamp", autumn: "torch",
                           forest: "torch", enchanted: "torch", desert: "torch", seaside: "torch", cavern: "torch",
                           highland: "brazier", snow: "brazier" };
function playLightOf(region) {
  return PLAY_LIGHT_SPRITES[region.lights] || PLAY_LIGHT_SPRITES[PLAY_LAND_LIGHTS[region.biome]] || "streetLamp";
}

const intersects = (r, x0, y0, x1, y1) => r[0] < x1 && r[2] > x0 && r[1] < y1 && r[3] > y0;

/* One block laid: the block's tiles and a margin round them - laid whole, at once (playLaySteps run to its end). */
function playLayBlock(index, cx, cy) {
  const steps = playLaySteps(index, cx, cy);
  for (;;) { const step = steps.next(); if (step.done) return step.value; }
}
/* A BLOCK LAID A FEW ROWS AT A TIME (the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的"): laying a block is
   ~100-200 ms of the page's thread - while walking, one laid in a frame held that frame that long, the walk jerking on
   each. Its steps (a row of its tiles, a stage) stop where they are (`yield`), so a block is laid over many frames, a
   few milliseconds in each (playBlockSlice; play.js playPrepWork); what needs it at once lays it whole (playLayBlock). */
/* WHAT A ROAD MAY PASS OVER (playLay; the user, 2026-11-26): what stops no step anyway - as the item loop of
   playLaySteps says it: what hangs, lies flat or is walked through. */
function playRoadPassesOver(item) {
  if (PLAY_WALL_KINDS.has(item.kind) || PLAY_UNDER_KINDS.has(item.kind) || item.on || item.hang) return true;
  return PLAY_WALK_THROUGH.has(item.kind) && !item.picture_url && !item.picture && !item.pixels;
}
function* playLaySteps(index, cx, cy) {
  const M = PLAY_LAY_MARGIN, W = PLAY_CHUNK + 2 * M;
  const x0 = cx * PLAY_CHUNK - M, y0 = cy * PLAY_CHUNK - M, x1 = x0 + W, y1 = y0 + W, count = W * W;
  const regions = index.regions;
  const ground = new Array(count), under = new Array(count), solid = new Uint8Array(count), kept = new Uint8Array(count);
  const doorway = new Uint8Array(count), none = new Uint8Array(count), owner = new Uint8Array(count);
  const nearest = new Uint8Array(count), light = new Float32Array(count * 7), inside = new Uint8Array(count);
  const far = new Uint8Array(count), sea = new Uint8Array(count), shore = new Uint8Array(count);   // from every place; the sea; its shore
  const rim = new Uint8Array(count);           // a dry land's own edge (playEdgeOf)
  const seen = new Uint8Array(count);          // something drawn there that shows it stands in the way (playSolidSeen)
  const plain = new Uint8Array(count);         // a land's own ground, as laid in step 1 (its seam with the next, playLandSeam)
  const at = (x, y) => (x >= x0 && x < x1 && y >= y0 && y < y1 ? (y - y0) * W + (x - x0) : -1);
  // 1. Whose ground, its patches, its light; beyond the edge, nothing.
  const reach = playReach(index, x0, y0, W);
  yield;
  for (let y = y0; y < y1; y += 1) {
    for (let x = x0; x < x1; x += 1) {
      const { a, b, toB, gap } = playWhoseWinding(index, x, y);
      const i = at(x, y);
      // ONE LAND A TILE, ALONG ONE WINDING LINE (the user, 2026-11-24: "这个地块交界处的混乱要改掉" - single tiles of the
      // other land's ground, its plants and lamps, scattered ten tiles deep each side): the land nearest the point the
      // border's noise moved it to (playWhoseWinding) - never a chance drawn tile by tile.
      const mine = a;
      owner[i] = mine;
      nearest[i] = a;
      const land = regions[mine].land;
      // Its ground in patches, not squares scattered: the list's first most of it, each next where smooth noise is
      // higher - a park in the city, a bare patch in the forest.
      const shade = playNoise(x, y, 1, 6);
      const pick = shade < 0.55 ? 0 : Math.min(land.ground.length - 1, 1 + Math.floor((shade - 0.55) / 0.45 * (land.ground.length - 1)));
      ground[i] = under[i] = land.ground[pick];
      plain[i] = 1;                                // its own ground (unless what follows makes it else)
      const pa = playPaletteAt(regions[a], x, y);
      const pb = b < 0 ? pa : playPaletteAt(regions[b], x, y);
      const wa = regions[a].land.wash || [0, 0, 0, 0], wb = b < 0 ? wa : regions[b].land.wash || [0, 0, 0, 0];
      const mix = (p, q) => p + (q - p) * toB;
      for (let k = 0; k < 3; k += 1) light[i * 7 + k] = mix(pa[0][k], pb[0][k]);
      const washA = [...pa[1]], washB = [...pb[1]];             // the palette's wash and the land's - the stronger
      if (wa[3] > washA[3]) washA.splice(0, 4, ...wa);
      if (wb[3] > washB[3]) washB.splice(0, 4, ...wb);
      for (let k = 0; k < 4; k += 1) light[i * 7 + 3 + k] = mix(washA[k], washB[k]);
      // THE LAND'S OWN SHAPE (playLandReach): its coast, the sea past it, the dark past that - a land of the sky or of
      // space its own void; between two lands not joined, a strait.
      const d0 = reach(x, y);
      const islands = (regions[a].layout || "") === "islands";
      // ITS CHOSEN OUTLINE (playLandShapeOut): its coast where the outline is - land within it, and a little round
      // what stands past it - else by what stands there.
      const shapeOut = playLandShapeOut(regions[a], x, y);
      // (Shaped: its reach two tiles past the outline's own distance - the shore just inside it, the sea or its wild
      // just past it; what stands past the outline keeps two tiles of ground round it.)
      const landReach = shapeOut === null ? playLandReach(x, y, islands) : 2;
      const d = shapeOut === null ? d0 : Math.max(0, Math.min(shapeOut + 2, d0 <= 2 ? d0 : 255));
      // The strait as wide as noise says, here two tiles each side, there seven - a shore, not a ruled line.
      const straitHalf = 1.5 + 5.5 * playNoise(x, y, 51, 7);
      // ONLY BETWEEN THE LANDS (the user, 2026-11-19: "小地图上白框显示这里是黑的" - a strait was laid all along the line
      // between two lands, out past them both to no end: a dry land's edge woods there, far off the map): past the
      // lands' reach and their sea, the dark as anywhere - as far out as their open side's band (PLAY_OPEN_MOST), no
      // spur of it on past both (2026-11-24).
      const strait = d - landReach <= PLAY_OPEN_MOST && gap / 2 < straitHalf
        && !index.joined.has(`${Math.min(a, b)},${Math.max(a, b)}`);
      far[i] = Math.min(255, d);
      // WHAT LIES BETWEEN, AS THE AGENT SAID (meet): the void, a bank of cloud, a cliff, a wall, glass - else water.
      const between = strait && b >= 0 && index.meet ? index.meet.get(`${Math.min(a, b)},${Math.max(a, b)}`) : "";
      const betweenEdge = { clouds: "cloudbank", cliff: "cliffs", wall: "citywall" }[between];
      if (strait && between === "void") {
        none[i] = 1; ground[i] = under[i] = regions[a].land.void || "voidSky"; solid[i] = 1;
      } else if (strait && between === "glass") {
        ground[i] = under[i] = "glassDome"; solid[i] = 1; rim[i] = 1;
      } else if (strait && betweenEdge && PLAY_EDGES[betweenEdge]) {
        const edge = PLAY_EDGES[betweenEdge];
        ground[i] = under[i] = edge.ground[Math.floor(playHash(x, y, 33) * edge.ground.length)];
        rim[i] = 1;
      } else if (d > landReach || strait) {
        const out = strait ? Math.max(1, Math.min(d - landReach, PLAY_SEA_MOST), straitHalf - gap / 2) : d - landReach;
        const most = playOutMost(regions[a], strait);           // its sea, its edge or its sky this far; then the dark
        if (out > most || regions[a].land.void) {
          none[i] = 1; ground[i] = under[i] = (out <= most && regions[a].land.void) || "none"; solid[i] = 1;
        } else if (!playWetLand(regions[a])) {
          // ITS OWN EDGE, NOT THE SEA (the user, 2026-11-19: "我看你现在出来是海岛，好像之前都是海岛"): a land the feeling
          // made dry - a forest, a snowfield, a desert, a city - runs out in its own wild, not to be walked, then the dark.
          const edge = playEdgeOf(regions[a], x, y);
          // ITS GROUND IN PATCHES, NOT TILE BY TILE (the user, 2026-11-19: "为啥这些是黑底的" - asphalt and paving
          // picked at random each tile, a scatter of dark squares): its first most of it, the next where noise is higher.
          const patch = playNoise(x, y, 33, 6);
          ground[i] = under[i] = edge.ground[patch < 0.6 ? 0 : Math.min(edge.ground.length - 1,
            1 + Math.floor((patch - 0.6) / 0.4 * (edge.ground.length - 1)))];
          // GROWN SHUT ONLY IN A THIN BAND BY THE DARK (the user, 2026-11-24: "不是所有边缘都要用很密的东西拦住的"): the last
          // PLAY_EDGE_SHUT tiles before the dark are grown thick (claim) - what grows there stands in the way; the edge's
          // land nearer in is walked, its own ground, now and then something growing on it, as any land.
          if (out > most - PLAY_EDGE_SHUT) rim[i] = 1;
        } else {
          const deep = out > PLAY_SHALLOW;
          ground[i] = under[i] = deep ? (playHash(x, y, 5) < 0.5 ? "seaDeep" : "seaDeep2") : (playHash(x, y, 5) < 0.5 ? "water" : "water2");
          solid[i] = 1; sea[i] = 1;
        }
      } else if (landReach - d < 1.4 && !islands && playWetLand(regions[a])) {
        ground[i] = under[i] = PLAY_SHORE[regions[a].biome] || (playHash(x, y, 9) < 0.5 ? "sand" : "sand2");   // the shore
        shore[i] = 1;
      } else if (d >= PLAY_WILD_FROM && PLAY_WILD[regions[mine].biome]) {
        const wild = PLAY_WILD[regions[mine].biome];
        ground[i] = under[i] = wild.ground[Math.floor(playHash(x, y, 31) * wild.ground.length)];
      }
      if (none[i] || solid[i] || sea[i] || shore[i] || rim[i] || !land.ground.includes(ground[i])) plain[i] = 0;
    }
    yield;                                       // a row at a time (playLaySteps)
  }
  // 1b. WHERE TWO LANDS' GROUNDS MEET, A SEAM (playLandSeam): one tile wide, on one side only - laid, not mixed.
  for (let y = y0 + 1; y < y1 - 1; y += 1) {
    for (let x = x0 + 1; x < x1 - 1; x += 1) {
      const i = at(x, y);
      if (!plain[i]) continue;
      for (const j of [i - 1, i + 1, i - W, i + W]) {
        if (owner[j] < owner[i] && plain[j] && playLandSeam(regions[owner[i]], regions[owner[j]])) {
          ground[i] = under[i] = PLAY_LAND_SEAM[Math.min(PLAY_LAND_SEAM.length - 1, Math.floor(playNoise(x, y, 13, 8) * PLAY_LAND_SEAM.length))];
          plain[i] = 0;
          break;
        }
      }
    }
  }
  const put = (x, y, piece, block = false, keep = 0) => {
    const i = at(x, y);
    if (i < 0) return;
    ground[i] = piece; solid[i] = block ? 1 : 0;
    if (keep) kept[i] = keep;
  };
  const pathOf = (x, y) => { const i = at(x, y); const land = regions[i < 0 ? 0 : owner[i]].land; return land.path[Math.floor(playHash(x, y, 3) * land.path.length)]; };
  const road = (x, y, piece) => {
    const i = at(x, y);
    if (i < 0 || kept[i] === 1 || kept[i] === 3) return;
    const wet = ground[i].startsWith("water") || sea[i];
    none[i] = 0;                                    // a road reaches on, into the dark if it must
    put(x, y, wet ? "bridge" : (piece || pathOf(x, y)), false, 2);
  };
  // 2. Water: the land's lakes and coasts, by smooth noise.
  for (let y = y0; y < y1; y += 1) {
    for (let x = x0; x < x1; x += 1) {
      const i = at(x, y), land = regions[owner[i]].land;
      if (!none[i] && !solid[i] && land.water && playNoise(x, y, 11) < land.water * 0.9) put(x, y, playHash(x, y, 5) < 0.5 ? "waterFresh" : "waterFresh2", true);
    }
    if ((y - y0) % 8 === 7) yield;
  }
  // The rooms' footprints first known (the islands' water stays off them).
  // A project's plot first: its places are laid over it.
  const rooms = index.zones.filter((one) => intersects(one.rect, x0, y0, x1, y1))
    .sort((p, q) => (q.zone.plot ? 1 : 0) - (p.zone.plot ? 1 : 0));
  for (const one of rooms) {
    const [rx0, ry0, rx1, ry1] = one.garden ? one.rect : [one.zone.x, one.zone.y, one.zone.x + one.zone.w + 2, one.zone.y + one.zone.h + 6];
    for (let y = Math.max(ry0, y0); y < Math.min(ry1, y1); y += 1) for (let x = Math.max(rx0, x0); x < Math.min(rx1, x1); x += 1) kept[at(x, y)] = 1;
  }
  // 3. A river through a river region's row below its middle - ON ITS LAND ONLY, WINDING (the user, 2026-11-20: "为啥这里
  //    地形会有一条矩形" - a straight band six tiles wide was laid from eight tiles past the land on each side, over the
  //    sea and its shore too, a rectangle of light water across the deep): it bends and narrows by noise, and stops where
  //    the land does - never over the sea, the shore, the land's own edge or the dark.
  for (const region of regions) {
    if ((region.layout || "") !== "river") continue;
    const r = region.rect, ry = region.oy + PLAY_CELL[1] + 4;
    for (let x = Math.max(r[0], x0); x < Math.min(r[2], x1); x += 1) {
      const bend = Math.round((playNoise(x, ry, 61, 18) - 0.5) * 10), wide = 3 + Math.round(playNoise(x, ry, 67, 9) * 3);
      for (let dy = 0; dy < wide; dy += 1) {
        const y = ry + bend + dy, i = at(x, y);
        if (i >= 0 && !kept[i] && !none[i] && !sea[i] && !shore[i] && !rim[i]) {
          put(x, y, playHash(x, y, 5) < 0.5 ? "waterFresh" : "waterFresh2", true);
        }
      }
    }
  }
  // 4. THE PATHS (playLay): as each region's layout lays them - a street in a grid, a boardwalk round islands, a
  //    bridge over water; the first steps from a door kept clear.
  for (let by = Math.floor(y0 / PLAY_CHUNK); by <= Math.floor((y1 - 1) / PLAY_CHUNK); by += 1) {
    for (let bx = Math.floor(x0 / PLAY_CHUNK); bx <= Math.floor((x1 - 1) / PLAY_CHUNK); bx += 1) {
      for (const [x, y, one] of index.pathBlocks.get(`${bx},${by}`) || []) {
        const i = at(x, y);
        if (i < 0) continue;
        // Its road's own pieces (playRoadPieces), never the land's under this tile - and of its few (dirt, dirt2) one
        // in patches along it, not one tile and the next (2026-11-24: "这个地块交界处的混乱要改掉").
        const pieces = one.pieces || playRoadPieces(regions[one.region], one.material);
        road(x, y, pieces[Math.min(pieces.length - 1, Math.floor(playNoise(x, y, 3, 8) * pieces.length))]);
        if (index.doorways.has(`${x},${y}`)) doorway[i] = 1;
      }
    }
  }
  yield;
  // 5. The rooms: walls in the region's material, floors, doors - and the way from each door down to its road.
  for (const one of rooms) {
    const zone = one.zone;
    const style = PLAY_STYLES[zone.style];
    // ITS OWN MATERIALS (agent/playmade.py; the user, 2026-11-19: "墙壁，地板的style再给不同的素材"): the floor and the
    // walls its design chose, else its style's, else its kind's.
    const wallMat = zone.wall_material && typeof PLAY_ROOM_MATERIALS !== "undefined"
      ? (PLAY_ROOM_MATERIALS.walls || {})[zone.wall_material] || ((play.made && play.made.walls) || {})[zone.wall_material] || null
      : null;                                                    // built in, else made by the agent (agent/playmade.py)
    const arch = `~${(wallMat && wallMat.set) || (style && style[0]) || one.region.architecture || "sandstone"}`
      + (wallMat && wallMat.svg ? `^${zone.wall_material}` : "");      // its own face over the set's (playWallTile)
    const floor = (zone.floor_material && typeof playFloorPiece === "function" && playFloorPiece(zone.floor_material))
      || (style && style[1]) || PLAY_FLOORS[zone.kind] || "wood";
    if (one.garden) {
      // AN OPEN PLACE: its edge, its ground; a pool's water two in from its edge; a park's path round it.
      const [fx, fy, fw, fh] = playFloorOf(zone);
      const ground2 = PLAY_FLOORS[zone.kind] || "grass";
      const pool = zone.kind === "pool" && fw >= 7 && fh >= 6;
      const nature = playNatural(zone);
      for (let y = fy - 1; y <= fy + fh; y += 1) {
        for (let x = fx - 1; x <= fx + fw; x += 1) {
          const edge = y === fy - 1 || y === fy + fh || x === fx - 1 || x === fx + fw;
          const ring = zone.kind === "park" && !edge && (y === fy || y === fy + fh - 1 || x === fx || x === fx + fw - 1);
          const wet = pool && x >= fx + 2 && x < fx + fw - 2 && y >= fy + 2 && y < fy + fh - 2;
          const made = !edge && nature.get(`${x},${y}`);
          // ITS OWN OUTLINE (agent/playgreat.py shape_has; the user, 2026-11-19: "你的区域可以是圆形的，平行四边形的，不一定是
          // 长方形"): a great ground, and each open part of it, only where its shape is - the land's own round it.
          if (zone.shape && !playShapeHas(zone.shape, [fx, fy, fw, fh], x, y)) continue;
          // NO RING ROUND IT (the user, 2026-11-19: "这个开放space, 没有必要旁边也有一个圈的地块"; "所有开放space都是，
          // 不需要地块"; "不需要周围一圈的地块"; then "这块地也是要铺满的，你现在看起来这个路像没走到这个空地一样（差一格）"):
          // its own ground out to its edge - the road, which comes to that edge, running onto it.
          if (zone.plot) {                                     // a project's ground: its roads kept across it
            const i0 = at(x, y);
            if (i0 >= 0 && kept[i0] === 2) continue;
          }
          if (made) {
            put(x, y, made[0], made[1], 1);
            const i1 = at(x, y);
            if (made[1] && i1 >= 0) seen[i1] = 1;               // a mountain's rock, under a coaster's track: its own
          }
          else put(x, y, wet ? (playHash(x, y, 5) < 0.5 ? "waterFresh" : "waterFresh2") : ring ? "dirt" : ground2, wet, 1);
          const i = at(x, y);
          if (i >= 0) none[i] = 0;
        }
      }
      continue;
    }
    const zx0 = zone.x, zy0 = zone.y, zx1 = zone.x + zone.w + 1, yb = zone.y + 3 + zone.h;
    const door = one.door;
    // HOW OPEN IT IS (agent/playworld.py FORMS; the user, 2026-11-18: "需要有一些半开放的设计"): a pavilion's walls only
    // pillars, every few tiles, and its back eaves; a hall open in front; round a court, its middle an open yard.
    const form = zone.form || "closed";
    const pavilion = form === "pavilion", openFront = form !== "closed";
    const court = form === "u_court" ? [zx0 + Math.max(3, Math.floor(zone.w / 4)), zy0 + 3 + Math.max(2, Math.floor(zone.h / 3)),
                                        zx1 - Math.max(3, Math.floor(zone.w / 4)), yb + 2] : null;
    const yard = (x, y) => court && x > court[0] && x < court[2] && y >= court[1] && y <= court[3];
    for (let x = zx0; x <= zx1; x += 1) {
      const end = x === zx0 ? "L" : x === zx1 ? "R" : "";
      put(x, zy0, (end === "L" ? "wallTL" : end === "R" ? "wallTR" : "wallT") + arch, true, 1);
      if (pavilion) {                                          // its eaves at the back; under them, its floor
        put(x, zy0 + 1, (end || (x - zx0) % 4 === 0 ? "wallSide" : "faceLo") + arch, true, 1);
        put(x, zy0 + 2, floor, false, 1);
        const i2 = at(x, zy0 + 2);
        if (i2 >= 0) inside[i2] = 1;
      } else {
        put(x, zy0 + 1, (end ? "wallSide" : "faceHi") + arch, true, 1);
        put(x, zy0 + 2, (end ? "wallSide" : "faceLo") + arch, true, 1);
      }
      for (let y = zy0 + 3; y < yb; y += 1) {
        if (yard(x, y)) { put(x, y, playHash(x, y, 37) < 0.15 ? "flowers" : "grass", false, 1); continue; }
        // AN OPEN SIDE ALL OPEN (the user, 2026-11-19: "半开放设计，不存在门上两个柱子的情况，一个地方开了就是这个边全空"):
        // a pavilion's sides only its corner posts.
        // NO POSTS (the user, 2026-11-19: "旁边4个柱子块既然是开放空间，就不用那4个突兀的块"): a pavilion open all round,
        // its sides nothing standing - only its eaves at the back.
        const wall = end && !pavilion;
        put(x, y, wall ? "wallSide" + arch : floor, Boolean(wall), 1);
        const i = at(x, y);
        if (i >= 0 && !wall) inside[i] = 1;
      }
      if (openFront) {                                         // open in front: its floor out to the step, the edge all open
        for (let y = yb; y <= yb + 2; y += 1) {
          const pillar = y === yb && Boolean(end) && !pavilion;  // a hall's side walls end at a corner; a pavilion none
          if (yard(x, y)) put(x, y, "grass", false, 1);
          else put(x, y, pillar ? "wallSide" + arch : floor, pillar, 1);
          const i = at(x, y);
          if (i >= 0 && !pillar) inside[i] = 1;
        }
      } else if (x >= door && x < door + PLAY_DOOR_W) {                // the door, two wide
        for (let y = yb; y <= yb + 2; y += 1) { put(x, y, floor, false, 1); const i = at(x, y); if (i >= 0) inside[i] = 1; }
      } else {
        const capped = x === door - 1 ? "doorL" : x === door + PLAY_DOOR_W ? "doorR" : "";
        put(x, yb, (end === "L" ? "wallBL" : end === "R" ? "wallBR" : capped || "wallT") + arch, true, 1);
        put(x, yb + 1, (end === "L" ? "outHiL" : end === "R" ? "outHiR" : "faceHi") + arch, true, 1);
        put(x, yb + 2, (end === "L" ? "outLoL" : end === "R" ? "outLoR" : "faceLo") + arch, true, 1);
      }
      for (let y = zy0; y <= yb + 2; y += 1) { const i = at(x, y); if (i >= 0) none[i] = 0; }
    }
    const outlined = Boolean(zone.shape && zone.shape.kind && zone.shape.kind !== "rect");
    if (outlined) {                                           // any room, a great ground's hall too
      // ITS OWN OUTLINE (playShapedRoom): within its box its outline's floor, its edge a wall; past the outline the
      // land's own ground; the box's walls only where the outline meets them.
      const shaped = playShapedRoom(zone, door), [fx, fy, fw, fh] = shaped.box;
      const has = (x, y) => shaped.inside.has(`${x},${y}`);
      const outside = (x, y) => { const i = at(x, y); if (i >= 0) { ground[i] = under[i]; solid[i] = 0; inside[i] = 0; } };
      for (let y = fy; y < fy + fh; y += 1) for (let x = fx; x < fx + fw; x += 1) {
        const key = `${x},${y}`, i = at(x, y);
        if (i < 0) continue;
        if (shaped.rim.has(key)) { ground[i] = "wallT" + arch; solid[i] = 1; inside[i] = 1; } else if (!has(x, y)) outside(x, y);
      }
      for (let x = zx0; x <= zx1; x += 1) {                     // the walls at the top and the bottom
        const col = Math.min(fx + fw - 1, Math.max(fx, x));
        if (!has(col, fy)) for (let y = zy0; y < fy; y += 1) outside(x, y);
        if (!has(col, fy + fh - 1)) for (let y = yb; y <= yb + 2; y += 1) outside(x, y);
      }
      for (let y = fy; y < fy + fh; y += 1) {                   // and at the sides
        if (!has(fx, y)) outside(zx0, y);
        if (!has(fx + fw - 1, y)) outside(zx1, y);
      }
    }
    // The walls inside a building of more than a cell, in its material.
    const tint = wallMat ? wallMat.tint : PLAY_STYLE_WALLS[zone.style];      // a material's face its own colour
    if (tint) {
      for (let y = zy0; y <= yb + 2; y += 1) for (let x = zx0; x <= zx1; x += 1) {
        const i = at(x, y);
        if (i >= 0 && solid[i] && !inside[i]) { const k = i * 7; light[k + 3] = tint[0]; light[k + 4] = tint[1]; light[k + 5] = tint[2]; light[k + 6] = tint[3]; }
      }
    }
    const insideWalls = form === "pavilion" || outlined ? new Set() : playInnerWalls(zone);
    for (const key of insideWalls) {
      const [wx, wy] = key.split(",").map(Number);
      const i = at(wx, wy);
      // A wall down the building drawn as a wall's side; one across it as a wall's top seen from above.
      const across = insideWalls.has(`${wx - 1},${wy}`) || insideWalls.has(`${wx + 1},${wy}`);
      if (i >= 0) { ground[i] = (across ? "wallT" : "wallSide") + arch; solid[i] = 1; inside[i] = 1; }
    }
    yield;                                       // a room at a time
  }
  // ROOMS OF ONE BUILDING (agent/playworld.py _join_halls; the user, 2026-11-19: "真正连通，允许有的连通有的不，像一个个
  // 房间"): a door through the wall two halls share, two tall, in the floor of the room it opens from.
  for (const one of rooms) {
    const zone = one.zone, style = PLAY_STYLES[zone.style];
    const floor = (style && style[1]) || PLAY_FLOORS[zone.kind] || "wood";
    for (const way of zone.inner_doors || []) {
      for (let y = way.y; y < way.y + 2; y += 1) {
        put(way.x, y, floor, false, 1);
        const i = at(way.x, y);
        if (i >= 0) inside[i] = 1;
      }
    }
  }
  // The things in the rooms stand in the way (the user: "agent家居什么没有碰撞阻拦") - all but what hangs or lies flat.
  for (const item of index.items) {
    if (PLAY_WALL_KINDS.has(item.kind) || PLAY_UNDER_KINDS.has(item.kind) || item.on || item.hang) continue;
    if (PLAY_WALK_THROUGH.has(item.kind) && !item.picture_url && !item.picture && !item.pixels) continue;   // a room's lamp too
    if (item.kind === "piece") {
      // A GREAT PIECE stands in the way on its ground - but for its way in, two tiles at the middle of its foot.
      // its way in where its picture put it (agent/playpieces.py read_svg "entrance") - and ONLY there (the user,
      // 2026-11-21: "有的地方block有的地方没有，看不清区别" - a picture with no door had a gap at the middle of its foot):
      // no entrance drawn, its whole ground stands in the way. Its ground and its way in are drawn (play.js
      // playPieceGroundDraw), so what stops the walker is seen.
      const way = (item.spec && item.spec.entrance) || null;
      for (let dy = 0; dy < item.h; dy += 1) for (let dx = 0; dx < item.w; dx += 1) {
        const x = item.x + dx, y = item.y + dy;
        if (way && dy === item.h - 1 && dx >= way[0] && dx <= way[way.length - 1]) continue;
        const i = at(x, y);
        if (i >= 0) { solid[i] = 1; seen[i] = 1; }
      }
      continue;
    }
    const [iw, ih] = playItemSize(item);                 // a thing made large stands in the way as large
    const items = typeof PLAY_ITEMS !== "undefined" ? PLAY_ITEMS : {};
    const plain = typeof playItemScale !== "function" || playItemScale(item) === 1;
    const look = plain && !item.picture_url && !item.picture && !item.pixels
      ? (Array.isArray(items[item.kind]) ? items[item.kind] : Array.isArray(PLAY_SCENERY[item.kind]) ? PLAY_SCENERY[item.kind] : null) : null;
    for (let dy = 0; dy < ih; dy += 1) {
      for (let dx = 0; dx < iw; dx += 1) {
        const i = at(item.x + dx, item.y + dy);
        if (i >= 0 && (!look || playTileDrawn(look, dx, dy))) { solid[i] = 1; seen[i] = 1; }
      }
    }
  }
  yield;
  // 6. The landmarks, on their paved squares.
  const deco = [];
  const place = (name, x, y, region) => {
    const spec = PLAY_SCENERY[name];
    if (!spec) return;
    const underfoot = PLAY_UNDERFOOT.has(name) || PLAY_WALK_THROUGH.has(name);
    for (let dy = 0; dy < spec[4]; dy += 1) {
      for (let dx = 0; dx < spec[3]; dx += 1) {
        const i = at(x + dx, y + dy);
        if (i < 0) continue;
        if (!underfoot && playTileDrawn(spec, dx, dy)) { solid[i] = 1; seen[i] = 1; }
        kept[i] = kept[i] || 4;
      }
    }
    const sound = PLAY_SCENERY_SOUND[name] || (PLAY_BIRD_TREES.has(name) && playHash(x, y, 29) < 0.3 ? "birds" : "");
    deco.push({ spec, x, y, region, name, sound });
  };
  for (const mark of index.landmarks) {
    const [sx0, sy0, sx1, sy1] = mark.square;
    if (!intersects([sx0 - 3, sy0 - 3, sx1 + 3, sy1 + 3], x0, y0, x1, y1)) continue;
    for (let y = sy0; y < sy1; y += 1) for (let x = sx0; x < sx1; x += 1) { put(x, y, mark.paving, false, 3); const i = at(x, y); if (i >= 0) none[i] = 0; }
    for (const [name, dx, dy] of PLAY_LANDMARKS[mark.landmark]) place(name, mark.cx + dx, mark.cy + dy, mark.region);
  }
  // 6b. BESIDE THE ROADS, AS THE ART DIRECTOR SAID (agent/playworld.py _aesthetics; the user, 2026-11-20: "所有道路，应该有路沿
  //     把它和空地区分开 ... 让agent决定要加什么路沿，弄好形状之后代码加（另外要注意处理比如宽路和窄路的区别，多个黏在一起的视觉
  //     效果）"): each road tile's free side - never another road's tile, so where roads run together or a road is wide
  //     nothing stands between them - its edge (stones, a hedge, flowers, posts), now and then a thing (a bench, a bin,
  //     a lamp, a planter, a hydrant, a sign), and the land's street lights as far apart as its night says.
  const looks = (play.world && play.world.road_looks) || {};
  // A hedge stands in the way: grown along a road less closely (the user, 2026-11-23: "要少点block move的东西").
  const EDGE_SPRITES = { stones: ["greyRock2", 0.2], hedge: ["bush", 0.3], flowers: ["redFlower", 0.4], posts: ["", 0.12] };
  const THING_SPRITES = { bench: "bench", bin: "bin", planter: "planter", hydrant: "hydrant", signpost: "signpost" };
  for (let y = y0; y < y1; y += 1) {
    for (let x = x0; x < x1; x += 1) {
      const road = index.paths.get(`${x},${y}`);
      if (!road) continue;
      const region = regions[road.region] || regions[0];
      const look = looks[road.material || (region.road || {}).material || "dirt"] || null;
      const night = region.night || {};
      for (const [dx, dy] of [[0, -1], [0, 1], [-1, 0], [1, 0]]) {
        const sx = x + dx, sy = y + dy, j = at(sx, sy);
        if (j < 0 || index.paths.has(`${sx},${sy}`) || kept[j] || solid[j] || none[j] || doorway[j] || sea[j]) continue;
        // ITS OWN LAND'S (2026-11-24, "这个地块交界处的混乱要改掉"): a lamp, a bench beside a road crossing into the next
        // land is that land's, where it stands - not the road's first land's carried over the border.
        const here = regions[owner[j]] || region, hereNight = here.night || {};
        const every = Math.max(3, (look && look.every) || 99), lampsEvery = Math.max(4, hereNight.lamps_every || 0);
        if (hereNight.lamps_every && (sx * 7 + sy * 13) % lampsEvery === 0) { place(playLightOf(here), sx, sy, here); break; }
        if (look && look.things && look.things.length && (sx * 5 + sy * 11) % every === 0 && playHash(sx, sy, 91) < 0.7) {
          const thing = look.things[Math.floor(playHash(sx, sy, 92) * look.things.length)];
          place(thing === "lamp" ? playLightOf(here) : THING_SPRITES[thing], sx, sy, here);
          break;
        }
        const edge = look && EDGE_SPRITES[look.edge];
        if (edge && playHash(sx, sy, 93) < edge[1] * (road.wide ? 1.3 : 1)) {
          place(edge[0] || playLightOf(here), sx, sy, here);
          break;
        }
      }
    }
    if ((y - y0) % 8 === 7) yield;
  }
  // 7. WHAT GROWS, decided tile by tile from where it is: a tile may hold something if it is free and a step from every
  //    room, door's way and solid thing; by a road, the theme's, else the land's; a solid one only where no neighbour
  //    has a stronger claim - so two never stand side by side, and it is the same whichever block is laid first.
  const near = (x, y, test) => { for (let dy = -1; dy <= 1; dy += 1) for (let dx = -1; dx <= 1; dx += 1) { const j = at(x + dx, y + dy); if (j >= 0 && test(j)) return true; } return false; };
  const claim = (x, y) => {
    const i = at(x, y);
    if (i < 0 || kept[i] || solid[i] || none[i]) return null;
    if (rim[i]) {
      // ITS EDGE GROWN SHUT (the user, 2026-11-19: "比如是个原始森林，你那些挡路的格子可以全部种上挡路的植物之类（根据不同的
      // 场景，挡路元素不一样）"): every tile of it one of what stands there in its scene - trees close in a primeval
      // forest, pines and rocks in the snow, cacti in the sand - seen, and not walked through.
      const name = playStandingOf(regions[owner[i]], x, y);
      return name ? { name, region: regions[owner[i]], strength: playHash(x, y, 61), underfoot: false, rim: true } : null;
    }
    if (near(x, y, (j) => kept[j] === 1 || doorway[j] || kept[j] === 3 || (solid[j] && !ground[j].startsWith("water")))) return null;
    const region = regions[owner[i]];
    // A YARD ROUND EVERY BUILDING (the user: the world as rich as the life): two or three tiles out, what suits the place.
    const yard = playYardOf(index, x, y);
    if (yard && playHash(x, y, 89) < 0.3) {
      let name = yard[Math.floor(playHash(x, y, 97) * yard.length)];
      if (name === "streetLamp") name = playLightOf(region);
      const spec = PLAY_SCENERY[name];
      if (spec && spec[3] === 1 && spec[4] <= 2) {
        // A yard's thing in the way, half as often (PLAY_FEWER_IN_WAY).
        if (!PLAY_UNDERFOOT.has(name) && playHash(x, y, 71) < PLAY_FEWER_IN_WAY) return null;
        return { name, region, strength: playHash(x, y, 61), underfoot: PLAY_UNDERFOOT.has(name) };
      }
    }
    const byRoad = [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([dx, dy]) => { const j = at(x + dx, y + dy); return j >= 0 && kept[j] === 2; });
    let name = "";
    if (byRoad) {
      const props = PLAY_THEMES[region.theme] || PLAY_THEMES.quiet;
      // A street lamp by the way now and then (the user: "夜晚周围暗，但是有路灯"), else the theme's.
      if (playHash(x, y, 83) < 0.045) name = "streetLamp";
      else if (playHash(x, y, 13) < 0.09) name = props[Math.floor(playHash(x, y, 17) * props.length)];
    } else if (shore[i]) {
      if (playHash(x, y, 19) < 0.03) name = "seaRock";                    // a rock now and then on the shore
    } else if (PLAY_LAND_STYLE[region.biome]) {
      name = playStyledThing(PLAY_LAND_STYLE[region.biome], x, y, far[i]);   // its own way (fields, graves, enclosures...)
    } else if (far[i] >= PLAY_WILD_FROM) {
      // THE WILD, far from every place: a mountain's rock and pines, or a forest close - the further, the closer.
      // A BUILT LAND'S WILD SPARSE (the user, 2026-12-02: "可以的" - a launch site's open pavement grew denser with
      // hydrants, bins and robots the further from every place): its own few things, as thin far as near.
      const wild = PLAY_WILD[region.biome] || PLAY_BUILT_WILD[region.biome];
      const grows = wild ? wild.grows : region.land.grows, thick = wild ? wild.thick : region.land.thick * 1.5 * Math.min(4, 1 + (far[i] - PLAY_WILD_FROM + 1) * 0.6);
      if (playHash(x, y, 19) < thick) name = grows[Math.floor(playHash(x, y, 23) * grows.length)];
    } else if (playHash(x, y, 19) < region.land.thick * 1.5) {
      name = region.land.grows[Math.floor(playHash(x, y, 23) * region.land.grows.length)];
    }
    // A STREET'S THINGS BY A ROAD ONLY (the user, 2026-12-02: "可以的"): a hydrant, a bin, a planter never out on open ground.
    if (!byRoad && PLAY_STREET_THINGS.has(name)) name = "";
    if (name === "streetLamp") name = playLightOf(region);
    const spec = name && PLAY_SCENERY[name];
    if (!spec || spec[3] !== 1 || spec[4] > 2) return null;
    // FEWER THINGS IN THE WAY WHERE ONE WALKS (the user, 2026-11-23: "要少点block move的东西" - asked, the things that block
    // walking): by the roads and over the lived land, a thing that stands in the way grows half as often; what is
    // stepped over (flowers, ferns, mushrooms) as before; the wild far from every place stays as close as it was.
    if (!PLAY_UNDERFOOT.has(name) && far[i] < PLAY_WILD_FROM && playHash(x, y, 71) < PLAY_FEWER_IN_WAY) return null;
    return { name, region, strength: playHash(x, y, 61), underfoot: PLAY_UNDERFOOT.has(name) };
  };
  const animals = [];
  for (let y = y0 + 2; y < y1 - 2; y += 1) {
    for (let x = x0 + 2; x < x1 - 2; x += 1) {
      const mine = claim(x, y);
      if (!mine) continue;
      if (!mine.underfoot && !mine.rim) {          // an edge grown shut: side by side, every tile
        let beaten = false;
        // A DENSE LAND (the primeval forest - the user: "另外还有原始森林type"): only a neighbour beside it, not one
        // across its corner, keeps a tree from growing - the trees close, corner to corner.
        const dense = mine.region.land.dense || mine.rim;
        for (let dy = -1; dy <= 1 && !beaten; dy += 1) {
          for (let dx = -1; dx <= 1; dx += 1) {
            if (!dx && !dy) continue;
            if (dense && dx && dy) continue;
            const other = claim(x + dx, y + dy);
            if (other && !other.underfoot && other.strength > mine.strength) { beaten = true; break; }
          }
        }
        if (beaten) continue;
      }
      // AN ANIMAL OF THE FIELDS LIVES (the user, 2026-11-18: "这些你可以把它们变成动的画"): not a still picture - one that
      // walks about where it was laid (play-act.js playResidents).
      if (playAlive(mine.name)) { animals.push({ name: mine.name, x, y }); continue; }
      deco.push({ spec: PLAY_SCENERY[mine.name], x, y, region: mine.region, name: mine.name, tall: PLAY_SCENERY[mine.name][4] > 1,
                  sound: PLAY_SCENERY_SOUND[mine.name] || (PLAY_BIRD_TREES.has(mine.name) && playHash(x, y, 29) < 0.3 ? "birds" : "") });
    }
    if ((y - y0) % 2 === 1) yield;
  }
  // NO WALL UNSEEN (the user, 2026-11-19: "这里好像有个隐形的墙，走不过去"): the edge's own ground is walked like any; only
  // what grows on it stands in the way (above), and the dark past it.
  if (index.closed) {                       // the house alone: every tile past its walls dark, nothing growing there
    for (let y = y0; y < y1; y += 1) {
      for (let x = x0; x < x1; x += 1) {
        const i = at(x, y);
        const house = index.zones.some((z) => x >= z.rect[0] && x < z.rect[2] && y >= z.rect[1]
                                             && y < z.rect[3] - (z.garden ? 0 : 2));
        if (!house) { none[i] = 1; solid[i] = 1; ground[i] = under[i] = "none"; }
      }
    }
    deco.length = 0;
    animals.length = 0;
  }
  for (const one of deco) {                 // what grows stands in the way too, unless stepped over
    if (PLAY_UNDERFOOT.has(one.name) || PLAY_WALK_THROUGH.has(one.name)) continue;
    const i = at(one.x, one.y);
    if (i >= 0) { solid[i] = 1; seen[i] = 1; }
  }
  // NO WALL UNSEEN, EVER (the user, 2026-11-19: "这里好像有个隐形的墙，走不过去"; "你要防止未来出现这个情况呀"): a tile
  // stands in the way only where it shows it - a thing or a plant drawn on it, or ground that is a wall, water, lava or
  // the dark. Whatever else made it solid, it is walked.
  // A ROAD IS ALWAYS WALKED (the user, 2026-11-26: "你设计的时候用代码保证，道路上是不存在挡路的东西的"): whatever was
  // laid on a road tile before (a thing on a plot, a landmark's scenery), it stops no step - and nothing is planted there.
  for (let i = 0; i < count; i += 1) if (kept[i] === 2) solid[i] = 0;
  // WHERE IT IS MEANT TO BLOCK, SOMETHING THAT BLOCKS (the user, 2026-11-19: "你设计该挡路的地方，你就种上挡路的东西"):
  // planted there, of its scene's own; only where nothing can stand is it opened.
  for (let i = 0; i < count; i += 1) {
    if (!solid[i] || seen[i] || playSolidSeen(ground[i])) continue;
    const x = x0 + (i % W), y = y0 + Math.floor(i / W), region = regions[owner[i]];
    const name = region && playStandingOf(region, x, y);
    if (name) {
      deco.push({ spec: PLAY_SCENERY[name], x, y, region, name, tall: PLAY_SCENERY[name][4] > 1, sound: "" });
      seen[i] = 1;
    } else solid[i] = 0;
  }
  // A BALUSTRADE IS NOT WALKED ON (the user, 2026-11-24: "我说的是这个围栏应该是不能踩上去的"): where a land's edge is drawn
  // as a balustrade (play.js playRimsOf / PLAY_RIM_LOOKS - the same stretch picked the same way, so what stops a step is
  // where it is drawn), its tile on the land's last row stands in the way - drawn, so never an unseen wall.
  if (typeof playRimsOf === "function") {
    for (let i = 0; i < count; i += 1) {
      if (none[i] || solid[i] || kept[i] === 2) continue;           // never on a road (2026-11-26)
      const bx = i % W, by = Math.floor(i / W);
      let edge = false;
      for (let dy = -1; dy <= 1 && !edge; dy += 1) {
        for (let dx = -1; dx <= 1; dx += 1) {
          const j = at(x0 + bx + dx, y0 + by + dy);
          if ((dx || dy) && j >= 0 && none[j]) { edge = true; break; }
        }
      }
      if (!edge) continue;
      const region = regions[owner[i]] || regions[0];
      const ways = playRimsOf(region);
      const wx = x0 + bx, wy = y0 + by;
      const way = ways[Math.min(ways.length - 1, Math.floor(playNoise(wx, wy, 77, PLAY_RIM_STRETCH) * ways.length))];
      if (way === "balustrade") { solid[i] = 1; seen[i] = 1; }
    }
  }
  yield;
  // 8. The land fades into the dark near the edge: the nearer, the darker.
  for (let y = y0 + 3; y < y1 - 3; y += 1) {
    for (let x = x0 + 3; x < x1 - 3; x += 1) {
      const i = at(x, y);
      if (none[i]) continue;
      let dist = 4;
      for (let dy = -3; dy <= 3 && dist > 1; dy += 1) {
        for (let dx = -3; dx <= 3; dx += 1) { const j = at(x + dx, y + dy); if (none[j]) dist = Math.min(dist, Math.max(Math.abs(dx), Math.abs(dy))); }
      }
      if (dist < 4) {
        // A LAND IN THE SKY WHITENS TOWARD ITS EDGE, NOT DARKENS (the user, 2026-11-21: "我说的边缘格子是这个黑色的边这里，变成白
        // 的"): past it is the sky, not the dark - lit as by the clouds round it.
        const sky = regions[owner[i]] && regions[owner[i]].land && regions[owner[i]].land.void === "voidSky";
        const k = i * 7, fade = (sky ? [0.5, 0.32, 0.16] : [0.55, 0.38, 0.2])[dist - 1] || 0;
        if (fade > light[k + 6]) {
          if (sky) { light[k + 3] = 250; light[k + 4] = 252; light[k + 5] = 255; } else { light[k + 3] = 27; light[k + 4] = 29; light[k + 5] = 34; }
          light[k + 6] = fade;
        }
      }
    }
    if ((y - y0) % 4 === 3) yield;
  }
  deco.sort((p, q) => p.y - q.y);
  // Each bush by where it stands, for a step to find it.
  const bushes = new Map();
  for (const one of deco) if (PLAY_RUSTLE.has(one.name)) { one.rustle = true; bushes.set(`${one.x},${one.y}`, one); }
  // FEW OF THEM (the user, 2026-11-18: "这些动物是有限制的（比如多少区域内不超过2个）"): of a block's own (those standing
  // in it, not its margin), PLAY_ANIMALS_A_BLOCK at most - the same ones each time.
  const own = animals.filter((one) => Math.floor(one.x / PLAY_CHUNK) === cx && Math.floor(one.y / PLAY_CHUNK) === cy)
    .sort((a, b) => playHash(a.x, a.y, 41) - playHash(b.x, b.y, 41)).slice(0, PLAY_ANIMALS_A_BLOCK);
  return { x0, y0, W, cx, cy, ground, under, solid, none, owner, nearest, light, inside, deco, bushes, animals: own };
}

/* A block, laid when first wanted; the longest unwanted let go of. One half laid (playBlockSlice) is laid on to its
   end, not begun again. */
function playBlock(index, cx, cy) {
  const key = `${cx},${cy}`;
  let block = index.laid.get(key);
  if (block) { index.laid.delete(key); index.laid.set(key, block); return block; }
  const begun = index.laying && index.laying.get(key);
  if (begun) {
    index.laying.delete(key);
    for (;;) { const step = begun.next(); if (step.done) { block = step.value; break; } }
  } else block = playLayBlock(index, cx, cy);
  playBlockKeep(index, key, block);
  return block;
}
function playBlockKeep(index, key, block) {
  index.laid.set(key, block);
  if (index.laid.size > PLAY_LAID_MOST) index.laid.delete(index.laid.keys().next().value);
}
/* A block laid on a little (the user, 2026-11-24: "走路会一卡一卡的"): its steps (playLaySteps) taken until `enough()`
   says the time is up - the block once laid, else null (laid on the next time it is asked). At most
   PLAY_LAYING_MOST half laid at once, the oldest begun let go of. */
const PLAY_LAYING_MOST = 6;
function playBlockSlice(index, cx, cy, enough) {
  const key = `${cx},${cy}`;
  if (index.laid.has(key)) return index.laid.get(key);
  if (!index.laying) index.laying = new Map();
  let steps = index.laying.get(key);
  if (!steps) {
    steps = playLaySteps(index, cx, cy);
    index.laying.set(key, steps);
    if (index.laying.size > PLAY_LAYING_MOST) index.laying.delete(index.laying.keys().next().value);
  }
  for (;;) {
    const step = steps.next();
    if (step.done) { index.laying.delete(key); playBlockKeep(index, key, step.value); return step.value; }
    if (enough()) return null;
  }
}

/* A tile, wherever it is: its block (laid if need be) and its place in it. */
/* A tile's cell only if its block is laid already - null if not (nothing laid for it: the land's motion, 2026-11-20). */
function playCellIfLaid(map, x, y) {
  const key = `${Math.floor(x / PLAY_CHUNK)},${Math.floor(y / PLAY_CHUNK)}`;
  return map.laid && map.laid.has(key) ? playCell(map, x, y) : null;
}
function playCell(map, x, y) {
  const cx = Math.floor(x / PLAY_CHUNK), cy = Math.floor(y / PLAY_CHUNK);
  const block = playBlock(map, cx, cy);
  return [block, (y - block.y0) * block.W + (x - block.x0)];
}

/* A tile's picture: a ground piece, or a wall piece in its region's material ("wallT~stone"); a piece that is only a
   colour (the city's asphalt - every tile of the set has a line painted on it) is ["#rrggbb"]. */
function playPieceSpec(piece) {
  const [name, archFace] = piece.split("~");
  const arch = archFace && archFace.split("^")[0];        // "^ice": its material's face (play.js playWallTile)
  const spec = PLAY_GROUND[name] || PLAY_MORE_GROUND[name];
  if (!spec || !arch || !PLAY_WALL_PIECES.has(name)) return spec;
  return [spec[0], spec[1] + (PLAY_ARCH_SHIFT[arch] || 0), spec[2]];
}

/* Each tile's light, once, over a block drawn: multiplied, then washed - softer inside the rooms (lit within). */
function playLight(context, block) {
  const M = PLAY_LAY_MARGIN;
  for (let ty = 0; ty < PLAY_CHUNK; ty += 1) {
    for (let tx = 0; tx < PLAY_CHUNK; tx += 1) {
      const i = (ty + M) * block.W + (tx + M);
      if (block.none[i]) continue;
      const soft = block.inside[i] ? 0.35 : 1;
      const l = block.light, k = i * 7;
      const r = 255 - (255 - l[k]) * soft, g = 255 - (255 - l[k + 1]) * soft, b = 255 - (255 - l[k + 2]) * soft;
      if (r < 254.5 || g < 254.5 || b < 254.5) {
        context.globalCompositeOperation = "multiply";
        context.fillStyle = `rgb(${r | 0},${g | 0},${b | 0})`;
        context.fillRect(tx * 16, ty * 16, 16, 16);
      }
      const a = l[k + 6] * soft;
      if (a > 0.005) {
        context.globalCompositeOperation = "source-over";
        context.fillStyle = `rgba(${l[k + 3] | 0},${l[k + 4] | 0},${l[k + 5] | 0},${a.toFixed(3)})`;
        context.fillRect(tx * 16, ty * 16, 16, 16);
      }
    }
  }
  context.globalCompositeOperation = "source-over";
}

/* The region a place is in (the nearest's), for its name shown on entering and its sound. */
function playRegionAt(map, x, y) {
  const [block, i] = playCell(map, Math.floor(x), Math.floor(y));
  return map.regions[block.nearest[i]] || map.regions[0];
}
