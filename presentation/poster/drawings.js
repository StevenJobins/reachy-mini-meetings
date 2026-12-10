// Drawings for the product poster (product.html): Reachy, people, the room and the headset view, all as SVG strings.
// Mockups, not screenshots.
const C = { red: '#B7352D', green: '#627313', petrol: '#007894', blue: '#215CAF', bronze: '#8E6713', purple: '#A30774',
  ink: '#1d1d1b', soft: '#4a4a48', grey: '#6F6F6F', speak: '#3fbf6f', gold: '#e0a526' };
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

// Reachy 2, head and upper body: x, y = bottom centre; s = scale (1 = about 160 units tall with antennas).
// o.aL, o.aR tilt the antennas (degrees); o.hat = false leaves the Santa hat off.
function reachy(x, y, s, o = {}) {
  const aL = o.aL ?? -14, aR = o.aR ?? 14, hat = o.hat !== false;
  const ant = (bx, a) => `<g transform="rotate(${a} ${bx} -136)"><path d="M${bx} -136 Q${bx * 1.3} -150 ${bx * 1.7} -162" fill="none" stroke="#4a4d55" stroke-width="2.2" stroke-linecap="round"/><circle cx="${bx * 1.7}" cy="-162" r="3" fill="#4a4d55"/></g>`;
  return `<g transform="translate(${x} ${y}) scale(${s})">
    <ellipse cx="0" cy="1" rx="48" ry="4" fill="rgba(0,0,0,.12)"/>
    <path d="M-46 0 L-42 -34 Q-40 -50 -22 -52 L22 -52 Q40 -50 42 -34 L46 0 Z" fill="#f4f4f1" stroke="#b9b8b2" stroke-width="1.4"/>
    <path d="M-20 -52 Q0 -40 20 -52" fill="none" stroke="#b9b8b2" stroke-width="1.2"/><circle cx="0" cy="-30" r="5" fill="#dcdbd5"/>
    <rect x="-9" y="-66" width="18" height="16" rx="3" fill="#3a3d44"/>
    ${hat ? '' : `${ant(-12, aL)}${ant(12, aR)}`}
    <rect x="-38" y="-140" width="76" height="76" rx="30" fill="#fbfbf9" stroke="#b9b8b2" stroke-width="1.4"/>
    <rect x="-31" y="-122" width="62" height="38" rx="19" fill="#1f2228"/>
    <circle cx="-15" cy="-103" r="11" fill="#353a44"/><circle cx="15" cy="-103" r="11" fill="#353a44"/>
    <circle cx="-15" cy="-103" r="6" fill="#0c0e12"/><circle cx="15" cy="-103" r="6" fill="#0c0e12"/>
    <circle cx="-17.5" cy="-106" r="2" fill="#8fb4ea"/><circle cx="12.5" cy="-106" r="2" fill="#8fb4ea"/>
    ${hat ? `${ant(-12, aL)}${ant(12, aR)}<path d="M-30 -136 Q-16 -178 22 -172 Q34 -162 28 -134 Z" fill="${C.red}"/><path d="M-6 -158 Q8 -176 26 -170" fill="none" stroke="#9b2b25" stroke-width="1.2"/>
      <rect x="-34" y="-142" width="68" height="12" rx="6" fill="#fff" stroke="#e6e3dc"/><circle cx="29" cy="-172" r="7" fill="#fff" stroke="#e6e3dc"/>` : ''}</g>`;
}

function person(x, y, s, o) {
  const { skin = '#e9b896', hair = '#4b3426', shirt = C.green, sweater = false, speaking = false, hairStyle = 'short', hat = false } = o;
  const hairPath = {
    short: `<path d="M-15 -62 Q-15 -80 0 -80 Q16 -80 15 -61 Q8 -72 -15 -62 Z" fill="${hair}"/>`,
    long: `<path d="M-16 -58 Q-18 -81 0 -81 Q18 -81 16 -58 L17 -40 L10 -42 Q12 -62 0 -70 Q-12 -62 -10 -42 L-17 -40 Z" fill="${hair}"/>`,
    bun: `<circle cx="0" cy="-82" r="7" fill="${hair}"/><path d="M-15 -62 Q-15 -80 0 -80 Q16 -80 15 -62 Q4 -70 -15 -62 Z" fill="${hair}"/>`,
  }[hairStyle];
  const knit = sweater ? `<path d="M-24 -24 l4 -4 l4 4 l4 -4 l4 4 l4 -4 l4 4 l4 -4 l4 4 l4 -4 l4 4 l4 -4 l4 4" fill="none" stroke="#fff" stroke-width="2"/>
      <path d="M-24 -14 h48" stroke="#fff" stroke-width="1.5" stroke-dasharray="2 3"/>
      <path d="M0 -38 l2.5 5 l5 .5 l-4 3.5 l1.5 5 l-5 -3 l-5 3 l1.5 -5 l-4 -3.5 l5 -.5 Z" fill="${C.gold}"/>` : '';
  const mouth = speaking ? `<ellipse cx="0" cy="-54" rx="3.4" ry="2.6" fill="#7a2e2a"/>` : `<path d="M-4 -55 Q0 -52 4 -55" fill="none" stroke="#7a2e2a" stroke-width="1.4" stroke-linecap="round"/>`;
  const santa = hat ? `<path d="M-15 -70 Q-6 -100 16 -94 Q22 -86 15 -70 Z" fill="${C.red}"/><rect x="-17" y="-74" width="34" height="8" rx="4" fill="#fff"/><circle cx="17" cy="-94" r="4.5" fill="#fff"/>` : '';
  return `<g transform="translate(${x} ${y}) scale(${s})">
    <path d="M-27 0 L-27 -24 Q-27 -44 -9 -44 L9 -44 Q27 -44 27 -24 L27 0 Z" fill="${shirt}"/>${knit}
    <rect x="-5" y="-48" width="10" height="7" fill="${skin}"/><circle cx="0" cy="-62" r="16" fill="${skin}"/>${hairPath}
    <circle cx="-5.5" cy="-62" r="1.8" fill="#2b2b2b"/><circle cx="5.5" cy="-62" r="1.8" fill="#2b2b2b"/>
    <circle cx="-9" cy="-56" r="2.6" fill="#f08f86" opacity=".45"/><circle cx="9" cy="-56" r="2.6" fill="#f08f86" opacity=".45"/>
    ${mouth}${santa}</g>`;
}

function tree(x, y, s) {
  const balls = [[-14, -34, C.red], [12, -30, C.gold], [-6, -58, C.gold], [9, -66, C.red], [-2, -88, C.red], [-22, -18, C.blue], [20, -14, C.red], [2, -42, C.blue]];
  return `<g transform="translate(${x} ${y}) scale(${s})"><rect x="-5" y="-10" width="10" height="12" fill="#6b4a2f"/>
    <path d="M-34 -8 L0 -52 L34 -8 Z M-28 -36 L0 -80 L28 -36 Z M-20 -64 L0 -106 L20 -64 Z" fill="#2f6b3a"/>
    <path d="M-30 -16 Q0 -6 28 -24 M-22 -46 Q0 -38 22 -54 M-14 -74 Q0 -68 14 -80" fill="none" stroke="${C.gold}" stroke-width="1.3"/>
    ${balls.map(([bx, by, c]) => `<circle cx="${bx}" cy="${by}" r="3.4" fill="${c}"/>`).join('')}
    <path d="M0 -118 l3 7 l7.5 .6 l-5.8 4.8 l2 7.4 l-6.7 -4.2 l-6.7 4.2 l2 -7.4 l-5.8 -4.8 l7.5 -.6 Z" fill="${C.gold}"/></g>`;
}

function garland(x1, x2, y, sag, n, r = 3.2) {
  const cols = [C.red, C.gold, '#3f9a52', '#4a8fe0']; let d = '', bulbs = ''; const w = (x2 - x1) / n;
  for (let i = 0; i < n; i++) {
    const a = x1 + i * w; d += `${i ? '' : `M${a} ${y}`} Q${a + w / 2} ${y + sag * 2} ${a + w} ${y} `;
    for (const t of [0.3, 0.7]) { const bx = a + t * w, by = y + 4 * sag * t * (1 - t);
      bulbs += `<ellipse cx="${bx}" cy="${by + r * 1.4}" rx="${r}" ry="${r * 1.3}" fill="${cols[(2 * i + (t > .5 ? 1 : 0)) % 4]}"/>`; }
  }
  return `<path d="${d}" fill="none" stroke="#2f5a33" stroke-width="${r * .5}"/>${bulbs}`;
}

function snowWindow(x, y, w, h) {
  let f = ''; for (let i = 0; i < w * h / 160; i++) f += `<circle cx="${x + rnd() * w}" cy="${y + rnd() * h * .8}" r="${.8 + rnd() * 1.4}" fill="#fff" opacity="${.6 + rnd() * .4}"/>`;
  return `<rect x="${x - 4}" y="${y - 4}" width="${w + 8}" height="${h + 8}" fill="#f7f4ee" stroke="#d6d0c4"/><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#26406b"/>
    <path d="M${x} ${y + h * .78} Q${x + w * .3} ${y + h * .62} ${x + w * .6} ${y + h * .76} T${x + w} ${y + h * .7} V${y + h} H${x} Z" fill="#eef3f8"/>
    <path d="M${x + w * .2} ${y + h * .74} l-6 0 l6 -16 l6 16 Z M${x + w * .78} ${y + h * .7} l-5 0 l5 -13 l5 13 Z" fill="#1d4a34"/>${f}
    <path d="M${x + w / 2} ${y} V${y + h} M${x} ${y + h / 2} H${x + w}" stroke="#f7f4ee" stroke-width="3"/>`;
}
function cookies(x, y, s) {
  return `<g transform="translate(${x} ${y}) scale(${s})"><ellipse cx="0" cy="0" rx="22" ry="6" fill="#fff" stroke="#ddd"/>
    <circle cx="-9" cy="-3" r="5" fill="#c98a45"/><circle cx="2" cy="-4" r="5" fill="#d59a55"/><circle cx="11" cy="-2" r="4.5" fill="#c98a45"/></g>`;
}
function mug(x, y, s, c) {
  return `<g transform="translate(${x} ${y}) scale(${s})"><rect x="-6" y="-14" width="12" height="14" rx="2" fill="${c}"/><path d="M6 -11 q6 0 6 5 q0 5 -6 5" fill="none" stroke="${c}" stroke-width="2.2"/></g>`;
}
function laptop(x, y, s) {
  return `<g transform="translate(${x} ${y}) scale(${s})"><path d="M-26 0 L26 0 L22 -4 L-22 -4 Z" fill="#b9bcc2"/><rect x="-21" y="-34" width="42" height="30" rx="2" fill="#2a2f38"/>
    <rect x="-18" y="-31" width="36" height="24" fill="#3a4250"/><circle cx="0" cy="-20" r="6" fill="#fff"/><circle cx="-2" cy="-20" r="1.2" fill="#22252b"/><circle cx="2" cy="-20" r="1.2" fill="#22252b"/></g>`;
}
function headsetIcon(x, y, s) {
  return `<g transform="translate(${x} ${y}) scale(${s})"><rect x="-22" y="-12" width="44" height="24" rx="11" fill="#2a2f38"/><rect x="-18" y="-8" width="36" height="16" rx="8" fill="#4a5568"/>
    <path d="M-22 -2 Q-34 -2 -34 10 M22 -2 Q34 -2 34 10" fill="none" stroke="#2a2f38" stroke-width="3"/><path d="M-12 -4 q4 -3 8 0" stroke="#9fd6ff" stroke-width="1.5" fill="none"/></g>`;
}

// the meeting room, seen from the side (viewBox 0 0 400 300)
function roomView() {
  return `<rect width="400" height="300" fill="#efe6d6"/><rect y="196" width="400" height="104" fill="#cdb898"/>
    ${snowWindow(30, 42, 110, 92)}${snowWindow(176, 42, 92, 92)}${tree(350, 202, 1.15)}${garland(-10, 410, 14, 9, 7)}
    ${person(92, 198, 1.05, { shirt: C.red, sweater: true, hairStyle: 'long', hair: '#7a4a28' })}
    ${person(172, 198, 1.05, { shirt: '#2f6b3a', sweater: true, speaking: true, skin: '#c98d68' })}
    ${person(252, 198, 1.05, { shirt: C.blue, hairStyle: 'bun', hair: '#2c2220', skin: '#f1c9a8', hat: true })}
    <path d="M18 196 L382 196 L398 256 L2 256 Z" fill="#9c6b45"/><rect x="2" y="256" width="396" height="10" fill="#7d5333"/>
    ${laptop(68, 238, 1)}${mug(126, 232, 1, C.red)}${cookies(190, 236, 1.1)}${mug(236, 230, .95, '#2f6b3a')}
    ${reachy(312, 246, .62, { aL: -18, aR: 18 })}`;
}

// what the person in the headset sees (viewBox 0 0 400 300)
function headsetView() {
  const tile = (y, icon, bg = 'rgba(22,26,34,.86)') => `<rect x="12" y="${y}" width="34" height="34" rx="9" fill="${bg}" stroke="rgba(255,255,255,.25)"/><image href="img/icons/${icon}.png" x="19" y="${y + 7}" width="20" height="20"/>`;
  const tag = (x, y, n, on) => `<rect x="${x - 23}" y="${y - 11}" width="46" height="20" rx="10" fill="${on ? C.speak : 'rgba(22,26,34,.86)'}"/><text x="${x}" y="${y + 4}" text-anchor="middle" font-size="12" font-weight="600" fill="${on ? '#0b1220' : '#fff'}">${n}</text>`;
  return `<defs><radialGradient id="vig" cx="50%" cy="48%" r="70%"><stop offset=".6" stop-opacity="0"/><stop offset="1" stop-opacity=".42"/></radialGradient></defs>
    <rect width="400" height="300" fill="#e8dece"/>${snowWindow(150, 26, 120, 96)}${tree(392, 226, 1.45)}${garland(-10, 410, 12, 8, 6, 3.6)}
    ${person(92, 246, 1.55, { shirt: C.red, sweater: true, hairStyle: 'long', hair: '#7a4a28' })}
    ${person(210, 246, 1.55, { shirt: '#2f6b3a', sweater: true, speaking: true, skin: '#c98d68' })}
    ${person(322, 246, 1.55, { shirt: C.blue, hairStyle: 'bun', hair: '#2c2220', skin: '#f1c9a8', hat: true })}
    <path d="M-10 236 L410 236 L410 300 L-10 300 Z" fill="#9c6b45"/>${cookies(150, 262, 1.6)}${mug(268, 262, 1.5, C.red)}
    <rect width="400" height="300" fill="url(#vig)"/>
    <circle cx="210" cy="150" r="27" fill="none" stroke="${C.speak}" stroke-width="3.5"/>
    ${tag(92, 104, 'Anna', false)}${tag(210, 104, 'Ben', true)}${tag(322, 104, 'Clara', false)}
    <path d="M203 88 L210 96 L217 88 Z" fill="rgba(22,26,34,.9)"/><rect x="102" y="34" width="216" height="55" rx="12" fill="rgba(22,26,34,.9)" stroke="rgba(255,255,255,.3)"/>
    <text x="114" y="55" font-size="14" font-weight="600" fill="#fff">Christmas dinner on Friday?</text><text x="114" y="74" font-size="11" fill="#b9c2d0">Weihnachtsessen am Freitag?</text>
    <rect x="300" y="132" width="88" height="70" rx="8" fill="rgba(250,250,248,.95)"/>
    <text x="308" y="148" font-size="10.5" font-weight="700" fill="${C.ink}">Notes</text><text x="308" y="163" font-size="8.5" fill="${C.soft}">• Dinner on Friday</text>
    <text x="308" y="176" font-size="8.5" fill="${C.soft}">• Ben books a table</text><text x="308" y="189" font-size="8.5" fill="${C.soft}">• Gifts: max. 20 CHF</text>
    ${tile(60, 'mic')}${tile(100, 'hand')}${tile(140, 'translate', 'rgba(33,92,175,.92)')}${tile(180, 'globe')}${tile(220, 'power', 'rgba(205,60,60,.92)')}`;
}
