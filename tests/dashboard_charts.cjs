const assert = require('node:assert/strict');
const {render} = require('../static/charts-renderer.js');
const values = [{label:'A <script>',value:4},{label:'B',value:6}];
for (const type of ['bar','line','donut','pareto']) {
  const html=render({type,title:'Test',values,cumulative:[40,100]});
  assert.ok(html.includes('Données du graphique'));
  assert.ok(!html.includes('<script>'));
  if(type!=='bar') assert.ok(html.includes('<svg'));
}
for (const chart of [
  {type:'box',boxes:[{label:'A',low:0,q1:1,median:2,q3:3,high:4,outliers:1}]},
  {type:'scatter',points:[{x:1,y:2,n:3}],x_label:'X',y_label:'Y'},
  {type:'heatmap',rows:['A'],columns:['B'],cells:[[{value:100,n:3}]]}
]) {
  assert.ok(render({...chart,title:'Test',values:[]}).includes('<svg'));
  assert.ok(render({...chart,title:'Test',values:[]}).includes('Données du graphique'));
}
assert.ok(render({type:'line',title:'Lacune',values:[{label:'A',value:1},{label:'B',value:null},{label:'C',value:2}]}).includes('Non renseigné'));
assert.ok(!render({type:'bar',title:'Signes',values:[{label:'A',value:-2},{label:'B',value:3}]}).includes('NaN'));
assert.equal(render({type:'box',values:[]}), '');
console.log('Graphiques vérifiés.');

// Exécuter les fonctions de la page avec un rapport représentatif.
const fs=require('node:fs'), vm=require('node:vm');
const page=fs.readFileSync(require.resolve('../static/index.html'),'utf8');
const code=page.slice(page.indexOf('const cleTexte='),page.indexOf('function data()'));
const elements=new Map();
const element=s=>{if(!elements.has(s)) elements.set(s,{innerHTML:'',textContent:'',previousElementSibling:{}});return elements.get(s)};
const report={
  sector_label:'Ventes',filename:'ventes.csv',rows:10,period:'2025',
  metrics:[{label:'Total',value:10}],decision_metrics:[{label:'Médiane',value:4}],
  charts:[{type:'donut',title:'Parts',values},{type:'bar',title:'Parts répétées',values}],
  decision_charts:[{type:'box',title:'Distribution',boxes:[{label:'A',low:0,q1:1,median:2,q3:3,high:4,outliers:0}]}],
  findings:[],actions:[],limits:[],quality:[],diagnostic:{coverage:[]},
  recommendations:{recommandations:[{titre:'Vérifier',action:'Contrôler',preuve:'Mesure',limite:'Contexte'}]}
};
const context={R:report,clean:false,DataCoachCharts:{render},$:element,$$:()=>[],
  esc:String,fmt:String,count:()=>{},reveal:()=>{},ticker:()=>{},data:()=>{}};
vm.runInNewContext(code+'\nrender();',context);
assert.match(element('#charts').innerHTML,/Distribution/);
assert.match(element('#charts').innerHTML,/Parts/);
assert.match(element('#paper').innerHTML,/Médiane/);
assert.match(element('#paper').innerHTML,/Vérifier/);
assert.match(element('#dashboard-extra').innerHTML,/Contrôler/);
assert.doesNotMatch(element('#charts').innerHTML,/Parts répétées/);
