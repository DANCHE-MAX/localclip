const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
test('new plan clears the preceding editor screenshot',async()=>{
 const elements=new Map();const document={getElementById(id){if(!elements.has(id))elements.set(id,{hidden:true,disabled:false,textContent:'',innerHTML:'',dataset:{},style:{},classList:{add(){},remove(){}},addEventListener(){}});return elements.get(id)},addEventListener(){}};
 const ctx=vm.createContext({document,setInterval(){},fetch:async url=>({ok:true,json:async()=>url==='/api/bootstrap'?{token:'t',settings:{}}:url==='/api/jobs'?[]:{status:'idle'}})});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../localclip/static/app.js'),'utf8'),ctx);await new Promise(setImmediate);
 vm.runInContext("editorState={status:'running',screenshot:true,updated_at:'one',plan:{id:'one',job_id:'x',name:'one',steps:[],selected:[0]}};renderEditor()",ctx);
 assert.equal(elements.get('editorShot').hidden,false);assert.match(elements.get('editorShot').src,/one/);
 vm.runInContext("editorState={status:'running',screenshot:false,updated_at:'two',plan:{id:'two',job_id:'x',name:'two',steps:[],selected:[0]}};renderEditor()",ctx);
 assert.equal(elements.get('editorShot').hidden,true);assert.equal(elements.get('editorShot').src,'');
});
test('only verified native exports are offered and in-flight export disables restart',async()=>{
 const elements=new Map();const document={getElementById(id){if(!elements.has(id))elements.set(id,{hidden:true,disabled:false,textContent:'',innerHTML:'',dataset:{},style:{},classList:{add(){},remove(){}},addEventListener(){}});return elements.get(id)},addEventListener(){}};
 const ctx=vm.createContext({document,setInterval(){},fetch:async url=>({ok:true,json:async()=>url==='/api/bootstrap'?{token:'t',settings:{}}:url==='/api/jobs'?[]:{status:'idle'}})});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../localclip/static/app.js'),'utf8'),ctx);await new Promise(setImmediate);
 vm.runInContext("editorState={status:'running',worker_active:true,runtime:{draft:'owned'},plan:{id:'a'.repeat(24),job_id:'x',name:'x',steps:[],selected:[0]}};renderEditor()",ctx);
 assert.ok(elements.has('editorExport'),'Native export action must be rendered');assert.equal(elements.get('editorExport').disabled,true);assert.equal(elements.get('editorExports').innerHTML,'');
 vm.runInContext("editorState={status:'complete',worker_active:false,runtime:{draft:'owned'},completed_exports:[{plan_id:'a'.repeat(24),clip:0,duration:18.1}],plan:{id:'a'.repeat(24),job_id:'x',name:'x',steps:[],selected:[0]}};renderEditor()",ctx);
 assert.equal(elements.get('editorExport').disabled,false);assert.match(elements.get('editorExports').innerHTML,/video/);assert.match(elements.get('editorExports').innerHTML,/download/);
 elements.get('editorExports').innerHTML='playing-video';vm.runInContext('renderEditor()',ctx);assert.equal(elements.get('editorExports').innerHTML,'playing-video','Polling must not reset native video playback');
});
