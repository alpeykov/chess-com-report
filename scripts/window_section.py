"""Report section "Accuracy and mistakes by period": an interactive breakdown the reader filters in the page.

Window choices: the last day with games, the last 7 days (ending on the last game's day), or any
from–to range picked with two date inputs. For the chosen window the page shows: games, score
(wins, draws, losses), the player's average accuracy and the opponents', blunders / mistakes /
inaccuracies in total and per game, each next to the same figure for all games, and the list of
games in the window (newest first) with links to chess.com.

Every number comes from OUT/sf_games.json (accuracy and move classes per game, by sf_scan.py) and
OUT/games.json (end time, rating, by stats.py); the page only filters and averages them.

build(folder) -> section dict (id "accuracy-window"), or None when sf_games.json is missing.
"""
import json
import pathlib

LANGS = ["bg", "en", "fr"]


def T(bg, en, fr):
    return {"bg": bg, "en": en, "fr": fr}


LBL = {
    "bg": {"day": "1 ден", "week": "7 дни", "all": "Всички", "from": "от", "to": "до", "games": "партии", "score": "успеваемост",
           "acc": "точност", "acc_opp": "точност на противниците", "blunder": "гафове", "mistake": "грешки", "inaccuracy": "неточности",
           "per_game": "на партия", "all_games": "всички партии", "none": "Няма партии в този период.",
           "date": "Дата", "opp": "Противник", "col": "Цвят", "res": "Резултат", "white": "бели", "black": "черни",
           "win": "победа", "draw": "реми", "loss": "загуба", "wdl": "П–Р–З", "range": "Период"},
    "en": {"day": "1 day", "week": "7 days", "all": "All", "from": "from", "to": "to", "games": "games", "score": "score",
           "acc": "accuracy", "acc_opp": "opponents' accuracy", "blunder": "blunders", "mistake": "mistakes", "inaccuracy": "inaccuracies",
           "per_game": "per game", "all_games": "all games", "none": "No games in this period.",
           "date": "Date", "opp": "Opponent", "col": "Colour", "res": "Result", "white": "White", "black": "Black",
           "win": "win", "draw": "draw", "loss": "loss", "wdl": "W–D–L", "range": "Period"},
    "fr": {"day": "1 jour", "week": "7 jours", "all": "Toutes", "from": "du", "to": "au", "games": "parties", "score": "score",
           "acc": "précision", "acc_opp": "précision des adversaires", "blunder": "gaffes", "mistake": "erreurs", "inaccuracy": "imprécisions",
           "per_game": "par partie", "all_games": "toutes les parties", "none": "Aucune partie sur cette période.",
           "date": "Date", "opp": "Adversaire", "col": "Couleur", "res": "Résultat", "white": "Blancs", "black": "Noirs",
           "win": "victoire", "draw": "nulle", "loss": "défaite", "wdl": "V–N–D", "range": "Période"},
}

CSS = """<style>
.accwin .ctl{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}
.accwin .ctl button{background:var(--surface);color:inherit;border:1px solid var(--border);border-radius:8px;padding:6px 14px;cursor:pointer;font:inherit}
.accwin .ctl button.on{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset}
.accwin .ctl input[type=date]{background:var(--surface);color:inherit;border:1px solid var(--border);border-radius:8px;padding:5px 8px;font:inherit;color-scheme:dark light}
.accwin .tile .l .cmp{display:block;opacity:.7;font-size:12px;margin-top:2px}
.accwin .tile .v.up{color:#7ddcaa}.accwin .tile .v.down{color:#ff8a8a}
.accwin .glist{max-height:420px;overflow:auto}
</style>"""

JS = r"""<script>
(function(){
  if (window.__accwin) return; window.__accwin = true;
  function init(root){
    var D = JSON.parse(root.querySelector('script.accwin-data').textContent), L = D.labels, G = D.games;
    var from = root.querySelector('input[data-k=from]'), to = root.querySelector('input[data-k=to]');
    var out = root.querySelector('.accwin-out'), btns = root.querySelectorAll('.ctl button');
    var first = G[0].d, last = G[G.length - 1].d;
    from.min = to.min = first; from.max = to.max = last;
    function addDays(s, k){ var t = new Date(s + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + k); return t.toISOString().slice(0, 10); }
    function stats(gs){
      var n = gs.length, s = {n: n, w: 0, dr: 0, l: 0, acc: 0, acco: 0, na: 0, b: 0, m: 0, i: 0};
      gs.forEach(function(g){
        if (g.o === 'w') s.w++; else if (g.o === 'd') s.dr++; else s.l++;
        if (g.a != null){ s.acc += g.a; s.acco += g.ao; s.na++; }
        s.b += g.b; s.m += g.m; s.i += g.i;
      });
      s.score = n ? Math.round(100 * (s.w + .5 * s.dr) / n) : 0;
      s.acc = s.na ? Math.round(10 * s.acc / s.na) / 10 : null; s.acco = s.na ? Math.round(10 * s.acco / s.na) / 10 : null;
      return s;
    }
    var ALL = stats(G);
    function pg(x, n){ return n ? (Math.round(100 * x / n) / 100).toFixed(2) : '0'; }
    function tile(v, lab, cmp, cls){ return '<div class="tile"><div class="v' + (cls ? ' ' + cls : '') + '">' + v + '</div><div class="l">' + lab +
      (cmp ? '<span class="cmp">' + cmp + '</span>' : '') + '</div></div>'; }
    function cls(v, ref, higherBetter){ if (v == null || ref == null || v === ref) return ''; return (v > ref) === higherBetter ? 'up' : 'down'; }
    function esc(s){ return String(s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
    function fmt(s){ var p = s.split('-'); return +p[2] + '.' + p[1] + '.' + p[0]; }
    function show(a, b){
      from.value = a; to.value = b;
      var gs = G.filter(function(g){ return g.d >= a && g.d <= b; }), s = stats(gs), h = '';
      if (!gs.length){ out.innerHTML = '<p class="hint">' + L.none + '</p>'; return; }
      var al = L.all_games + ': ';
      h += '<div class="tiles">';
      h += tile(s.n, L.games + ' (' + fmt(a) + (a === b ? '' : ' – ' + fmt(b)) + ')', L.wdl + ' ' + s.w + '–' + s.dr + '–' + s.l);
      h += tile(s.score + '%', L.score, al + ALL.score + '%', cls(s.score, ALL.score, true));
      h += tile(s.acc == null ? '–' : s.acc + '%', L.acc, al + ALL.acc + '%', cls(s.acc, ALL.acc, true));
      h += tile(s.acco == null ? '–' : s.acco + '%', L.acc_opp, al + ALL.acco + '%');
      h += tile(pg(s.b, s.n), L.blunder + ' ' + L.per_game + ' (' + s.b + ')', al + pg(ALL.b, ALL.n), cls(+pg(s.b, s.n), +pg(ALL.b, ALL.n), false));
      h += tile(pg(s.m, s.n), L.mistake + ' ' + L.per_game + ' (' + s.m + ')', al + pg(ALL.m, ALL.n), cls(+pg(s.m, s.n), +pg(ALL.m, ALL.n), false));
      h += tile(pg(s.i, s.n), L.inaccuracy + ' ' + L.per_game + ' (' + s.i + ')', al + pg(ALL.i, ALL.n), cls(+pg(s.i, s.n), +pg(ALL.i, ALL.n), false));
      h += '</div><div class="scroll glist"><table><tr><th>' + L.date + '</th><th>' + L.opp + '</th><th>' + L.col + '</th><th>' + L.res +
           '</th><th class="num">' + L.acc + '</th><th class="num">' + L.blunder + '</th><th class="num">' + L.mistake + '</th><th class="num">' + L.inaccuracy + '</th></tr>';
      gs.slice().reverse().forEach(function(g){
        var res = g.o === 'w' ? L.win : g.o === 'd' ? L.draw : L.loss, tg = g.o === 'w' ? 'w' : g.o === 'd' ? 'n' : 'l';
        h += '<tr><td>' + fmt(g.d) + (g.t ? ' ' + g.t : '') + '</td><td><a href="' + esc(g.u) + '" target="_blank" rel="noopener">' + esc(g.op) + '</a></td><td>' +
             (g.c === 'w' ? L.white : L.black) + '</td><td><span class="tag ' + tg + '">' + res + '</span></td><td class="num">' + (g.a == null ? '–' : g.a + '%') +
             '</td><td class="num">' + g.b + '</td><td class="num">' + g.m + '</td><td class="num">' + g.i + '</td></tr>';
      });
      out.innerHTML = h + '</table></div>';
    }
    function on(k){ btns.forEach(function(x){ x.classList.toggle('on', x.dataset.k === k); }); }
    btns.forEach(function(x){ x.addEventListener('click', function(){
      var k = x.dataset.k; on(k);
      if (k === 'day') show(last, last); else if (k === 'week') show(addDays(last, -6), last); else show(first, last);
    }); });
    function custom(){ on(''); var a = from.value || first, b = to.value || last; if (a > b){ var t = a; a = b; b = t; } show(a, b); }
    from.addEventListener('change', custom); to.addEventListener('change', custom);
    on('week'); show(addDays(last, -6), last);
  }
  function go(){ document.querySelectorAll('.accwin').forEach(init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
})();
</script>"""


def build(folder):
    folder = pathlib.Path(folder)
    p = folder / "sf_games.json"
    if not p.exists():
        return None
    sf = json.loads(p.read_text(encoding="utf-8"))
    rows = {r["n"]: r for r in json.loads((folder / "games.json").read_text(encoding="utf-8"))}
    games = []
    for g in sorted(sf, key=lambda x: (rows.get(x["n"], {}).get("end") or x["date"], x["n"])):
        r = rows.get(g["n"], {})
        end = r.get("end") or ""
        cl = g.get("classes") or {}
        games.append({"d": g["date"].replace(".", "-"), "t": end[11:16] if len(end) >= 16 else "",
                      "c": "w" if g["color"] == "white" else "b", "o": {"win": "w", "draw": "d"}.get(g["outcome"], "l"),
                      "a": g.get("acc"), "ao": g.get("acc_opp"),
                      "b": cl.get("blunder", 0), "m": cl.get("mistake", 0), "i": cl.get("inaccuracy", 0),
                      "op": g.get("opp", ""), "u": g.get("link", "")})
    html = {}
    for lg in LANGS:
        L = LBL[lg]
        data = json.dumps({"labels": L, "games": games}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        intro = T("<p>Изберете период: последния ден с партии, последните 7 дни или свои дати. Числата под всяка плочка са за всички партии; "
                  "зелено значи по-добре от обичайното, червено – по-зле. Грешките са по прага на Stockfish: гаф – спад над 30%, грешка – над 20%, неточност – над 10%.</p>",
                  "<p>Pick a period: the last day with games, the last 7 days, or your own dates. The figure under each tile is for all games; "
                  "green means better than usual, red worse. Mistakes use Stockfish's thresholds: blunder – a drop over 30%, mistake – over 20%, inaccuracy – over 10%.</p>",
                  "<p>Choisissez une période : le dernier jour joué, les 7 derniers jours, ou vos propres dates. Le chiffre sous chaque case vaut pour toutes les parties ; "
                  "vert = mieux que d'habitude, rouge = moins bien. Seuils Stockfish : gaffe – chute de plus de 30 %, erreur – plus de 20 %, imprécision – plus de 10 %.</p>")[lg]
        html[lg] = (f'{CSS}<div class="accwin">{intro}<div class="ctl">'
                    f'<button type="button" data-k="day">{L["day"]}</button><button type="button" data-k="week">{L["week"]}</button>'
                    f'<button type="button" data-k="all">{L["all"]}</button>'
                    f'<span>{L["from"]}</span><input type="date" data-k="from"><span>{L["to"]}</span><input type="date" data-k="to"></div>'
                    f'<div class="accwin-out"></div><script type="application/json" class="accwin-data">{data}</script></div>{JS}')
    return {"id": "accuracy-window",
            "title": T("Точност и грешки по периоди", "Accuracy and mistakes by period", "Précision et erreurs par période"),
            "toc_title": T("Точност по периоди", "Accuracy by period", "Précision par période"),
            "html": html}
