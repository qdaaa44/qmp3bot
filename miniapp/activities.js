/* Q.mp3 — 45 предметных сценок Кьюды: каждый реквизит нарисован отдельно и участвует в действии. */
(() => {
  const activities = [
    ["water_plants","Поливает цветы",51,"peek","look","water","wateringcan","flowerpot","Кьюда наклоняет лейку и поливает цветок."],
    ["read_book","Читает книгу",16,"sit","look","read","book","bookmark","Кьюда устроился с раскрытой книгой и листает страницы."],
    ["make_coffee","Готовит кофе",76,"look","eat","stir","kettle","mug","Кьюда наливает кофе в кружку, над ней поднимается пар."],
    ["take_photo","Фотографирует комнату",51,"peek","excited","flash","camera","photo","Кьюда поднимает фотоаппарат и делает снимок."],
    ["clean_shelf","Протирает полку",76,"look","stretch","wipe","cloth","shelf","Кьюда водит тряпкой по полке."],
    ["play_game","Играет в приставку",48,"sit","excited","press","controller","monitor","Кьюда нажимает кнопки геймпада перед экраном."],
    ["write_notes","Записывает идею",76,"sit","look","write","pen","notepad","Кьюда выводит заметки в блокноте."],
    ["make_beat","Собирает бит",76,"look","sway","press","drumpad","mixer","Кьюда нажимает пэды и крутит ручки микшера."],
    ["tune_guitar","Настраивает гитару",48,"look","sway","tune","tuningkey","guitar","Кьюда подкручивает колок и проверяет струну."],
    ["water_cactus","Опрыскивает кактус",51,"peek","happy","spray","sprayer","cactus","Кьюда распыляет воду на кактус."],
    ["feed_fish","Кормит рыбок",51,"peek","look","sprinkle","fishfood","fishbowl","Кьюда сыплет корм в аквариум, рыбки подплывают."],
    ["fold_laundry","Складывает вещи",16,"look","stretch","fold","shirt","laundrybasket","Кьюда складывает футболку и кладёт её в корзину."],
    ["dance_mirror","Танцует перед зеркалом",48,"dance","excited","bounce","speaker","mirror","Кьюда танцует перед зеркалом под музыку."],
    ["shadow_boxing","Тренируется",48,"jump","dance","punch","glove","punchbag","Кьюда бьёт по небольшой боксёрской груше."],
    ["yoga","Делает растяжку",16,"stretch","sway","glow","waterbottle","yogamat","Кьюда тянется на коврике рядом с бутылкой воды."],
    ["juggle","Жонглирует",48,"excited","jump","toss","ball","ball","Кьюда подбрасывает и ловит мячи."],
    ["build_tower","Строит башню",48,"sit","look","stack","blocks","blocks","Кьюда ставит кубик на башню."],
    ["solve_puzzle","Собирает пазл",76,"sit","look","place","puzzlepiece","puzzle","Кьюда подбирает деталь и вставляет её в пазл."],
    ["draw_doodle","Рисует каракули",43,"paint","excited","write","crayon","paper","Кьюда рисует цветным карандашом на листе."],
    ["read_comic","Читает комикс",16,"sit","excited","read","bookmark","comic","Кьюда листает раскрытый комикс."],
    ["listen_radio","Слушает радио",42,"sway","look","tune","radio","antenna","Кьюда настраивает радиоприёмник и слушает волну."],
    ["practice_dj","Пробует себя диджеем",42,"dance","sway","spin","vinyl","turntable","Кьюда ставит пластинку и крутит диск."],
    ["sing_along","Подпевает песне",42,"dance","excited","bounce","microphone","musicstand","Кьюда поёт в микрофон перед нотной стойкой."],
    ["look_stars","Смотрит на звёзды",51,"peek","look","glow","telescope","star","Кьюда смотрит в телескоп на звёзды."],
    ["watch_rain","Наблюдает за дождём",51,"peek","sway","glow","umbrella","windowdrop","Кьюда держит зонт у окна и следит за каплями."],
    ["paper_plane","Запускает бумажный самолётик",48,"jump","excited","toss","paperplane","paper","Кьюда запускает самолётик, тот пролетает через комнату."],
    ["origami","Складывает оригами",76,"sit","look","fold","paper","crane","Кьюда складывает лист и получается бумажный журавлик."],
    ["make_sandwich","Готовит бутерброд",76,"eat","happy","stack","bread","sandwich","Кьюда кладёт начинку между ломтиками хлеба."],
    ["drink_water","Пьёт воду",76,"eat","happy","bounce","bottle","glass","Кьюда поднимает бутылку и наливает воду в стакан."],
    ["eat_cookie","Ест печенье",76,"eat","excited","bounce","cookie","plate","Кьюда берёт печенье с тарелки и откусывает."],
    ["stretch_yawn","Зевает и потягивается",16,"stretch","sleep","glow","blanket","pillow","Кьюда потягивается рядом с подушкой и пледом."],
    ["polish_vinyl","Чистит пластинку",42,"look","sway","wipe","cleaningbrush","vinyl","Кьюда очищает винил щёткой."],
    ["sort_records","Разбирает пластинки",42,"sit","look","stack","vinyl","recordcrate","Кьюда сортирует пластинки по коробкам."],
    ["check_speakers","Проверяет колонки",76,"look","excited","press","speaker","soundmeter","Кьюда нажимает кнопку и проверяет уровень звука."],
    ["make_playlist","Составляет плейлист",76,"sit","sway","write","pencil","playlist","Кьюда записывает треки в список."],
    ["fix_toy","Чинит игрушку",16,"look","happy","tune","screwdriver","teddy","Кьюда подкручивает винтик на игрушке."],
    ["arrange_pillows","Поправляет подушки",16,"look","stretch","fold","pillow","bed","Кьюда взбивает подушку и ровняет покрывало."],
    ["dust_turntable","Убирает проигрыватель",42,"look","happy","wipe","duster","turntable","Кьюда смахивает пыль с проигрывателя."],
    ["window_greeting","Машет прохожим",51,"peek","happy","bounce","curtain","window","Кьюда отодвигает штору и машет в окно."],
    ["little_parade","Устраивает мини-парад",48,"dance","jump","bounce","drum","trumpet","Кьюда шагает и отбивает ритм на барабане."],
    ["meditate","Медитирует",16,"sit","sway","glow","incense","cushion","Кьюда сидит на подушке рядом с дымящейся палочкой."],
    ["daydream","Мечтает",51,"look","sway","glow","cloudlamp","notebook","Кьюда смотрит на маленькую лампу-облако и мечтает."],
    ["celebrate","Празднует маленькую победу",48,"excited","dance","toss","confetti","trophy","Кьюда подбрасывает конфетти рядом с кубком."],
    ["hide_surprise","Готовит сюрприз",16,"peek","excited","stack","ribbon","giftbox","Кьюда завязывает ленточку на подарочной коробке."],
    ["count_coins","Считает монетки",76,"sit","look","stack","coins","coinjar","Кьюда складывает монетки в банку."]
  ].map((a,i)=>({id:a[0],title:a[1],spot:a[2],first:a[3],second:a[4],action:a[5],tool:a[6],target:a[7],caption:a[8],motion:i%8}));

  const C = "#d9b48a", D = "#8b5a3c", G = "#75956b", W = "#d5e8e4", Y = "#e8c46f", R = "#a85c4e";
  const icons = {
    flowerpot: `<g><path d="M16 49H82L73 94H26Z" fill="#b96654" class="prop-stroke"/><path d="M13 44H85V54H13Z" fill="#8d513c" class="prop-stroke"/><path d="M19 48Q48 39 79 48" fill="none" stroke="#38271d" stroke-width="5"/><path d="M49 45V16" stroke="#527b4e" stroke-width="6" stroke-linecap="round"/><path d="M48 30Q17 28 24 11Q39 4 49 29Q56 5 76 9Q83 25 49 34" fill="#789c69" stroke="#36533d" stroke-width="3"/><path d="M48 28Q34 16 31 14M51 29Q65 15 72 13" fill="none" stroke="#b6ce91" stroke-width="2"/><path d="M31 60l3 22m27-22l-3 22" stroke="#d98c72" stroke-width="2" opacity=".6"/></g>`,
    wateringcan: `<g><path d="M12 38Q12 27 25 27H57Q70 27 70 40V78Q70 88 59 88H25Q12 88 12 78Z" fill="#9db8b2" class="prop-stroke"/><path d="M23 39H59V77H23Z" fill="#739b9a" opacity=".45"/><path d="M26 27Q25 7 43 7Q63 7 62 29" fill="none" stroke="#d6e5d9" stroke-width="8" stroke-linecap="round"/><path d="M68 43L89 27L97 33L73 59" fill="#9db8b2" class="prop-stroke"/><path d="M92 29L99 19" stroke="#d6e5d9" stroke-width="6" stroke-linecap="round"/><ellipse cx="94" cy="16" rx="7" ry="5" fill="#d6e5d9" stroke="#281b17" stroke-width="2"/><path d="M18 45Q40 51 64 44" fill="none" stroke="#d8eee4" stroke-width="2" opacity=".8"/><path d="M31 17h21" stroke="#f0e5d2" stroke-width="3" stroke-linecap="round"/></g>`,
    book: `<g class="target"><path d="M8 28Q33 18 51 31v43Q29 61 8 73z" fill="#d9c6a5" class="prop-stroke"/><path d="M51 31q19-13 43-3v45Q71 61 51 74z" fill="#eee0c7" class="prop-stroke"/><path d="M51 31v43M17 39q14-5 26 1M17 49q14-5 26 1M61 39q14-5 26-1M61 49q14-5 26-1" stroke="${D}" stroke-width="2" fill="none"/></g>`,
    bookmark: `<path d="M20 13h20v42l-10-8-10 8z" fill="${R}" class="prop-stroke"/>`,
    kettle: `<g><path d="M18 39Q18 14 47 14Q76 14 76 40V82H18Z" fill="#ad704b" class="prop-stroke"/><path d="M24 39Q9 28 8 47Q8 65 21 66" fill="none" stroke="#75472f" stroke-width="7"/><path d="M76 43Q103 27 101 52Q99 70 76 65" fill="none" stroke="#75472f" stroke-width="7"/><path d="M29 15Q47 3 65 15" fill="none" stroke="#e8cba6" stroke-width="5"/><path d="M37 9H58" stroke="#75472f" stroke-width="5" stroke-linecap="round"/><path d="M26 46H68" stroke="#dca77b" stroke-width="3" opacity=".65"/><path d="M47 24V31" stroke="#f0d7b6" stroke-width="3" stroke-linecap="round"/></g>`,
    mug: `<g><path d="M12 37H70V88H12Z" rx="7" fill="#d5b68f" class="prop-stroke"/><path d="M70 46Q99 34 96 61Q94 81 70 75" fill="none" stroke="#d5b68f" stroke-width="9"/><path d="M18 43H64" stroke="#f1dfc4" stroke-width="4"/><path d="M18 70H64" stroke="#9c674b" stroke-width="3"/><ellipse cx="41" cy="38" rx="29" ry="6" fill="#6e4430" stroke="#281b17" stroke-width="2"/><path d="M27 34Q39 30 53 34" stroke="#b88659" stroke-width="2" fill="none"/></g>`,
    camera: `<g><path d="M10 31h75v46H10z" rx="8" fill="#4a4948" class="prop-stroke"/><path d="M25 31l8-12h25l8 12" fill="#77716b" class="prop-stroke"/><circle cx="48" cy="54" r="18" fill="#8da8a7" stroke="#211b1a" stroke-width="5"/><circle cx="48" cy="54" r="9" fill="#243c50"/><circle cx="76" cy="40" r="4" fill="#e7c56e"/></g>`,
    photo: `<g><rect x="14" y="12" width="70" height="66" rx="4" fill="#e9ddc9" class="prop-stroke"/><path d="M20 62l18-20 13 13 10-10 17 17" fill="none" stroke="${G}" stroke-width="6"/><circle cx="60" cy="30" r="7" fill="${Y}"/></g>`,
    cloth: `<path d="M15 28q25-18 45 0t22 38q-22 19-44 0T15 28" fill="#d9a8a2" class="prop-stroke"/><path d="M23 39l43 23M35 27l41 23" stroke="#f3d4c8" stroke-width="3"/>`,
    shelf: `<g><path d="M10 24h90v8H10zM10 69h90v8H10z" fill="#98623f" class="prop-stroke"/><path d="M20 32v37m70-37v37" stroke="#70452e" stroke-width="5"/><rect x="25" y="43" width="18" height="25" rx="2" fill="#8d6150"/><rect x="49" y="38" width="15" height="30" rx="2" fill="#d1ad75"/><rect x="70" y="47" width="15" height="21" rx="2" fill="#66806c"/></g>`,
    controller: `<path d="M16 33q-7 0-11 24l-3 15q-1 12 11 8l17-14h26l17 14q12 4 11-8l-3-15q-4-24-11-24z" fill="#777b7b" class="prop-stroke"/><path d="M20 47v18m-9-9h18" stroke="#292729" stroke-width="5"/><circle cx="61" cy="49" r="4" fill="${Y}"/><circle cx="72" cy="60" r="4" fill="${R}"/>`,
    monitor: `<g><rect x="8" y="9" width="88" height="59" rx="5" fill="#292d34" class="prop-stroke"/><rect x="14" y="15" width="76" height="47" fill="#597d84"/><path d="M16 55l20-20 14 12 13-19 25 27" fill="none" stroke="#e2c47d" stroke-width="4"/><path d="M52 68v12m-20 0h40" stroke="#78614b" stroke-width="5"/></g>`,
    pen: `<g><path d="M20 75l9-10 45-47 10 10-45 47z" fill="#d1a34f" class="prop-stroke"/><path d="M20 75l-3 9 12-4" fill="#e8dfcb"/><path d="M70 18l10 10" stroke="#f5e1b8" stroke-width="3"/></g>`,
    notepad: `<g><rect x="15" y="10" width="68" height="78" rx="5" fill="#e7d8bd" class="prop-stroke"/><path d="M28 30h43M28 43h43M28 56h35M28 69h38" stroke="#8b7160" stroke-width="3"/><path d="M24 10v78" stroke="${R}" stroke-width="3"/></g>`,
    drumpad: `<g><rect x="9" y="23" width="86" height="58" rx="7" fill="#37373a" class="prop-stroke"/>${[0,1,2,3,4,5,6,7].map((n)=>'<rect x="'+(18+n%4*19)+'" y="'+(32+Math.floor(n/4)*21)+'" width="13" height="13" rx="3" fill="'+(n%3===0?R:n%3===1?Y:G)+'" stroke="#1b1716" stroke-width="2"/>').join("")}</g>`,
    mixer: `<g><rect x="8" y="18" width="90" height="65" rx="6" fill="#474342" class="prop-stroke"/>${[0,1,2,3].map(n=>'<circle cx="'+(26+n*20)+'" cy="34" r="7" fill="#c4a16f" stroke="#201b19" stroke-width="2"/>').join("")}<path d="M24 53v19m20-19v19m20-19v19m20-19v19" stroke="#c7b6a0" stroke-width="3"/><path d="M20 61h8m12 4h8m12-7h8m12 9h8" stroke="${R}" stroke-width="4"/></g>`,
    guitar: `<g><path d="M49 15q-13-9-21 4-8 13 1 24-14 13-5 27 9 14 23 3 12-10 5-23 14-9 5-25-3-7-8-10z" fill="#bd7745" class="prop-stroke"/><path d="M48 20l38-9 5 8-37 14" fill="#98613c" class="prop-stroke"/><path d="M39 22l13 42m-9-43l13 41" stroke="#f1dfbd" stroke-width="1.5"/><circle cx="42" cy="51" r="5" fill="#3c2922"/></g>`,
    tuningkey: `<g><path d="M12 54h72" stroke="#c9c4b8" stroke-width="6"/><circle cx="20" cy="54" r="9" fill="#b9c3c4" stroke="#343536" stroke-width="3"/><circle cx="84" cy="54" r="9" fill="#b9c3c4" stroke="#343536" stroke-width="3"/><path d="M48 54V24m-10 0h20" stroke="#c9c4b8" stroke-width="5"/></g>`,
    sprayer: `<g><path d="M27 35h43v47H27z" fill="#9ab6a9" class="prop-stroke"/><path d="M34 35v-9h27l8 9m-20-9v-8h28" fill="none" stroke="#d6e4d7" stroke-width="5"/><path d="M72 18l18 3" stroke="#d6e4d7" stroke-width="4"/></g>`,
    cactus: `<g><path d="M24 47h47l-6 34H30z" fill="#b86d4f" class="prop-stroke"/><path d="M48 48V12q-16-9-17 9v8m17 0q16-10 17 8" fill="none" stroke="#69956b" stroke-width="12" stroke-linecap="round"/><path d="M44 21l-5 4m15 4l5 4" stroke="#d7e5a5" stroke-width="2"/></g>`,
    fishbowl: `<g><path d="M15 28q0 52 38 52t38-52z" fill="#8db7bd" fill-opacity=".4" stroke="#c5e0dc" stroke-width="4"/><path d="M18 43q34-9 70 0" stroke="#77aeb6" stroke-width="4" fill="none"/><path d="M34 57q12-12 24 0-12 13-24 0m22 0l9-7v14z" fill="#e4b56d"/><circle cx="43" cy="55" r="2" fill="#241b18"/></g>`,
    fishfood: `<g><path d="M22 30h52l-7 51H29z" fill="#c99c5b" class="prop-stroke"/><path d="M18 30h60v8H18z" fill="#e1c18b" class="prop-stroke"/>${[0,1,2,3,4].map(n=>'<circle cx="'+(34+n*7)+'" cy="'+(47+n%2*9)+'" r="3" fill="#704b31"/>').join("")}</g>`,
    shirt: `<path d="M30 15l15 8 15-8 22 15-12 15-10-7v43H20V38l-10 7L0 30z" transform="translate(9 0)" fill="#9bb2a2" class="prop-stroke"/>`,
    laundrybasket: `<g><path d="M12 35h78l-8 47H20z" fill="#a87852" class="prop-stroke"/><path d="M18 44h66m-62 12h58m-55 12h51" stroke="#e2bd91" stroke-width="3"/><path d="M26 34q12-18 25-2 14-19 27 2" fill="none" stroke="#d6b8a0" stroke-width="5"/></g>`,
    mirror: `<g><rect x="20" y="8" width="56" height="74" rx="25" fill="#93b3b5" stroke="#a77c5c" stroke-width="7"/><path d="M30 60l35-39" stroke="#e3f0e9" stroke-width="4" opacity=".7"/><path d="M48 82v7m-17 0h34" stroke="#8a6147" stroke-width="5"/></g>`,
    speaker: `<g><rect x="18" y="10" width="58" height="78" rx="7" fill="#403a37" class="prop-stroke"/><circle cx="47" cy="35" r="13" fill="#8b8278" stroke="#1c1716" stroke-width="4"/><circle cx="47" cy="66" r="9" fill="#9b8872" stroke="#1c1716" stroke-width="4"/></g>`,
    punchbag: `<g><path d="M49 8v14m-18 0h36" stroke="#a88a6d" stroke-width="5"/><path d="M29 22q20-9 40 0v48q-20 14-40 0z" fill="#a34f43" class="prop-stroke"/><path d="M34 36h30" stroke="#e2b18a" stroke-width="3"/></g>`,
    glove: `<path d="M24 75q-10-5-9-18l5-25q2-9 10-7 6 1 5 11l2-19q2-9 10-7 8 2 5 13l1-8q3-9 10-5 6 3 2 13l4-3q10-2 10 9l-5 30q-5 20-26 20z" fill="#a84f44" class="prop-stroke"/>`,
    yogamat: `<g><rect x="10" y="40" width="90" height="38" rx="12" fill="#6d8d78" class="prop-stroke"/><ellipse cx="12" cy="59" rx="8" ry="18" fill="#9ab39a" stroke="#2b3028" stroke-width="3"/><path d="M24 50h72" stroke="#b7c9a9" stroke-width="2"/></g>`,
    waterbottle: `<g><path d="M35 20h30v10l7 8v43H28V38l7-8z" fill="#8ab7b2" class="prop-stroke"/><path d="M38 20h24v-9H38z" fill="#d7e5d7"/><path d="M32 52h32" stroke="#d5e6db" stroke-width="3"/></g>`,
    ball: `<circle cx="48" cy="48" r="30" fill="#d9a65e" stroke="#3b2b22" stroke-width="4"/><path d="M22 31q24 17 52 1M18 57q27-10 58 11" fill="none" stroke="#f0d7a8" stroke-width="4"/>`,
    blocks: `<g><rect x="10" y="55" width="35" height="30" rx="3" fill="#b65c4e" class="prop-stroke"/><rect x="48" y="55" width="35" height="30" rx="3" fill="#719277" class="prop-stroke"/><rect x="29" y="22" width="35" height="30" rx="3" fill="#d5ae65" class="prop-stroke"/><path d="M22 66h11m27 0h11m-20-22h11" stroke="#f3d9ac" stroke-width="3"/></g>`,
    puzzle: `<g><rect x="12" y="22" width="70" height="58" rx="4" fill="#d5c6a8" class="prop-stroke"/><path d="M12 51h70M47 22v58" stroke="#987d60" stroke-width="3"/><path d="M39 43q-8-15 7-15 15 0 7 15v9H39z" fill="#719277"/><path d="M47 52v14" stroke="#987d60" stroke-width="3"/></g>`,
    puzzlepiece: `<path d="M23 25h18q-5-16 8-16t8 16h18v19q16-5 16 8t-16 8v18H56q5-16-8-16t-8 16H23V58q-16 5-16-8t16-8z" fill="#d4a85f" class="prop-stroke"/>`,
    crayon: `<g><path d="M22 72l12-53 28 7-12 53z" fill="#bd6755" class="prop-stroke"/><path d="M34 19l10-12 18 19" fill="#e9c4a4" class="prop-stroke"/><path d="M29 49l28 7" stroke="#f4d0aa" stroke-width="3"/></g>`,
    paper: `<g><path d="M18 10h57l13 14v65H18z" fill="#e7ddc9" class="prop-stroke"/><path d="M75 10v15h13M29 42h46M29 53h38M29 64h42" stroke="#b49d82" stroke-width="3"/></g>`,
    comic: `<g><path d="M12 13h38v70H12z" fill="#d6b36f" class="prop-stroke"/><path d="M50 13h38v70H50z" fill="#e8d5b7" class="prop-stroke"/><path d="M18 22h26v22H18z" fill="#a5b6a0"/><path d="M57 22h25v22H57z" fill="#c47d66"/><path d="M20 56h24m-24 9h24m13-9h22m-22 9h22" stroke="#84664f" stroke-width="3"/></g>`,
    radio: `<g><rect x="10" y="28" width="80" height="52" rx="8" fill="#986746" class="prop-stroke"/><rect x="18" y="36" width="42" height="30" rx="3" fill="#333b39"/><path d="M22 52q8-15 16 0t16 0" stroke="#9bb5a0" fill="none" stroke-width="3"/><circle cx="74" cy="45" r="7" fill="#d6b777"/><circle cx="74" cy="64" r="5" fill="#d6b777"/><path d="M30 28l-8-15 5-3 13 18" stroke="#c9b18a" stroke-width="3"/></g>`,
    antenna: `<path d="M50 77L78 10M50 77L22 10M50 77V8" stroke="#c8b99b" stroke-width="3" fill="none"/><circle cx="50" cy="8" r="5" fill="#c9b47d"/>`,
    vinyl: `<g class="target"><circle cx="49" cy="49" r="39" fill="#242225" stroke="#b5a18b" stroke-width="4"/><circle cx="49" cy="49" r="29" fill="none" stroke="#514b4c" stroke-width="2"/><circle cx="49" cy="49" r="18" fill="none" stroke="#514b4c" stroke-width="2"/><circle cx="49" cy="49" r="8" fill="#b96e54"/><circle cx="49" cy="49" r="2" fill="#211918"/></g>`,
    turntable: `<g><rect x="8" y="24" width="90" height="60" rx="7" fill="#75503b" class="prop-stroke"/><circle cx="50" cy="52" r="25" fill="#262326" stroke="#b59a79" stroke-width="3"/><circle cx="50" cy="52" r="5" fill="#d7b36f"/><path d="M78 33l-9 17" stroke="#d9c29f" stroke-width="5" stroke-linecap="round"/></g>`,
    microphone: `<g><rect x="37" y="10" width="24" height="45" rx="12" fill="#b7b9b1" class="prop-stroke"/><path d="M27 39q0 35 22 35t22-35M49 74v12m-15 0h30" fill="none" stroke="#b7b9b1" stroke-width="5"/><path d="M40 22h18m-18 8h18" stroke="#55595a" stroke-width="2"/></g>`,
    musicstand: `<g><path d="M15 15h70v40H15z" fill="#bba78b" class="prop-stroke"/><path d="M22 25h55m-55 9h55" stroke="#74604d" stroke-width="3"/><path d="M50 55v33m-16 0h32" stroke="#a98a69" stroke-width="4"/></g>`,
    telescope: `<g><path d="M20 20l65-9 8 19-65 9z" fill="#83999b" class="prop-stroke"/><path d="M43 37l-15 49m42-54l15 54M27 86h60" stroke="#a68b69" stroke-width="4"/><path d="M18 15l-5 22" stroke="#d6c6a9" stroke-width="4"/></g>`,
    star: `<path d="M49 7l11 27 29 2-22 18 7 29-25-16-25 16 7-29L9 36l29-2z" fill="#e8c76f" stroke="#765b37" stroke-width="3"/>`,
    umbrella: `<g><path d="M12 42q36-55 76 0-18-9-25 0-15-10-26 0-13-9-25 0" fill="#a65b50" class="prop-stroke"/><path d="M50 42v42q0 10 9 7" fill="none" stroke="#d7c09a" stroke-width="4"/></g>`,
    windowdrop: `<g><rect x="12" y="10" width="74" height="72" fill="#526c83" stroke="#a98768" stroke-width="6"/><path d="M49 10v72M12 46h74" stroke="#b99676" stroke-width="4"/>${[0,1,2,3].map(n=>'<path d="M'+(26+n*16)+' '+(17+n%2*9)+'q-6 10 0 15q6-5 0-15" fill="#b9dce0"/>').join("")}</g>`,
    paperplane: `<path d="M7 39L94 10 63 88 47 54z" fill="#e7dfce" class="prop-stroke"/><path d="M47 54L94 10" stroke="#a58d70" stroke-width="2"/>`,
    crane: `<path d="M15 20l35 25 35-25-15 42-20 21-20-21z" fill="#e9ddc8" class="prop-stroke"/><path d="M50 45v38m-15-21l15 8 15-8" stroke="#a58b6c" stroke-width="2" fill="none"/>`,
    bread: `<g><path d="M7 56Q7 10 50 10Q93 10 93 56V88H7Z" fill="#d5a56d" class="prop-stroke"/><path d="M17 53Q17 23 50 23Q83 23 83 53" fill="none" stroke="#f3d9aa" stroke-width="8"/><path d="M13 68H87" stroke="#b77e4c" stroke-width="2" opacity=".65"/><path d="M24 82H76" stroke="#f0d2a0" stroke-width="3" opacity=".8"/></g>`,
    sandwich: `<g><path d="M5 61Q48 5 95 61L50 91Z" fill="#d9ae75" class="prop-stroke"/><path d="M12 60Q48 17 88 60L50 79Z" fill="#f1d29a"/><path d="M13 56Q49 32 87 56L80 66Q49 53 20 68Z" fill="#71966a" stroke="#36533d" stroke-width="2.5"/><path d="M16 63Q49 43 84 63L77 74Q49 60 22 75Z" fill="#e7bd4d" stroke="#9a702c" stroke-width="2.5"/><path d="M20 68Q49 49 80 68L73 79Q49 67 26 81Z" fill="#b94f45" stroke="#74352e" stroke-width="2.5"/><path d="M5 61Q48 5 95 61L87 72Q49 24 13 72Z" fill="#e5b878" class="prop-stroke"/><path d="M31 54l8-5m15-3l7 5m-4 20l8 3" stroke="#f4e3bf" stroke-width="2" stroke-linecap="round"/></g>`,
    bottle: `<g><path d="M35 15h28v12l8 10v47H27V37l8-10z" fill="#84aaa6" class="prop-stroke"/><path d="M39 15h20V7H39z" fill="#d7dfd1"/><path d="M30 54h32" stroke="#d4e5db" stroke-width="4"/></g>`,
    glass: `<path d="M22 18h55L69 81H31z" fill="#b7d4d0" fill-opacity=".5" stroke="#d6e6df" stroke-width="4"/><path d="M27 49h45" stroke="#8bc0c4" stroke-width="3"/>`,
    cookie: `<path d="M50 12q14-8 19 8 19-1 17 17 15 15-2 27 1 19-19 18-14 13-26-2-21 4-24-15-17-12-4-29-3-19 18-21 8-13 21-3z" fill="#bd8752" class="prop-stroke"/>${[0,1,2,3,4,5].map(n=>'<circle cx="'+(28+n*9%48)+'" cy="'+(31+(n*13)%35)+'" r="3" fill="#49332a"/>').join("")}`,
    plate: `<ellipse cx="50" cy="54" rx="43" ry="25" fill="#d9d4c8" stroke="#6c6057" stroke-width="4"/><ellipse cx="50" cy="54" rx="30" ry="15" fill="none" stroke="#aaa094" stroke-width="2"/>`,
    pillow: `<path d="M14 30q-7-14 10-17h54q17 3 10 17v34q7 15-10 18H24q-17-3-10-18z" fill="#b6a0a0" class="prop-stroke"/><path d="M27 32q22-12 46 0v31q-24 12-46 0z" fill="#d2baba" opacity=".8"/>`,
    blanket: `<path d="M12 20h76v60H12z" fill="#6e4d54" class="prop-stroke"/><path d="M12 36h76m-76 16h76m-76 16h76" stroke="#b57e7b" stroke-width="4"/>`,
    cleaningbrush: `<g><path d="M24 12h13v55H24z" fill="#b98a5c" class="prop-stroke"/><path d="M14 65h33v17H14z" fill="#d2c0a3" class="prop-stroke"/><path d="M18 81v7m8-7v7m8-7v7m8-7v7" stroke="#d2c0a3" stroke-width="3"/></g>`,
    recordcrate: `<g><path d="M10 38h80v46H10z" fill="#986746" class="prop-stroke"/>${[0,1,2,3,4].map(n=>'<path d="M'+(20+n*14)+' 39v-25h10v25" fill="'+(n%2?R:"#66816c")+'" stroke="#2c201a" stroke-width="2"/>').join("")}<path d="M16 52h68" stroke="#d7b68a" stroke-width="3"/></g>`,
    soundmeter: `<g><rect x="25" y="10" width="50" height="75" rx="8" fill="#3b4140" class="prop-stroke"/><rect x="33" y="20" width="34" height="23" rx="3" fill="#b3c4a2"/><path d="M36 37l8-10 7 8 7-7 6 9" fill="none" stroke="#435e4d" stroke-width="3"/><circle cx="50" cy="64" r="10" fill="#c69e61"/></g>`,
    playlist: `<g><rect x="16" y="10" width="68" height="78" rx="5" fill="#e5d7bc" class="prop-stroke"/><path d="M29 29h42m-42 14h42m-42 14h42m-42 14h30" stroke="#8b6b52" stroke-width="3"/><circle cx="22" cy="29" r="3" fill="${R}"/><circle cx="22" cy="43" r="3" fill="${G}"/></g>`,
    screwdriver: `<g><path d="M48 13l8 8-26 48-8-5z" fill="#b6b6ad" class="prop-stroke"/><path d="M49 11q15-9 22 4l-11 15-15-8z" fill="#a65a4e" class="prop-stroke"/></g>`,
    teddy: `<g><circle cx="50" cy="30" r="24" fill="#b68b65" class="prop-stroke"/><circle cx="29" cy="13" r="10" fill="#b68b65" class="prop-stroke"/><circle cx="71" cy="13" r="10" fill="#b68b65" class="prop-stroke"/><ellipse cx="50" cy="67" rx="26" ry="21" fill="#b68b65" class="prop-stroke"/><circle cx="42" cy="29" r="3" fill="#211918"/><circle cx="58" cy="29" r="3" fill="#211918"/><ellipse cx="50" cy="39" rx="7" ry="5" fill="#e3c4a0"/></g>`,
    bed: `<g><path d="M10 45h82v33H10z" fill="#6e4d54" class="prop-stroke"/><path d="M13 45q0-20 25-20h43q10 0 10 20" fill="#b69a98" class="prop-stroke"/><path d="M17 78v9m68-9v9" stroke="#8d6249" stroke-width="5"/></g>`,
    duster: `<g><path d="M24 68l40-48" stroke="#91633e" stroke-width="7" stroke-linecap="round"/><path d="M57 24q-8-19 8-18 12 0 9 14 15-7 19 7 4 14-12 18-20 6-24-21z" fill="#d6b68e" class="prop-stroke"/></g>`,
    curtain: `<g><path d="M12 12h76v70H12z" fill="#4d2730" stroke="#9b6b58" stroke-width="4"/><path d="M13 14q20 16 12 68H13zm74 0Q67 30 76 82h11z" fill="#853f45" stroke="#48242c" stroke-width="3"/></g>`,
    window: `<g><rect x="10" y="8" width="80" height="78" fill="#273c57" stroke="#a78364" stroke-width="6"/><path d="M50 8v78M10 47h80" stroke="#b58c69" stroke-width="4"/><circle cx="70" cy="26" r="8" fill="#e8d99d"/></g>`,
    drum: `<g><ellipse cx="50" cy="34" rx="32" ry="13" fill="#d5c5a5" stroke="#4b3428" stroke-width="4"/><path d="M18 34v35q32 20 64 0V34" fill="#a65b4c" class="prop-stroke"/><path d="M18 42h64m-64 20h64" stroke="#e0b48d" stroke-width="3"/></g>`,
    trumpet: `<g><path d="M12 45h48l28-22v44L60 49H12z" fill="#d5a84f" class="prop-stroke"/><path d="M35 45v-15m13 15V25m13 20V32" stroke="#f0d48a" stroke-width="4"/><circle cx="31" cy="30" r="4" fill="#d5a84f"/></g>`,
    incense: `<g><path d="M50 15l-8 58" stroke="#c4a37b" stroke-width="4"/><path d="M42 73h25l-5 13H47z" fill="#986849" class="prop-stroke"/><path d="M47 12q-12-13 0-20m12 20q-12-13 0-20" stroke="#b7aaa0" stroke-width="3" fill="none" opacity=".8" class="steam"/></g>`,
    cushion: `<path d="M13 36q0-17 17-17h40q17 0 17 17v30q0 17-17 17H30q-17 0-17-17z" fill="#6b8272" class="prop-stroke"/><path d="M24 35q25-12 52 0v32q-27 12-52 0z" fill="#93a98d"/>`,
    cloudlamp: `<g><path d="M21 58q-17-3-10-19 6-12 19-8 7-25 29-13 13 6 10 17 22-4 23 15-2 13-19 13H25z" fill="#ead39d" class="prop-stroke"/><path d="M32 64v14m20-14v14m20-14v14" stroke="#d3a85e" stroke-width="4"/></g>`,
    trophy: `<g><path d="M30 12h40v25q0 25-20 25T30 37z" fill="#d7b35e" class="prop-stroke"/><path d="M30 20H13q-4 25 20 28m37-28h17q4 25-20 28M50 62v17m-17 0h34" fill="none" stroke="#c99d50" stroke-width="6"/></g>`,
    confetti: `<g>${[0,1,2,3,4,5,6].map(n=>'<rect class="spark" x="'+(15+n*11)+'" y="'+(15+(n%3)*13)+'" width="6" height="13" rx="2" fill="'+[R,Y,G,W][n%4]+'" transform="rotate('+(n*27)+' '+(18+n*11)+' '+(20+(n%3)*13)+')"/>').join("")}</g>`,
    giftbox: `<g><rect x="15" y="35" width="70" height="48" rx="4" fill="#a34e49" class="prop-stroke"/><path d="M10 30h80v12H10z" fill="#d5b36c" class="prop-stroke"/><path d="M47 30q-28-26-29-6 0 12 29 6m5 0q28-26 29-6 0 12-29 6" fill="#d7b56e" class="prop-stroke"/><path d="M46 35v48" stroke="#e5cc8b" stroke-width="6"/></g>`,
    ribbon: `<g><path d="M50 18q-28-23-30 0-1 18 30 18 31 0 30-18-2-23-30 0z" fill="#d9bd7a" class="prop-stroke"/><path d="M50 34L29 78l19-9 5 14 10-46" fill="#c5a15e" class="prop-stroke"/></g>`,
    coins: `<g>${[0,1,2,3,4,5].map(n=>'<ellipse cx="'+(20+n*12)+'" cy="'+(50+(n%2)*13)+'" rx="9" ry="5" fill="#d9b45f" stroke="#795b2d" stroke-width="2"/>').join("")}<circle cx="49" cy="24" r="10" fill="#e6c46c" stroke="#795b2d" stroke-width="2"/><path d="M49 17v14m-4-10h8" stroke="#8e6931" stroke-width="2"/></g>`,
    coinjar: `<g><path d="M27 25h46v58H27z" rx="9" fill="#9eb5a5" fill-opacity=".65" stroke="#d4dfd0" stroke-width="4"/><path d="M23 24h54v8H23z" fill="#d1b27b" class="prop-stroke"/><path d="M39 21v-6h22v6" stroke="#d1b27b" stroke-width="4"/><circle cx="39" cy="57" r="7" fill="#d8b15d"/><circle cx="57" cy="69" r="7" fill="#d8b15d"/></g>`
  };
  icons.pencil = icons.pen;
  icons.notebook = icons.notepad;

  function art(item) {
    const tool = icons[item.tool] || icons.book;
    const target = icons[item.target] || icons.paper;
    const EFFECTS = {
      water_plants:'<path class="fx-water" d="M207 79Q205 101 216 123"/><g class="fx-drops"><circle cx="207" cy="93" r="2.5"/><circle cx="212" cy="106" r="2"/><circle cx="216" cy="118" r="2.5"/></g>',
      make_coffee:'<path class="fx-coffee" d="M209 104Q214 112 214 126"/><path class="fx-steam" d="M208 118q-5-7 0-13m8 13q-5-7 0-13m8 13q-5-7 0-13"/>',
      water_cactus:'<g class="fx-mist"><circle cx="204" cy="92" r="2"/><circle cx="213" cy="98" r="2.5"/><circle cx="221" cy="92" r="2"/></g>',
      feed_fish:'<g class="fx-food"><circle cx="213" cy="90" r="2.5"/><circle cx="220" cy="99" r="2"/><circle cx="226" cy="107" r="2.5"/><circle cx="232" cy="115" r="2"/></g><path class="fx-ripple" d="M205 137q14-7 28 0m-23 5q9-4 18 0"/>',
      take_photo:'<path class="fx-flash" d="M190 50l8-10 8 10-8 10z"/>',
      clean_shelf:'<g class="fx-dust"><circle cx="210" cy="73" r="3"/><circle cx="222" cy="68" r="2"/><circle cx="235" cy="74" r="2.5"/></g>',
      write_notes:'<path class="fx-ink" d="M199 125q8-8 16 0t16 0"/>',
      make_beat:'<g class="fx-equalizer"><path d="M204 72v15m8-24v24m8-17v17m8-28v28"/></g>',
      tune_guitar:'<path class="fx-vibration" d="M211 55q10-10 20 0m-24-7q14-17 28 0"/>',
      play_game:'<g class="fx-game"><path d="M218 54l5-5m-5 5l5 5m9-10l5 5-5 5"/></g>',
      fold_laundry:'<path class="fx-fold" d="M200 105l14 10 14-10"/>',
      dance_mirror:'<g class="fx-sparkles"><path d="M210 50v12m-6-6h12m15-13v9m-4-4h8"/></g>',
      shadow_boxing:'<path class="fx-impact" d="M224 70l8-7m-4 13l11-1m-15-17l2-9"/>',
      yoga:'<path class="fx-breath" d="M205 66q10-8 20 0t20 0"/>',
      juggle:'<g class="fx-juggle"><circle cx="209" cy="52" r="5"/><circle cx="230" cy="38" r="5"/><circle cx="248" cy="54" r="5"/></g>',
      build_tower:'<path class="fx-build" d="M220 74v-16m-7 8h14"/>',
      solve_puzzle:'<path class="fx-snap" d="M222 92l5 5 10-12"/>',
      draw_doodle:'<path class="fx-drawing" d="M197 128q8-13 15 0t15 0t15-4"/>',
      read_book:'<path class="fx-page" d="M220 85q9-8 18 0"/>',
      read_comic:'<path class="fx-page" d="M220 85q9-8 18 0"/>',
      listen_radio:'<g class="fx-radio"><path d="M216 48q12-12 24 0m-30-6q18-19 36 0"/></g>',
      practice_dj:'<path class="fx-vinyl" d="M220 105a17 17 0 1 0 1 0"/>',
      sing_along:'<g class="fx-notes"><path d="M214 54q-8-10 0-15m12 18q-8-10 0-15m12 18q-8-10 0-15"/></g>',
      look_stars:'<g class="fx-stars"><path d="M216 48v12m-6-6h12m15-12v9m-4-4h8"/></g>',
      watch_rain:'<g class="fx-rain"><path d="M216 70l-4 12m14-14l-4 12m14-12l-4 12"/></g>',
      paper_plane:'<path class="fx-flight" d="M190 52Q230 22 275 42"/>',
      origami:'<path class="fx-fold" d="M203 108l12-12 12 12"/>',
      make_sandwich:'<path class="fx-stack" d="M213 115v-14m-6 7h12"/>',
      drink_water:'<path class="fx-water-fill" d="M220 108v22"/>',
      eat_cookie:'<g class="fx-crumbs"><circle cx="207" cy="92" r="2"/><circle cx="216" cy="98" r="2"/><circle cx="223" cy="91" r="1.7"/></g>',
      stretch_yawn:'<path class="fx-yawn" d="M215 45q12-10 24 0"/>',
      polish_vinyl:'<path class="fx-clean-ring" d="M220 105a17 17 0 1 0 1 0"/>',
      sort_records:'<path class="fx-sort" d="M208 74h24m-20 7h20m-16 7h16"/>',
      check_speakers:'<g class="fx-sound"><path d="M210 52q10-12 20 0m-26-7q16-20 32 0"/></g>',
      make_playlist:'<path class="fx-check" d="M205 70l5 5 9-11m2 14l5 5 9-11"/>',
      fix_toy:'<g class="fx-sparks"><path d="M214 82l-5-5m15 4l5-6m-7 15l4 5"/></g>',
      arrange_pillows:'<path class="fx-fluff" d="M206 88q12-10 24 0"/>',
      dust_turntable:'<g class="fx-dust"><circle cx="210" cy="75" r="3"/><circle cx="224" cy="69" r="2"/><circle cx="236" cy="76" r="2"/></g>',
      window_greeting:'<path class="fx-wave" d="M212 50q10-10 20 0t20 0"/>',
      little_parade:'<g class="fx-music"><path d="M212 46l6-8 6 8m5 7l6-8 6 8"/></g>',
      meditate:'<path class="fx-steam" d="M210 76q-6-8 0-15m10 15q-6-8 0-15"/>',
      daydream:'<g class="fx-thought"><circle cx="220" cy="55" r="4"/><circle cx="232" cy="44" r="6"/><circle cx="248" cy="34" r="8"/></g>',
      celebrate:'<g class="fx-confetti"><path d="M208 45l5 8m8-17l-2 9m15-7l5 8m8-2l-5 7"/></g>',
      hide_surprise:'<path class="fx-ribbon" d="M211 92q-12-14 0-18 10 2 0 18m0 0q12-14 0-18"/>',
      count_coins:'<g class="fx-coins"><circle cx="212" cy="76" r="4"/><circle cx="224" cy="68" r="4"/><circle cx="236" cy="76" r="4"/></g>'
    };
    const extra = EFFECTS[item.id] || '<path class="fx-spark" d="M220 50l4-8m0 13l8 2"/>';
    // The real room sprite stays visible; this overlay contains only props and a reaching arm.
    // Grip points are defined in each prop's own 0..100 SVG space.
    // The hand is transformed into the scene's coordinates so it actually meets the held object.
    const GRIPS = {
      wateringcan:[43,18], book:[52,60], kettle:[12,48], camera:[78,54], cloth:[45,45],
      controller:[48,55], pen:[28,70], drumpad:[45,45], guitar:[78,18], sprayer:[55,20],
      fishfood:[50,28], shirt:[45,50], speaker:[47,35], glove:[48,58], waterbottle:[50,25],
      ball:[48,48], blocks:[48,66], puzzlepiece:[50,50], crayon:[50,50], bookmark:[30,30],
      radio:[45,50], vinyl:[48,50], microphone:[50,18], telescope:[50,45], umbrella:[50,45],
      paperplane:[50,50], paper:[50,50], bread:[50,62], bottle:[50,25], cookie:[50,50],
      cleaningbrush:[50,50], recordcrate:[50,55], pencil:[28,70], screwdriver:[25,65],
      pillow:[50,45], duster:[50,40], curtain:[50,50], drum:[50,45], incense:[50,25],
      cloudlamp:[50,50], confetti:[50,35], ribbon:[50,50], coins:[50,45]
    };
    const grip = GRIPS[item.tool] || [50,50];
    const handX = Math.round(130 + grip[0] * .78);
    const handY = Math.round(65 + grip[1] * .78);
    const arm = '<g class="activity-reach"><path d="M148 132Q151 118 ' + (handX-7) + ' ' + (handY+6) + 'T' + handX + ' ' + handY + '" fill="none" stroke="#211918" stroke-width="13" stroke-linecap="round"/><path d="M148 129Q151 115 ' + (handX-7) + ' ' + (handY+3) + 'T' + handX + ' ' + (handY-3) + '" fill="none" stroke="#b99575" stroke-width="7" stroke-linecap="round"/><ellipse class="activity-hand" cx="' + handX + '" cy="' + handY + '" rx="8" ry="6"/></g>';
    return '<svg class="kuda-activity-art" viewBox="0 0 320 170" role="img" aria-label="' + item.title + '">'+
      '<ellipse class="prop-shadow" cx="222" cy="158" rx="92" ry="7"/>'+
      '<g class="target-position" transform="translate(180 91) scale(.78)"><g class="target-motion">'+target+'</g></g>'+
      '<g class="tool-position" transform="translate(130 65) scale(.78)"><g class="tool-motion">'+tool+'</g></g>'+extra+arm+'</svg>';
  }
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  // Each activity is a small task with a beginning, visible work stages and a finished result.
  const TASKS = {
    water_plants:["Подходит к цветку","Набирает воду в лейку","Поливает землю у корней","Цветок полит — готово!"],
    read_book:["Устраивается поудобнее","Открывает книгу","Читает и перелистывает страницы","Дочитал главу — готово!"],
    make_coffee:["Ставит кружку на стол","Берёт кофейник","Наливает кофе в кружку","Кофе готов — поднимается пар!"],
    take_photo:["Выбирает ракурс","Поднимает фотоаппарат","Наводится и нажимает кнопку","Снимок готов!"],
    clean_shelf:["Берёт тряпку","Смахивает пыль слева направо","Протирает дальний край","Полка чистая — готово!"],
    play_game:["Берёт геймпад","Запускает игру","Проходит уровень","Уровень пройден — победа!"],
    write_notes:["Открывает блокнот","Придумывает идею","Записывает её ручкой","Заметка готова!"],
    make_beat:["Включает драм-пэд","Записывает ритм","Настраивает микшер","Бит собран — готово!"],
    tune_guitar:["Берёт гитару","Подкручивает колок","Проверяет звучание струны","Гитара настроена!"],
    water_cactus:["Берёт распылитель","Наводит на кактус","Опрыскивает растение","Кактус освежён!"],
    feed_fish:["Открывает баночку корма","Берёт щепотку","Сыплет корм в аквариум","Рыбки покормлены!"],
    fold_laundry:["Расправляет футболку","Складывает рукава","Сворачивает футболку","Кладёт аккуратную вещь в корзину!"],
    dance_mirror:["Включает колонку","Слушает вступление","Танцует перед зеркалом","Танец окончен — красота!"],
    shadow_boxing:["Надевает перчатку","Принимает стойку","Делает серию ударов","Тренировка завершена!"],
    yoga:["Раскладывает коврик","Садится и выравнивает спину","Делает растяжку","Практика завершена!"],
    juggle:["Подбирает мячи","Подбрасывает первый мяч","Жонглирует несколькими мячами","Поймал все мячи — готово!"],
    build_tower:["Выбирает кубики","Ставит основание","Добавляет верхние кубики","Башня построена!"],
    solve_puzzle:["Находит нужную деталь","Поворачивает её","Вставляет в свободное место","Пазл собран!"],
    draw_doodle:["Выбирает цветной карандаш","Намечает контур","Добавляет детали","Рисунок готов!"],
    read_comic:["Открывает комикс","Рассматривает первый кадр","Перелистывает страницу","Комикс прочитан!"],
    listen_radio:["Включает радио","Крутит настройку","Находит любимую волну","Волна поймана — слушает!"],
    practice_dj:["Ставит пластинку на диск","Опускает иглу","Крутит винил и сводит ритм","Сет готов!"],
    sing_along:["Подходит к микрофону","Настраивает стойку","Поёт припев","Песня исполнена!"],
    look_stars:["Подвигает телескоп","Наводит на небо","Рассматривает звезду","Звезда найдена!"],
    watch_rain:["Подходит к окну","Раскрывает зонт","Следит за дорожками дождя","Дождь переждали!"],
    paper_plane:["Берёт лист бумаги","Складывает крылья","Прижимает сгибы","Самолётик готов — запускает!"],
    origami:["Расправляет лист","Складывает первый угол","Формирует крылья и хвост","Журавлик готов!"],
    make_sandwich:["Кладёт первый ломтик хлеба","Добавляет сыр","Кладёт колбасу и зелень","Накрывает вторым ломтиком — бутерброд готов!"],
    drink_water:["Ставит стакан","Открывает бутылку","Наливает воду","Стакан наполнен — можно пить!"],
    eat_cookie:["Берёт печенье с тарелки","Подносит ко рту","Откусывает кусочек","Печенье съедено!"],
    stretch_yawn:["Подходит к подушке","Потягивает руки вверх","Зевает и расслабляется","Проснулся и размялся!"],
    polish_vinyl:["Берёт щёточку","Кладёт пластинку ровно","Чистит дорожки по кругу","Пластинка чистая!"],
    sort_records:["Вынимает пластинки","Сравнивает обложки","Раскладывает по порядку","Коллекция отсортирована!"],
    check_speakers:["Включает колонку","Запускает тестовый сигнал","Смотрит на уровень звука","Звук проверен!"],
    make_playlist:["Открывает список треков","Выбирает любимые песни","Записывает порядок","Плейлист готов!"],
    fix_toy:["Осматривает игрушку","Берёт отвёртку","Подкручивает винтик","Игрушка снова целая!"],
    arrange_pillows:["Поднимает подушку","Взбивает её","Ровняет покрывало","Кровать аккуратно заправлена!"],
    dust_turntable:["Берёт мягкую щётку","Смахивает пыль с крышки","Чистит края проигрывателя","Проигрыватель чистый!"],
    window_greeting:["Подходит к окну","Раздвигает штору","Замечает прохожего и машет","Поздоровался!"],
    little_parade:["Берёт барабан","Отбивает маршевый ритм","Проходит маленьким парадом","Парад завершён!"],
    meditate:["Усаживается на подушку","Успокаивает дыхание","Медитирует под лёгкий дымок","Сеанс завершён!"],
    daydream:["Открывает блокнот","Замечает лампу-облако","Задумывается и рисует идею","Мечта сохранена!"],
    celebrate:["Берёт конфетти","Подбрасывает его вверх","Поднимает кубок","Маленькая победа отпразднована!"],
    hide_surprise:["Берёт коробку","Кладёт сюрприз внутрь","Закрывает крышку","Оборачивает ленту и завязывает бант — подарок готов!"],
    count_coins:["Собирает монетки","Считает их по одной","Опускает в копилку","Все монетки на месте!"]
  };
  let active = null, activePromise = null, lastId = "";
  function ensureScene(stage) {
    let scene = stage.querySelector("#kudaActivityScene");
    if (scene) return scene;
    scene = document.createElement("div");
    scene.id = "kudaActivityScene";
    scene.className = "kuda-activity-scene";
    scene.setAttribute("aria-hidden", "true");
    stage.appendChild(scene);
    return scene;
  }
  function run(id, ctx) {
    const item = activities.find(a => a.id === id);
    if (!item) return Promise.resolve(false);
    if (activePromise) return activePromise.catch(() => false).then(() => run(id, ctx));
    active = id; lastId = id;
    activePromise = (async () => {
      const scene = ensureScene(ctx.stage);
      scene.className = "kuda-activity-scene act-" + item.action + " act-id-" + item.id;
      scene.classList.toggle("from-right", item.spot > 60);
      scene.style.left = (item.spot - 39) + "%";
      scene.innerHTML = art(item) + '<div class="kuda-activity-caption"></div><div class="kuda-task-progress"><span></span></div>';
      const caption = scene.querySelector(".kuda-activity-caption");
      const progress = scene.querySelector(".kuda-task-progress span");
      const steps = TASKS[item.id] || [item.caption, "Кьюда выполняет действие", "Проверяет результат", "Готово!"];
      ctx.stage.classList.add("activity-running");
      const setPose = pose => { ctx.show(pose, pose); scene.dataset.pose = pose; };
      const stepPose = [item.first, item.second, item.action === "toss" ? "jump" : item.second, "excited"];
      try {
        ctx.say(steps[0]);
        setPose("walk");
        const travel = Number(ctx.go(item.spot)) || 0;
        await wait(travel + 180);
        scene.classList.add("visible");
        for (let i=0;i<steps.length;i++) {
          scene.dataset.step = String(i);
          scene.classList.toggle("completed", i === steps.length - 1);
          caption.textContent = steps[i];
          progress.style.width = ((i + 1) / steps.length * 100) + "%";
          ctx.say(steps[i]);
          setPose(stepPose[Math.min(i, stepPose.length - 1)]);
          await wait(i === steps.length - 1 ? 1450 : 1550);
        }
        scene.classList.add("finished");
        caption.textContent = "✓ " + (steps[steps.length - 1].replace(/[.!…]+$/,""));
        setPose("excited");
        await wait(1150);
        scene.classList.remove("visible");
        await wait(250);
        return true;
      } catch (error) {
        console.error("Kuda activity failed:", item.id, error);
        ctx.say("Кьюда отвлёкся. Попробуй ещё раз.");
        return false;
      } finally {
        scene.classList.remove("visible","finished","completed");
        ctx.stage.classList.remove("activity-running");
        ctx.show("idle", "idle");
        active = null;
        activePromise = null;
      }
    })();
    return activePromise;
  }
  function random() {
    const pool = activities.filter(a => a.id !== lastId);
    return pool[Math.floor(Math.random() * pool.length)].id;
  }
  window.KudaActivities = { activities, run, random, get active(){ return active; } };
})();
