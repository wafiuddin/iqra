// The illustration lives in the page so the sky and landscape can change together.
export function Pine({ x, y, scale = 1 }: { x: number; y: number; scale?: number }) {
  return <g transform={`translate(${x} ${y}) scale(${scale})`}>
    <path d="M-3 0V-58H3V0Z" fill="var(--tree-ink)"/>
    <path d="M0-133Q-5-102-27-81Q-18-81-11-84Q-20-64-36-54Q-22-52-17-56Q-25-37-42-25Q-8-26 0-30Q16-22 41-25Q23-38 16-57Q25-52 35-54Q20-68 12-85Q17-81 26-81Q8-104 0-133Z" fill="var(--tree)"/>
    <path d="M0-130Q-3-84 0-30Q16-22 41-25Q23-38 16-57Q25-52 35-54Q20-68 12-85Q17-81 26-81Q8-104 0-130Z" fill="var(--tree-ink)" opacity=".45"/>
  </g>;
}

export function Flower({ x, y, scale = 1 }: { x: number; y: number; scale?: number }) {
  return <g transform={`translate(${x} ${y}) scale(${scale})`}>
    <path d="M0 28Q0 4 3 2M0 19Q1 11 12 11Q10 19 0 19ZM0 25Q-9 23-9 17Q-3 16 0 25Z" stroke="var(--tree-ink)" strokeWidth="1.7" fill="var(--tree)"/>
    <path d="M3-4C-3-14-9-4-2 0C-11 4-4 11 2 5C6 14 14 7 8 2C18-1 12-9 6-4Q4-7 3-4Z" fill="#fff3d8"/>
    <circle cx="4" cy="1" r="3.6" fill="#e99543"/>
  </g>;
}

function BookStack() {
  return <g stroke="#203f52" strokeLinejoin="round" strokeWidth="3.2" strokeLinecap="round">
    <g transform="rotate(-2 445 291)">
      <path d="M312 278H603Q599 298 603 316H312Q292 316 292 297Q292 278 312 278Z" fill="#2b6078"/>
      <path d="M308 283Q297 296 308 311H602Q599 298 602 283Z" fill="#f7ddaa"/>
      <path d="M315 291H498M326 303H547M538 291H586" stroke="#cda476" strokeWidth="2"/>
      <path d="M530 296L556 295L557 329L545 322L531 331Z" strokeWidth="2.5" fill="#c85e40"/>
    </g>
    <g transform="rotate(2 439 267)">
      <path d="M271 239H550Q572 239 572 259Q572 279 550 279H271Q279 258 271 239Z" fill="#dc7047"/>
      <path d="M274 245H552Q564 260 552 273H274Q279 258 274 245Z" fill="#fff2d4"/>
      <path d="M282 251H358M489 252H548M302 266H505" stroke="#dcba8a" strokeWidth="2"/>
      <path d="M306 259H331L325 293L313 284L298 290Z" fill="#527e79" strokeWidth="2.5"/>
    </g>
  </g>;
}

function Mascot() {
  const ink = '#203f52';
  return <g className="book-mascot" stroke={ink} fill="none" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round">
    <path d="M383 227Q356 230 362 260M431 227Q405 229 417 264" strokeWidth="6"/>
    <path d="M364 253Q349 243 342 257Q337 266 365 265Q369 260 364 253ZM418 256Q409 249 402 258Q394 269 422 267Q425 263 418 256Z" fill={ink}/>
    <g className="wave-hand">
      <path d="M341 182Q287 199 272 144" stroke="var(--arm)" strokeWidth="5.5"/>
      <path d="M275 153Q288 141 284 132Q282 127 276 135L274 119C273 109 264 111 265 120L265 130Q254 111 251 121Q249 125 256 136Q242 124 242 134Q244 149 264 154Z" fill="#fff8e7" strokeWidth="3.3"/>
    </g>
    <path d="M503 178Q553 172 556 204" stroke="var(--arm)" strokeWidth="5"/>
    <path d="M550 194Q536 200 537 208Q538 212 544 209Q544 225 553 219Q559 224 563 217Q575 216 561 196Z" fill="#fff8e7" strokeWidth="3.2"/>
    <g transform="rotate(-5 413 167)">
      <path d="M312 94Q368 78 418 101Q481 78 524 94L521 232Q464 214 426 235L407 235Q377 216 313 228Z" fill="#37758a"/>
      <path d="M320 88Q368 70 417 96Q467 70 515 88V221Q469 206 417 229Q374 205 320 218Z" fill="#f8d9a5" strokeWidth="3"/>
      <path d="M326 79Q375 65 417 93Q464 65 509 79L508 213Q465 197 417 224Q370 198 326 211Z" fill="#fffbec" strokeWidth="3.5"/>
      <path d="M416 94Q399 87 390 86Q406 146 399 213L417 223Z" fill="#f6edd6" stroke="none"/>
      <path d="M417 94V224" strokeWidth="3"/>
      <path d="M449 79Q457 70 478 73V116L466 109L452 121Z" fill="#f38255" strokeWidth="3"/>
      <path d="M345 99Q365 96 390 105M345 109Q361 107 376 112M438 128Q461 118 489 121" stroke="#c9aa80" strokeWidth="3"/>
      <g className="story-eyes" stroke="none" fill={ink}>
        <ellipse cx="371" cy="149" rx="7" ry="10"/><ellipse cx="463" cy="149" rx="7" ry="10"/>
        <circle cx="373" cy="146" r="2.4" fill="white"/><circle cx="465" cy="146" r="2.4" fill="white"/>
      </g>
      <g stroke="none" fill="#ffb18c"><ellipse cx="352" cy="162" rx="14" ry="7.8"/><ellipse cx="480" cy="162" rx="14" ry="7.8"/></g>
      <path d="M400 163Q417 185 434 163" strokeWidth="4.5"/>
    </g>
  </g>;
}

function Cat() {
  return <g fill="#f39c55" stroke="#233e4c" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round">
    <path d="M580 272Q598 212 655 229Q700 240 678 287Q664 304 593 300L570 290Z"/>
    <path d="M644 230L646 249M660 235L658 250M674 248L668 257" stroke="#c6623a" strokeWidth="7"/>
    <path d="M636 280Q620 292 588 281Q567 274 570 291Q581 315 649 301Q671 297 674 283" fill="#ffb96b"/>
    <path d="M573 282Q582 283 586 302Q569 302 567 291Q566 285 573 282Z" fill="#fff3d8"/>
    <path d="M568 239L576 208L593 225Q604 221 614 226L633 213L635 246Q645 279 597 280Q555 278 568 239Z"/>
    <path d="M575 234L578 219L587 228ZM618 231L628 222L628 238Z" fill="#cc6042" stroke="none"/>
    <path d="M592 228l2 9m9-10v9m8-7-1 5" strokeWidth="4" stroke="#c6623a"/>
    <path d="M581 269Q586 243 600 254Q620 246 622 271Q606 285 581 269Z" stroke="none" fill="#ffedcb"/>
    <path d="M578 248q5 7 12 1m17 0q7 7 13-1m-22 11-1-2h4l-3 2m-4 4q3 2 5-2q2 5 5 2M577 260l-16-2m18 7-14 3m55-11 18-2m-18 8 17 3" strokeWidth="2.6" fill="none"/>
  </g>;
}

export default function LibraryScene() {
  return <svg className="library-scene" viewBox="0 0 740 340" fill="none" aria-hidden="true" focusable="false">
    <g className="sky-clouds" fill="var(--cloud)">
      <path d="M23 99Q29 91 49 90Q59 68 87 75Q117 29 151 70Q173 65 185 89Q216 88 221 99Z"/>
      <path d="M524 93Q538 74 561 79Q581 42 619 64Q648 27 686 66Q733 61 748 93Z"/>
      <path d="M150 164Q159 152 179 154Q190 133 210 148Q226 147 231 164Z"/>
    </g>
    <circle cx="211" cy="211" r="56" fill="var(--sun)"/>
    <g className="night-stars" fill="#ffde9f">
      <circle cx="157" cy="34" r="2"/><circle cx="301" cy="74" r="2"/><circle cx="518" cy="56" r="2.6"/><circle cx="579" cy="21" r="2"/><circle cx="154" cy="134" r="2.6"/>
      <path d="M600 43a27 27 0 1 0 24 37a24 24 0 0 1-24-37Z"/>
    </g>
    <path d="M0 340V268Q88 265 134 236Q216 181 332 218T479 207Q621 132 740 163V340Z" fill="var(--far)"/>
    <path d="M0 340V303Q91 265 148 272Q211 281 297 230Q376 195 516 237Q606 249 742 186V340Z" fill="var(--middle)"/>
    <path d="M0 340Q143 266 279 289L306 318L265 340Z" fill="var(--bank)"/>
    <g opacity=".75"><Pine x={171} y={271} scale={.45}/><Pine x={195} y={269} scale={.3}/><Pine x={632} y={249} scale={.67}/><Pine x={608} y={236} scale={.39}/></g>
    <Pine x={709} y={298} scale={1.31}/><Pine x={654} y={278} scale={.88}/><Pine x={235} y={300} scale={.7}/>
    <path d="M0 347Q208 277 336 300Q474 318 559 300Q681 282 740 257V350Z" fill="var(--field)"/>
    <path d="M116 340Q242 305 365 324T742 301V342Z" fill="var(--bank)"/>
    <g stroke="#406b60" fill="#5c9180" strokeWidth="2.5">
      <path d="M281 317Q208 255 198 266Q185 291 281 317ZM276 316Q212 235 236 229Q252 225 276 316ZM273 310Q251 237 280 247Q292 257 273 310Z"/>
      <path d="M690 317Q723 235 759 250Q754 284 690 317ZM687 331Q681 257 703 259Q719 265 687 331Z"/>
    </g>
    <ellipse cx="461" cy="319" rx="221" ry="12" fill="#183b50" opacity=".16"/>
    <g stroke="var(--doodle)" strokeWidth="2" strokeLinecap="round">
      <path d="M136 187q8-1 13 4q0-7 9-12M162 202q5-2 9 2q0-6 6-9M594 121q9 0 14 7q3-9 12-10"/>
      <path strokeDasharray="5 7" d="M183 136C218 125 280 102 279 58C279 24 223 47 249 76Q275 102 352 47"/>
    </g>
    <g className="fly-letter" stroke="#345468" strokeWidth="2.5" strokeLinejoin="round">
      <path d="M323 32L400 19L361 63L351 44Z" fill="#fff9e8"/>
      <path d="M351 44L400 19L356 51L352 62Z" fill="#ef9860"/>
    </g>
    <g fill="var(--twinkle)">
      <path d="M554 90Q555 112 572 113Q555 115 554 136Q552 115 535 113Q552 112 554 90ZM297 85Q299 99 309 101Q298 103 297 116Q295 103 285 101Q296 99 297 85ZM582 165Q583 176 594 178Q584 179 582 191Q581 179 571 178Q580 177 582 165Z"/>
      <circle cx="523" cy="34" r="4"/><circle cx="257" cy="191" r="3.5"/><circle cx="567" cy="148" r="3"/>
    </g>
    <BookStack/><Mascot/><Cat/>
    <Flower x={218} y={308} scale={1.1}/><Flower x={249} y={310} scale={.7}/><Flower x={192} y={322} scale={.74}/>
    <Flower x={665} y={321} scale={.7}/><Flower x={702} y={300} scale={1.2}/><Flower x={729} y={312} scale={.9}/>
  </svg>;
}
