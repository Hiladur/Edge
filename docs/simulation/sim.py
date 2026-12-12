
import json,time,csv,itertools,collections
from datetime import datetime,timezone,timedelta
IST=timezone(timedelta(hours=5,minutes=30))
J=json.load(open('/workspace/hackathon/cases/sim/a_data.json'))
A=J['A']; O={k:sorted(x for x in v['c'] if (x[5] if len(x)>5 else 1e9)>=50) for k,v in J['ohlcv'].items()}
SPIKES=0
for k,c in O.items():
    for i in range(1,len(c)-1):
        if (c[i][2]>10*c[i-1][4] and c[i][2]>10*c[i+1][4]) or (c[i][1]>0 and c[i][2]>20*max(c[i][1],c[i][4])) or (c[i][1]>0 and c[i][4]>20*c[i][1] and c[i][3]<c[i][1]*1.01):
            c[i]=[c[i][0],c[i][1],max(c[i][1],c[i][4]),c[i][3],c[i][4]]; SPIKES+=1
NOW=max((c[-1][0] for c in O.values() if c),default=time.time())
OOS0=datetime(2026,12,5,23,0,tzinfo=IST).timestamp(); OOS1=datetime(2026,12,12,23,0,tzinfo=IST).timestamp()
SLIP=1.03; FEE=0.01; SIZE=1000.0
def trade(a,target,stop,H):
    c=O.get(a['chain']+'|'+str(a['pool'])) or []
    ts=a['ts']; pre=[x for x in c if x[0]<=ts]
    if not c or not pre:
        loss=stop if stop else 0.5
        return dict(exit_ts=ts+H*3600,mult=(1-loss),exit='no path → stop-out',missing=True,entry_px=None)
    p0=pre[-1][4]; e=p0*SLIP; sp=e*(1-stop) if stop else None
    path=[x for x in c if x[0]>ts-ts%900 and x[0]<=ts+H*3600]
    parts=[]; rem=1.0; ex='time exit'; last=e/SLIP; exit_ts=ts+H*3600
    for x in path:
        last=x[4]
        if sp and x[3]<=sp:
            parts.append((rem,sp/e)); rem=0; ex='stop'; exit_ts=x[0]; break
        if target=='half2' and rem==1.0 and x[2]>=2*e:
            parts.append((0.5,2.0)); rem=0.5
        elif isinstance(target,float) and x[2]>=target*e:
            parts.append((rem,target)); rem=0; ex=f'target {target}x'; exit_ts=x[0]; break
    if rem>0:
        dead = (ts+H*3600<=NOW) and (not path or path[-1][0] < ts+H*3600-6*3600)
        parts.append((rem,0.0 if dead else last/e))
        if dead: ex='pool dead → valued at $0'
        if ts+H*3600>NOW: ex='marked to market'
        elif dead: pass
        if target=='half2' and len(parts)==2: ex='half at 2x + '+ex
    gross=sum(w*m for w,m in parts)
    return dict(exit_ts=exit_ts,mult=gross,exit=ex,missing=False,entry_px=e)
def pnl_of(mult): return SIZE*(1-FEE)*mult*(1-FEE)-SIZE
def portfolio(alerts,rulefor):
    cash=10000.0; held={}; trades=[]; skipped=collections.Counter(); events=[]
    for a in alerts:
        for k,(ets,proc) in list(held.items()):
            if ets<=a['ts']: cash+=proc; del held[k]
        key=a['ticker']+'|'+str(a['ca'] or a['pool'])
        if key in held: skipped['already held']+=1; continue
        if cash<SIZE: skipped['no cash']+=1; continue
        t,s,h=rulefor(a); r=trade(a,t,s,h)
        p=pnl_of(r['mult']); cash-=SIZE; held[key]=(r['exit_ts'],SIZE+p)
        trades.append(dict(ticker=a['ticker'],ca=a['ca'] or '',chain=a['chain'],type=a['card_type'],alert_ist=datetime.fromtimestamp(a['ts'],IST).strftime('%d %b %H:%M'),entry_mc=a['mcap'],exit=r['exit'],exit_ist=datetime.fromtimestamp(min(r['exit_ts'],NOW),IST).strftime('%d %b %H:%M'),pnl=round(p,2),missing=r['missing'],ts=a['ts'],exit_ts=r['exit_ts']))
    eq=10000.0; curve=[]; peak=eq; mdd=0
    for t in sorted(trades,key=lambda t:t['exit_ts']):
        eq+=t['pnl']; curve.append((t['exit_ts'],eq)); peak=max(peak,eq); mdd=min(mdd,eq/peak-1)
    n=len(trades); net=sum(t['pnl'] for t in trades); wins=sum(1 for t in trades if t['pnl']>0)
    return dict(trades=trades,n=n,net=net,ret=net/10000,win=(wins/n if n else 0),exp=(net/n if n else 0),mdd=mdd,curve=curve,skipped=dict(skipped),missing=sum(t['missing'] for t in trades))
A.sort(key=lambda a:a['ts'])
def sel(t0,t1): return [a for a in A if t0<=a['ts']<t1]
BASE={'a':('half2',0.35,48),'b':(2.0,0.35,48),'c':(None,None,24)}
out={'base':{},'windows':{}}
lines=[]
wins_def=[('Last 7 days (5 Dec 23:00 → 12 Dec 23:00 IST)',OOS0,OOS1)]
d0=datetime(2026,12,2,0,0,tzinfo=IST)
for i in range(0,10):
    s=d0+timedelta(days=i); e=s+timedelta(days=7)
    if e.timestamp()>OOS1+3600: break
    wins_def.append((f'{s:%d %b} → {e:%d %b} 00:00 IST',s.timestamp(),e.timestamp()))
res={}
for wname,t0,t1 in wins_def:
    for rk,rv in BASE.items():
        res[(wname,rk)]=portfolio(sel(t0,t1),lambda a,rv=rv:rv)
# grid
TG=[1.3,1.5,2.0,3.0,'half2',None]; ST=[0.2,0.3,0.4,0.5,None]; HS=[12,24,48,72]
IS=[a for a in A if a['ts']<OOS0]; OOS=sel(OOS0,OOS1)
types=sorted(set(a['card_type'] for a in A))
grid_rows=[]; choice={}; choice_oos={}
def evalset(alerts,rule):
    rs=[trade(a,*rule) for a in alerts]; ps=[pnl_of(r['mult']) for r in rs]
    n=len(ps); return (sum(ps), (sum(1 for p in ps if p>0)/n if n else 0), n)
for grp in ['ALL']+types:
    for period,als in (('in',IS),('oos',OOS)):
        sub=[a for a in als if grp=='ALL' or a['card_type']==grp]
        best=None
        for rule in itertools.product(TG,ST,HS):
            net,win,n=evalset(sub,rule)
            grid_rows.append(dict(group=grp,period=period,target=rule[0],stop=rule[1],hours=rule[2],n=n,net_pnl=round(net,2),win_pct=round(win*100,1),expectancy=round(net/n,2) if n else 0))
            if n and (best is None or (net,win)>(best[0],best[1])): best=(net,win,n,rule)
        (choice if period=='in' else choice_oos)[grp]=best
def rule_from(ch):
    return lambda a: (ch.get(a['card_type']) or ch['ALL'])[3]
res_is=portfolio(IS,rule_from(choice)); res_oos=portfolio(OOS,rule_from(choice)); res_opt=portfolio(OOS,rule_from(choice_oos))
json.dump(dict(windows=[w[0] for w in wins_def],res={f'{k[0]}||{k[1]}':v for k,v in res.items()},choice={k:v for k,v in choice.items()},choice_oos=choice_oos,is_=res_is,oos=res_oos,opt=res_opt,nA=len(A),nIS=len(IS),nOOS=len(OOS),types=types,typecount={t:[sum(1 for a in IS if a['card_type']==t),sum(1 for a in OOS if a['card_type']==t)] for t in types},missing_pools=sum(1 for v in O.values() if not v)),open('/workspace/hackathon/cases/sim/sim_results.json','w'),default=str)
with open('/workspace/hackathon/cases/sim/grid_results.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(grid_rows[0].keys())); w.writeheader(); w.writerows(grid_rows)
for wn in [w[0] for w in wins_def]:
    print(wn,' | '.join(f"{rk}: n={res[(wn,rk)]['n']} net={res[(wn,rk)]['net']:+.0f} ({res[(wn,rk)]['ret']*100:+.1f}%) win={res[(wn,rk)]['win']*100:.0f}% mdd={res[(wn,rk)]['mdd']*100:.1f}% miss={res[(wn,rk)]['missing']} skip={res[(wn,rk)]['skipped']}" for rk in 'abc'))
print('spikes capped',SPIKES); print('nA',len(A),'IS',len(IS),'OOS',len(OOS),'missing pools',sum(1 for v in O.values() if not v),'of',len(O))
for g,b in choice.items(): print('IS choice',g,b and (round(b[0]),round(b[1]*100),b[2],b[3]))
for g,b in choice_oos.items(): print('OOS-opt',g,b and (round(b[0]),round(b[1]*100),b[2],b[3]))
for nm,r in (('IS',res_is),('OOS',res_oos),('OPT',res_opt)): print(nm,'n',r['n'],'net %+.0f'%r['net'],'ret %+.1f%%'%(r['ret']*100),'win %.0f%%'%(r['win']*100),'exp %.0f'%r['exp'],'mdd %.1f%%'%(r['mdd']*100),'miss',r['missing'],r['skipped'])

for nm,r in (('OOS',res_oos),('OPT',res_opt)):
    print(nm,'top',[(t['ticker'],t['alert_ist'],t['exit'],round(t['pnl'])) for t in sorted(r['trades'],key=lambda t:-t['pnl'])[:4]])
