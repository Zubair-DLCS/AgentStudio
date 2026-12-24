import React, {useState, useCallback} from 'react';
import {createRoot} from 'react-dom/client';
import {ReactFlow, Background, Controls, MiniMap, useNodesState, useEdgesState, addEdge} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import './style.css';
import Research from './Research';
import SystematicReview from './SystematicReview';
import CorpusReview from './CorpusReview';

function App(){
 const [mode,setMode]=useState('workflow');
 const [handoff,setHandoff]=useState(null);
 function openEvidence(protocol){setHandoff(protocol);setMode('slr');}
 const [nodes,setNodes,onNodesChange]=useNodesState([{id:'planner',position:{x:80,y:80},data:{label:'Planner'}},{id:'reviewer',position:{x:340,y:80},data:{label:'Reviewer'}}]);
 const [edges,setEdges,onEdgesChange]=useEdgesState([{id:'initial',source:'planner',target:'reviewer'}]);
 const [selected,setSelected]=useState(null);
 const [prompt,setPrompt]=useState('');
 const [records,setRecords]=useState([]);
 const [error,setError]=useState('');
 const [busy,setBusy]=useState(false);
 const [name,setName]=useState('my-workflow');
 const [notice,setNotice]=useState('');
 const [savedNames,setSavedNames]=useState([]);
 async function refreshNames(){try{const r=await fetch('/api/workflows');if(!r.ok)throw new Error('Could not list workflows');setSavedNames((await r.json()).names);}catch(e){setError(e.message);}}
 React.useEffect(()=>{refreshNames();},[]);
 function exportWorkflow(){const blob=new Blob([JSON.stringify({nodes,edges,prompt},null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='agentstudio-workflow.json';a.click();URL.revokeObjectURL(url);}

 async function persist(load){setError('');try{const r=await fetch('/api/workflows/'+encodeURIComponent(name),load?{}:{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({nodes,edges,prompt})});if(!r.ok)throw new Error('Workflow operation failed');if(load){const w=await r.json();setNodes(w.nodes);setEdges(w.edges);setPrompt(w.prompt);setSelected(null);setRecords([]);setNotice('Workflow loaded');}else{setNotice('Workflow saved');await refreshNames();}}catch(e){setError(e.message);}}
 const onConnect=useCallback(c=>setEdges(es=>addEdge(c,es)),[setEdges]);
 const active=nodes.find(n=>n.id===selected);
 function template(kind){
 const labels=kind==='review'?['Writer','Reviewer','Editor']:['Planner','Specialist A','Specialist B','Synthesizer'];
 const links=kind==='review'?[[0,1],[1,2]]:[[0,1],[0,2],[1,3],[2,3]];
 setNodes(labels.map((label,i)=>({id:'t'+i,position:{x:80+(i%2)*240,y:60+Math.floor(i/2)*140},data:{label,instructions:'Act as '+label+'. Complete your assigned role using the supplied input.'}})));
 setEdges(links.map(([a,b])=>({id:'t'+a+'-'+b,source:'t'+a,target:'t'+b})));
 setSelected(null);setRecords([]);setError('');
 }
 function addAgent(){const id=crypto.randomUUID();setNodes(ns=>[...ns,{id,position:{x:100+ns.length*25,y:180+ns.length*25},data:{label:'New agent'}}]);setSelected(id);}
 async function run(){
  setBusy(true);setError('');setRecords([]);
  try{
   const response=await fetch('/api/execute/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nodes:nodes.map(n=>({id:n.id,label:n.data.label,instructions:n.data.instructions||''})),edges:edges.map(e=>({source:e.source,target:e.target})),prompt})});
   if(!response.ok||!response.body)throw new Error('Execution failed');
   const reader=response.body.getReader(), decoder=new TextDecoder();
   let buffer='';
   function consume(line){
     if(!line.trim())return;
     const event=JSON.parse(line);
     if(event.status==='error')throw new Error(event.message);
     setRecords(old=>[...old.filter(r=>r.id!==event.id),event]);
   }
   try{
     while(true){const {done,value}=await reader.read();if(done)break;
       buffer+=decoder.decode(value,{stream:true});
       const lines=buffer.split('\n');buffer=lines.pop();lines.forEach(consume);
     }
     buffer+=decoder.decode();consume(buffer);
   }finally{await reader.cancel();reader.releaseLock();}

  }catch(e){setError(e.message);}finally{setBusy(false);}
 }
 return <main><header><h1>AgentStudio</h1><span className='version'>v0.1.0 · Visual agent workflows</span></header><nav className='mode-nav'><button onClick={()=>setMode('workflow')}>Workflow editor</button><button onClick={()=>setMode('corpus')}>Literature Review Expert</button><button onClick={()=>setMode('research')}>Quick literature search</button><button onClick={()=>{setHandoff(null);setMode('slr');}}>Systematic review</button></nav><div hidden={mode!=='research'}><Research/></div><div hidden={mode!=='corpus'}><CorpusReview onEvidence={openEvidence}/></div><div hidden={mode!=='slr'}><SystematicReview initialProtocol={handoff}/></div><section style={{display:mode==='workflow'?undefined:'none'}} className="workspace"><aside><fieldset disabled={busy}><h2>Workflow</h2><label>Templates<select defaultValue='' onChange={e=>{if(e.target.value)template(e.target.value);e.target.value='';}}><option value=''>Choose template</option><option value='review'>Writer / reviewer / editor</option><option value='team'>Specialist team</option></select></label><button onClick={addAgent}>+ Add agent</button><p>Drag nodes and connect their handles. Select a node to edit its name.</p>{active&&<label>Agent name<input value={active.data.label} onChange={e=>setNodes(ns=>ns.map(n=>n.id===selected?{...n,data:{...n.data,label:e.target.value}}:n))}/></label>}{active&&<label>Instructions<textarea value={active.data.instructions||''} onChange={e=>setNodes(ns=>ns.map(n=>n.id===selected?{...n,data:{...n.data,instructions:e.target.value}}:n))}/></label>}<label>Saved workflows<select value='' onChange={e=>setName(e.target.value)}><option value=''>Choose saved workflow</option>{savedNames.map(n=><option key={n} value={n}>{n}</option>)}</select></label><label>Workflow name<input value={name} onChange={e=>setName(e.target.value)}/></label><button disabled={!name.trim()} onClick={()=>persist(false)}>Save workflow</button><button disabled={!name.trim()} onClick={()=>persist(true)}>Load workflow</button><button onClick={exportWorkflow}>Export JSON</button>{notice&&<p role='status'>{notice}</p>}<label>Task<textarea value={prompt} onChange={e=>setPrompt(e.target.value)} placeholder="Enter a task"/></label><button disabled={busy||!nodes.length||!prompt.trim()} onClick={run}>{busy?'Running…':'Run workflow'}</button></fieldset></aside><div className="canvas"><ReactFlow nodes={nodes.map(n=>({...n,style:{...n.style,borderColor:records.find(r=>r.id===n.id)?.status==='completed'?'#16a34a':records.find(r=>r.id===n.id)?.status==='running'?'#f59e0b':undefined,borderWidth:2}}))} edges={edges} nodesDraggable={!busy} nodesConnectable={!busy} elementsSelectable={!busy} deleteKeyCode={busy?null:['Backspace','Delete']} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect} onNodeClick={(_,n)=>setSelected(n.id)} onPaneClick={()=>setSelected(null)} fitView><Background/><Controls/><MiniMap/></ReactFlow></div><aside aria-live="polite"><h2>Execution</h2><p className='progress-label'>{records.filter(r=>r.status==='completed').length} / {nodes.length} agents completed</p><progress max={Math.max(1,nodes.length)} value={records.filter(r=>r.status==='completed').length}/>{error&&<p role="alert">{error}</p>}{!records.length&&!error&&<p>No execution results yet.</p>}{records.map(r=><article key={r.id}><strong>{nodes.find(n=>n.id===r.id)?.data.label||r.id} · {r.status}</strong><pre>{r.output||'Processing…'}</pre></article>)}</aside></section></main>
}
createRoot(document.getElementById('root')).render(<App/>);
