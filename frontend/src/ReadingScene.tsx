import { memo } from 'react';
import { Flower, Pine } from './LibraryScene';

// The ginger cat from the library has found a sunny spot to read.
function ReaderCat() {
  return <g stroke="#203f52" strokeWidth="3.2" strokeLinejoin="round" strokeLinecap="round" fill="#f79e59">
    <path d="M343 206C286 214 272 175 252 187C232 202 276 239 342 226Z"/>
    <path d="M262 186Q250 193 251 209Q259 208 267 216Q266 198 278 197Z" fill="#fff1d5" stroke="none"/>
    <path d="M291 205Q284 210 284 221M305 210Q299 214 298 224" stroke="#c6653c" strokeWidth="6"/>
    <path d="M320 207Q326 136 397 148Q469 132 481 207Z"/>
    <path d="M331 117L327 62Q327 52 336 57L376 85Q399 79 425 85L464 57Q473 52 473 63L469 117C505 177 445 185 401 185C355 185 296 174 331 117Z"/>
    <path d="M340 102L337 71L361 90Q350 93 340 102ZM460 102L463 71L439 90Q451 94 460 102Z" fill="#dc7157" stroke="none"/>
    <path d="M380 88l5 12m15-14v16m20-14-5 12M326 128l14 6m-16 7 12 3m138-16-14 6m16 7-12 3" fill="none" stroke="#c6653c" strokeWidth="6"/>
    <path d="M354 178C364 156 377 135 400 144C423 135 436 156 446 178Q402 196 354 178Z" stroke="none" fill="#fff1d5"/>
    <g className="cat-eyes" fill="#203f52" stroke="none">
      <ellipse cx="367" cy="132" rx="6.4" ry="8.7"/><ellipse cx="433" cy="132" rx="6.4" ry="8.7"/>
      <circle cx="369" cy="129" r="2.2" fill="white"/><circle cx="435" cy="129" r="2.2" fill="white"/>
    </g>
    <g stroke="none" fill="#ef795c">
      <ellipse cx="353" cy="147" rx="10" ry="5"/><ellipse cx="447" cy="147" rx="10" ry="5"/>
    </g>
    <path d="M395 147Q400 145 405 147L400 151Z" fill="#203f52" strokeWidth="2.2"/>
    <path d="M400 151Q400 159 390 156M400 151Q400 159 410 156M340 151l-29-3m31 10-25 5m143-12 29-3m-31 10 25 5" strokeWidth="2.5" fill="none"/>
    <path d="M324 225C296 246 270 224 284 207Q297 190 324 207ZM476 225C504 246 530 224 516 207Q503 190 476 207Z" fill="#fff1d5"/>
    <path d="M291 225q-4-6 2-10M509 225q4-6-2-10" strokeWidth="2.4"/>
  </g>;
}

function OpenBook() {
  return <g stroke="#203f52" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round">
    <path d="M300 176Q354 167 400 198Q446 167 500 176L518 232Q461 224 412 246H388Q339 224 282 232Z" fill="#36788b"/>
    <path d="M303 170Q363 164 400 195Q437 164 497 170L511 224Q460 217 400 242Q340 217 289 224Z" fill="#f9d89e" strokeWidth="2.5"/>
    <path d="M400 190C372 169 330 158 307 165L295 216C320 210 368 219 400 240C432 219 480 210 505 216L493 165C470 158 428 169 400 190Z" fill="#fffcec"/>
    <path d="M400 191Q385 181 370 176Q396 191 386 230L400 238Z" fill="#f6eacd" stroke="none"/>
    <path d="M400 190V239" strokeWidth="2.5"/>
    <path d="M318 179q35 0 64 15m-66-5q34 0 65 15m-67-5q21 0 43 6M482 179q-35 0-64 15m66-5q-34 0-65 15m67-5q-21 0-43 6" fill="none" stroke="#ceaf83" strokeWidth="3.4"/>
    <path d="M457 220Q467 217 479 218L486 250L473 243L464 254Z" fill="#ed7946" strokeWidth="2.4"/>
  </g>;
}

function ReadingScene() {
  return <svg viewBox="0 0 800 270" fill="none" focusable="false">
    <circle cx="579" cy="137" r="62" fill="#ffcd86"/>
    <g fill="#fffdf2">
      <path d="M-12 80Q9 54 31 61Q58 20 95 52Q119 44 130 68Q148 68 156 80Z"/>
      <path d="M484 70Q492 59 511 58Q524 31 550 51Q564 45 574 58Q588 58 592 70Z"/>
      <path d="M617 105Q626 93 654 91Q672 61 701 78Q728 37 766 76Q799 72 815 105Z"/>
    </g>
    <path d="M0 113Q86 119 203 171T492 161Q580 118 650 145T800 141V270H0Z" fill="#b9d5d4"/>
    <path d="M0 151Q70 144 186 193T441 186Q574 165 634 191Q693 168 800 128V270H0Z" fill="#90b7b4"/>
    <g opacity=".78"><Pine x={126} y={204} scale={.62}/><Pine x={159} y={197} scale={.36}/>
      <Pine x={623} y={197} scale={.5}/><Pine x={651} y={201} scale={.34}/></g>
    <path d="M0 182Q130 173 274 196T555 193Q643 164 800 187V270H0Z" fill="#bfd6a6"/>
    <Pine x={27} y={219} scale={1.17}/><Pine x={85} y={213} scale={.86}/>
    <Pine x={706} y={209} scale={.8}/><Pine x={772} y={211} scale={1.14}/>
    <path d="M0 199Q67 215 217 224T556 231Q707 222 800 187V270H0Z" fill="#94ba91"/>
    <path d="M0 270Q215 205 398 221Q588 204 800 270Z" fill="#d1dfa3"/>
    <ellipse cx="398" cy="234" rx="140" ry="13" fill="#203f52" opacity=".17"/>
    <g stroke="#507788" strokeWidth="2.4" strokeLinecap="round">
      <path strokeDasharray="4 7" d="M118 138C192 133 225 66 193 66C163 66 168 131 251 68"/>
      <path d="M549 121q8-1 13 5q1-8 10-12m11 20q5 0 10 4q0-5 7-8"/>
    </g>
    <g stroke="#28495d" strokeWidth="2.6" strokeLinejoin="round">
      <path d="M222 54L295 32L262 79L251 65Z" fill="#fffdf2"/>
      <path d="M251 65L295 32L255 71L252 79Z" fill="#f59759"/>
    </g>
    <g fill="#dd7738">
      <path className="cat-glint" d="M280 109Q282 124 295 126Q282 128 280 145Q278 128 264 126Q278 124 280 109Z"/>
      <path className="cat-glint" d="M510 85Q512 100 525 102Q512 104 510 119Q508 104 495 102Q508 100 510 85Z"/>
      <circle cx="303" cy="103" r="3"/><circle cx="522" cy="128" r="3"/>
    </g>
    <ReaderCat/><OpenBook/>
    <Flower x={224} y={217} scale={.88}/><Flower x={246} y={231} scale={.56}/>
    <Flower x={554} y={226} scale={.8}/><Flower x={577} y={214} scale={1.14}/>
    <Flower x={117} y={236} scale={.78}/><Flower x={681} y={233} scale={.75}/>
  </svg>;
}

export default memo(ReadingScene);
