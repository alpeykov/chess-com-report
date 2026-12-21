"""Download a player's games from the public chess.com API (no login needed).

usage: python fetch_games.py USERNAME --dir OUT [--months N] [--last-only] [--game ID]

Writes OUT/games.pgn (standard chess only, oldest first) and OUT/last.pgn (the most recent game).
--months N limits the download to the last N monthly archives (default: all).
--last-only fetches just the newest archive and writes only last.pgn (for a single-game analysis).
"""
import argparse
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "chess-com-report-skill/1.0"}


def get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                sys.exit(f"chess.com user not found: {url}")
            if e.code == 429 and attempt < 3:
                time.sleep(2 + attempt * 3)
                continue
            raise


def pgn_of(g):
    """The game's PGN, with its Link header set to the game's chess.com URL.

    chess.com started putting a UUID in the PGN's Link header (game/live/59d19552-...), while the API's "url"
    keeps the numeric id that the report uses for page names and links."""
    pgn = g["pgn"].strip()
    if g.get("url"):
        pgn = re.sub(r'\[Link "[^"]*"\]', lambda m: f'[Link "{g["url"]}"]', pgn, count=1)
    return pgn


TCN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?{~}(^)[_]@#$,./&-*++="


def tcn_moves(s):
    """Decode chess.com's TCN move list (two characters a move) into UCI strings."""
    sq = lambda i: "abcdefgh"[i % 8] + str(i // 8 + 1)
    out = []
    for k in range(0, len(s) - 1, 2):
        f, t = TCN.index(s[k]), TCN.index(s[k + 1])
        promo = ""
        if t > 63:
            promo = "qnrbkp"[(t - 64) // 3]
            t = f + (-8 if f < 16 else 8) + (t - 1) % 3 - 1
        out.append(sq(f) + sq(t) + promo)
    return out


def pgn_from_callback(game_id):
    """A live game's PGN from chess.com's game page data, for games the public API does not list yet.

    The monthly archives of api.chess.com can lag behind by many minutes; the game page's callback
    (www.chess.com/callback/live/game/ID) has the moves (TCN), the headers and the clock per move."""
    import chess, chess.pgn
    req = urllib.request.Request(f"https://www.chess.com/callback/live/game/{game_id}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        g = json.load(r)["game"]
    h = g["pgnHeaders"]
    board, game = chess.Board(), chess.pgn.Game()
    for k in ("Event", "Site", "Date", "White", "Black", "Result", "ECO", "WhiteElo", "BlackElo", "TimeControl", "Termination"):
        if k in h:
            game.headers[k] = str(h[k])
    end = re.match(r"(\d+):(\d+):(\d+)", str(h.get("EndTime", "")))
    if end:
        game.headers["EndTime"] = "%02d:%s:%s" % (int(end.group(1)), end.group(2), end.group(3))
    if g.get("endTime"):  # the API's PGNs carry UTC date and time; the report reads UTCDate
        import datetime
        t = datetime.datetime.fromtimestamp(int(g["endTime"]), datetime.timezone.utc)
        game.headers["UTCDate"] = game.headers["EndDate"] = t.strftime("%Y.%m.%d")
        game.headers["UTCTime"] = t.strftime("%H:%M:%S")
    else:
        game.headers["UTCDate"] = game.headers.get("Date", "????.??.??")
    game.headers["Link"] = f"https://www.chess.com/game/live/{game_id}"
    clocks = [int(x) for x in str(g.get("moveTimestamps") or "").split(",") if x.strip().isdigit()]
    node = game
    for i, u in enumerate(tcn_moves(g["moveList"])):
        node = node.add_variation(chess.Move.from_uci(u))
        if i < len(clocks):
            c = clocks[i] / 10
            node.comment = "[%%clk %d:%02d:%04.1f]" % (c // 3600, c % 3600 // 60, c % 60)
    return str(game)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--months", type=int, default=0)
    ap.add_argument("--last-only", action="store_true")
    ap.add_argument("--game", help="a live game id or URL: write last.pgn from the game page (when the API lags)")
    a = ap.parse_args()
    user = a.username.strip().lower()
    out = pathlib.Path(a.dir)
    out.mkdir(parents=True, exist_ok=True)
    if a.game:
        gid = re.search(r"(\d{6,})", a.game).group(1)
        pgn = pgn_from_callback(gid)
        (out / "last.pgn").write_text(pgn + "\n", encoding="utf-8")
        w, b = re.search(r'\[White "([^"]*)"', pgn).group(1), re.search(r'\[Black "([^"]*)"', pgn).group(1)
        print(f"Last game: {w} vs {b} https://www.chess.com/game/live/{gid}")
        return

    archives = get(f"https://api.chess.com/pub/player/{user}/games/archives")["archives"]
    if not archives:
        sys.exit("No games found for this user.")
    if a.last_only:
        archives = archives[-2:]  # the newest month may be empty right after the 1st
    elif a.months:
        archives = archives[-a.months:]

    games = []
    for url in archives:
        for g in get(url).get("games", []):
            if g.get("rules") == "chess" and g.get("pgn"):
                games.append(g)
        time.sleep(0.3)
    if not games:
        sys.exit("No standard chess games found.")
    games.sort(key=lambda g: g["end_time"])

    (out / "last.pgn").write_text(pgn_of(games[-1]) + "\n", encoding="utf-8")
    if not a.last_only:
        (out / "games.pgn").write_text("\n\n".join(pgn_of(g) for g in games) + "\n", encoding="utf-8")
        tc = {}
        for g in games:
            tc[g.get("time_class", "?")] = tc.get(g.get("time_class", "?"), 0) + 1
        print(f"{len(games)} games saved to {out / 'games.pgn'}; by time class: {tc}")
    last = games[-1]
    print(f"Last game: {last['white']['username']} vs {last['black']['username']} {last['url']}")


if __name__ == "__main__":
    main()
