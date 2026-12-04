#!/usr/bin/env python3
"""Builds README.md and the Neovim-style animated SVGs in assets/ from ../bio.toml.

Run:  python3 assets/generate.py      (Python 3.11+, no packages needed)
assets/stats.svg is only rebuilt when GITHUB_TOKEN is set (the GitHub Action sets it);
otherwise the existing file is kept.
"""
import json
import os
import re
import sys
import tomllib
import urllib.request
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
ROOT = ASSETS.parent

# ── palette: Tokyo Night (Omarchy's default theme) ─────────────────────────
BG, BG_DARK, BLACK, BG_HL = "#1a1b26", "#16161e", "#15161e", "#292e42"
GUTTER, COMMENT, FG_DARK, FG = "#3b4261", "#565f89", "#a9b1d6", "#c0caf5"
BLUE, CYAN, MAGENTA, ORANGE = "#7aa2f7", "#7dcfff", "#bb9af7", "#ff9e64"
YELLOW, GREEN, GREEN1, RED = "#e0af68", "#9ece6a", "#73daca", "#f7768e"
SHADOW, FLOAT, EDGE = "#394b70", "#27a1b9", "#2f3549"
BLOCKS = ["#414868", RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN, FG_DARK]
LEVELS = {"NONE": BG_HL, "FIRST_QUARTILE": "#425139", "SECOND_QUARTILE": "#637e4b",
          "THIRD_QUARTILE": "#84aa5c", "FOURTH_QUARTILE": GREEN}
MODES = {"NORMAL": BLUE, "COMMAND": YELLOW, "TERMINAL": GREEN1}
FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,'Liberation Mono',Menlo,monospace"
PIDS = [1337, 2024, 4096, 8080, 3000, 5432, 6379, 9000]          # decorative `ps` columns
CPUS = ["87.5", "64.0", "42.0", "33.3", "21.7", "12.5", "8.0", "4.2"]
MONTHS = "Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des".split()

# ── layout ─────────────────────────────────────────────────────────────────
W = 860                      # every big image shares this width so they scale alike
FS, LH = 14, 20
CW = FS * 0.6                # monospace advance; textLength pins every line to it
TAB_H, SL_H, CMD_H = 26, 22, 24   # bufferline, lualine, command line
SBW = 226                    # neo-tree sidebar width
CHAR, THINK, AFTER, LINE, GAP, LOAD = 0.055, 0.45, 0.3, 0.045, 0.5, 1.1

CSS = (f"text{{font-family:{FONT};font-size:{FS}px;white-space:pre}}"
       ".ln{animation:show .06s linear both}.cv{opacity:0}.bar{transform-box:fill-box;transform-origin:left}"
       ".blink{animation:blink 1.05s steps(1) infinite}.pulse{animation:pulse 1.8s ease-in-out infinite}"
       "@keyframes show{from{opacity:0}}@keyframes on{from{opacity:0}}@keyframes off{from,to{opacity:0}}"
       "@keyframes typing{from{opacity:1;transform:none}to{opacity:1;transform:translateX(var(--w))}}"
       "@keyframes grow{from{transform:scaleX(0)}}@keyframes blink{50%{opacity:0}}@keyframes pulse{50%{fill-opacity:.25}}")
REDUCED = "@media (prefers-reduced-motion:reduce){*{animation:none!important}.alt{display:none}}"

# 5x7 pixel font for the dashboard header ('#' = filled)
PIXEL = {k: v.split() for k, v in {
    "A": ".###. #...# #...# ##### #...# #...# #...#", "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.", "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####", "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .####", "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.", "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#", "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#", "N": "#...# #...# ##..# #.#.# #..## #...# #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.", "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#", "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".#### #.... #.... .###. ....# ....# ####.", "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.", "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# #.#.# .#.#.", "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..", "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.", "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####", "3": "##### ...#. ..#.. ...#. ....# #...# .###.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.", "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": "..##. .#... #.... ####. #...# #...# .###.", "7": "##### ....# ...#. ..#.. .#... .#... .#...",
    "8": ".###. #...# #...# .###. #...# #...# .###.", "9": ".###. #...# #...# .#### ....# ...#. .##..",
    "-": ".... .... .... #### .... .... ....", ".": ".. .. .. .. .. ## ##",
    "_": "..... ..... ..... ..... ..... ..... #####", "!": "# # # # # . #",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..", " ": "... ... ... ... ... ... ...",
}.items()}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


# ── primitives ─────────────────────────────────────────────────────────────
def tspan(text, color, style=""):
    a = f' fill="{color}"'
    if "b" in style:
        a += ' font-weight="700"'
    if "i" in style:
        a += ' font-style="italic"'
    if "p" in style:
        a += ' class="pulse"'
    return f"<tspan{a}>{escape(text, quote=False)}</tspan>"


def text(x, y, segs, cw=CW, cls=None, limit=W - 12):
    n = sum(len(s[0]) for s in segs)
    line = "".join(s[0] for s in segs)
    check(x + n * cw <= limit, f"baris terlalu panjang, pendekkan: {line.strip()!r}")
    c = f' class="{cls}"' if cls else ""
    return f'<text{c} x="{x:g}" y="{y:g}" textLength="{n * cw:g}" lengthAdjust="spacing">{"".join(tspan(*s) for s in segs)}</text>'


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}"{extra}/>'


def tri(x, y, fill, left=False):
    """Powerline arrow, SL_H tall, pointing right (or left) from x."""
    d = -11 if left else 11
    return f'<polygon points="{x:g},{y:g} {x + d:g},{y + SL_H / 2:g} {x:g},{y + SL_H:g}" fill="{fill}"/>'


def highlight(cmd):
    """zsh-syntax-highlighting look: command green, strings yellow, flags cyan."""
    segs, expect_cmd = [], True
    for tok in re.findall(r'"[^"]*"|\s+|[^\s"]+', cmd):
        if tok.isspace():
            color = FG
        elif tok == "|":
            color, expect_cmd = FG, True
        elif expect_cmd:
            color, expect_cmd = GREEN, False
        elif tok.startswith('"'):
            color = YELLOW
        elif tok.startswith("-"):
            color = CYAN
        else:
            color = FG
        segs.append((tok, color))
    return segs


def cursor_mask(x, y, n, anim, bg=BG):
    # A cursor block plus a background-coloured mask, slid right one character per step:
    # what the mask uncovers looks typed. Hidden by default so reduced-motion shows the full text.
    return (f'<g class="cv" style="--w:{n * CW:g}px;animation:{anim}">'
            f'<rect x="{x:g}" y="{y - 12:g}" width="{CW:g}" height="15" fill="{FG}"/>'
            f'<rect x="{x + CW:g}" y="{y - 15:g}" width="{max(n - 1, 0) * CW:g}" height="20" fill="{bg}"/></g>')


def show(t, inner):
    return f'<g class="ln" style="animation-delay:{t:.2f}s">{inner}</g>'


def during(a=None, b=None, alt=False):
    """Attributes that make a <g> visible from time a until time b (either may be open)."""
    anims = ([f"on .01s {a:.2f}s both"] if a is not None else []) + ([f"off .01s {b:.2f}s forwards"] if b is not None else [])
    return (' class="alt"' if alt else "") + (f' style="animation:{",".join(anims)}"' if anims else "")


def svg(w, h, title, css, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'xml:space="preserve" role="img"><title>{escape(title)}</title><style>{css}</style>{body}</svg>\n')


# ── neovim chrome ──────────────────────────────────────────────────────────
def frame(h, title, body, css=""):
    return svg(W, h, title, CSS + css + REDUCED,
               f'<defs><clipPath id="r"><rect width="{W}" height="{h}" rx="8"/></clipPath></defs>'
               f'<g clip-path="url(#r)">{rect(0, 0, W, h, BG)}{body}</g>'
               f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="7.5" fill="none" stroke="{EDGE}"/>')


def tabline(tabs, offset=None):
    """bufferline.nvim: optional sidebar title, then buffers as (name, active, modified)."""
    out, x, ty = [rect(0, 0, W, TAB_H, BLACK)], 0, 17
    if offset:
        out.append(rect(0, 0, SBW, TAB_H, BG_DARK) + text(CW, ty, [(offset, BLUE, "b")]))
        x = SBW + 1
    for name, active, modified in tabs:
        w = (len(name) + 6) * CW
        out.append(rect(x, 0, w, TAB_H, BG if active else BG_DARK))
        if active:
            out.append(text(x, ty, [("▎", BLUE)]))
        out.append(text(x + 2 * CW, ty, [(name, FG if active else COMMENT, "b" if active else "")]))
        out.append(text(x + w - 2 * CW, ty, [("●", ORANGE) if modified else ("×", COMMENT)]))
        x += w + 1
    return "".join(out)


def statusline(y, layers, branch, name, ft, progress, pos):
    """lualine: [mode]>[branch]> name ......... ft <[progress]<[pos].
    layers = [(mode, attrs)]: stacked mode blocks, the animation in attrs decides which one shows."""
    ty, mw = y + 15.5, 10 * CW
    bw, pw, aw = (len(branch) + 2) * CW, (len(progress) + 2) * CW, (len(pos) + 2) * CW
    cx, rb = mw + 11 + bw, W - aw - 11 - pw
    out = [rect(0, y, W, SL_H, BG_DARK),
           rect(mw, y, 11 + bw, SL_H, GUTTER), text(mw + 11 + CW, ty, [(branch, BLUE)]), tri(cx, y, GUTTER),
           text(cx + 11 + CW, ty, [(name, FG_DARK)]), text(rb - 11 - (len(ft) + 1) * CW, ty, [(ft, FG_DARK)]),
           rect(rb, y, W - aw - rb, SL_H, GUTTER), tri(rb, y, GUTTER, left=True), text(rb + CW, ty, [(progress, BLUE)])]
    for mode, attrs in layers:
        col = MODES[mode]
        out.append(f"<g{attrs}>" + rect(0, y, mw, SL_H, col) + text((mw - len(mode) * CW) / 2, ty, [(mode, BLACK, "b")])
                   + tri(mw, y, col) + rect(W - aw, y, aw, SL_H, col) + tri(W - aw, y, col, left=True)
                   + text(W - aw + CW, ty, [(pos, BLACK, "b")], limit=W) + "</g>")
    return "".join(out)


def cmdline(y, segs, start, enter):
    """Types an ex command in the command line from `start`; Enter at `enter` clears it."""
    base, n = y + 17, sum(len(s[0]) for s in segs)
    anim = f"typing {n * CHAR:.2f}s steps({n}) {start + CHAR:.2f}s both,off .01s {enter:.2f}s forwards"
    return f"<g{during(start, enter, alt=True)}>" + text(10, base, segs) + cursor_mask(10, base, n, anim) + "</g>"


# ── terminal buffer (the profile session) ──────────────────────────────────
def ps(user, pid, cpu, cmd, dim=False):
    name, _, args = cmd.partition(" ")
    cols = [(f"{user:<{len(user) + 1}}", BLUE), (f"{pid:>5}  ", MAGENTA), (f"{cpu:>4}  ", YELLOW),
            (name, FG, "b"), (" " + args if args else "", COMMENT)]
    return [(s[0], COMMENT) for s in cols] if dim else cols


def session(c):
    user, username, t = c["profil"]["user"], c["profil"]["username"], c["terminal"]
    steps = [
        ("cmd", "guest", f"ssh {username.lower()}@github.com"),
        ("load", f"Connecting to {username}"),
        ("out", [("Access granted. ", GREEN, "b"), (t["sambutan"], FG)]),
        ("cmd", user, "neofetch"),
        ("neofetch",),
    ]
    if t["proyek"]:
        steps.append(("cmd", user, "ps aux | grep ngoding"))
        steps.append(("out", [(f"{'USER':<{len(user) + 1}}{'PID':>5}  {'%CPU':>4}  COMMAND", COMMENT, "b")]))
        steps += [("out", ps(user, PIDS[i % len(PIDS)], CPUS[i % len(CPUS)], p)) for i, p in enumerate(t["proyek"])]
        steps.append(("out", ps(user, 404, "0.1", "grep --color=auto ngoding", dim=True)))
    if t["skills"]:
        steps.append(("cmd", user, "ls ./skills"))
        steps.append(("out", [seg for s in t["skills"] for seg in ((s + "/", BLUE, "b"), ("  ", FG))]))
    if t["fortune"]:
        steps.append(("cmd", user, "fortune"))
        steps.append(("out", [(t["fortune"], YELLOW, "i")]))
    return steps + [("end", user)]


def term_lines(c, steps, x0, y, t):
    """Renders a shell session from baseline y at time t; returns (elements, next baseline, end time)."""
    host = c["profil"]["username"].lower()
    art = c["terminal"]["ascii"].splitlines()
    els = []
    for i, (kind, *args) in enumerate(steps):
        if kind in ("cmd", "end"):
            if i:
                y, t = y + LH, t + GAP
            who = args[0]
            top = [("┌──(", BLUE), (f"{who}㉿github", YELLOW if who == "guest" else MAGENTA, "b"),
                   (")-[", BLUE), ("~", FG, "b"), ("]", BLUE)]
            els.append(show(t, text(x0, y, top)))
            y += LH
            xs = x0 + 4 * CW
            body = text(x0, y, [("└─", BLUE), ("$", BLUE, "b")])
            if kind == "end":
                els.append(show(t, body + rect(xs, y - 12, CW, 15, FG, ' class="blink"')))
            else:
                cmd = args[1]
                start = t + THINK
                end = start + len(cmd) * CHAR + AFTER
                anim = f"typing {len(cmd) * CHAR:.2f}s steps({len(cmd)}) {start:.2f}s both,off .01s {end:.2f}s forwards"
                els.append(show(t, body + text(xs, y, highlight(cmd)) + cursor_mask(xs, y, len(cmd), anim)))
                t = end
            y += LH
        elif kind == "out":
            els.append(show(t, text(x0, y, args[0])))
            y, t = y + LH, t + LINE
        elif kind == "load":
            label = args[0] + "  "
            bx, bw, s = x0 + (len(label) + 1) * CW, 24 * CW, t + 0.15
            inner = (text(x0, y, [(label, FG), ("[", COMMENT)])
                     + rect(bx + 1, y - 10, bw - 2, 11, BLUE, f' class="bar" style="animation:grow {LOAD}s steps(24) {s:.2f}s both"')
                     + text(bx + bw, y, [("]", COMMENT)])
                     + show(s + LOAD, text(bx + bw + 2 * CW, y, [("100%", GREEN, "b")])))
            els.append(show(t, inner))
            y, t = y + LH, s + LOAD + 0.25
        elif kind == "neofetch":
            fields = c["neofetch"]
            kw = max(map(len, fields), default=0) + 2
            info = [[(host, BLUE, "b"), ("@", FG), ("github", BLUE, "b")], [("-" * (len(host) + 7), COMMENT)]]
            for k, v in fields.items():
                val = [("● ", GREEN, "p"), (v[1:].strip(), FG)] if v.startswith("●") else [(v, FG)]
                info.append([(f"{k + ':':<{kw}}", BLUE, "b")] + val)
            info += [[], "colors"]
            off, ix = (len(info) - len(art)) // 2, x0 + (max(map(len, art), default=0) + 5) * CW
            for r, row in enumerate(info):
                inner = text(x0, y, [(art[r - off], FG, "b")]) if 0 <= r - off < len(art) else ""
                if row == "colors":
                    inner += "".join(rect(ix + k * 3 * CW, y - 13, 3 * CW, 16, b) for k, b in enumerate(BLOCKS))
                elif row:
                    inner += text(ix, y, row)
                if inner:
                    els.append(show(t, inner))
                y, t = y + LH, t + LINE
    return els, y, t


def neotree(c):
    """neo-tree rows built from bio.toml: projects as files, skills as folders."""
    t, room = c["terminal"], int(SBW / CW) - 2
    fit = lambda s, indent: s if len(s) <= room - indent else s[:room - indent - 1] + "…"
    rows = [[(fit(f"~/{c['profil']['username'].lower()}", 0), FG_DARK, "b")]]
    for folder, items, is_dir in [("proyek", [p.split()[0] for p in t["proyek"]], False), ("skills", t["skills"], True)]:
        if not items:
            continue
        rows.append([("▾ ", COMMENT), (folder, BLUE, "b")])
        for k, item in enumerate(items):
            mark = "└ " if k == len(items) - 1 else "│ "
            rows.append([("  " + mark, GUTTER)] + ([("▸ ", COMMENT), (fit(item, 6), BLUE)] if is_dir else [(fit(item, 4), FG)]))
    return rows + [[("  README.md", FG)], [("  bio.toml", FG), ("  M", YELLOW)]]


def nvim_terminal(c):
    start = 0.5
    enter = start + 10 * CHAR + 0.35                      # ":terminal" + Enter
    els, y, _ = term_lines(c, session(c), SBW + 15, TAB_H + 24, enter + 0.25)
    tree = neotree(c)
    sl_y = max(y - LH + 14, TAB_H + 24 + (len(tree) - 1) * LH + 14)
    lines = (y - TAB_H - 24) // LH
    H = sl_y + SL_H + CMD_H
    body = (rect(0, TAB_H, SBW, sl_y - TAB_H, BG_DARK) + rect(SBW, TAB_H, 1, sl_y - TAB_H, BLACK)
            + "".join(text(CW, TAB_H + 24 + i * LH, row) for i, row in enumerate(tree))
            + "".join(els)
            + tabline([("zsh", True, False), ("README.md", False, False), ("bio.toml", False, True)], "Neo-tree")
            + statusline(sl_y, [("NORMAL", ""), ("COMMAND", during(start, enter, alt=True)), ("TERMINAL", during(enter))],
                         "main", "term://~//1337:/bin/zsh", "zsh", "Bot", f"{lines}:1")
            + cmdline(sl_y + SL_H, [(":terminal", FG)], start, enter))
    return frame(H, f"Neovim — {c['banner']['nama']}", body)


# ── :checkhealth buffer (GitHub stats) ─────────────────────────────────────
STATS_QUERY = """query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    pullRequests { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes { stargazerCount languages(first: 10, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name color } } } }
    }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar { totalContributions weeks { contributionDays { date weekday contributionCount contributionLevel } } }
    }
  }
}"""


def fetch_stats(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": STATS_QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "bio-generator"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors") or not (body.get("data") or {}).get("user"):
        raise RuntimeError((body.get("errors") or [{"message": f"user {login!r} tidak ditemukan"}])[0]["message"])
    return body["data"]["user"]


def streaks(counts):
    """(current, longest) runs of days with contributions; an empty today doesn't break the current run."""
    longest = run = 0
    for n in counts:
        run = run + 1 if n else 0
        longest = max(longest, run)
    current = 0
    for i, n in enumerate(reversed(counts)):
        if n:
            current += 1
        elif i:
            break
    return current, longest


def health_rows(c, s):
    """The report as buffer lines: lists of segments, or ("months"|"heat", weeks)."""
    repos = s["repositories"]
    cal = s["contributionsCollection"]["contributionCalendar"]
    cur, best = streaks([d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]])
    ok = lambda label, value, good=True: [("- ", FG), ("OK" if good else "WARNING", GREEN if good else YELLOW, "b"),
                                          (f" {label}: ", FG), (str(value), CYAN)]
    head = lambda title: [(title, BLUE, "b"), (" ~", COMMENT)]
    rows = [[("=" * 78, COMMENT)],
            [(c["profil"]["username"].lower(), ORANGE, "b"), (": ", FG), ('require("github.health").check()', COMMENT)],
            [], head("Statistik"),
            ok("Stars", sum(r["stargazerCount"] for r in repos["nodes"])), ok("Repo publik", repos["totalCount"]),
            ok("Followers", s["followers"]["totalCount"]), ok("Pull request", s["pullRequests"]["totalCount"]),
            ok("Commit (1 thn)", s["contributionsCollection"]["totalCommitContributions"]),
            ok("Kontribusi (1 thn)", cal["totalContributions"]),
            ok("Streak sekarang", f"{cur} hari", cur > 0), ok("Streak terpanjang", f"{best} hari")]

    langs = {}  # shortcut: only the first 100 public repos count; paginate if you ever pass 100
    for r in repos["nodes"]:
        for e in r["languages"]["edges"]:
            langs.setdefault(e["node"]["name"], [0, e["node"]["color"] or COMMENT])[0] += e["size"]
    top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:5]
    if top:
        total, nw = sum(v[0] for v in langs.values()), max(len(name) for name, _ in top) + 2
        rows += [[], head("Bahasa")]
        for name, (size, color) in top:
            pct = size / total * 100
            filled = round(pct / 100 * 30)
            rows.append([("- ", FG), ("● ", color), (f"{name:<{nw}}", FG), ("█" * filled, BLUE),
                         ("░" * (30 - filled), GUTTER), (f"  {pct:5.1f}%", COMMENT)])

    weeks = [w["contributionDays"] for w in cal["weeks"] if w["contributionDays"]]
    rows += [[], head("Kontribusi"), ("months", weeks), ("heat", weeks),
             [("- ", FG), ("OK", GREEN, "b"), (" ", FG), (str(cal["totalContributions"]), CYAN),
              (" kontribusi dalam setahun terakhir", FG)]]
    return rows


def nvim_health(c, s):
    start, cmd = 0.5, ":checkhealth github"
    enter = start + (len(cmd) + 1) * CHAR + 0.35
    x0, numr, pitch = 6 * CW + 4, 4 * CW + 4, 13.5
    y, t, ln = TAB_H + 22, enter + 0.15, 0
    els = [show(enter, rect(0, y - 15, W, LH, BG_HL) + rect(x0, y - 12, CW, 15, FG, ' class="blink"'))]
    for row in health_rows(c, s):
        span = 5 if row and row[0] == "heat" else 1
        for k in range(span):  # relativenumber: cursor line shows its absolute number, left-aligned
            num = "1" if ln + k == 0 else str(ln + k)
            els.append(show(t, text(6, y + k * LH, [(num, ORANGE, "b")]) if ln + k == 0
                            else text(numr - len(num) * CW, y + k * LH, [(num, GUTTER)])))
        if row and row[0] == "months":
            weeks = row[1]
            months = [int(w[0]["date"][5:7]) for w in weeks]
            starts = [wi for wi, m in enumerate(months) if wi == 0 or m != months[wi - 1]]
            for k, wi in enumerate(starts):  # label a month where it starts, unless the next label is too close
                if (k + 1 == len(starts) or starts[k + 1] - wi >= 3) and wi < len(weeks) - 2:
                    els.append(show(t, text(x0 + wi * pitch, y, [(MONTHS[months[wi] - 1], COMMENT)])))
        elif row and row[0] == "heat":
            for wi, week in enumerate(row[1]):  # columns appear left to right
                els.append(show(t + wi * 0.015, "".join(
                    rect(x0 + wi * pitch, y - 13 + int(d["weekday"]) * pitch, 11, 11,
                         LEVELS.get(d["contributionLevel"], BG_HL), ' rx="2"') for d in week)))
            t += len(row[1]) * 0.015
        elif row:
            els.append(show(t, text(x0, y, row)))
        y, t, ln = y + span * LH, t + LINE, ln + span
    sl_y = y - LH + 14
    H = sl_y + SL_H + CMD_H
    body = ("".join(els)
            + tabline([("health://", True, False), ("zsh", False, False), ("README.md", False, False)])
            + statusline(sl_y, [("NORMAL", ""), ("COMMAND", during(start, enter, alt=True))],
                         "main", "health://", "checkhealth", "Top", "1:1")
            + cmdline(sl_y + SL_H, [(cmd, FG)], start, enter))
    return frame(H, f"Statistik GitHub {c['profil']['username']}", body)


# ── dashboard (banner) ─────────────────────────────────────────────────────
def mix(a, b, f):
    pa, pb = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(pa, pb))


def banner(c):
    b = c["banner"]
    name, role, cmds = b["nama"], b["role"], b["perintah"]
    bad = sorted({ch for ch in name.upper() if ch not in PIXEL})
    check(not bad, f"banner.nama hanya boleh huruf, angka, spasi dan - . _ ! ? (tidak bisa: {' '.join(bad)})")
    glyphs = [PIXEL[ch] for ch in name.upper()]
    cols = sum(len(g[0]) + 1 for g in glyphs) - 1
    px = min(9, (W - 120) / max(cols, 1))
    check(px >= 4, f"banner.nama terlalu panjang: {name!r}")
    check(len(role) * CW <= W - 80, f"banner.role terlalu panjang (maks {int((W - 80) / CW)} karakter): {role!r}")
    bits = " ".join(f"{x:08b}" for x in b["biner"].encode())
    bin_fs = min(11, (W - 120) / (0.6 * max(len(bits), 1)))
    check(bin_fs >= 6, f"banner.biner terlalu panjang (maks 20 huruf): {b['biner']!r}")
    check(cmds and all(cmd.strip() for cmd in cmds), "banner.perintah harus berisi minimal satu perintah dan tidak boleh kosong")

    # header: one path per pixel row (rows shade from blue to magenta) over a flat offset shadow
    hx, hy = (W - cols * px) / 2, 34
    run = lambda x, y, w: f"M{x:g} {y:g}h{w:g}v{px:g}h-{w:g}z"
    rows, shadow = [[] for _ in range(7)], []
    x = hx
    for g in glyphs:
        for r, line in enumerate(g):
            for m in re.finditer(r"#+", line):  # one rectangle per horizontal run of pixels
                rx, ry, rw = x + m.start() * px, hy + r * px, len(m.group()) * px
                rows[r].append(run(rx, ry, rw))
                shadow.append(run(rx + px * .35, ry + px * .35, rw))
        x += (len(g[0]) + 1) * px
    header = (f'<path d="{"".join(shadow)}" fill="{SHADOW}"/>'
              + "".join(f'<path d="{"".join(d)}" fill="{mix(BLUE, MAGENTA, r / 6)}"/>' for r, d in enumerate(rows) if d))

    role_y = hy + 7 * px + 34
    bin_y = role_y + 28
    sl_y = bin_y + 22
    H = sl_y + SL_H + CMD_H

    # command line: each command owns one slot of the cycle: type, hold, Enter (clears)
    K, S = len(cmds), 3.4
    P, fr = K * S, 100 / K
    base = sl_y + SL_H + 17
    rot = []
    for i, cmd in enumerate(cmds):
        segs = [(":", FG), ("!", ORANGE)] + highlight(cmd)
        n, d = len(cmd) + 2, -((K - i) % K) * S
        rot.append(f'<g class="rot{" alt" if i else ""}" style="animation-delay:{d:g}s">' + text(10, base, segs)
                   + cursor_mask(10, base, n, f"rtype {P:g}s steps({n}) {d:g}s infinite") + "</g>")
    css = (f".rot{{animation:rot {P:g}s linear infinite}}"
           f"@keyframes rot{{0%,{.79 * fr:.2f}%{{opacity:1}}{.79 * fr + .05:.2f}%,100%{{opacity:0}}}}"
           f"@keyframes rtype{{0%{{opacity:1;transform:none}}{.35 * fr:.2f}%,100%{{opacity:1;transform:translateX(var(--w))}}}}"
           f"@keyframes modecyc{{0%,79%{{opacity:1}}79.5%,100%{{opacity:0}}}}")
    body = (header
            + f'<text x="{W / 2:g}" y="{role_y:g}" text-anchor="middle" fill="{FG_DARK}">{escape(role)}</text>'
            + f'<text x="{W / 2:g}" y="{bin_y:g}" text-anchor="middle" fill="{COMMENT}" style="font-size:{bin_fs:.3g}px" '
              f'textLength="{len(bits) * bin_fs * 0.6:g}" lengthAdjust="spacing">{bits}</text>'
            + statusline(sl_y, [("NORMAL", ""), ("COMMAND", f' class="alt" style="animation:modecyc {S:g}s linear infinite"')],
                         "main", "dashboard", "dashboard", "All", "1:1")
            + "".join(rot))
    return frame(H, f"{name} — {role}", body, css)


# ── which-key style contact buttons ────────────────────────────────────────
def button(name, key):
    segs = [(key, CYAN, "b"), (" → ", COMMENT), (name, FG)]
    w = round(sum(len(s[0]) for s in segs) * CW + 28)
    body = (rect(.5, .5, w - 1, 33, BG_DARK, f' rx="6" stroke="{FLOAT}"') + text(14, 22, segs, limit=w))
    return svg(w, 34, name, CSS, body)


# ── README ─────────────────────────────────────────────────────────────────
def link(value):
    if "://" in value or value.startswith("mailto:"):
        return value
    return f"mailto:{value}" if "@" in value else f"https://{value}"


def readme(c, contacts, has_stats):
    b, t, extra = c["banner"], c["terminal"], c["lainnya"]
    attr = lambda s: escape(s, quote=True)
    summary = "Neovim dengan terminal animasi. " + ", ".join(f"{k}: {v.lstrip('● ')}" for k, v in c["neofetch"].items()) + "."
    if t["proyek"]:
        summary += " Sedang dikerjakan: " + ", ".join(t["proyek"]) + "."
    if t["skills"]:
        summary += " Skills: " + ", ".join(t["skills"]) + "."
    out = ["<!-- File ini dibuat otomatis dari bio.toml oleh assets/generate.py. Jangan edit di sini: ubah bio.toml. -->", "",
           '<p align="center">', f'  <img src="assets/banner.svg" width="100%" alt="{attr(b["nama"] + " — " + b["role"])}" />', "</p>", "",
           '<p align="center">', f'  <img src="assets/terminal.svg" width="100%" alt="{attr(summary)}" />', "</p>", ""]
    if contacts:
        out.append('<p align="center">')
        out += [f'  <a href="{attr(link(v))}"><img src="assets/btn-{attr(k)}.svg" alt="{attr(k)}: {attr(v)}" /></a>' for k, v in contacts.items()]
        out += ["</p>", ""]
    if has_stats:
        out += ['<p align="center">',
                '  <img src="assets/stats.svg" width="100%" alt="Statistik GitHub: stars, repo, kontribusi, streak, '
                'bahasa yang paling sering dipakai, dan kalender kontribusi setahun terakhir" />',
                "</p>", ""]
    if extra["pesan_rahasia"]:
        bits = " ".join(f"{x:08b}" for x in extra["pesan_rahasia"].encode())
        out += ['<p align="center">', f"  <code>{bits}</code><br />", "  <sub>// decode me</sub>", "</p>", ""]
    return "\n".join(out)


def build(c):
    contacts = {k: v for k, v in c["kontak"].items() if v}
    keys = {}
    for k in contacts:
        check(re.fullmatch(r"[A-Za-z0-9_-]+", k), f"nama tombol kontak hanya boleh huruf, angka, - atau _: {k!r}")
        keys[k] = next((ch for ch in k.lower() if ch.isalnum() and ch not in keys.values()), k[0].lower())
    files = {ASSETS / "banner.svg": banner(c), ASSETS / "terminal.svg": nvim_terminal(c)}
    files.update({ASSETS / f"btn-{k}.svg": button(k, keys[k]) for k in contacts})
    stats = ASSETS / "stats.svg"
    if c["lainnya"]["statistik"]:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("ℹ statistik tidak diperbarui: GITHUB_TOKEN tidak ada (GitHub Action yang akan membuatnya)")
        else:
            try:
                files[stats] = nvim_health(c, fetch_stats(c["profil"]["username"], token))
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as e:  # API down or odd reply: keep the previous stats.svg
                print(f"⚠ statistik gagal diambil, versi lama dipakai: {e}", file=sys.stderr)
    files[ROOT / "README.md"] = readme(c, contacts, c["lainnya"]["statistik"] and (stats in files or stats.exists()))
    stale = [p for p in ASSETS.glob("btn-*.svg") if p not in files]  # contacts removed from bio.toml
    if not c["lainnya"]["statistik"]:
        stale.append(stats)
    return files, stale


def main():
    try:
        files, stale = build(tomllib.loads((ROOT / "bio.toml").read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"❌ bio.toml tidak valid: {e}")
    except KeyError as e:
        sys.exit(f"❌ bio.toml: isian {e} tidak ditemukan")
    except ValueError as e:
        sys.exit(f"❌ {e}")
    for old in stale:
        old.unlink(missing_ok=True)
    for path, content in files.items():
        path.write_text(content, encoding="utf-8")
        print(f"✔ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
