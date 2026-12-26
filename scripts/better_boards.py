"""A board under every mistake of the key-moment table: the better move with arrows and Stockfish's line after it.

    python better_boards.py FOLDER [FOLDER ...]   compute the lines for archived games (game_analysis/<game>/)

    ensure(folder)                  write FOLDER/better_lines.json (only rows that are missing or changed are analysed)
    add_to_spec(spec, folder, pgn)  put a step-through board into each row that has a better move and no puzzle board yet

A row gets a board when its "better" move differs from the played one, for the player's and the opponent's mistakes.
Rows with a puzzle (last_game_section.py) keep it: the puzzle shows the same arrows and line once it is solved.
First frame: red = the move played, green = the better move. Every later frame has an arrow for the next move of the
line (green = the side that had the better move, yellow = the other side).
"""
import argparse
import json
import os
import pathlib
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import chess
import chess.engine
import chess.pgn

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sf_engine import find_stockfish, open_engine, win_pct  # noqa: E402

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
PLIES = 8  # half-moves shown, the better move included
EXTRA = 4  # at most this many more, so the line does not stop in the middle of an exchange
SECONDS = 0.8
ROW = re.compile(r'<tr class="mv-row">(?:(?!</tr>).)*?\{\{GOTO:game:(\d+):[^}]*\}\}(?P<cells>(?:(?!</tr>).)*)</tr>'
                 r'<tr class="mv-exp"><td colspan="5">(?:(?!</td></tr>).)*</td></tr>', re.S)
TX = {
    "title": dict(bg="Ход {n} · по-добрият ход и развитието", en="Move {n} · the better move and what follows",
                  fr="Coup {n} · le meilleur coup et la suite"),
    "start": dict(bg="Червено: изиграният ход {played}. Зелено: по-добрият ход {better}. Натиснете &#9654;, за да видите развитието според Stockfish.",
                  en="Red: the move played, {played}. Green: the better move, {better}. Press &#9654; to see what follows according to Stockfish.",
                  fr="Rouge : le coup joué, {played}. Vert : le meilleur coup, {better}. Appuyez sur &#9654; pour voir la suite selon Stockfish."),
    "line": dict(bg="По-добре: {line}. Шанс за вас: {good}% вместо {bad}% след {played}.",
                 en="Better: {line}. Your chances: {good}% instead of {bad}% after {played}.",
                 fr="Mieux : {line}. Vos chances : {good} % au lieu de {bad} % après {played}."),
    "same": dict(bg="По-добре: {line}.", en="Better: {line}.", fr="Mieux : {line}."),  # equal chances say nothing
    "end": dict(bg="Край на варианта: {mat}.", en="End of the line: {mat}.", fr="Fin de la suite : {mat}."),
    "mate": dict(bg="Мат.", en="Mate.", fr="Mat."),
    "even": dict(bg="фигурите са равни", en="material is equal", fr="matériel égal"),
    "up": dict(bg="имате {k} повече", en="you are {k} up", fr="vous avez {k} de plus"),
    "down": dict(bg="имате {k} по-малко", en="you are {k} down", fr="vous avez {k} de moins"),
    "points": dict(bg=("точка", "точки"), en=("point", "points"), fr=("point", "points")),
}


def _sans(pgn):
    g = chess.pgn.read_game(open(pgn, encoding="utf-8"))
    b, out = g.board(), []
    for m in g.mainline_moves():
        out.append(b.san(m))
        b.push(m)
    return out, g.headers


def _board(sans):
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b


def _parse(board, text):
    try:
        return board.parse_san(re.sub(r"[!?]+$", "", re.sub(r"^\d+\.+", "", text.strip())))
    except ValueError:
        return None


def rows(html, sans):
    """[(ply, better move in SAN)] for the rows of the key-moment table that name a better move."""
    out, seen = [], set()
    for m in ROW.finditer(html):
        ply = int(m.group(1))
        codes = re.findall(r"<code>([^<]*)</code>", m.group("cells"))
        if ply in seen or ply >= len(sans) or len(codes) < 2:
            continue
        b = _board(sans[:ply])
        mv = _parse(b, codes[1])
        if mv is None or b.san(mv) == sans[ply]:
            continue
        seen.add(ply)
        out.append((ply, b.san(mv)))
    return out


def _with_puzzle(spec):
    vs = dict(spec.get("viewers") or {}, **((spec.get("game_analysis") or {}).get("extra_viewers") or {}))
    return {v.get("from_ply") for v in vs.values() if v.get("puzzle")}


def _html(spec):
    h = (spec.get("game_analysis") or {}).get("html")
    return h if isinstance(h, dict) else {}


def ensure(folder, seconds=SECONDS, jobs=None):
    """Compute the missing lines of one archived game; returns how many rows were analysed."""
    folder = pathlib.Path(folder)
    spec = json.loads((folder / "analysis_spec.json").read_text(encoding="utf-8"))
    html = next(iter(_html(spec).values()), "")
    sans, _ = _sans(folder / "game.pgn")
    path = folder / "better_lines.json"
    have = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    skip, want, out = _with_puzzle(spec), [], {}
    for ply, san in rows(html, sans):
        if ply in skip:
            continue
        old = have.get(str(ply))
        if old and old["line"][0] == san:
            out[str(ply)] = old
        else:
            want.append((ply, san))
    if want:
        local, engines, lock, sf = threading.local(), [], threading.Lock(), find_stockfish()

        def eng():
            if not hasattr(local, "e"):
                local.e = open_engine(sf, threads=1, hash_mb=64)
                with lock:
                    engines.append(local.e)
            return local.e

        def white_wp(info):
            s = info["score"].white()
            return round(win_pct(mate=s.mate()) if s.is_mate() else win_pct(cp=s.score()), 1)

        def work(job):
            ply, san = job
            b = _board(sans[:ply])
            played = b.copy()
            played.push_san(sans[ply])
            bad = None if played.is_game_over() else white_wp(eng().analyse(played, chess.engine.Limit(time=seconds)))
            b.push_san(san)
            line, good, noisy = [san], None, 0
            # a short line is continued from its last position; a line goes on until two moves in a row are quiet (no capture, no check)
            while not b.is_game_over() and (len(line) < PLIES or (noisy and len(line) < PLIES + EXTRA)):
                info = eng().analyse(b, chess.engine.Limit(time=seconds))
                good = white_wp(info) if good is None else good
                pv = info.get("pv", [])
                if not pv:
                    break
                for m in pv:
                    if len(line) >= PLIES + EXTRA or (len(line) >= PLIES and not noisy):
                        break
                    noisy = 2 if b.is_capture(m) or b.gives_check(m) else max(0, noisy - 1)
                    line.append(b.san(m))
                    b.push(m)
            if good is None:  # the better move ends the game
                good = 50.0 if not b.is_checkmate() else (100.0 if b.turn == chess.BLACK else 0.0)
            return ply, {"line": line, "good": good, "bad": good if bad is None else bad}

        try:
            with ThreadPoolExecutor(jobs or max(1, min(6, (os.cpu_count() or 2) // 2))) as ex:
                for ply, r in ex.map(work, want):
                    out[str(ply)] = r
        finally:
            for e in engines:
                e.quit()
    if want or set(out) != set(have) or not path.exists():
        path.write_text(json.dumps(dict(sorted(out.items(), key=lambda x: int(x[0]))), ensure_ascii=False, indent=1), encoding="utf-8")
    return len(want)


def _num(ply, san):
    return f"{ply // 2 + 1}.{san}" if ply % 2 == 0 else f"{ply // 2 + 1}...{san}"


def _arrow(board, move, colour):
    return [chess.square_name(move.from_square), chess.square_name(move.to_square), colour]


def _material(board, me, lg):
    s = sum(VAL.get(p.piece_type, 0) * (1 if p.color == me else -1) for p in board.piece_map().values())
    return TX["even"][lg] if not s else TX["up" if s > 0 else "down"][lg].format(k=f'{abs(s)} {TX["points"][lg][abs(s) != 1]}')


def viewer(sans, ply, r, me, sf_moves):
    """One step-through board: the decision position with both arrows, then Stockfish's line."""
    line = r["line"]
    b = _board(sans[:ply])
    arrows = {str(ply): [_arrow(b, b.parse_san(sans[ply]), "red"), _arrow(b, b.parse_san(line[0]), "green")]}
    side = b.turn
    for i, s in enumerate(line):
        if i:
            arrows[str(ply + i)] = [_arrow(b, b.parse_san(s), "green" if b.turn == side else "yellow")]
        b.push_san(s)
    pov = lambda w: w if me == chess.WHITE else 100 - w
    good, bad = pov(r["good"]), pov(r["bad"])
    # the table's text uses sf_last.json: show the same numbers when they agree with this check
    m = sf_moves.get(ply)
    if m and m.get("before") is not None and m.get("after") is not None:
        mine = lambda v: v if m.get("mine") else 100 - v
        if abs(mine(m["before"]) - good) <= 8:
            good = mine(m["before"])
        if abs(mine(m["after"]) - bad) <= 8:
            bad = mine(m["after"])
    text = " ".join(_num(ply + i, s) if i == 0 or (ply + i) % 2 == 0 else s for i, s in enumerate(line))
    played, better, end = _num(ply, sans[ply]), _num(ply, line[0]), ply + len(line)
    fill = lambda k: {lg: TX[k][lg].format(played=played, better=better, line=text, good=round(good), bad=round(bad)) for lg in TX[k]}
    last = {lg: (TX["mate"][lg] if b.is_checkmate() else TX["end"][lg].format(mat=_material(b, me, lg))) for lg in TX["end"]}
    notes = {str(ply): fill("start"), str(ply + 1): fill("line" if round(good) != round(bad) else "same")}
    notes[str(end)] = {lg: f"{notes[str(end)][lg]} {last[lg]}" if str(end) in notes else last[lg] for lg in last}
    n = f"{ply // 2 + 1}" + ("." if ply % 2 == 0 else "...")
    return {"moves": " ".join(sans[:ply] + line), "orientation": "white" if me == chess.WHITE else "black", "from_ply": ply,
            "title": {lg: TX["title"][lg].format(n=n) for lg in TX["title"]}, "notes": notes, "arrows": arrows}


def add_to_spec(spec, folder, pgn):
    folder = pathlib.Path(folder)
    path = folder / "better_lines.json"
    ga = spec.get("game_analysis") or {}
    if not path.exists() or not isinstance(ga.get("html"), dict):
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    sf = json.loads((folder / "sf_last.json").read_text(encoding="utf-8")) if (folder / "sf_last.json").exists() else {}
    sf_moves = {m["ply"]: m for m in sf.get("moves", [])}
    sans, _ = _sans(pgn)
    me = chess.BLACK if (ga.get("viewer") or {}).get("orientation") == "black" else chess.WHITE
    skip, viewers = _with_puzzle(spec), {}
    for lg, text in list(ga["html"].items()):
        better = dict(rows(text, sans))
        done = set()

        def put(m):
            ply = int(m.group(1))
            r = data.get(str(ply))
            if not r or ply in skip or ply in done or better.get(ply) != r["line"][0]:
                return m.group(0)
            done.add(ply)
            viewers.setdefault(f"bb{ply}", viewer(sans, ply, r, me, sf_moves))
            return m.group(0)[:-len("</td></tr>")] + f'<div class="pz-row">{{{{V:bb{ply}}}}}</div></td></tr>'

        ga["html"][lg] = ROW.sub(put, text)
    if viewers:
        spec["viewers"] = dict(spec.get("viewers") or {}, **viewers)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--seconds", type=float, default=SECONDS)
    a = ap.parse_args()
    for f in a.folders:
        print(f"better_lines.json: {ensure(f, a.seconds)} rows analysed in {pathlib.Path(f).name}")


if __name__ == "__main__":
    main()
