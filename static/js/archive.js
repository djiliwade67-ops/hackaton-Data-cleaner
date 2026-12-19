import { $, node, set } from "./dom.js";
import * as api from "./api.js";
import { active } from "./memory.js";

function storage(action){
  return new Promise((resolve,reject)=>{
    const open=indexedDB.open("datacoach-archives",1);
    open.onupgradeneeded=()=>open.result.createObjectStore("threads",{autoIncrement:true});
    open.onerror=()=>reject(open.error);
    open.onsuccess=()=>{
      const db=open.result;
      const tx=db.transaction("threads","readwrite");
      const request=action(tx.objectStore("threads"));
      tx.oncomplete=()=>resolve(request.result);
      tx.onabort=()=>reject(tx.error);
      db.close();
    };
  });
}

export function library(state,activate,showView,refresh,root){
  const dialog=$("archive");
  const info=t=>set("archive-info",t);
  async function run(action){
    if(state.busy) return;
    state.busy=true;
    refresh();
    $("save-thread").disabled=true;
    try {await action();}
    catch(e){info("Opération impossible. "+e.message);}
    finally {state.busy=false;refresh();$("save-thread").disabled=!state.history.length;}
  }
  async function restore(id){
    if(state.history.length || state.attachment){
      info("Enregistrez ce fil si nécessaire, puis ouvrez une nouvelle conversation avant de restaurer une copie.");
      return;
    }
    const saved=await storage(s=>s.get(id));
    if(!saved) throw new Error("Cette copie n’existe plus.");
    const files=[];
    try {
      for(const f of saved.files){
        info("Restauration de "+f.name+"…");
        const response=await api.upload(f.attachment,f.objective,true);
        f.session=response.session;
        files.push(f);
        if(f.corrections) f.session=(await api.remap(f.session,f.corrections,true)).session;
      }
      const file=files.find(f=>f.id===saved.active);
      const report=file?await api.report(file):null;
      Object.assign(state,{files,history:saved.history,nextId:saved.nextId});
      root.dataset.theme=saved.theme;
      set("theme-label",saved.theme==="dark"?"Clair":"Sombre");
      if(file) activate(file,report);
      showView("chat");
      dialog.close();
    } catch(e){
      await Promise.allSettled(files.map(f=>api.remove(f.session)));
      throw e;
    }
  }
  async function list(){
    const titles=[];
    await storage(s=>{
      const scan=s.openCursor(null,"prev");
      scan.onsuccess=()=>{
        const cursor=scan.result;
        if(cursor){
          titles.push([cursor.key,cursor.value.title]);
          cursor.continue();
        }
      };
      return scan;
    });
    const box=$("saved-list");
    box.replaceChildren();
    for(const [id,label] of titles){
      const row=node("div","dc-saved");
      const open=node("button","v3-button v3-secondary","Reprendre");
      const del=node("button","v3-button v3-ghost","Supprimer");
      open.onclick=()=>run(()=>restore(id));
      del.onclick=()=>run(async()=>{
        if(!window.confirm("Supprimer définitivement cette copie et ses fichiers ?")) return;
        await storage(s=>s.delete(id));
        await list();
        info("Copie supprimée.");
      });
      row.append(node("strong","",label),open,del);
      box.append(row);
    }
    if(!titles.length) box.append(node("p","","Aucune copie enregistrée."));
  }
  $("library").onclick=()=>{
    if(state.busy) return;
    dialog.showModal();
    info("");
    run(list);
  };
  $("save-thread").onclick=()=>run(async()=>{
    const file=active(state);
    const title=(file?.name||"Conversation")+" · "+new Date().toLocaleString("fr-FR");
    await storage(s=>s.add({title,files:state.files.map(({session,...f})=>f),
      active:file?.id,nextId:state.nextId,history:state.history,theme:root.dataset.theme||"light"}));
    await list();
    info("Copie enregistrée. Les prochaines modifications nécessiteront une nouvelle sauvegarde.");
  });
}
