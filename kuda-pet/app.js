const ASSETS="../miniapp/pet/";
const sprites={idle:"idle.png",happy:"happy.png",walk:"walk.png",sleep:"sleep.png",eat:"burger.png"};
const defaults={hunger:32,energy:78,happy:84,last:Date.now(),sleeping:false};
let state=loadState();
const pet=document.querySelector("#pet"),stage=document.querySelector("#petStage"),bubble=document.querySelector("#bubble"),mood=document.querySelector("#mood");
const clamp=n=>Math.max(0,Math.min(100,n));
function loadState(){try{return {...defaults,...JSON.parse(localStorage.getItem("kuda-pet-state")||"{}")}}catch{return {...defaults}}}
function save(){state.last=Date.now();localStorage.setItem("kuda-pet-state",JSON.stringify(state))}
function decay(){const hours=Math.max(0,(Date.now()-state.last)/3600000);state.hunger=clamp(state.hunger+hours*5);state.energy=clamp(state.energy-hours*3);state.happy=clamp(state.happy-hours*2);state.last=Date.now();if(state.energy<12)state.sleeping=true;save();render()}
function pose(name,animation=""){const file=sprites[name]||sprites.idle;pet.src=ASSETS+file;stage.className="pet-stage "+animation}
function say(text){bubble.textContent=text}
function render(){const vals=[["hunger",state.hunger],["energy",state.energy],["happy",state.happy]];for(const [key,value] of vals){document.querySelector("#"+key+"Text").textContent=Math.round(value)+"%";document.querySelector("#"+key+"Bar").style.width=value+"%"}if(state.sleeping){mood.textContent="спит";pose("sleep","sleep")}else if(state.hunger>78){mood.textContent="голодный";pose("idle")}else if(state.energy<25){mood.textContent="устал";pose("idle")}else if(state.happy>75){mood.textContent="довольный";pose("happy")}else{mood.textContent="спокойный";pose("idle")}}
function sparkle(){const el=document.querySelector("#spark");el.classList.remove("show");void el.offsetWidth;el.classList.add("show")}
function act(action){decay();if(action==="feed"){state.hunger=clamp(state.hunger-35);state.happy=clamp(state.happy+8);state.sleeping=false;pose("eat","happy");say("О, бургер. Вот это разговор.");}
if(action==="play"){if(state.energy<12){say("Я выжат. Дай сначала поспать.");return}state.happy=clamp(state.happy+17);state.energy=clamp(state.energy-13);state.sleeping=false;pose("walk","walk");say("Погнали! Только не слишком долго.");}
if(action==="sleep"){state.sleeping=!state.sleeping;if(state.sleeping){pose("sleep","sleep");say("Не буди меня. Я на подзарядке.");}else{state.energy=clamp(state.energy+22);pose("happy","happy");say("Ну всё, я снова в строю.");}}
if(action==="pet"){state.happy=clamp(state.happy+9);state.sleeping=false;pose("happy","happy");say("Ладно, это было приятно. Ещё разок.");sparkle()}
save();renderMetersOnly()}
function renderMetersOnly(){for(const [key,value] of [["hunger",state.hunger],["energy",state.energy],["happy",state.happy]]){document.querySelector("#"+key+"Text").textContent=Math.round(value)+"%";document.querySelector("#"+key+"Bar").style.width=value+"%"}if(state.sleeping)mood.textContent="спит";else if(state.hunger>78)mood.textContent="голодный";else if(state.energy<25)mood.textContent="устал";else mood.textContent=state.happy>75?"довольный":"спокойный"}
document.querySelectorAll("[data-action]").forEach(button=>button.addEventListener("click",()=>act(button.dataset.action)));
stage.addEventListener("click",()=>act("pet"));
decay();
if("serviceWorker" in navigator){window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}))}
document.addEventListener("visibilitychange",()=>{if(!document.hidden)decay()});