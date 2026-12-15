import React,{useState} from 'react';
export default function Research(){
 const [manuscript,M]=useState(''),[objective,O]=useState(''),[events,E]=useState([]),[busy,B]=useState(false),[error,F]=useState('');
 const papers=events.filter(e=>e.stage==='paper').map(e=>e.paper);
 async function run(){
 B(true);E([]);F('');
 try{
 const r=await fetch('/api/research/discover',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({manuscript,objective,limit:10})});
 if(!r.ok||!r.body)throw Error('Research request failed');
 const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='',complete=false;
 function consume(line){if(!line.trim())return;const e=JSON.parse(line);E(old=>[...old,e]);if(e.stage==='complete')complete=true;if(e.stage==='error')F(e.message);}
 try{while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});const lines=buffer.split('\n');buffer=lines.pop();lines.forEach(consume);}consume(buffer+decoder.decode());if(!complete)F(old=>old||'Research ended without a completion event');}finally{reader.releaseLock();}
 }catch(e){F(e.message);}finally{B(false);}
 }
 function exportTrace(){const url=URL.createObjectURL(new Blob([JSON.stringify({objective,events,papers},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='research-trace.json';a.click();URL.revokeObjectURL(url);}
 return <section className="research"><aside><h2>Research brief</h2><fieldset disabled={busy}><label>Manuscript text<textarea maxLength={200000} value={manuscript} onChange={e=>M(e.target.value)}/></label><label>Load plain text<input type="file" accept=".txt,.md,text/plain" onChange={async e=>{const f=e.target.files?.[0];if(!f)return;if(f.size>800000){F('File too large');return;}const t=await f.text();if(t.length>200000){F('Text too long');return;}M(t);}}/></label><label>Research objective<textarea maxLength={1000} value={objective} onChange={e=>O(e.target.value)}/></label><button disabled={objective.trim().length<3} onClick={run}>Start scholarly search</button></fieldset><p>Search uses your objective. Manuscript analysis is not yet implemented. Only the objective is sent to Crossref.</p><button disabled={busy||!events.length} onClick={exportTrace}>Export research trace</button></aside><section className="research-results"><h2>Discovered publications ({papers.length})</h2><p>DOI metadata checked; relevance and claim support not verified.</p>{papers.map(p=><article key={p.doi}><strong>{p.title}</strong><p>{p.authors.join(', ')} · {p.year||'Unknown year'}</p><a href={'https://doi.org/'+encodeURI(p.doi)} target="_blank" rel="noreferrer">{p.doi}</a><p>Metadata only</p></article>)}</section><aside><h2>Live research activity</h2><p role="status">{busy?'Research running': 'Research idle'}</p>{error&&<p role="alert">{error}</p>}{events.map((e,i)=><article key={i}><small>{e.timestamp}</small><p>{e.message}</p>{e.query&&<pre>{e.query}</pre>}{e.doi&&<small>{e.doi}</small>}</article>)}</aside></section>
}
