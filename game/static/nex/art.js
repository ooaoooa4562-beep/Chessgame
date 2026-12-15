// NEX line icons. The shapes use a common 24-unit grid.
const shapes={
 branch:'<path d="M6 5v14m0-5c0-6 12-1 12-9m-3 3 3-3 3 3"/><circle cx="6" cy="4" r="2"/><circle cx="6" cy="20" r="2"/>',
 play:'<path d="m8 4 12 8-12 8z" fill="currentColor"/>',
 chess:'<path d="M6 20h14M8 17h10q1-12-8-14l1 3-7 6 3 2 5-3q0 3-4 6Zm3-9h.2"/>',
 puzzle:'<path d="M4 5h5a3 3 0 1 1 6 0h5v6a3 3 0 1 0 0 5v4h-6a3 3 0 1 0-5 0H4v-6a3 3 0 1 0 0-5z"/>',
 study:'<path d="M12 7C9 5 7 4 2 5v14q5-1 10 1 5-2 10-1V5q-6-1-10 2Zm0 0v13M6 9l2 .4M6 13l2 .4"/>',
 analysis:'<path d="M3 3v17h18M6 15l4-5 4 2 6-7m-5 0h5v5"/>',
 trophy:'<path d="M6 4h12v5a6 6 0 0 1-12 0zM6 6H2q0 6 5 6m11-6h4q0 6-5 6m-5 3v5m-5 1h10"/>',
 friends:'<circle cx="9" cy="8" r="4"/><path d="M2 21v-2a7 5 0 0 1 14 0v2m0-17a4 4 0 0 1 0 8m3 3q4 1 3 6"/>',
 rank:'<path d="M3 20V10h6v10m0 0V4h6v16m0 0v-7h6v7H3Z"/>',
 history:'<path d="M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l4 2"/>',
 watch:'<path d="M1.7 12q4-7 10.3-7t10.3 7q-4 7-10.3 7T1.7 12Z"/><circle cx="12" cy="12" r="3"/>',
 settings:'<path d="m10 2-.6 2.5-2 .95L5 4.8 2.8 8.5l1.8 1.8v3.4l-1.8 1.8L5 19.2l2.4-.65 2 .95L10 22h4l.6-2.5 2-.95 2.4.65 2.2-3.7-1.8-1.8v-3.4l1.8-1.8L19 4.8l-2.4.65-2-.95L14 2Z"/><circle cx="12" cy="12" r="3.4"/>',
 profile:'<circle cx="12" cy="8" r="4.5"/><path d="M4 21a8 6 0 1 1 16 0"/>',
 more:'<g fill="currentColor" stroke="none"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></g>',
 globe:'<circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4.2" ry="9.5"/><path d="M3 9h18M3 15h18"/>',
 bot:'<rect x="3" y="7" width="18" height="13" rx="4"/><path d="M12 7V3m-2 0h4m-6 9v2m8-2v2M1 12v3m22-3v3M10 17h4"/>',
 board:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18m6-18v18M3 9h18M3 15h18"/><path stroke="none" fill="currentColor" d="M9 3h6v6H9zM3 9h6v6H3zm12 0h6v6h-6zm-6 6h6v6H9z"/>',
 local:'<rect x="5" y="2" width="14" height="20" rx="3"/><path d="M10 5h4m-4 14h4m-5-6 3 2 3-2m-6-2 3-2 3 2"/>',
 invite:'<circle cx="9" cy="7" r="4"/><path d="M2 20a7 6 0 1 1 14 0m3-12v6m-3-3h6"/>',
 clock:'<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
 bullet:'<path fill="currentColor" d="M21.5 3Q14 1 8 10l6 6q9-6 7.5-13ZM6 12l6 6-2.5 2.5-6-6Z" stroke-width="1.3"/><path d="m6 18-3 3"/>',
 blitz:'<path d="M14 2 4 14h7l-1 8 10-12h-7Z" fill="currentColor"/>',
 rapid:'<circle cx="12" cy="14" r="8"/><path d="m12 14 3-4m-5-8h4m-2 0v3m6 3 2-2"/>',
 classical:'<path d="M5 3h14M5 21h14M7 3v4q0 2.5 4 5-4 3-4 5v4m10-18v4q0 2.5-4 5 4 3 4 5v4m-7-4h4l2 3H8Z"/>',
 infinity:'<path d="M12 12C2-4-3 22 8 16q2-1 4-4c10-16 15 10 4 4-2-1-3-2-4-4Z"/>',
 edit:'<path d="m16 4 4 4M3 21l5-1L21 7a3 3 0 0 0-4-4L4 16z"/>',
 sliders:'<path d="M3 6h4m5 0h9M3 18h9m5 0h4"/><circle cx="9.5" cy="6" r="2.5"/><circle cx="14.5" cy="18" r="2.5"/>',
 chevron:'<path d="m9 5 7 7-7 7"/>',
 down:'<path d="m5 9 7 7 7-7"/>',
 arrow:'<path d="M4 12h16m-7-7 7 7-7 7"/>',
 back:'<path d="M20 12H4m7-7-7 7 7 7"/>',
 flip:'<path d="M4 10V8a3 3 0 0 1 3-3h12m-4-3 4 3-4 4m5 5v2a3 3 0 0 1-3 3H5m4-4-4 4 4 3"/>',
 sound:'<path d="M3 9h4l5-5v16l-5-5H3zM16 8q3 4 0 8m3-11q6 7 0 14"/>',
 mute:'<path d="M3 9h4l5-5v16l-5-5H3zM16 9l6 6m0-6-6 6"/>',
 close:'<path d="m5 5 14 14M5 19 19 5"/>',
 check:'<path d="m4 12 5 5L20 6" stroke-width="2.4"/>',
 flag:'<path d="M5 22V4q4-2 7 0t8 0v10q-4 2-8 0t-7 0"/>',
 draw:'<path d="m5 19 14-14M5 5l2-1v6m7 6c1-4 7-2 4 1l-4 4h6"/>',
 first:'<path d="M5 5v14m13-14-7 7 7 7"/>',
 prev:'<path d="m15 5-7 7 7 7"/>',
 next:'<path d="m9 5 7 7-7 7"/>',
 last:'<path d="M19 5v14M6 5l7 7-7 7"/>',
 retry:'<path d="M4 11a8 8 0 1 1 1 6M4 4v7h7"/>',
 copy:'<rect x="8" y="8" width="13" height="13" rx="3"/><path d="M5 16H4q-1 0-1-2V6a3 3 0 0 1 3-3h8q2 0 2 2"/>',
 share:'<circle cx="5" cy="12" r="2.5"/><circle cx="18" cy="5" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m7 11 9-5M7 13l9 5"/>',
 plus:'<path d="M12 4v16m-8-8h16"/>',
 minus:'<path d="M4 12h16"/>',
 medal:'<circle cx="12" cy="15" r="6.5"/><path d="m5 2 3 7m11-7-3 7M9 2l3 6 3-6m-5 13 1.5 1.5L14 14"/>',
 crown:'<path d="M5 17 3 6l5 4 4-7 4 7 5-4-2 11ZM6 21h12"/>',
 lock:'<rect x="5" y="10" width="14" height="11" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
 block:'<circle cx="12" cy="12" r="9"/><path d="M6 6l12 12"/>',
 report:'<path d="M12 3 2 20h20L12 3Zm0 6v5m0 3h.1"/>',
 search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
 download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
 upload:'<path d="M12 15V3M7 8l5-5 5 5M4 16v4h16v-4"/>',
 sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1m-1-13 1-1M6 18l-1 1"/>',
 moon:'<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>',
 hint:'<path d="M8 17a10 10 0 0 0-2-4 7 7 0 1 1 12 0 10 10 0 0 0-2 4ZM10 21h4m-2-4v-6"/>',
 palette:'<path d="M13 21a9 9 0 1 1 8-10c0 5-7 1-7 5s3 5-1 5Z"/><path stroke-width="3" d="M7 12h.1M10 7h.1m5 1h.1"/>',
 fullscreen:'<path d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6"/>',
 wifi:'<path d="M2 8q10-9 20 0M5 12q7-6 14 0m-11 4q4-3 8 0m-4 4h.1"/>',
 link:'<path d="m9 15 6-6M7 11l-2 2a4 4 0 0 0 6 6l2-2m-2-10 2-2a4 4 0 0 1 6 6l-2 2"/>',
 spark:'<path d="m12 2 2.75 7.25L22 12l-7.25 2.75L12 22l-2.75-7.25L2 12l7.25-2.75Z"/>',
};
export function icon(key,size=21) {
 if(!shapes[key])throw Error("Icon "+key);
 return `<svg class="icon i-${key}" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round">${shapes[key]}</svg>`;
}

export const brand = `<img src="/static/nex/mark.svg" width="40" height="40" alt=""><span><b>NEX</b> Chess</span>`;

// Original small illustration for the daily tactics card.
export const dailyArt = `<svg width="76" height="70" viewBox="0 0 94 84" fill="none" aria-hidden="true">
<path d="M8 63q38-17 78 0L49 78Z" fill="#171007" opacity=".3"/>
<g transform="rotate(-13 45 42)">
<path d="M12 18h24a10 10 0 1 1 19 0h19v20q-7-4-12 0-6 5 0 12 4 3 12-1v23H53a9 9 0 1 0-17 0H12V51a9 9 0 1 1 0-17Z" fill="#B56E26" stroke="#B56E26" stroke-width="4" stroke-linejoin="round"/>
<path d="M12 14h24a10 10 0 1 1 19 0h19v20q-7-4-12 0-6 5 0 12 4 3 12-1v20H53a9 9 0 1 0-17 0H12V46a9 9 0 1 1 0-17Z" fill="#FBB947" stroke="#FFD67D" stroke-width="2" stroke-linejoin="round"/>
<path d="m44 22 4 11 10 4-10 4-4 10-4-10-10-4 10-4Z" fill="#FFF2BF"/></g>
<path d="m77 6 2.5 7 7 2.5-7 2.5-2.5 7-2.5-7-7-2.5 7-2.5Z" fill="#FFE19B"/></svg>`;
