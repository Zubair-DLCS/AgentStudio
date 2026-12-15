import React,{useState} from 'react';
export default function Research(){
 const [manuscript,M]=useState(''),[objective,O]=useState(''),[events,E]=useState([]),[busy,B]=useState(false),[error,F]=useState('');
 const [library,L]=useState([]),[reading,R]=useState(false),[readError,RE]=useState('');
 async function readPaper(file){
 if(!file)return;R(true);RE('');
 try{if(file.size>15000000)throw Error('PDF exceeds 15 MB');
 const r=await fetch('/api/research/evidence?objective='+encodeURIComponent(objective),{method:'POST',headers:{'Content-Type':'application/pdf'},body:file});
 if(!r.ok)throw Error('PDF extraction failed ('+r.status+')');
 const data=await r.json();L(old=>[...old.filter(p=>p.sha256!==data.sha256),{...data,name:file.name,objective}]);
 }catch(e){RE(e.message);}finally{R(false);}
 }
 const [review,V]=useState(null),[writing,W]=useState(false),[writeError,WE]=useState('');
 async function synthesize(){
 W(true);WE('');V(null);
 try{
 const evidence=library.flatMap(p=>p.passages.map(v=>({name:p.name,sha256:p.sha256,page:v.page,passage:v.passage}))).slice(0,40);
 const r=await fetch('/api/research/synthesize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({objective,evidence})});
 const data=await r.json();if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Synthesis failed');V(data);
 }catch(e){WE(e.message);}finally{W(false);}
 }
 async function exportReview(){
 try{const r=await fetch('/api/research/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(review)});if(!r.ok)throw Error('Export failed');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download='Literature_Review.docx';a.click();URL.revokeObjectURL(url);}catch(e){WE(e.message);}
 }
 const papers=events.filter(e=>e.stage==='paper').map(e=>e.paper);
 async function run(auto=false){
 B(true);E([]);F('');if(auto)V(null);
 try{
 const r=await fetch(auto?'/api/research/autonomous':'/api/research/discover',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({manuscript,objective,limit:10})});
 if(!r.ok||!r.body)throw Error('Research request failed');
 const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='',complete=false;
 function consume(line){if(!line.trim())return;const e=JSON.parse(line);E(old=>[...old,e]);if(e.stage==='complete')complete=true;if(e.stage==='review')V(e.review);if(e.stage==='error')F(e.message);}
 try{while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});const lines=buffer.split('\n');buffer=lines.pop();lines.forEach(consume);}consume(buffer+decoder.decode());if(!complete)F(old=>old||'Research ended without a completion event');}finally{reader.releaseLock();}
 }catch(e){F(e.message);}finally{B(false);}
 }
 function exportTrace(){const url=URL.createObjectURL(new Blob([JSON.stringify({objective,events,papers,library,review},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='research-trace.json';a.click();URL.revokeObjectURL(url);}
 return <section className="research"><aside><h2>Research brief</h2><fieldset disabled={busy}><label>Manuscript text<textarea maxLength={200000} value={manuscript} onChange={e=>M(e.target.value)}/></label><label>Load plain text<input type="file" accept=".txt,.md,text/plain" onChange={async e=>{const f=e.target.files?.[0];if(!f)return;if(f.size>800000){F('File too large');return;}const t=await f.text();if(t.length>200000){F('Text too long');return;}M(t);}}/></label><label>Research objective<textarea maxLength={1000} value={objective} onChange={e=>O(e.target.value)}/></label><button disabled={objective.trim().length<3} onClick={()=>run(false)}>Start scholarly search</button><button disabled={objective.trim().length<3} onClick={()=>run(true)}>Run autonomous review</button></fieldset><p>Search uses your objective and frequency-based manuscript keywords. The objective and extracted manuscript keywords are sent to scholarly search services.</p><button disabled={busy||reading||(!events.length&&!library.length)} onClick={exportTrace}>Export research trace</button><h2>Read a paper</h2><label>Upload scholarly PDF<input type="file" accept=".pdf,application/pdf" disabled={reading||objective.trim().length<3} onChange={e=>{readPaper(e.target.files?.[0]);e.target.value='';}}/></label><p role="status">{reading?'Extracting PDF passages…':'PDF reader ready'}</p>{readError&&<p role="alert">{readError}</p>}</aside><section className="research-results"><h2>Discovered publications ({papers.length})</h2><p>DOI metadata checked; relevance and claim support not verified.</p>{papers.map(p=><article key={p.doi}><strong>{p.title}</strong><p>{p.authors.join(', ')} · {p.year||'Unknown year'}</p><a href={'https://doi.org/'+encodeURI(p.doi)} target="_blank" rel="noreferrer">{p.doi}</a><p>Metadata only · lexical score: {p.lexical_score ?? 'Not calculated'}</p></article>)}<h2>Evidence library ({library.length} PDFs)</h2>{library.map(p=><article key={p.sha256}><h3>{p.name}</h3><p>{p.pages} pages · {p.passages.length} candidate passages</p><p>Objective: {p.objective}</p><details><summary>Document fingerprint</summary><pre>{p.sha256}</pre></details>{p.empty_pages.length>0&&<p>Pages without extracted text: {p.empty_pages.join(', ')}</p>}<p>{p.notice}</p>{p.passages.map((v,i)=><details key={i}><summary>Page {v.page} · {v.keyword_matches} keyword matches · unverified</summary><p>{v.passage}</p></details>)}<button onClick={()=>L(old=>old.filter(x=>x.sha256!==p.sha256))}>Remove paper</button></article>)}<h2>Literature synthesis</h2><p>Uses up to 40 extracted passages in library order. Requires a configured live model; evidence may be sent to that provider.</p><button disabled={writing||reading||busy||objective.trim().length<3||!library.some(p=>p.passages.length)} onClick={synthesize}>{writing?'Writing and auditing…':'Generate Literature Review'}</button><p role="status">{writing?'Awaiting writer and auditor results':''}</p>{writeError&&<p role="alert">{writeError}</p>}{review&&<article><p>{review.notice}</p><button onClick={exportReview}>Export Word draft</button><h3>Model-supported claims ({review.claims.length})</h3>{review.claims.map((c,i)=><div key={i}><p>{c.claim}</p>{c.citations.map((id,j)=><details key={j}><summary>{id} · {review.sources[id].name} · {review.sources[id].locator || 'page '+review.sources[id].page}</summary><p>{review.sources[id].passage}</p><small>{review.sources[id].sha256}</small></details>)}</div>)}<h3>Rejected claims ({review.rejected.length})</h3>{review.rejected.map((c,i)=><p key={i}>{c.claim} — {c.reason}</p>)}</article>}</section><aside><h2>Live research activity</h2><p role="status">{busy?'Research running': 'Research idle'}</p>{error&&<p role="alert">{error}</p>}{events.map((e,i)=><article key={i}><small>{e.timestamp}</small><p>{e.message}</p>{e.query&&<pre>{e.query}</pre>}{e.keywords&&<p>Keywords: {e.keywords.join(', ')}</p>}{e.queries&&<pre>{e.queries.join('\n')}</pre>}{e.doi&&<small>{e.doi}</small>}{e.document&&<details><summary>{e.document.name}</summary>{e.document.passages.map((p,i)=><p key={i}>{p.locator}: {p.passage}</p>)}</details>}</article>)}</aside></section>
}
