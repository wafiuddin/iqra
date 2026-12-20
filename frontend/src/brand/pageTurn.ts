import lottie from 'lottie-web/build/player/lottie_light';

// Local Lottie shape keys in ReadingScene's 800 × 270 coordinate system.
// Build fresh data for each player. Lottie resolves path tangents in place.
type Point = [number, number];
type Path = { v: Point[]; i: Point[]; o: Point[]; c: boolean };

function paper(angle: number): Path {
  const width = Math.cos(angle);
  const lift = Math.sin(angle);
  // The two spine corners stay put. The loose edge lifts and curls over
  // the spine, with the near corner trailing the far one.
  return {
    c: true,
    v: [[400, 190], [400 + 93 * width + 6 * lift, 165 - 22 * lift],
        [400 + 105 * width + 12 * lift, 216 - 24 * lift], [400, 240]],
    i: [[0, 0], [-23 * width + 10 * lift, -7], [3 * lift, -13 * lift], [32 * width + 15 * lift, -21 - 10 * lift]],
    o: [[28 * width + 12 * lift, -21 - 10 * lift], [3 * lift, 14 * lift], [-25 * width + 12 * lift, -6], [0, 0]],
  };
}

// Interpolate the printed rules between the upper and lower page edges.
function rule(sheet: Path, depth: number, length: number): Path {
  const between = ([x, y]: Point, [u, v]: Point): Point =>
    [x + (u - x) * depth, y + (v - y) * depth];
  const [x, y] = between(sheet.v[1], sheet.v[2]);
  const [u, v] = between(sheet.v[0], sheet.v[3]);
  const dx = (x - u) * length;
  const dy = (y - v) * length;
  const bend = between(sheet.i[1], sheet.o[2]);
  return {
    c: false, v: [[x - dx * .2, y + 1], [x - dx, y - dy * .73]],
    i: [[0, 0], [dx * .25, dy * .52]], o: [[bend[0] * .8, bend[1] * .24], [0, 0]],
  };
}

const linear = { i: { x: .67, y: .67 }, o: { x: .33, y: .33 } };
function fade(keys: [number, number][]) {
  return {
    p: { k: [0, 0] }, a: { k: [0, 0] }, r: { k: 0 }, s: { k: [100, 100] },
    o: { a: 1, k: keys.map(([t, v]) => ({ t, s: [v], ...linear })) },
  };
}

function shape(draw: (sheet: Path) => Path) {
  const keys = Array.from({ length: 17 }, (_, i) => {
    const t = i / 16;
    return { t: 4 + i * 2, s: [draw(paper(Math.PI * t))], ...linear };
  });
  return { ty: 'sh', ks: { a: 1, k: keys } };
}

const stroke = (color: number[], width: number) => ({
  ty: 'st', c: { k: color }, o: { k: 100 }, w: { k: width }, lc: 2, lj: 2,
});

export function turnPages(container: HTMLElement) {
  const player = lottie.loadAnimation({
    container, renderer: 'svg', loop: true, autoplay: false,
    animationData: {
      v: '5.13.0', fr: 30, ip: 0, op: 84, w: 800, h: 270, assets: [],
      layers: [{
        ty: 4, ind: 1, nm: 'Turning page', ip: 0, op: 84, st: 0, sr: 1,
        ks: fade([[3, 0], [7, 100], [33, 100], [37, 0]]),
        shapes: [
          { ty: 'gr', it: [
            shape(sheet => rule(sheet, .26, .82)), shape(sheet => rule(sheet, .46, .82)),
            shape(sheet => rule(sheet, .66, .58)), stroke([.81, .69, .51, 1], 3.2),
            { ty: 'tr', ...fade([[13, 100], [19, 0], [22, 0], [28, 100]]) },
          ] },
          { ty: 'gr', it: [
            shape(sheet => sheet), stroke([.125, .247, .322, 1], 2.8),
            { ty: 'fl', c: { k: [1, .988, .925, 1] }, o: { k: 100 } },
          ] },
        ],
      }],
    },
  });
  player.setSubframe(false);
  return player;
}
