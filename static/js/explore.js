import { $, node, set } from "./dom.js";
import { explore } from "./api.js";
import { overview } from "./overview.js";
import { active } from "./memory.js";

let revision=0;
export function exploration(state){
  const file=active(state), report=state.report;
  const pin=file?.pin?.context===file.context?file.pin:null;
  const axis=$("explore-axis"),value=$("explore-value"),open=$("explore-open"),clear=$("explore-clear");
  const info=t=>set("explore-info",t);
  const unpin=$("unpin");
  const version=++revision;
  let pending=0;
  axis.hidden=value.hidden=clear.hidden=true;
  open.hidden=false;
  unpin.hidden=!pin;
  $("takeaways").hidden=false;
  unpin.onclick=()=>{delete file.pin;exploration(state);};
  info(pin?"Sélection de la conversation":"");
  const focused=file.focus?{metrics:report.decision_metrics?.slice(0,2),charts:report.decision_charts?.slice(0,1)}:null;
  overview(report,pin||focused);
  async function load(column="",item=""){
    const request=++pending;
    info("Calcul en cours…");
    try {
      const r=await explore(file,column,item);
      if(version!==revision || request!==pending) return;
      if(!column){
        if(!r.options.length){info("Aucune catégorie comparable disponible.");return;}
        axis.replaceChildren(new Option("Choisir une catégorie",""),...r.options.map(o=>new Option(o.label,o.column)));
        axis.hidden=false;
        open.hidden=true;
        clear.hidden=false;
        axis.onchange=()=>{
          ++pending;
          const option=r.options.find(o=>o.column===axis.value);
          value.hidden=!option;
          overview(report,pin||focused);
          unpin.hidden=!pin;
          $("takeaways").hidden=false;
          info("");
          if(option) value.replaceChildren(new Option("Toutes les valeurs",""),...option.values.map(v=>new Option(v,v)));
        };
        value.onchange=()=>value.value?load(axis.value,value.value):axis.onchange();
        info("");
      } else {
        overview(r);
        unpin.hidden=true;
        $("takeaways").hidden=true;
        info(r.rows+" lignes · Indicateurs et graphiques filtrés. Chat, rapport et export sur le fichier entier.");
      }
    } catch(e){
      if(version===revision && request===pending){exploration(state);info(e.message);}
    }
  }
  $("customize").onclick=()=>{
    $("open-drawer").click();
    const input=$("drawer-input");
    if(!input.value) input.value="Adapte mon tableau de bord pour ";
    input.focus();
  };
  open.onclick=()=>load();
  clear.onclick=()=>exploration(state);
}
