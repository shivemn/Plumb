// All icons share the same 24px grid. Only fixed paths are inserted as SVG.
import { svg } from "./common.js";

const icons = {
  repo: "M5 19a3 3 0 0 1 3-3h11V3H8a3 3 0 0 0-3 3v13a2 2 0 0 0 2 2h12v-5M9 7h6",
  arrow: "M6 18 18 6M7 6h11v11",
  bookmark:"M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4Z",
  stack:"m2 7 10-5 10 5-10 5Zm0 5 10 5 10-5M2 17l10 5 10-5",
  bolt:"m14 2-11 12h8l-1 8 11-13h-8Z",
  leaf:"M20 3C15 7 4 3 4 14a7 7 0 0 0 7 7c10 0 10-12 9-18ZM3 22l13-13",
  code:"m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  network:"M5 8V6m14 12v-2M4 4h4v4H4zm12 12h4v4h-4zM6 8v7a3 3 0 0 0 3 3h7m2-2V8m-2-4h4v4h-4z",
  moon:"M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z",
  terminal:"M4 6l6 6-6 6M12 18h8",
  chart:"M4 19V9m8 10V4m8 15v-7",
  app:"M3 4h18v16H3zM3 9h18M9 9v11",
};
export function icon(name) {
  return svg('<path d="' + icons[name] + '"/>', {class:"glyph",viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":"1.8","stroke-linejoin":"round","stroke-linecap":"round","aria-hidden":"true"});
}

export function github() {
  return svg('<path fill="currentColor" d="M12 1C5.91 1 1 5.99 1 12.15c0 4.92 3.15 9.1 7.52 10.58.56.1.76-.24.76-.54v-2.1c-3.07.68-3.72-1.32-3.72-1.32-.5-1.3-1.22-1.64-1.22-1.64-1-.71.08-.69.08-.69 1.1.08 1.69 1.16 1.69 1.16.99 1.74 2.59 1.24 3.22.95.1-.74.38-1.24.7-1.53-2.46-.28-5.04-1.24-5.04-5.51 0-1.22.43-2.21 1.14-2.99-.12-.29-.49-1.42.11-2.96 0 0 .93-.31 3.04 1.14a10.2 10.2 0 0 1 5.53 0c2.1-1.45 3.03-1.14 3.03-1.14.61 1.54.23 2.67.12 2.96.71.78 1.13 1.77 1.13 2.99 0 4.28-2.6 5.22-5.06 5.5.39.35.75 1.03.75 2.08v3.1c0 .3.2.65.76.54A11.15 11.15 0 0 0 23 12.15C23 5.99 18.09 1 12 1Z"/>',{class:"glyph",viewBox:"0 0 24 24","aria-hidden":"true"});
}

export function architectureArt() {
  // Coordinate space for each sheet is an isometric square.
  const face = "M-132 -6 -10 -70Q0 -75 10 -70L132 -6Q144 0 132 6L10 70Q0 75 -10 70L-132 6Q-144 0 -132 -6Z";
  const sheet = (y,top) => '<g transform="translate(259 '+y+')">' +
    '<path d="M-138 0v12q0 4 6 6l122 64q10 5 20 0l122-64q6-2 6-6V0" fill="url(#'+(top?'edge':'ice')+')" stroke="'+(top?'#354dd3':'#829ffa')+'"/>' +
    '<path d="'+face+'" fill="url(#'+(top?'blue':'glass')+')" stroke="'+(top?'#698cff':'#9fbafb')+'" stroke-width="1.4"/>' +
    '<path transform="scale(.89)" d="'+face+'" fill="none" stroke="'+(top?'#a4bfff':'#86a5ed')+'" opacity=".65"/>' +
    (top ? '<g transform="matrix(1 .52 -1 .52 0 0)" fill="none" stroke="white" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"><path d="M-21 -18 -40 1 -21 20 M21 -18 40 1 21 20 M9 -29 -9 29"/></g>' :
      '<path d="m-82 -24 135 70M-48 -42 87 28M-86 24 51-47M-52 42 86-30" fill="none" stroke="#7199ea" opacity=".6"/>') +
    '<path d="m-124 14 80 42" stroke="white" opacity=".5" stroke-width="2"/></g>';
  const tile = (x,y,key) => '<g transform="translate('+x+' '+y+')"><rect x="-24" y="-21" width="48" height="48" rx="13" fill="#579487" opacity=".13"/><rect x="-24" y="-24" width="48" height="48" rx="13" class="tile-face"/><path transform="translate(-12 -12)" d="'+icons[key]+'" stroke="var(--brass)" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></g>';
  const art = `
    <defs>
      <linearGradient id="blue" x2=".85" y2=".85"><stop stop-color="#d0f3e7"/><stop offset=".55" stop-color="#9cd3c2"/><stop offset="1" stop-color="#76b7a6"/></linearGradient>
      <linearGradient id="edge"><stop stop-color="#a5dac9"/><stop offset=".5" stop-color="#72ae9f"/><stop offset=".51" stop-color="#6ea596"/><stop offset="1" stop-color="#568579"/></linearGradient>
      <linearGradient id="ice"><stop stop-color="#ebebfa"/><stop offset=".5" stop-color="#ded9f4"/><stop offset=".51" stop-color="#c3b9e4"/><stop offset="1" stop-color="#b1a9d7"/></linearGradient>
      <linearGradient id="glass" x2="1" y2=".5"><stop stop-color="#f5feff"/><stop offset="1" stop-color="#d8d4ed"/></linearGradient>
      <radialGradient id="pool"><stop stop-color="#b6afd6" stop-opacity=".32"/><stop offset="1" stop-color="#b6afd6" stop-opacity="0"/></radialGradient>
      <pattern id="matrix" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="12" cy="12" r="1.1" fill="currentColor" opacity=".35"/></pattern>
    </defs>
    <rect width="520" height="408" fill="url(#matrix)"/>
    <ellipse cx="259" cy="291" rx="217" ry="112" fill="url(#pool)"/>
    <g fill="none" stroke="currentColor" stroke-width="1.5">
      <path d="M51 135v45q0 6 6 9l102 54M404 64l-72 39v60M456 273l-52-28q-9-6-9-15v-21l-48-24M105 328l56-31v-35l30-18"/>
      <path stroke-dasharray="4 6" d="m48 239 207 111 205-110M178 117l-61-33m202 246 58 31m-57-259 79 43 71-38M259 95V26"/>
      <path d="M108 218v60l150 81 154-81v-52" opacity=".4"/>
    </g>
    <g fill="var(--brass)"><circle cx="51" cy="183" r="4"/><circle cx="395" cy="219" r="4"/><circle cx="161" cy="297" r="4"/><circle cx="259" cy="42" r="4"/><circle cx="117" cy="84" r="3"/><circle cx="399" cy="145" r="4"/><circle cx="377" cy="361" r="3"/></g>
  ` + sheet(251,false)+sheet(196,false)+sheet(141,true)+tile(51,135,"network")+tile(404,64,"repo")+tile(456,273,"terminal")+tile(105,328,"chart");
  return svg(art, {class:"architecture-art",viewBox:"0 0 520 408","aria-hidden":"true"});
}
