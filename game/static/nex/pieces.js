// Two original sets. A single inline sprite avoids duplicating paths on every redraw.
const base=`<path d="M26 70Q22 71 22 77L16 82Q14 84 14 90H86Q86 84 84 82L78 77Q78 71 74 70Z"/>
<path class="cut" d="M23 77H77M18 83H82"/>`;
const classic={
 p:`<path d="M37 43A15.8 15.8 0 1 1 63 43Q64 46 69 49C72 51 70 56 66 56H34C30 56 28 51 31 49Q36 46 37 43Z"/>
 <path d="M37 56Q37 68 26 75L21 82Q19 85 19 90H81Q81 85 79 82L74 75Q63 68 63 56Z"/>
 <path class="cut" d="M28 76H72M22 83H78M35 51H65"/><path class="shine" d="M40 32Q41 24 48 23M40 60Q39 68 34 72"/>`,
 r:`<path d="M18 16H32V27H43V16H57V27H68V16H82V38L72 46V65L78 73H22L28 65V46L18 38Z"/>
 <path class="cut" d="M20 37H80M28 45H72M28 65H72"/><path class="shine" d="M34 50V60M24 22V31"/>${base}`,
 n:`<path d="M25 72C24 62 33 51 48 43L50 35L42 45L32 48L25 55L16 53L12 44L20 32L30 23L35 12L41 18L48 7L53 16C68 18 81 31 84 51L82 73Z"/>
 <path d="M24 72C29 54 53 55 55 33C61 46 48 62 59 72Z" class="darken" stroke="none"/>
 <path class="cut" d="M49 43Q58 33 52 26M28 59Q36 52 44 51M57 21C72 29 75 44 73 58M20 48L26 46"/>
 <path class="shine" d="M34 26L24 36M63 30Q70 42 68 52"/>
 <path class="detail" d="M30 33L39 28Q39 36 30 33Z" stroke-width="1.5"/>
 <circle class="detail" cx="19" cy="43" r="1.4" stroke-width="1.3"/>${base}`,
 b:`<circle cx="50" cy="13" r="6"/><path d="M50 18Q29 31 29 42Q29 53 43 57Q37 67 25 72H75Q63 67 57 57Q71 53 71 42Q71 31 50 18Z"/>
 <path class="cut" d="M55 24L43 40" stroke-width="5"/><path class="cut" d="M34 49H66M41 56H59M37 63H63"/>
 <path class="shine" d="M40 33Q34 38 35 43M60 33Q67 40 63 44"/>${base}`,
 q:`<path d="M15 28L32 55Q35 63 26 72H74Q65 63 68 55L85 28L65 42L69 18L55 39L50 13L45 39L31 18L35 42Z"/>
 <path d="M26 18a5 5 0 1 1 0 .1ZM45 12a5 5 0 1 1 0 .1ZM64 18a5 5 0 1 1 0 .1ZM9 26a5 5 0 1 1 0 .1ZM81 26a5 5 0 1 1 0 .1Z" transform="translate(0 0)"/>
 <path class="cut" d="M29 50Q50 44 71 50M33 56Q50 51 67 56M33 63H67"/>${base}`,
 k:`<path d="M46 6H54V13H62V20H54V30H46V20H38V13H46Z"/>
 <path d="M50 34Q45 24 35 25C16 24 12 37 20 48L33 60H67L80 48C88 37 84 24 65 25Q55 24 50 34Z"/>
 <path class="cut" d="M50 34V54M25 42Q21 31 34 31Q44 31 49 46M75 42Q79 31 66 31Q56 31 51 46"/>
 <path d="M28 56Q50 48 72 56L67 63L75 73H25L33 63Z"/><path class="cut" d="M33 63Q50 58 67 63"/>
 ${base}`
};

const foot='<path d="M22 77H78L84 89H16Z"/>';
const modern={
 p:'<circle cx="50" cy="32" r="16"/><path d="M36 49H64L71 57H61Q62 70 76 79H24Q38 70 39 57H29Z"/>'+foot,
 n:'<path d="m23 78 6-16 22-18-25 9-12-14L42 9l6 9 17 6 15 21-3 33Z"/><path class="cut" d="m35 34 5-3m13-3 14 17v17"/>'+foot,
 b:'<path d="M50 10 28 41l11 17-12 19h46L61 58l11-17Z"/><path class="cut" d="M54 26 44 43M35 55H65"/>'+foot,
 r:'<path d="M21 15h13v12h9V15h14v12h9V15h13v24l-12 9v19l8 10H25l8-10V48l-12-9Z"/><path class="cut" d="M23 39h54M33 65h34"/>'+foot,
 q:'<path d="m14 21 22 21 14-30 14 30 22-21-20 41 8 15H26l8-15Z"/><path class="cut" d="M34 61h32"/>'+foot,
 k:'<path d="M45 8h10v10h10v9H55v13l18-8 8 10-15 20 8 15H26l8-15-15-20 8-10 18 8V27H35v-9h10Z"/><path class="cut" d="M34 61h32"/>'+foot
};

export const pieceNames={k:"король",q:"ферзь",b:"слон",n:"конь",p:"пешка",r:"ладья"};
export const isWhite=p=>p===p.toUpperCase();
export function installPieces(){
 const unique=[];
 for (const [set,shapes] of Object.entries({classic,modern})) {
  for(const [piece,path] of Object.entries(shapes)){
   for(const color of ['w','b']){
    unique.push(`<symbol id="${set}-${color}${piece}" viewBox="0 0 100 100"><g fill="url(#ivory-${color})" stroke="#191c22" stroke-width="3.8" stroke-linejoin="round" stroke-linecap="round" class="chess-${color}">${path}</g></symbol>`)
   }
  }
 }
 document.body.insertAdjacentHTML('afterbegin',`<svg width="0" height="0" style="position:absolute" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><defs>
 <linearGradient id="ivory-w" x2="95%" y2="30%"><stop stop-color="#fff"/><stop offset=".60" stop-color="#fffdf5"/><stop offset="1" stop-color="#e3dfd4"/></linearGradient>
 <linearGradient id="ivory-b" x2="95%" y2="30%"><stop stop-color="#46484e"/><stop offset=".6" stop-color="#2e3037"/><stop offset="1" stop-color="#23252d"/></linearGradient>
 ${unique.join('')}</defs></svg>`);
}
export function piece(p,style=document.documentElement.dataset.pieces||"classic") {
 const type=p.toLowerCase();
 if(!pieceNames[type])return "";
 return `<svg class="piece-svg" viewBox="0 0 100 100" aria-hidden="true"><use href="#${style}-${isWhite(p)?"w":"b"}${type}"/></svg>`;
}
