"""Top-of-report cards, like the job search report: a row of compact cards with a window switch
(Today / 7 days / 30 days / All) at the top of the main report, under the contents.

"Today" is the last day with games (labelled "Today" when that is the reader's today, else its date);
7 and 30 days end on that day. For the chosen window the cards show: games, wins, draws, losses,
score, rating (main time class, start → end of the window, with the change), average accuracy,
blunders, missed mates, wins by mate, losses on time and average seconds per move.

Data: OUT/games.json (stats.py: date, result, how, rating, time class), OUT/sf_games.json
(sf_scan.py: accuracy, move classes, seconds per move) and OUT/flagged.json (scan.py: missed mates).

build(folder) -> {lang: html} or None when games.json is missing. Put it in the spec as "top_cards";
build_report.py shows it instead of the static "tiles".
"""
import json
import pathlib

LANGS = ["bg", "en", "fr"]

LBL = {
    "bg": {"today": "Днес", "day": "Последен ден", "d7": "7 дни", "d30": "30 дни", "all": "Всички",
           "games": "партии", "w": "победи", "d": "реми", "l": "загуби", "score": "успеваемост", "rating": "рейтинг",
           "acc": "точност", "blunders": "гафове", "missed": "пропуснати матове", "mates": "победи с мат",
           "timeouts": "загуби по време", "spent": "сек. на ход", "none": "Няма партии в този период.", "per": "на партия"},
    "en": {"today": "Today", "day": "Last day", "d7": "7 days", "d30": "30 days", "all": "All",
           "games": "games", "w": "wins", "d": "draws", "l": "losses", "score": "score", "rating": "rating",
           "acc": "accuracy", "blunders": "blunders", "missed": "missed mates", "mates": "wins by mate",
           "timeouts": "losses on time", "spent": "sec per move", "none": "No games in this period.", "per": "per game"},
    "fr": {"today": "Aujourd'hui", "day": "Dernier jour", "d7": "7 jours", "d30": "30 jours", "all": "Tout",
           "games": "parties", "w": "victoires", "d": "nulles", "l": "défaites", "score": "score", "rating": "classement",
           "acc": "précision", "blunders": "gaffes", "missed": "mats manqués", "mates": "victoires par mat",
           "timeouts": "pertes au temps", "spent": "s par coup", "none": "Aucune partie sur cette période.", "per": "par partie"},
}

CSS = """<style>
.topcards{margin:16px 0}
.topcards .tc-bar{display:flex;justify-content:flex-end;gap:4px;margin:0 0 8px}
.topcards .tc-bar button{font:600 13px var(--font);color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:5px 12px;cursor:pointer}
.topcards .tc-bar button.on{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset;color:var(--accent)}
.topcards .tc-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:8px}
.topcards .tc{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:10px 12px;min-height:74px}
.topcards .tc .v{font-size:24px;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1.15}
.topcards .tc .v small{font-size:13px;font-weight:700;margin-left:4px}
.topcards .tc .l{color:var(--muted);font-size:10.5px;text-transform:uppercase;letter-spacing:.06em;font-weight:600;margin-top:4px;line-height:1.3}
.topcards .tc.acc .v{color:var(--accent)}.topcards .tc.good .v,.topcards .up{color:#7ddcaa}.topcards .tc.bad .v,.topcards .down{color:#ff8a8a}
.topcards .tc.warn .v{color:#f4b860}
.topcards .tc-none{color:var(--muted);padding:10px 0}
</style>"""

JS = r"""<script>
(function(){
  if (window.__topcards) return; window.__topcards = true;
  function init(root){
    var D = JSON.parse(root.querySelector('script.tc-data').textContent), L = D.labels, G = D.games;
    var out = root.querySelector('.tc-row'), btns = root.querySelectorAll('.tc-bar button');
    var last = G[G.length - 1].d, first = G[0].d;
    var now = new Date(), today = now.getFullYear() + '-' + ('0' + (now.getMonth() + 1)).slice(-2) + '-' + ('0' + now.getDate()).slice(-2);
    function fmt(s){ var p = s.split('-'); return +p[2] + '.' + p[1] + '.'; }
    root.querySelector('button[data-k=day]').textContent = last === today ? L.today : L.day + ' (' + fmt(last) + ')';
    function addDays(s, k){ var t = new Date(s + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + k); return t.toISOString().slice(0, 10); }
    function card(v, lab, cls){ return '<div class="tc' + (cls ? ' ' + cls : '') + '"><div class="v">' + v + '</div><div class="l">' + lab + '</div></div>'; }
    function show(a){
      var idx = [], i;
      for (i = 0; i < G.length; i++) if (G[i].d >= a) idx.push(i);
      if (!idx.length){ out.innerHTML = '<div class="tc-none">' + L.none + '</div>'; return; }
      var s = {n: 0, w: 0, dr: 0, l: 0, acc: 0, na: 0, b: 0, mm: 0, mt: 0, to: 0, sp: 0, ns: 0}, r0 = null, r1 = null;
      idx.forEach(function(k){
        var g = G[k]; s.n++;
        if (g.o === 'w') s.w++; else if (g.o === 'd') s.dr++; else s.l++;
        if (g.a != null){ s.acc += g.a; s.na++; }
        s.b += g.b; s.mm += g.mm;
        if (g.o === 'w' && g.h === 'checkmate') s.mt++;
        if (g.o === 'l' && g.h === 'time') s.to++;
        if (g.s != null){ s.sp += g.s; s.ns++; }
        if (g.r != null){ if (r0 == null) r0 = g.r; r1 = g.r; }
      });
      var nxt = null;  // rating after the window = the next main-class game's rating, else the current rating
      for (i = idx[idx.length - 1] + 1; i < G.length; i++) if (G[i].r != null){ nxt = G[i].r; break; }
      if (nxt == null) nxt = D.now != null ? D.now : r1;
      var score = Math.round(100 * (s.w + .5 * s.dr) / s.n), dr = (r0 != null && nxt != null) ? nxt - r0 : null;
      var h = '';
      h += card(s.n, L.games, 'acc');
      h += card(s.w, L.w, 'good');
      h += card(s.dr, L.d, '');
      h += card(s.l, L.l, 'bad');
      h += card(score + '%', L.score, score >= 50 ? 'good' : 'bad');
      h += card((nxt == null ? '–' : nxt) + (!dr ? '' : '<small class="' + (dr > 0 ? 'up' : dr < 0 ? 'down' : '') + '">' + (dr > 0 ? '+' : '') + dr + '</small>'), L.rating, '');
      h += card(s.na ? (Math.round(10 * s.acc / s.na) / 10) + '%' : '–', L.acc, '');
      h += card(s.b, L.blunders + ' (' + (s.b / s.n).toFixed(1) + ' ' + L.per + ')', s.b ? 'warn' : '');
      h += card(s.mm, L.missed, s.mm ? 'warn' : '');
      h += card(s.mt, L.mates, '');
      h += card(s.to, L.timeouts, s.to ? 'bad' : '');
      h += card(s.ns ? (s.sp / s.ns).toFixed(1) : '–', L.spent, '');
      out.innerHTML = h;
    }
    function pick(k){
      btns.forEach(function(x){ x.classList.toggle('on', x.dataset.k === k); });
      show(k === 'day' ? last : k === 'd7' ? addDays(last, -6) : k === 'd30' ? addDays(last, -29) : first);
    }
    btns.forEach(function(x){ x.addEventListener('click', function(){ pick(x.dataset.k); }); });
    pick('day');
  }
  function go(){ document.querySelectorAll('.topcards').forEach(init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
})();
</script>"""


def build(folder):
    folder = pathlib.Path(folder)
    gp = folder / "games.json"
    if not gp.exists():
        return None
    rows = json.loads(gp.read_text(encoding="utf-8"))
    summ = json.loads((folder / "summary.json").read_text(encoding="utf-8")) if (folder / "summary.json").exists() else {}
    main_tc = summ.get("main_time_class")
    sf = {}
    if (folder / "sf_games.json").exists():
        sf = {g["n"]: g for g in json.loads((folder / "sf_games.json").read_text(encoding="utf-8"))}
    missed = {}
    if (folder / "flagged.json").exists():
        for f in json.loads((folder / "flagged.json").read_text(encoding="utf-8")):
            if f.get("mine") and f.get("kind") == "missed_mate":
                missed[f["game"]] = missed.get(f["game"], 0) + 1
    games = []
    for r in sorted(rows, key=lambda x: (x.get("end") or x["date"], x["n"])):
        g = sf.get(r["n"], {})
        cl = g.get("classes") or {}
        games.append({"d": r["date"].replace(".", "-"), "o": {"win": "w", "draw": "d"}.get(r["outcome"], "l"), "h": r.get("how", ""),
                      "r": r.get("my_elo") if (not main_tc or r.get("time_class") == main_tc) else None,
                      "a": g.get("acc"), "b": cl.get("blunder", 0), "mm": missed.get(r["n"], 0), "s": g.get("avg_spent")})
    now = (summ.get("rating") or {}).get("now")
    html = {}
    for lg in LANGS:
        L = LBL[lg]
        data = json.dumps({"labels": L, "games": games, "now": now}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        html[lg] = (f'{CSS}<div class="topcards"><div class="tc-bar">'
                    f'<button type="button" data-k="day">{L["day"]}</button><button type="button" data-k="d7">{L["d7"]}</button>'
                    f'<button type="button" data-k="d30">{L["d30"]}</button><button type="button" data-k="all">{L["all"]}</button></div>'
                    f'<div class="tc-row"></div><script type="application/json" class="tc-data">{data}</script></div>{JS}')
    return html
