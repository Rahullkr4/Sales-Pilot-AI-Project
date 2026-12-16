import streamlit as st, sqlite3, json, os, time, urllib.request, re
from datetime import datetime,timedelta
st.set_page_config(page_title="SalesPilot AI",layout="wide")
db=sqlite3.connect("sales.db",check_same_thread=False)
db.executescript("""CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY, consent INTEGER DEFAULT 0,status TEXT DEFAULT 'New',due TEXT,budget INTEGER,need TEXT); CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,lead TEXT,role TEXT,body TEXT,latency REAL DEFAULT 0); CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,lead TEXT,kind TEXT,stamp TEXT);""")
CAT=[("IdeaPad Demo",45000,"study office"),("ThinkPad Demo",75000,"business coding"),("Legion Demo",110000,"gaming design")]
def event(l,k):
 db.execute("insert into events(lead,kind,stamp) values(?,?,?)",(l,k,datetime.now().isoformat()));db.commit()
def update(l,**kw):
 for k,v in kw.items():db.execute(f"update leads set {k}=? where id=?",(v,l))
 db.commit()
def history(l):return db.execute("select role,body from messages where lead=? order by id",(l,)).fetchall()
def save(l,r,b,t=0):
 db.execute("insert into messages(lead,role,body,latency) values(?,?,?,?)",(l,r,b,t));db.commit()
def respond(l,q,fail):
 s=q.lower(); consent,status,budget,need=db.execute("select consent,status,budget,need from leads where id=?",(l,)).fetchone()
 nums=re.findall(r"\b\d{4,6}\b",s)
 if any(x in s for x in ["stop","opt out","unsubscribe","no further"]):
  update(l,consent=0,due=None,status="Opted out");event(l,"opt_out");return "Opt-out recorded."
 if "discount" in s:event(l,"discount_objection");return "Unauthorized discounts cannot be offered. I can suggest a cheaper option."
 if any(x in s for x in ["competitor","dell","hp "]):event(l,"competitor_objection");return "Competitor prices are not verified. What matters most: budget or performance?"
 if len(set(nums))>1:return "Which amount is your maximum budget?"
 if nums:budget=int(nums[0]);update(l,budget=budget)
 for n in ["gaming","coding","study","office","business","design"]:
  if n in s:need=n;update(l,need=n)
 if "human" in s:update(l,status="Escalated",due=None);event(l,"escalation");return "Human review recorded."
 if any(x in s for x in ["follow up","callback","undecided"]):
  if consent and status not in ["Converted","Opted out","Escalated"]:
   update(l,due=(datetime.now()+timedelta(minutes=1)).isoformat(),status="Warm");event(l,"followup_scheduled");return "In-app follow-up scheduled in one minute."
  return "Follow-up requires consent and an active lead."
 matches=[p for p in CAT if budget and p[1]<=budget and need and need in p[2]]
 if "confirm demo reservation" in s:
  if not matches:return "Please clarify budget and use case."
  if status=="Converted":return "Reservation already recorded."
  update(l,status="Converted",due=None);event(l,"conversion");return "Demo reservation recorded for "+matches[0][0]+". No real purchase."
 if status not in ["Converted","Opted out","Escalated"]:update(l,status="Hot" if matches else "Warm")
 base=f"Suitable demo product: {matches[0][0]} at INR {matches[0][1]}. Type confirm demo reservation to reserve." if matches else "Please clarify your budget in INR and use case (study, coding, gaming, office, business or design)."
 key=os.getenv("GROQ_API_KEY")
 if fail:event(l,"model_failure");return "Safe fallback: "+base
 if not key:return base+" (Local fallback mode.)"
 try:
  payload={"model":os.getenv("GROQ_MODEL","llama-3.1-8b-instant"),"messages":[{"role":"system","content":"Rephrase the verified response conversationally. Never add prices, specifications, promises or actions. Verified response: "+base}]+[{"role":r,"content":b} for r,b in history(l)[-8:]],"temperature":0.2}
  req=urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
  with urllib.request.urlopen(req,timeout=12) as res:out=json.load(res)["choices"][0]["message"]["content"]
  if any(n not in base for n in re.findall(r"\d+",out)):raise ValueError("Unverified number")
  event(l,"model_success");return out+"\n\nVerified: "+base
 except Exception:event(l,"model_failure");return "Safe fallback: "+base
def tick():
 for l, in db.execute("select id from leads where consent=1 and due<=? and status not in ('Converted','Opted out','Escalated')",(datetime.now().isoformat(),)).fetchall():
  save(l,"assistant","Scheduled follow-up: Are you still interested?");update(l,due=None);event(l,"followup_delivered")
def report():
 statuses=dict(db.execute("select status,count(*) from leads group by status").fetchall());total=sum(statuses.values());converted=statuses.get("Converted",0)
 return {"leads":total,"converted":converted,"conversion_rate":converted/max(total,1),"statuses":statuses,"events":dict(db.execute("select kind,count(*) from events group by kind").fetchall()),"mean_response_seconds":db.execute("select avg(latency) from messages where role='assistant' and latency>0").fetchone()[0]}
st.title("SalesPilot AI");st.caption("Synthetic electronics sales • no real orders or external messages")
page=st.sidebar.radio("Workspace",["Sales assistant","CRM","Management report","Evaluation"]);tick()
if page=="Sales assistant":
 l=st.text_input("Synthetic lead ID","demo-001");db.execute("insert or ignore into leads(id) values(?)",(l,));db.commit()
 c=db.execute("select consent from leads where id=?",(l,)).fetchone()[0]
 v=st.checkbox("Consent to in-app follow-ups",value=bool(c),key="consent_"+l)
 if v!=bool(c):update(l,consent=int(v),**({"due":None} if not v else {}))
 fail=st.toggle("Simulate model failure")
 st.caption("Live model configured" if os.getenv("GROQ_API_KEY") else "Local fallback mode")
 for r,b in history(l):st.chat_message(r).write(b)
 if q:=st.chat_input("Ask about laptops"):
  t=time.monotonic();save(l,"user",q);a=respond(l,q,fail);save(l,"assistant",a,time.monotonic()-t);st.rerun()
 st.button("Refresh inbox")
elif page=="CRM":
 import pandas as pd
 st.dataframe(pd.read_sql_query("select * from leads",db));st.dataframe(pd.read_sql_query("select * from events",db))
elif page=="Management report":
 r=report();a,b,c=st.columns(3);a.metric("Leads",r["leads"]);b.metric("Conversions",r["converted"]);c.metric("Conversion rate",f"{r['conversion_rate']:.1%}");st.bar_chart(r["statuses"]);st.json(r);st.download_button("Export report",json.dumps(r,indent=2),"management-report.json")
else:
 st.write("Test undecided, competitor, discount, returning lead, contradictory budget, model failure and opt-out.");st.json(report());st.caption("Live model benchmarking pending.")
