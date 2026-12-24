"""Opt-in coverage-first metadata retrieval experiment; no model or PDF access.

Independent concept lanes, native title/abstract/full-text search when configured,
and evidence-free lexical ranking. Shares the existing strict v5 registry gates.
"""
import argparse
from fractions import Fraction
import html
import json
import os
from pathlib import Path
import re

import httpx
from backend import discovery_v5 as v5
from backend.deep_discovery import read_response
from backend.slr import PacedClient, doi_value, norm, require, sha

OPENALEX = "https://api.openalex.org/works"
S2 = "https://api.semanticscholar.org/graph/v1/paper/search"


def lexical_coverage(text, blocks):
    # Order-independent token matches for phrases; simple plural equivalence.
    # No embeddings or semantic-equivalence claim.
    tokens = set(norm(text).split())
    def variants(t):
        return {t, t[:-1]} if len(t)>4 and t.endswith("s") else {t}
    stems = set().union(*(variants(t) for t in tokens)) if tokens else set()
    return sum(any(all(variants(t)&stems for t in norm(phrase).split())
                   for phrase in block) for block in blocks)


class Strategy:
    version = "6.0"
    pages = 2

    def __init__(self, external=None):
        require(external in (None,"OpenAlex","Semantic Scholar"),"Unknown supplemental index")
        self.external=external

    def lanes(self, plan):
        blocks=plan["blocks"]; core=blocks[0]; outcome=blocks[-1]
        paired=[" ".join(b[i%len(b)] for b in blocks) for i in range(4)]
        boolean=" AND ".join("TITLE_ABS:("+" OR ".join('"'+t+'"' for t in b)+")" for b in blocks)
        core_boolean="TITLE_ABS:("+" OR ".join('"'+t+'"' for t in core)+")"
        native="DBLP" if plan["domain"]=="computing" else "Europe PMC"
        raw=[("Crossref bibliographic",paired[0]),
             (native,paired[0] if native=="DBLP" else boolean),
             ("Crossref title",paired[1])]
        raw += [("Crossref bibliographic",t) for t in core]
        raw += [("Crossref title",t) for t in outcome[:2]]
        raw += [("Crossref bibliographic",t) for t in paired[2:]]
        raw += [(native,core[-1] if native=="DBLP" else core_boolean)]
        # Replace, never append, two deeper lanes if a configured index exists.
        # The first 150 nominal rows and total 1200-row maximum are unchanged.
        raw=list(dict.fromkeys(raw))[:12]
        if self.external:
            raw=raw[:10]+[(self.external,paired[2]),(self.external,core[0])]
        return [{"provider":p,"query":q} for p,q in dict.fromkeys(raw)]

    def request(self,lane,years,page,cursor):
        p,q=lane["provider"],lane["query"];lo,hi=years
        if p=="OpenAlex":
            return OPENALEX,{"search":q,"filter":f"from_publication_date:{lo}-01-01,to_publication_date:{hi}-12-31",
                            "select":"id,doi,title,abstract_inverted_index","per_page":v5.ROWS,"page":page+1}
        if p=="Semantic Scholar":
            return S2,{"query":q,"year":f"{lo}-{hi}","fields":"externalIds,title,abstract",
                       "limit":v5.ROWS,"offset":page*v5.ROWS}
        url,params=v5.request(lane,years,page,cursor)
        if p.startswith("Crossref "):params["select"]+=",abstract"
        if p=="Europe PMC":params["resultType"]="core"
        return url,params

    def parse(self,provider,r):
        if provider not in ("OpenAlex","Semantic Scholar"):
            return v5.parse_page(provider,r)
        x=read_response(r)
        if provider=="OpenAlex":
            rows,total=x["results"],x["meta"]["count"]
            extract=lambda t:t.get("doi")
        else:
            rows,total=x.get("data",[]),x["total"]
            extract=lambda t:(t.get("externalIds") or {}).get("DOI")
        require(isinstance(rows,list) and len(rows)<=v5.ROWS and all(isinstance(t,dict) for t in rows)
                and type(total) is int and total>=len(rows),"Malformed supplemental search page")
        return [(doi_value(extract(t)),(t.get("title") or "")[:500] if isinstance(t.get("title"),str) else "")
                for t in rows],total,None

    def features(self,provider,x,rank,title,blocks):
        # Keep only bounded lexical features; never send abstracts to a model.
        abstract=""
        if provider.startswith("Crossref "):abstract=x["message"]["items"][rank].get("abstract","")
        elif provider=="Europe PMC":abstract=x["resultList"]["result"][rank].get("abstractText","")
        elif provider=="Semantic Scholar":abstract=x["data"][rank].get("abstract","")
        elif provider=="OpenAlex":
            idx=x["results"][rank].get("abstract_inverted_index")
            # For bag-of-words coverage the positions are not needed.
            if isinstance(idx,dict):abstract=" ".join(str(k)[:80] for k in list(idx)[:2000])
        abstract=html.unescape(re.sub(r"<[^>]*>"," ",abstract[:20000])) if isinstance(abstract,str) else ""
        return {"title_coverage":lexical_coverage(title,blocks),
                "metadata_coverage":lexical_coverage(title+" "+abstract,blocks),
                "abstract_available":bool(abstract.strip())}

    def ranked(self,records,blocks):
        def key(r):
            hits=[o for o in r["origins"] if o["kind"]=="search"]
            coverage=max((o.get("metadata_coverage",0) for o in hits),default=0)
            title=max((o.get("title_coverage",0) for o in hits),default=0)
            best={}
            for o in hits:
                p=o["provider"].split()[0] if o["provider"].startswith("Crossref") else o["provider"]
                rank=o["page"]*v5.ROWS+o["rank"]
                best[p]=min(best.get(p,rank),rank)
            fusion=sum((Fraction(1,61+n) for n in best.values()),Fraction())
            return (-coverage,-title,-fusion,r["doi"])
        return sorted(records.values(),key=key)

    def graph_eligible(self,record,blocks):
        title=record.get("metadata",{}).get("title","")
        return (lexical_coverage(title,blocks)>=1 and
                max((o.get("metadata_coverage",0) for o in record["origins"]),default=0)>=len(blocks))


class KeyedClient:
    """Inject credential only into the provider call, never the report."""
    def __init__(self,client,provider,key):
        self.client,self.provider,self.key=client,provider,key
    def get(self,url,**kwargs):
        require(url==(OPENALEX if self.provider=="OpenAlex" else S2),"Credential route mismatch")
        if self.provider=="OpenAlex":
            kwargs["params"]={**kwargs.get("params",{}),"api_key":self.key}
        else:kwargs["headers"]={"x-api-key":self.key}
        return self.client.get(url,**kwargs)


def live(plan,notify=lambda *_:None,*,baseline=None):
    oa=os.getenv("OPENALEX_API_KEY");ss=os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    external="OpenAlex" if oa else "Semantic Scholar" if ss else None
    strategy=Strategy(external)
    with httpx.Client(timeout=25,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/1.0"}) as c:
        clients={p:PacedClient(c,min_interval=2,max_cooldown=60) for p in ("Crossref","Europe PMC","DBLP")}
        if external:
            clients[external]=KeyedClient(PacedClient(c,min_interval=2,max_cooldown=60),external,oa or ss)
        base=baseline(clients["Crossref"]) if baseline else None
        report=v5.discover(plan,clients,notify,strategy=strategy)
    report["supplemental_index"]={"provider":external,"status":"configured" if external else "not_configured"}
    return report,base


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();require(a.plan.stat().st_size<=64000 and not a.output.exists(),"Invalid plan/output")
    r,_=live(json.loads(a.plan.read_text()),lambda stage,msg:print(stage,msg,flush=True))
    a.output.write_text(json.dumps(r,indent=2),encoding="utf-8")
    if not r["execution_complete"]:raise SystemExit(1)

if __name__=="__main__":main()
