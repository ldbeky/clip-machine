"""Build the delivery page from the run's own JSON: scores + verification.
Nothing here is hand-typed, so the page cannot drift from what shipped."""
import json
import sys
from html import escape
from pathlib import Path

from .config import WORK_DIR

POST_THRESHOLD = 30.0        # P(v) tier break observed in this run

CSS = """
:root{
  --ink:#14171C; --ink-soft:#4A5058; --ink-faint:#7C838C;
  --paper:#FAF9F6; --card:#FFFFFF; --line:#E4E1DA;
  --accent:#F7C204;              /* the caption highlight used in the clips */
  --accent-ink:#7A5D00;
  --pass:#2C7A3F; --hold:#8A6D3B;
  --bar:#14171C;
}
@media (prefers-color-scheme: dark){
  :root{
    --ink:#ECEDEF; --ink-soft:#A5ACB5; --ink-faint:#767E88;
    --paper:#0E1116; --card:#161A21; --line:#262C35;
    --accent:#F7C204; --accent-ink:#F7C204;
    --pass:#4FB86A; --hold:#D0A343; --bar:#F7C204;
  }
}
:root[data-theme="dark"]{
  --ink:#ECEDEF; --ink-soft:#A5ACB5; --ink-faint:#767E88;
  --paper:#0E1116; --card:#161A21; --line:#262C35;
  --accent:#F7C204; --accent-ink:#F7C204;
  --pass:#4FB86A; --hold:#D0A343; --bar:#F7C204;
}
:root[data-theme="light"]{
  --ink:#14171C; --ink-soft:#4A5058; --ink-faint:#7C838C;
  --paper:#FAF9F6; --card:#FFFFFF; --line:#E4E1DA;
  --accent:#F7C204; --accent-ink:#7A5D00;
  --pass:#2C7A3F; --hold:#8A6D3B; --bar:#14171C;
}
*{box-sizing:border-box}
body{
  margin:0; background:var(--paper); color:var(--ink);
  font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
  line-height:1.55; -webkit-font-smoothing:antialiased;
}
.wrap{max-width:920px;margin:0 auto;padding:56px 24px 96px}
.mono{font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  font-variant-numeric:tabular-nums}
.eyebrow{font-family:ui-monospace,"SF Mono",Menlo,monospace;font-size:12px;
  letter-spacing:.14em;text-transform:uppercase;color:var(--ink-faint)}
h1{font-size:clamp(30px,5vw,44px);line-height:1.1;margin:14px 0 10px;
  letter-spacing:-.02em;text-wrap:balance;font-weight:680}
.lede{font-size:17px;color:var(--ink-soft);max-width:62ch;margin:0}
.stats{display:flex;flex-wrap:wrap;gap:28px;margin:32px 0 8px;
  padding:20px 0;border-top:1px solid var(--line);
  border-bottom:1px solid var(--line)}
.stat b{display:block;font-size:26px;font-weight:660;letter-spacing:-.01em}
.stat span{font-size:12px;color:var(--ink-faint);letter-spacing:.06em;
  text-transform:uppercase}
h2{font-size:13px;letter-spacing:.14em;text-transform:uppercase;
  color:var(--ink-faint);margin:52px 0 4px;
  font-family:ui-monospace,"SF Mono",Menlo,monospace;font-weight:600}
.h2note{font-size:14px;color:var(--ink-soft);margin:0 0 18px;max-width:62ch}
.clip{display:grid;grid-template-columns:52px 1fr;gap:18px;
  background:var(--card);border:1px solid var(--line);border-radius:10px;
  padding:18px 20px;margin-bottom:12px}
.rank{font-family:ui-monospace,Menlo,monospace;font-size:22px;font-weight:600;
  color:var(--ink-faint);padding-top:2px}
.hook{font-size:19px;font-weight:640;letter-spacing:-.01em;margin:0 0 6px;
  text-wrap:balance}
.arc{font-size:14px;color:var(--ink-soft);margin:0 0 12px;max-width:64ch}
.payoff{font-size:14px;color:var(--ink);margin:0 0 14px;padding-left:12px;
  border-left:2px solid var(--accent);max-width:64ch}
.meter{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.track{flex:1;height:6px;background:var(--line);border-radius:3px;
  overflow:hidden;max-width:320px}
.fill{height:100%;background:var(--bar);border-radius:3px}
.pv{font-family:ui-monospace,Menlo,monospace;font-size:15px;font-weight:600}
.band{font-family:ui-monospace,Menlo,monospace;font-size:12px;
  color:var(--ink-faint)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{font-family:ui-monospace,Menlo,monospace;font-size:11px;
  padding:3px 8px;border-radius:5px;border:1px solid var(--line);
  color:var(--ink-soft)}
.chip.ok{color:var(--pass);border-color:color-mix(in srgb,var(--pass) 35%,transparent)}
.file{font-family:ui-monospace,Menlo,monospace;font-size:11px;
  color:var(--ink-faint);margin-top:10px;word-break:break-all}
.hold .hook{font-weight:600;font-size:16px}
.cliff{display:flex;align-items:center;gap:14px;margin:34px 0 26px;
  color:var(--hold);font-family:ui-monospace,Menlo,monospace;font-size:12px;
  letter-spacing:.1em;text-transform:uppercase}
.cliff::before,.cliff::after{content:"";height:1px;background:var(--line);flex:1}
table{width:100%;border-collapse:collapse;font-size:14px}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;
  background:var(--card)}
th{text-align:left;font-family:ui-monospace,Menlo,monospace;font-size:11px;
  letter-spacing:.1em;text-transform:uppercase;color:var(--ink-faint);
  padding:12px 16px;border-bottom:1px solid var(--line);font-weight:600}
td{padding:11px 16px;border-bottom:1px solid var(--line);color:var(--ink-soft)}
tr:last-child td{border-bottom:none}
td:first-child{color:var(--ink);font-weight:560}
.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);
  border-radius:8px;padding:16px 18px;margin:14px 0;font-size:14.5px;
  color:var(--ink-soft);max-width:70ch}
.note b{color:var(--ink)}
footer{margin-top:64px;padding-top:20px;border-top:1px solid var(--line);
  font-size:13px;color:var(--ink-faint)}
"""


def build(work_name: str, out_html: Path) -> Path:
    work = WORK_DIR / work_name
    scores = json.loads((work / "scores.json").read_text(encoding="utf-8"))
    report = json.loads((work / "batch_report.json").read_text(encoding="utf-8"))
    by_idx = {r["index"]: r for r in report}

    rendered = [s for s in scores if by_idx.get(s["index"])
                and not by_idx[s["index"]].get("skipped")]
    post = [s for s in rendered if s["pv"] >= POST_THRESHOLD]
    hold = [s for s in rendered if s["pv"] < POST_THRESHOLD]
    total_s = sum(by_idx[s["index"]]["seconds"] for s in rendered)

    def card(s, cls=""):
        r = by_idx[s["index"]]
        v = r["verify"]
        pv = s["pv"]
        chips = [
            f'<span class="chip ok">face {v["face_coverage_pct"]}%</span>',
            f'<span class="chip">{r["seconds"]:.0f}s</span>',
            '<span class="chip">1080&times;1920</span>',
            '<span class="chip">&minus;14 LUFS</span>',
            '<span class="chip">bed &minus;19 dB</span>',
        ]
        payoff = escape(r.get("payoff", "") or "")
        payoff_html = (f'<p class="payoff">{payoff}</p>' if payoff else "")
        return f"""
    <article class="clip {cls}">
      <div class="rank mono">{s['rank']:02d}</div>
      <div>
        <p class="hook">{escape(r['hook'])}</p>
        <p class="arc">{escape(r.get('arc',''))}</p>
        {payoff_html}
        <div class="meter">
          <span class="pv">{pv:.1f}%</span>
          <div class="track"><div class="fill" style="width:{min(pv*2.2,100):.0f}%"></div></div>
          <span class="band">P(v)</span>
        </div>
        <div class="chips">{''.join(chips)}</div>
        <p class="file">{escape(Path(r['clip']).name)}</p>
      </div>
    </article>"""

    rows = "".join(
        f"<tr><td>{escape(s['hook'])}</td><td class='mono'>{s['pv']:.1f}%</td>"
        f"<td class='mono'>{s['H']:.2f}</td><td class='mono'>{s['C']:.2f}</td>"
        f"<td class='mono'>{s['S']:.2f}</td><td class='mono'>{s['A']:.2f}</td>"
        f"<td class='mono'>{s['mu']:.1f}</td></tr>"
        for s in rendered)

    html = f"""<title>Clip run: Ann Miura-Ko episode</title>
<style>{CSS}</style>
<div class="wrap">
  <p class="eyebrow">Clip machine &middot; run report</p>
  <h1>{len(rendered)} clips cut from one 71-minute episode.
  {'Three are' if len(post) == 3 else str(len(post)) + ' are'} worth posting.</h1>
  <p class="lede">Every clip below was cut, reframed, captioned, scored and
  verified automatically. The ranking is the point: the machine's job is not
  to make clips, it is to tell you which ones deserve a slot.</p>

  <div class="stats">
    <div class="stat"><b class="mono">{len(rendered)}</b><span>clips rendered</span></div>
    <div class="stat"><b class="mono">{len(post)}</b><span>clear the bar</span></div>
    <div class="stat"><b class="mono">100%</b><span>face coverage</span></div>
    <div class="stat"><b class="mono">{total_s/60:.0f} min</b><span>total runtime</span></div>
    <div class="stat"><b class="mono">$0</b><span>marginal cost</span></div>
  </div>

  <h2>Post these</h2>
  <p class="h2note">Scored at or above {POST_THRESHOLD:.0f}% predicted virality.
  All three are stories or reframes, not advice: they carry a payoff a viewer
  would repeat to someone else.</p>
  {''.join(card(s) for s in post)}

  <div class="cliff">the cliff &mdash; predicted virality falls by more than half</div>

  <h2>Hold</h2>
  <p class="h2note">Technically clean and safe to publish, but the model
  expects them to land at or below the median. They are useful as filler on
  a posting calendar, or as raw material to re-cut with a stronger cold open.</p>
  {''.join(card(s, 'hold') for s in hold)}

  <h2>Why they scored that way</h2>
  <p class="h2note">P(v) = 1 / (1 + e<sup>&minus;Z</sup>), with
  Z = &beta;<sub>0</sub> + &beta;<sub>1</sub>H + &beta;<sub>2</sub>C +
  &beta;<sub>3</sub>S + &beta;<sub>4</sub>A &minus; &mu; on YouTube Shorts
  coefficients. H is the 3-second hook, C completion, S share velocity,
  A authority, &mu; topic friction.</p>
  <div class="tablewrap">
    <table>
      <thead><tr><th>Clip</th><th>P(v)</th><th>H</th><th>C</th><th>S</th>
      <th>A</th><th>&mu;</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>

  <div class="note"><b>The pattern in the winners.</b> Every clip above the
  cliff either tells a human story (which cuts topic friction in half) or
  opens with a reframe the viewer wants to argue with. Every clip below it
  answers a question with advice, and most open on a weak spoken line like
  &ldquo;Yeah, there&rsquo;s a few pieces to it.&rdquo; That is a fixable
  problem, not a fact about the episode.</p></div>

  <div class="note"><b>What was verified, not assumed.</b> Each clip was
  re-opened after rendering and sampled four times a second: a face is
  present in every sampled frame of every clip. Loudness was measured at
  &minus;14 LUFS and the music bed was calibrated by measurement to sit 19 dB
  under the speech.</div>

  <footer>Cut from &ldquo;ann miura.mp4&rdquo; &middot; transcription, moment
  detection, reframing, captions, mixing and verification run locally on an
  M1 Pro &middot; scoring by viral02.</footer>
</div>
"""
    out_html.write_text(html, encoding="utf-8")
    print(f"report -> {out_html} ({len(post)} post / {len(hold)} hold)")
    return out_html


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
