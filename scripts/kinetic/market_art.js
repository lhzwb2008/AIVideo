/* Notebook illustrations. Each viewBox is 400 units wide. Motion is a pure
   function of shot progress. Only the caller's checked label may supply text. */
(() => {
  'use strict';
  const ratios = Object.freeze({
    coin: 1, cash: .7, chart: .8, report: 1.2, chip: 1, server: 1.08,
    factory: .8, bank: .9, phone: 1.6, cart: .9, house: .94, barrel: 1.2,
    ship: .78, battery: .65, globe: 1.15, rocket: 1.5
  });
  const tau = Math.PI * 2;
  const paths = new Map();
  function shape(d) {
    if (typeof d !== 'string') return d;
    if (!paths.has(d)) paths.set(d, new Path2D(d));
    return paths.get(d);
  }
  function blend(base, other, t) {
    const a = parseInt(base.slice(1), 16), b = parseInt(other.slice(1), 16);
    return '#' + [16, 8, 0].map(s => Math.round(((a >> s) & 255) * (1-t)
      + ((b >> s) & 255) * t).toString(16).padStart(2, '0')).join('');
  }
  const hex = (value, fallback) => /^#[0-9a-f]{6}$/i.test(value) ? value : fallback;
  function tools(c, u, opts) {
    const ink = hex(opts.ink, '#232323'), paper = hex(opts.paper, '#FFFDF4');
    const primary = hex(opts.color, '#1F8A80');
    const color = primary === ink ? blend(ink, paper, .3)
      : primary === paper ? '#DBC9F5' : primary;
    const tint = hex(opts.accent, '#FFE066');
    const accent = tint === primary || tint === ink || tint === paper
      ? (color === '#FFE066' ? '#7B5CC4' : '#FFE066') : tint;
    const light = blend(color, paper, .66), dark = blend(color, ink, .42);
    const text = typeof opts.text === 'string' ? opts.text.trim() : '';
    const cycle = Math.sin(tau * u);
    function paint(d, fill, w = 5, stroke = ink) {
      const p = shape(d);
      if (fill) { c.fillStyle = fill; c.fill(p); }
      if (w) { c.lineWidth = w; c.strokeStyle = stroke; c.stroke(p); }
      return p;
    }
    const line = (d, w = 4, stroke = ink) => paint(d, null, w, stroke);
    function box(x, y, w, h, radius, fill, weight, stroke) {
      const d = new Path2D();
      d.roundRect(x, y, w, h, radius);
      return paint(d, fill, weight, stroke);
    }
    function oval(x, y, rx, ry, fill, weight, stroke) {
      const d = new Path2D();
      d.ellipse(x, y, rx, ry, 0, 0, tau);
      return paint(d, fill, weight, stroke);
    }
    function group(x, y, angle, fn) {
      c.save(); c.translate(x, y); c.rotate(angle); fn(); c.restore();
    }
    function mask(d, fn) {
      c.save(); c.clip(shape(d)); fn(); c.restore();
    }
    function gleam(d, width, height) {
      mask(d, () => group((width + 205) * u - 60, 0, .32, () => {
        box(-19, -height, 30, 3 * height, 0, paper + '77', 0);
        box(20, -height, 9, 3 * height, 0, paper + 'AE', 0);
      }));
    }
    function label(x, y, maxWidth, size) {
      if (!text) return;
      c.save();
      const font = 'px Marker,"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif';
      c.font = '400 ' + size + font;
      const fitted = Math.min(size, size * maxWidth / Math.max(1, c.measureText(text).width));
      c.font = '400 ' + Math.max(.58 * size, fitted) + font;
      c.fillStyle = ink; c.textAlign = 'center'; c.textBaseline = 'alphabetic';
      const m = c.measureText(text);
      c.fillText(text, x, y + (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2, maxWidth);
      c.restore();
    }
    return {c, u, cycle, ink, paper, color, light, dark, accent, text,
      paint, line, box, oval, group, mask, gleam, label};
  }

  function coin(b) {
    const {u, ink, paper, color, dark, accent, text, oval, line, group, gleam, label} = b;
    oval(206, 211, 184, 181, dark, 7);
    for (let k = 0; k < 18; k++) {
      group(206, 211, -.66 + k * .149, () => line('M165 0H182', 3, paper));
    }
    const face = oval(194, 188, 182, 180, color, 7);
    oval(194, 188, 157, 155, null, 4);
    oval(194, 188, 144, 142, accent, 4);
    for (let j = 0; j < 24; j++) {
      group(194, 188, j * tau/24, () => oval(168, 0, 3, 3, ink, 0));
    }
    gleam(face, 390, 380);
    if (text) {
      oval(194, 188, 132, 111, paper, 3);
      label(194, 188, 232, 88);
    } else {
      group(194, 188, .08 * Math.sin(tau*u), () => {
        b.paint('M0 -96L84 -13L0 95L-84 -13Z', paper, 6);
        b.paint('M-84 -13H84L0 95Z', color, 5);
        line('M-84 -13L0 25L84 -13M0 -96V25', 5);
      });
    }
  }

  function cash(b) {
    const {cycle, ink, paper, color, dark, light, accent, text, box, oval, group, line, label} = b;
    box(19, 68, 370, 199, 12, dark, 6);
    for (let y = 62; y >= 26; y -= 9) box(15, y, 370, 196, 9, light, 3);
    group(198, 115, cycle*.022, () => {
      box(-186, -99, 372, 198, 11, color, 6);
      box(-168, -82, 336, 164, 12, light, 4);
      for (const x of [-154, 154]) {
        for (const y of [-68, 68]) oval(x, y, 13, 13, accent, 3);
        oval(x, 0, 12, 30, color, 3);
      }
      oval(0, 0, 78, 72, paper, 5);
      oval(0, 0, 64, 60, null, 3, dark);
      if (text) {
        box(-127, -39, 254, 78, 12, paper, 3);
        label(0, 0, 235, 57);
      } else {
        for (let i = 0; i < 10; i++) group(0, 0, i * tau/10, () => oval(24, 0, 27, 10, null, 3, dark));
        oval(0, 0, 20, 20, accent, 4, ink);
      }
    });
    if (!text) {
      box(254, 12, 59, 257, 5, paper, 4);
      line('M268 15V264M299 15V264', 5, accent);
      line('M254 218H313', 3);
    }
  }

  // An unnumbered market glyph, not a plot of measured prices. No scale or arrow.
  function chart(b) {
    const {u, ink, paper, color, light, accent, text, box, oval, line, label} = b;
    box(16, 20, 375, 288, 18, color, 5);
    box(8, 10, 375, 286, 18, paper, 6);
    box(17, 20, 357, 52, 12, light, 0);
    if (text) label(192, 46, 301, 40);
    else {
      for (const x of [44, 70, 96]) oval(x, 45, 7, 7, color, 3);
      line('M264 45H346', 5);
    }
    line('M44 100V259H351', 5);
    line('M46 138H346M46 179H346M46 220H346M121 100V257M198 100V257M275 100V257', 2, light);
    const points = [[60,181],[112,140],[151,206],[207,166],[247,123],[298,220],[341,181]];
    const pos = (points.length-1) * Math.min(1, .12 + u*1.25);
    const k = Math.min(points.length-2, Math.floor(pos)), f = pos-k;
    const [x, y] = points[k].map((v, i) => v + f * (points[k+1][i] - v));
    const path = new Path2D();
    path.moveTo(...points[0]);
    for (let i = 1; i <= k; i++) path.lineTo(...points[i]);
    path.lineTo(x, y);
    line(path, 12, ink); line(path, 6, color);
    oval(x, y, 10 + 2*Math.sin(u*tau*3), 10 + 2*Math.sin(u*tau*3), accent, 4);
  }

  function report(b) {
    const {u, paper, color, light, accent, text, box, oval, paint, line, label} = b;
    box(47, 33, 323, 434, 9, color, 6);
    paint('M23 12H261L349 100V442H23Z', paper, 6);
    paint('M261 12V100H348Z', light, 5);
    line('M55 58H209M55 82H138', 6);
    box(53, 137, 264, 66, 5, light, 0);
    if (text) label(185, 169, 247, 48);
    else line('M69 156H294M69 182H222', 7);
    for (let j = 0; j < 4; j++) {
      const width = (j === 3 ? 141 : 253) * Math.min(1, Math.max(0, u * 5 - j));
      box(56, 244+j*34, width, 6, 3, color, 0);
    }
    oval(278, 364, 47, 47, accent, 5);
    oval(278, 364, 36, 36, paper, 3);
    line('M262 364L273 377L295 349', 7);
    line('M57 396Q78 345 85 395Q105 362 114 388L167 380', 4);
  }

  function chip(b) {
    const {u, paper, color, dark, accent, text, box, line, oval, group, label} = b;
    box(51, 51, 298, 298, 25, dark, 7);
    for (let side = 0; side < 4; side++) group(200, 200, side * tau/4, () => {
      for (let k = -3; k <= 3; k++) {
        box(33*k-8, -192, 16, 44, 3, paper, 4);
        if (k) box(33*k-2, -147, 4, 36, 0, accent, 0);
      }
      const phase = (u*2 + side*.25)%1;
      const glow = Math.sin(Math.PI*phase);
      oval(0, -191 + 46*phase, 6*glow, 6*glow, accent, 2*glow);
    });
    box(84, 84, 232, 232, 14, color, 6);
    box(107, 107, 186, 186, 9, paper, 5);
    oval(128, 128, 7, 7, dark, 0);
    if (text) label(200, 201, 169, 66);
    else {
      line('M126 220H153L174 199H216L239 176H275M202 126V163L183 182M213 269V239L234 218H276', 6, dark);
      for (const [x,y] of [[183,182],[239,176],[213,239],[153,220]]) oval(x, y, 8, 8, accent, 3);
    }
  }

  function server(b) {
    const {u, paper, color, light, dark, accent, box, line, oval} = b;
    box(32, 25, 336, 392, 20, dark, 7);
    for (let row = 0; row < 3; row++) {
      const y = 11 + 130*row;
      box(15, y, 370, 117, 14, row===1 ? light : paper, 6);
      box(32, y+18, 187, 79, 9, color, 4);
      for (let j = 0; j < 8; j++) box(48+21*j, y+32, 6, 50, 3, dark, 0);
      for (let j = 0; j < 3; j++) {
        const glow = .5 + .5*Math.sin(tau*(2*u - j/3 + row/5));
        oval(260+42*j, y+45, 13, 13, blend(dark, accent, glow), 4);
      }
      box(249, y+79, 108, 10, 5, dark, 0);
    }
    line('M63 404H100M300 404H337', 5, light);
  }

  function factory(b) {
    const {u, paper, color, light, dark, accent, paint, line, box, oval} = b;
    for (let k = 0; k < 3; k++) {
      const t = (u*1.4 + k/3)%1, radius = (9 + 10*t)*Math.sin(Math.PI*t);
      oval(295-102*t, 68-45*t, 1.3*radius, radius, light, Math.min(3,radius));
    }
    paint('M277 228L286 89H339L351 228Z', paper, 6);
    box(278, 70, 69, 25, 4, color, 5);
    line('M291 118H336M290 147H337', 13, color);
    paint('M13 305V160L119 90V160L228 90V177H383V305Z', light, 6);
    paint('M9 151L126 76V98L9 176ZM117 151L234 76V98L117 176Z', color, 4);
    for (let j=0; j<4; j++) box(33+47*j, 203, 35, 47, 3, j===1 ? accent : paper, 4);
    box(258, 201, 94, 103, 3, dark, 5);
    for (let j=0; j<4; j++) box(264, 209+14*j, 82, 6, 2, light, 0);
    line('M7 306H392', 7);
  }

  function bank(b) {
    const {paper, color, dark, accent, light, text, paint, line, box, oval, gleam, label} = b;
    paint('M10 107L200 10L390 107Z', color, 7);
    line('M62 92L200 29L338 92', 4, paper);
    const seal = oval(200, 72, 25, 25, accent, 5);
    gleam(seal, 400, 110);
    box(35, 112, 330, 186, 0, dark, 3);
    box(21, 104, 358, 61, 4, paper, 6);
    if (text) label(200, 134, 325, 43);
    else line('M56 134H344', 5, color);
    for (const x of [35, 125, 215, 305]) {
      box(x+6, 171, 45, 129, 2, paper, 4);
      box(x+32, 175, 16, 117, 0, light, 0);
      box(x+20.5, 185, 3, 97, 1, color, 0);
      box(x, 166, 57, 16, 3, accent, 4);
      box(x, 284, 57, 16, 3, paper, 4);
    }
    box(25, 302, 350, 21, 4, light, 5);
    box(8, 324, 384, 24, 4, color, 5);
  }

  function phone(b) {
    const {u, ink, paper, color, dark, accent, light, text, box, oval, line, mask, label} = b;
    box(37, 22, 336, 609, 54, dark, 9);
    box(23, 9, 336, 603, 52, color, 8);
    const screen = box(42, 32, 298, 555, 36, paper, 5);
    mask(screen, () => {
      box(42, 32, 298, 152, 0, light, 0);
      if (text) label(191, 124, 275, 56);
      else line('M80 122H258M80 145H196', 7, dark);
      for (let j=0; j<3; j++) {
        const y = 219 + j*112 - 10*Math.sin(Math.PI*u);
        box(67, y, 249, 86, 13, j===1 ? light : paper, 4);
        oval(110, y+43, 24, 24, j===0 ? accent : color, 4);
        box(158, y+26, 129, 7, 3, ink, 0);
        box(158, y+51, 82, 7, 3, dark, 0);
      }
    });
    box(126, 40, 130, 22, 11, ink, 0);
    line('M143 570H238', 7);
  }

  function cart(b) {
    const {u, cycle, paper, color, accent, light, paint, box, line, oval, group} = b;
    for (const x of [135,301]) group(x, 314, tau*u*1.5, () => {
      oval(0, 0, 32, 32, paper, 7);
      line('M-24 0H24M0 -24V24', 4, color);
      oval(0, 0, 9, 9, accent, 4);
    });
    group(159, 104+6*cycle, -.19, () => {
      box(-52, -66, 104, 105, 3, light, 5);
      box(-12, -64, 24, 34, 1, color, 3);
    });
    group(279, 100-5*cycle, .13, () => {
      box(-52, -77, 104, 127, 8, accent, 5);
      line('M-24 -46H24', 8);
    });
    paint('M76 105H387L351 226H104Z', paper, 6);
    line('M91 141H373M99 182H363M130 107L146 222M190 107L197 224M253 107L246 224M315 107L299 224', 5, color);
    line('M15 65H65L113 266H341', 15);
    line('M15 65H65L113 266H341', 6, color);
  }

  function house(b) {
    const {cycle, paper, color, dark, accent, light, paint, box, line} = b;
    box(280, 43, 49, 107, 2, light, 5);
    paint('M50 168L200 55L350 168V356H50Z', paper, 7);
    paint('M54 175L199 75L346 175V205L201 105L54 205Z', light, 0);
    paint('M9 158L200 12L391 158L365 193L200 67L35 193Z', color, 7);
    line('M48 151L200 36L274 94', 4, paper);
    box(90, 201, 89, 155, 4, color, 5);
    box(157, 276, 12, 12, 6, accent, 3);
    box(213, 198, 99, 98, 3, light, 5);
    box(217, 202, 91, 44+36*cycle, 1, accent, 0);
    line('M262 200V294M214 247H310', 4, dark);
    line('M29 359H373', 8);
  }

  function barrel(b) {
    const {u, paper, color, dark, accent, light, text, paint, box, oval, line, group, gleam, label} = b;
    paint('M39 58V417C39 480 361 480 361 417V58Z', color, 7);
    line('M67 89V414', 15, light);
    line('M339 79V425', 21, dark);
    for (const y of [141, 329, 394]) group(0, y, 0, () => {
      paint('M29 -10Q200 52 371 -10V11Q200 76 29 11Z', paper, 5);
    });
    oval(200, 59, 168, 49, dark, 6);
    gleam(oval(200, 54, 154, 36, light, 4), 400, 100);
    oval(284, 49, 26, 13, color, 4);
    if (text) {
      box(66, 205, 268, 102, 13, paper, 4);
      label(200, 256, 242, 66);
    } else {
      group(200, 248 + 6*Math.sin(u*tau), 0, () => {
        paint('M0 -62C-21 -28 -48 -13 -48 15A48 48 0 1 0 48 15C48 -13 20 -28 0 -62Z', accent, 5);
        line('M-26 2Q-35 26 -14 38', 6, paper);
      });
    }
  }

  function ship(b) {
    const {cycle, u, paper, color, accent, dark, light, paint, box, line, group} = b;
    group(200, 166 + 5*cycle, cycle*.036, () => {
      box(-123, -140, 29, 50, 3, color, 5);
      box(-146, -105, 95, 119, 5, paper, 6);
      box(-154, -92, 111, 36, 4, light, 5);
      line('M-125 -91V-57M-97 -91V-57M-69 -91V-57', 4);
      for (let k=0; k<5; k++) {
        const x = -36 + k%3*63, y = k<3 ? -40 : -93;
        box(x, y, 60, 49, 3, [color, light, accent][k%3], 4);
        for (let j=0; j<3; j++) box(x+12+j*15, y+8, 5, 33, 1, dark, 0);
      }
      paint('M-186 6H115L131 -13H186L155 71H-149Z', color, 6);
      paint('M-174 31H168L160 53H-164Z', paper, 4);
      line('M-139 71H147', 6);
    });
    for (let j=0; j<2; j++) {
      const wave = new Path2D();
      for (let x=10; x<=390; x+=5) wave.lineTo(x, 257+28*j+7*Math.sin(x*.072 + tau*u + j));
      line(wave, 6, j ? color : dark);
    }
  }

  function battery(b) {
    const {ink, paper, color, light, accent, text, paint, box, line, gleam, label} = b;
    box(340, 83, 51, 96, 12, light, 7);
    box(9, 21, 345, 218, 29, paper, 8);
    const cell = box(26, 40, 310, 181, 15, color, 5);
    line('M46 60H305', 5, light);
    gleam(cell, 355, 230);
    if (text) {
      box(46, 84, 270, 92, 10, paper, 3);
      label(181, 130, 253, 60);
    } else paint('M182 4L89 151H161L137 253L272 96H197L227 4Z', accent, 6, ink);
  }

  function globe(b) {
    const {u, paper, color, dark, light, accent, oval, line, box, mask, group} = b;
    box(180, 351, 40, 75, 6, light, 5);
    box(92, 418, 216, 30, 14, color, 6);
    group(200, 195, .36, () => {
      line('M0 -186A186 186 0 0 1 0 186M0 -186V186', 9, dark);
      const sphere = oval(0, 0, 163, 163, light, 6);
      mask(sphere, () => {
        for (let i=0; i<6; i++) {
          const x = 163 * Math.cos((i + u)*Math.PI/6);
          oval(0, 0, Math.abs(x), 163, null, 3, dark);
        }
        for (const y of [-107, -54, 0, 54, 107]) box(-165, y, 330, 3, 0, dark, 0);
      });
      const orbit = new Path2D();
      orbit.ellipse(0, 0, 181, 83, -.6, 0, tau);
      line(orbit, 9, paper); line(orbit, 4);
      group(0, 0, -.6, () => oval(181*Math.cos(tau*u), 83*Math.sin(tau*u), 17, 17, accent, 5));
    });
  }

  function rocket(b) {
    const {u, paper, color, dark, light, accent, paint, oval, box, line, group, c} = b;
    group(200, 436, 0, () => {
      c.scale(1, .86 + .13*Math.sin(tau*u*8));
      paint('M-47 0Q-65 61 -29 110L-25 86L0 157L26 87L31 111Q62 59 47 0Z', accent, 6);
      paint('M-22 0Q-31 45 0 92Q31 45 22 0Z', paper, 3);
    });
    paint('M122 257L32 356L19 458L150 385H250L381 458L368 356L278 257Z', color, 7);
    line('M55 413L63 370L107 325M345 413L337 370L293 325', 6, light);
    box(129, 388, 142, 61, 13, dark, 6);
    paint('M200 12C103 93 83 247 117 404H283C317 247 297 93 200 12Z', paper, 8);
    paint('M200 12Q150 58 128 124Q201 104 272 124Q250 58 200 12Z', color, 6);
    line('M119 367H281', 22, color);
    oval(200, 219, 70, 70, accent, 6);
    oval(200, 219, 50, 50, light, 6);
    line('M173 218L198 193M190 236L217 209', 7, paper);
    paint('M200 303Q167 348 200 457Q233 348 200 303Z', color, 5);
  }

  const artists = {coin, cash, chart, report, chip, server, factory, bank, phone,
    cart, house, barrel, ship, battery, globe, rocket};
  function draw(c, kind, width, progress = 0, options = {}) {
    if (!Number.isFinite(width) || width <= 0 || !Object.hasOwn(artists, kind)) return;
    const u = Number.isFinite(progress) ? Math.min(1, Math.max(0, progress)) : 0;
    c.save();
    try {
      c.scale(width/400, width/400);
      c.translate(-200, -200*ratios[kind]);
      c.lineCap = c.lineJoin = 'round';
      c.setLineDash([]);
      artists[kind](tools(c, u, options || {}));
    } finally {
      c.restore();
    }
  }
  window.MarketArt = Object.freeze({ratios, draw});
})();
