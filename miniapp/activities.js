/* Q.mp3 — 45 самостоятельных занятий Кьюды. Без внешних зависимостей. */
(() => {
  const activities = [
    ["water_plants","Поливает цветы","🪴","💧",51,"peek","look","Кьюда проверяет, не засохли ли цветы."],
    ["read_book","Читает книгу","📖","🔖",16,"sit","look","Кьюда нашёл книгу и увлёкся."],
    ["make_coffee","Готовит кофе","☕","♨️",76,"look","eat","На кухонном уголке пахнет свежим кофе."],
    ["take_photo","Фотографирует комнату","📷","✨",51,"peek","excited","Кьюда решил сохранить этот уютный момент."],
    ["clean_shelf","Протирает полку","🧽","🫧",76,"look","stretch","Кьюда наводит порядок на полке."],
    ["play_game","Играет в приставку","🎮","🕹️",48,"sit","excited","Кьюда запустил старую игру."],
    ["write_notes","Записывает идею","✍️","💡",76,"look","paint","Кьюда записывает внезапную идею."],
    ["make_beat","Собирает бит","🎛️","🎚️",76,"sway","excited","Кьюда крутит ручки и собирает новый грув."],
    ["tune_guitar","Настраивает гитару","🎸","🎵",48,"look","sway","Кьюда настраивает струны."],
    ["water_cactus","Опрыскивает кактус","🌵","💦",51,"peek","happy","Даже кактусу иногда нужна забота."],
    ["feed_fish","Кормит рыбок","🐟","🫧",51,"peek","look","Кьюда кормит воображаемых рыбок у окна."],
    ["fold_laundry","Складывает вещи","🧺","👕",16,"look","stretch","Кьюда разбирает маленькую стопку вещей."],
    ["dance_mirror","Танцует перед зеркалом","🪩","🕺",48,"dance","excited","Кьюда проверяет новые движения."],
    ["shadow_boxing","Тренируется","🥊","💥",48,"jump","dance","Кьюда устроил короткую тренировку."],
    ["yoga","Делает растяжку","🧘","🌿",16,"stretch","sway","Кьюда спокойно разминается."],
    ["juggle","Жонглирует","🤹","✨",48,"excited","jump","Кьюда решил показать цирковой номер."],
    ["build_tower","Строит башню","🧱","🏗️",48,"sit","look","Кьюда строит башню из кубиков."],
    ["solve_puzzle","Собирает пазл","🧩","🔍",76,"sit","look","Кьюда сосредоточенно ищет нужную деталь."],
    ["draw_doodle","Рисует каракули","🖍️","🎨",43,"paint","excited","Кьюда оставляет новый рисунок в блокноте."],
    ["read_comic","Читает комикс","💬","📚",16,"sit","excited","Кьюда нашёл смешной комикс."],
    ["listen_radio","Слушает радио","📻","🎶",42,"sway","look","Кьюда поймал интересную волну."],
    ["practice_dj","Пробует себя диджеем","🎧","💿",42,"dance","sway","Кьюда делает маленький DJ-сет."],
    ["sing_along","Подпевает песне","🎤","🎵",42,"dance","excited","Кьюда тихонько подпевает знакомому треку."],
    ["look_stars","Смотрит на звёзды","🔭","⭐",51,"peek","look","Кьюда ищет созвездия за окном."],
    ["watch_rain","Наблюдает за дождём","🌧️","☔",51,"peek","sway","Кьюда задумчиво смотрит на дождь."],
    ["paper_plane","Запускает бумажный самолётик","🛩️","💨",48,"jump","excited","Самолётик Кьюды отправился в полёт."],
    ["origami","Складывает оригами","🦢","📄",76,"sit","look","Кьюда складывает бумажную фигурку."],
    ["make_sandwich","Готовит бутерброд","🥪","🍅",76,"eat","happy","Кьюда собрал себе перекус."],
    ["drink_water","Пьёт воду","🥤","💧",76,"eat","happy","Кьюда вспомнил, что надо попить воды."],
    ["eat_cookie","Ест печенье","🍪","☕",76,"eat","excited","Кьюда нашёл печенье. Одно… ну почти."],
    ["stretch_yawn","Зевает и потягивается","🥱","💤",16,"stretch","sleep","Кьюда отвлёкся и сладко зевнул."],
    ["polish_vinyl","Чистит пластинку","💿","🧼",42,"look","sway","Кьюда бережно очищает любимую пластинку."],
    ["sort_records","Разбирает пластинки","📀","🗂️",42,"sit","look","Кьюда сортирует свою коллекцию."],
    ["check_speakers","Проверяет колонки","🔊","🔧",76,"look","excited","Кьюда проверяет звук в студии."],
    ["make_playlist","Составляет плейлист","📝","🎼",76,"sit","sway","Кьюда собирает плейлист под настроение."],
    ["fix_toy","Чинит игрушку","🧸","🪛",16,"look","happy","Кьюда чинит старую игрушку."],
    ["arrange_pillows","Поправляет подушки","🛏️","🪶",16,"look","stretch","Кьюда устраивает кровать поуютнее."],
    ["dust_turntable","Убирает проигрыватель","🧹","✨",42,"look","happy","Кьюда протирает свой проигрыватель."],
    ["window_greeting","Машет прохожим","👋","🏙️",51,"peek","happy","Кьюда заметил кого-то за окном и машет рукой."],
    ["little_parade","Устраивает мини-парад","🎺","🥁",48,"dance","jump","Кьюда марширует по комнате."],
    ["meditate","Медитирует","🕯️","🌙",16,"sit","sway","Кьюда на минуту выключил суету."],
    ["daydream","Мечтает","💭","☁️",51,"look","sway","Кьюда задумался о чём-то своём."],
    ["celebrate","Празднует маленькую победу","🎉","🎊",48,"excited","dance","Кьюда радуется маленькой победе."],
    ["hide_surprise","Готовит сюрприз","🎁","🤫",16,"peek","excited","Кьюда кое-что приготовил, но пока не скажет."],
    ["count_coins","Считает монетки","🪙","🧮",76,"sit","look","Кьюда пересчитывает свои сокровища."]
  ].map((a, i) => ({
    id:a[0], title:a[1], icon:a[2], extra:a[3], spot:a[4],
    first:a[5], second:a[6], caption:a[7], motion:i % 8
  }));

  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  let active = null;
  let lastId = "";
  function ensureScene(stage) {
    let scene = stage.querySelector("#kudaActivityScene");
    if (scene) return scene;
    scene = document.createElement("div");
    scene.id = "kudaActivityScene";
    scene.className = "kuda-activity-scene";
    scene.setAttribute("aria-hidden", "true");
    scene.innerHTML = '<div class="kuda-activity-bubble"><span class="kuda-activity-icon"></span><span class="kuda-activity-extra"></span></div><div class="kuda-activity-caption"></div>';
    stage.appendChild(scene);
    return scene;
  }
  async function run(id, ctx) {
    const item = activities.find(a => a.id === id);
    if (!item || active) return false;
    active = id; lastId = id;
    const scene = ensureScene(ctx.stage);
    const bubble = scene.querySelector(".kuda-activity-bubble");
    scene.className = "kuda-activity-scene motion-" + item.motion;
    scene.querySelector(".kuda-activity-icon").textContent = item.icon;
    scene.querySelector(".kuda-activity-extra").textContent = item.extra;
    scene.querySelector(".kuda-activity-caption").textContent = item.title;
    ctx.say(item.caption);
    ctx.show("walk", "walk");
    const travel = ctx.go(item.spot);
    await wait(travel + 180);
    if (ctx.cancelled && ctx.cancelled()) { scene.classList.remove("visible"); active = null; return false; }
    scene.classList.add("visible");
    ctx.show(item.first, item.first);
    await wait(1550);
    bubble.classList.add("pulse");
    ctx.show(item.second, item.second);
    await wait(1850);
    bubble.classList.remove("pulse");
    scene.classList.remove("visible");
    await wait(350);
    ctx.show("idle", "idle");
    active = null;
    return true;
  }
  function random() {
    const pool = activities.filter(a => a.id !== lastId);
    return pool[Math.floor(Math.random() * pool.length)].id;
  }
  window.KudaActivities = { activities, run, random, get active(){ return active; } };
})();
