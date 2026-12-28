"""Render portable local snapshots. SQLite is the authoritative archive."""
import csv
from datetime import datetime
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from monitor import encode, events
from scan import NY, KIGALI

FIELDS=("signal_utc","symbol","minutes","setup","direction","kind","signal_ny","signal_kigali",
        "observed_utc","delay_seconds","close","swept","sweep_ny","equal","zone","low","high",
        "target_source","target","plan","note","entry","stop","lots","risk","currency","targets")


def esc(value):
    return escape(str(value),quote=True)


def clocks(t,format="%H:%M"):
    return (f'<span class="ny">{t.astimezone(NY).strftime(format)}</span>'
            f'<span class="rw">{t.astimezone(KIGALI).strftime(format)}</span>')


def candles(frame,latest):
    bars=frame.closed[-40:]
    # Never draw through a missing candle or a market closure.
    for j in range(len(bars)-1,0,-1):
        if bars[j].opened-bars[j-1].opened!=frame.step:
            bars=bars[j:]
            break
    low=min(b.low for b in bars)
    high=max(b.high for b in bars)
    pad=(high-low)/10 or 1
    low,high=low-pad,high+pad
    def y(price):
        return 12+float((high-price)/(high-low))*174
    def x(i):
        return 13+(40-len(bars)+i)*11
    out=['<svg viewBox="0 0 542 219" role="img" aria-label="Completed candles and confirmation time">']
    for j in range(5):
        p=low+(high-low)*j/4
        yy=y(p)
        out.append(f'<path d="M5 {yy:.2f}H451" stroke="#e4e9ed"/>'
                   f'<text x="538" y="{yy+4:.2f}" text-anchor="end">{p:,.2f}</text>')
    for i,b in enumerate(bars):
        opened=b.opened
        closed=opened+frame.step
        xx=x(i)
        if latest and datetime.fromisoformat(latest["signal_utc"])==closed:
            out.append(f'<path d="M{xx} 7V187" stroke="#5844a8" stroke-dasharray="3 3"/>'
                       f'<circle cx="{xx}" cy="7" r="4" fill="#5844a8"/>')
        color="#008272" if b.close>=b.open else "#c35946"
        top,bottom=y(max(b.open,b.close)),y(min(b.open,b.close))
        out.append(f'<g fill="{color}"><title>{closed:%H:%M} UTC close · O {b.open} H {b.high} '
                   f'L {b.low} C {b.close}</title><path d="M{xx} {y(b.high):.2f}V{y(b.low):.2f}" '
                   f'stroke="{color}"/><rect x="{xx-3}" y="{top:.2f}" width="6" '
                   f'height="{max(1,bottom-top):.2f}"/></g>')
        if (len(bars)-1-i)%9==0:
            for cls,z in (("ny",NY),("rw",KIGALI)):
                out.append(f'<text class="{cls}" x="{xx}" y="210" text-anchor="middle">'
                           f'{closed.astimezone(z):%H:%M}</text>')
    return "".join(out)+"</svg>"


def card(symbol,state,frame,error,latest):
    heading=f'<h2>{esc(symbol)}</h2>'
    if error:
        return (f'<article><div class="row">{heading}<span class="tag warn">Paused</span></div>'
                f'<p class="error">{esc(error)}</p><small>Waiting for a valid snapshot. '
                'No new confirmations are recorded for this symbol.</small></article>')
    labels={"primed":"History loaded","advanced":"Updated","unchanged":"No new close",
            "gap":"Gap detected","resynced":"History reset"}
    mark="warn" if state in ("gap","resynced") else ""
    price=frame.closed[-1].close
    detail="No recorded setup"
    if latest:
        e=latest
        at=datetime.fromisoformat(e["signal_utc"])
        kind="FVG" if e["zone"]=="gap" else "Breaker"
        detail=(f'<b class="{esc(e["direction"])}">{esc(e["direction"].title())}</b> · '
                f'{clocks(at,"%d %b %H:%M")} · {kind} {esc(e["low"])} – {esc(e["high"])}')
    return (f'<article><div class="row">{heading}<span class="tag {mark}">{labels[state]}</span></div>'
            f'<div class="row prices"><strong>{price:,}</strong><span>Closed {clocks(frame.through,"%H:%M")}</span></div>'
            f'{candles(frame,latest)}<div class="last"><small>Last confirmation</small>{detail}</div></article>')


def journal_row(e):
    t=datetime.fromisoformat(e["signal_utc"])
    timing="On time" if e["kind"]=="fresh" else "Catch-up"
    delayed="warn" if e["kind"]=="catchup" else ""
    parts=[f'Sweep at {esc(e["swept"])}',f'Equal-level match · {esc(e["equal"])}',
           f'First objective · {esc(e["target_source"] or "none")} {esc(e["target"] or "")}']
    if e["plan"]=="planned":
        parts+=[f'Illustrative entry {esc(e["entry"])} · Stop {esc(e["stop"])}',
                f'{esc(e["lots"])} lots · Modeled risk {esc(e["risk"])} {esc(e["currency"])}']
        for i,leg in enumerate(e["targets"],1):
            parts.append(f'TP{i} · {esc(leg["price"])} for {esc(leg["lots"])} lots')
    elif e["plan"]!="off":
        parts.append("Plan skipped · "+esc(e["note"]))
    else:
        parts.append("Planning is off.")
    return (f'<tr><td>{clocks(t,"%d %b %H:%M")}</td><td><b>{esc(e["symbol"])}</b></td>'
            f'<td class="{esc(e["direction"])}">{esc(e["direction"].title())}</td>'
            f'<td><span class="tag {delayed}">{timing}</span> +{e["delay_seconds"]}s</td>'
            f'<td>{esc(e["close"])}</td><td>{esc(e["low"])} – {esc(e["high"])}</td>'
            f'<td><details><summary>Details</summary><div>{"<br>".join(parts)}</div></details></td></tr>')


def render(states,settings,now,rows,demo):
    template=Path(__file__).with_name("feed_template.html").read_text(encoding="utf-8")
    cards=[]
    for name,values in states.items():
        latest=next((e for e in rows if e["symbol"]==name),None)
        cards.append(card(name,*values,latest))
    table="".join(journal_row(e) for e in rows)
    if not table:
        table='<tr><td colspan="7">No new confirmations recorded. Initial history is used for context.</td></tr>'
    values=dict(title="Fictional replay" if demo else "Local snapshot",
                timestamp=str(int(now.timestamp())),clock=clocks(now,"%d %b %Y · %H:%M:%S"),
                mode="demo" if demo else "monitor",
                window=esc(settings.window),setup=esc(settings.setup),minutes=str(settings.minutes),
                cards="".join(cards),table=table,delay=str(settings.delay),
                message=("Both price streams are fictional. One update was deliberately delayed to test recovery."
                         if demo else "This file shows the last saved update. Keep the Python monitor running."))
    import re
    return re.sub(r"@@([a-z]+)@@",lambda m: values[m.group(1)],template)


def atomic(path,write):
    tmp=None
    try:
        with NamedTemporaryFile("w",encoding="utf-8",newline="",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            write(f)
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def save_review(folder,db,states,settings,now,*,demo=False,journal=True):
    if journal:
        def write(f):
            writer=csv.DictWriter(f,fieldnames=FIELDS)
            writer.writeheader()
            for e in reversed(events(db)):
                writer.writerow(dict(e,targets=encode(e["targets"])))
        atomic(folder/"Live_Signals.csv",write)
    page=render(states,settings,now,events(db,tuple(states),100),demo)
    atomic(folder/"Live_Feed_Review.html",lambda f:f.write(page))
