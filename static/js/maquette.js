// Présentation uniquement : reflète l'état de l'application sur les classes de la maquette.
import { $, renderIcons } from "./dom.js";
const app=$("dc-v3"), html=document.documentElement;
try { app.dataset.theme=localStorage.getItem("dc-theme")||"light"; } catch {}
function sync(){
  html.dataset.theme=app.dataset.theme;
  const dash=!$("dashboard-screen").hidden;
  document.body.classList.toggle("home",!dash);
  document.body.classList.toggle("open",dash && !$("drawer").hidden);
  $("bar0").hidden=!dash;
  $("chat-screen").classList.toggle("started",!$("full-thread").hidden);
  $("open-dashboard").hidden=$("chat-context").hidden;
  $("sample-main").hidden=$("how").hidden=!$("full-thread").hidden;
  $("seg").hidden=$("scenario-label").hidden;
  [...$("seg").querySelectorAll("button")].forEach((b,i)=>{
    b.setAttribute("aria-pressed",String(!!i===($("scenario").value==="without")));
    b.disabled=$("scenario").disabled;
  });
  document.querySelectorAll(".seg").forEach(s=>{
    const b=s.querySelector("[aria-current],[aria-pressed=true]");
    if(b) Object.assign(s.querySelector("i").style,{left:b.offsetLeft+"px",width:b.offsetWidth+"px"});
  });
}
[...$("seg").querySelectorAll("button")].forEach((b,i)=>b.onclick=()=>{
  $("scenario").value=i?"without":"current";
  $("scenario").onchange();
});
$("theme").onclick=$("theme2").onclick=()=>{
  app.dataset.theme=app.dataset.theme==="dark"?"light":"dark";
  try { localStorage.setItem("dc-theme",app.dataset.theme); } catch {}
};
$("again").onclick=()=>$("new-top").click();
$("how").onclick=()=>{$("welcome").querySelector("p").textContent="Vous joignez un fichier. Je contrôle les colonnes et les doublons, puis j’ouvre le tableau de bord. Vous pouvez ensuite me poser vos questions.";};
$("mq").innerHTML=["date","région","produit","canal","montant","référence","quantité","remise"].map(c=>`<span>${c}</span>`).join("").repeat(4);
new MutationObserver(sync).observe(app,{subtree:true,childList:true,attributes:true,attributeFilter:["hidden","data-theme","aria-current","disabled"]});
addEventListener("resize",sync);
document.fonts.ready.then(sync);
renderIcons();
sync();
