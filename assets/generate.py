#!/usr/bin/env python3
"""Builds README.md and the animated SVGs in assets/ from ../bio.toml.

Run:  python3 assets/generate.py      (Python 3.11+, no packages needed)
assets/stats.svg is only rebuilt when GITHUB_TOKEN is set (the GitHub Action sets it);
otherwise the existing file is kept.
"""
import json
import os
import random
import re
import sys
import tomllib
import urllib.request
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
ROOT = ASSETS.parent

# ── palette ────────────────────────────────────────────────────────────────
BG, BAR, BORDER = "#0d1117", "#161b22", "#30363d"
GREEN, BLUE, WHITE = "#39ff14", "#58a6ff", "#e6edf3"
GREY, YELLOW, PURPLE = "#8b949e", "#e3b341", "#d2a8ff"
BLOCKS = ["#484f58", "#ff7b72", "#3fb950", "#d29922", "#58a6ff", "#bc8cff", "#39c5cf", "#b1bac4"]
FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,'Liberation Mono',Menlo,monospace"
PIDS = [1337, 2024, 4096, 8080, 3000, 5432, 6379, 9000]          # decorative `ps` columns
CPUS = ["87.5", "64.0", "42.0", "33.3", "21.7", "12.5", "8.0", "4.2"]
LEVELS = {"NONE": BAR, "FIRST_QUARTILE": "#0e4429", "SECOND_QUARTILE": "#006d32", "THIRD_QUARTILE": "#26a641", "FOURTH_QUARTILE": GREEN}
MONTHS = "Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des".split()

# ── layout ─────────────────────────────────────────────────────────────────
W = 860                      # banner and terminal share a width so they scale alike
FS, LH = 14, 20
CW = FS * 0.6                # monospace advance; textLength pins every line to it
PAD = 22
CHAR, THINK, AFTER, LINE, GAP, LOAD = 0.055, 0.45, 0.3, 0.045, 0.5, 1.1
PANEL = 540                  # usable text width inside the banner panel


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def tspan(text, color, style=""):
    a = f' fill="{color}"'
    if "b" in style:
        a += ' font-weight="700"'
    if "i" in style:
        a += ' font-style="italic"'
    if "p" in style:
        a += ' class="pulse"'
    return f"<tspan{a}>{escape(text, quote=False)}</tspan>"


def text(x, y, segs, cw=CW, cls=None):
    n = sum(len(s[0]) for s in segs)
    line = "".join(s[0] for s in segs)
    check(x + n * cw <= W - 12, f"baris terlalu panjang untuk terminal, pendekkan: {line.strip()!r}")
    c = f' class="{cls}"' if cls else ""
    return f'<text{c} x="{x:g}" y="{y:g}" textLength="{n * cw:g}" lengthAdjust="spacing">{"".join(tspan(*s) for s in segs)}</text>'


def highlight(cmd):
    """zsh-syntax-highlighting look: command green, strings yellow, flags purple."""
    segs, expect_cmd = [], True
    for tok in re.findall(r'"[^"]*"|\s+|[^\s"]+', cmd):
        if tok.isspace():
            color = WHITE
        elif tok == "|":
            color, expect_cmd = WHITE, True
        elif expect_cmd:
            color, expect_cmd = GREEN, False
        elif tok.startswith('"'):
            color = YELLOW
        elif tok.startswith("-"):
            color = PURPLE
        else:
            color = WHITE
        segs.append((tok, color))
    return segs


def cursor_mask(x, y, n, cw, h, bg, anim):
    # A cursor block plus a background-coloured mask, slid right one character per step:
    # what the mask uncovers looks typed. Hidden by default so reduced-motion shows the full text.
    return (f'<g class="cv" style="--w:{n * cw:g}px;animation:{anim}">'
            f'<rect x="{x:g}" y="{y - h + 3:g}" width="{cw:g}" height="{h}" fill="{GREEN}"/>'
            f'<rect x="{x + cw:g}" y="{y - h:g}" width="{max(n - 1, 0) * cw:g}" height="{h + 5}" fill="{bg}"/></g>')


def show(t, inner):
    return f'<g class="ln" style="animation-delay:{t:.2f}s">{inner}</g>'


def ps(user, pid, cpu, cmd, dim=False):
    name, _, args = cmd.partition(" ")
    cols = [(f"{user:<{len(user) + 1}}", BLUE), (f"{pid:>5}  ", PURPLE), (f"{cpu:>4}  ", YELLOW),
            (name, WHITE, "b"), (" " + args if args else "", GREY)]
    return [(s[0], GREY) for s in cols] if dim else cols


def session(c):
    user, username, t = c["profil"]["user"], c["profil"]["username"], c["terminal"]
    steps = [
        ("cmd", "guest", f"ssh {username.lower()}@github.com"),
        ("load", f"Connecting to {username}"),
        ("out", [("Access granted. ", GREEN, "b"), (t["sambutan"], WHITE)]),
        ("cmd", user, "neofetch"),
        ("neofetch",),
    ]
    if t["proyek"]:
        steps.append(("cmd", user, "ps aux | grep ngoding"))
        steps.append(("out", [(f"{'USER':<{len(user) + 1}}{'PID':>5}  {'%CPU':>4}  COMMAND", GREY, "b")]))
        steps += [("out", ps(user, PIDS[i % len(PIDS)], CPUS[i % len(CPUS)], p)) for i, p in enumerate(t["proyek"])]
        steps.append(("out", ps(user, 404, "0.1", "grep --color=auto ngoding", dim=True)))
    if t["skills"]:
        steps.append(("cmd", user, "ls ./skills"))
        steps.append(("out", [seg for s in t["skills"] for seg in ((s + "/", BLUE, "b"), ("  ", WHITE))]))
    if t["fortune"]:
        steps.append(("cmd", user, "fortune"))
        steps.append(("out", [(t["fortune"], YELLOW, "i")]))
    return steps + [("end", user)]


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


def stats_steps(c, s):
    user = c["profil"]["user"]
    repos = s["repositories"]
    cal = s["contributionsCollection"]["contributionCalendar"]
    cur, best = streaks([d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]])
    rows = [("Stars", sum(r["stargazerCount"] for r in repos["nodes"])), ("Repo publik", repos["totalCount"]),
            ("Followers", s["followers"]["totalCount"]), ("Pull request", s["pullRequests"]["totalCount"]),
            ("Commit (1 thn)", s["contributionsCollection"]["totalCommitContributions"]),
            ("Kontribusi (1 thn)", cal["totalContributions"]),
            ("Streak sekarang", f"{cur} hari"), ("Streak terpanjang", f"{best} hari")]
    steps = [("cmd", user, f"gh stats --user {c['profil']['username'].lower()}")]
    for (k1, v1), (k2, v2) in zip(rows[::2], rows[1::2]):
        steps.append(("out", [(f"{k1:<20}", GREEN, "b"), (f"{v1!s:<12}", WHITE), (f"{k2:<20}", GREEN, "b"), (str(v2), WHITE)]))

    langs = {}  # shortcut: only the first 100 public repos count; paginate if you ever pass 100
    for r in repos["nodes"]:
        for e in r["languages"]["edges"]:
            langs.setdefault(e["node"]["name"], [0, e["node"]["color"] or GREY])[0] += e["size"]
    top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:5]
    if top:
        total, nw = sum(v[0] for v in langs.values()), max(len(name) for name, _ in top) + 2
        steps.append(("cmd", user, "top --languages"))
        for name, (size, color) in top:
            pct = size / total * 100
            filled = round(pct / 100 * 30)
            steps.append(("out", [(f"{name:<{nw}}", WHITE), ("█" * filled, color), ("░" * (30 - filled), BORDER), (f"  {pct:5.1f}%", GREY)]))

    steps.append(("cmd", user, 'git log --graph --since="1 year ago"'))
    steps.append(("heatmap", [w["contributionDays"] for w in cal["weeks"] if w["contributionDays"]]))
    steps.append(("out", [(f"{cal['totalContributions']} kontribusi", GREEN, "b"), (" dalam setahun terakhir", GREY)]))
    return steps + [("end", user)]


def terminal(c, steps, title, path="~"):
    user, host = c["profil"]["user"], c["profil"]["username"].lower()
    art = c["terminal"]["ascii"].splitlines()
    els, y, t = [], 36 + 28, 0.4
    for i, (kind, *args) in enumerate(steps):
        if kind in ("cmd", "end"):
            if i:
                y, t = y + LH, t + GAP
            who = args[0]
            top = [("┌──(", GREEN), (f"{who}㉿github", YELLOW if who == "guest" else BLUE, "b"),
                   (")-[", GREEN), ("~", WHITE, "b"), ("]", GREEN)]
            els.append(show(t, text(PAD, y, top)))
            y += LH
            xs = PAD + 4 * CW
            body = text(PAD, y, [("└─", GREEN), ("$", BLUE, "b")])
            if kind == "end":
                body += f'<rect class="blink" x="{xs:g}" y="{y - 12}" width="{CW:g}" height="15" fill="{GREEN}"/>'
                els.append(show(t, body))
            else:
                cmd = args[1]
                start, dur = t + THINK, len(cmd) * CHAR
                end = start + dur + AFTER
                anim = f"typing {dur:.2f}s steps({len(cmd)}) {start:.2f}s both,done .01s {end:.2f}s forwards"
                body += text(xs, y, highlight(cmd)) + cursor_mask(xs, y, len(cmd), CW, 15, BG, anim)
                els.append(show(t, body))
                t = end
            y += LH
        elif kind == "out":
            els.append(show(t, text(PAD, y, args[0])))
            y, t = y + LH, t + LINE
        elif kind == "load":
            label = args[0] + "  "
            bx, bw, s = PAD + (len(label) + 1) * CW, 24 * CW, t + 0.15
            inner = (text(PAD, y, [(label, WHITE), ("[", GREY)])
                     + f'<rect class="bar" x="{bx + 1:g}" y="{y - 10}" width="{bw - 2:g}" height="11" fill="{GREEN}" '
                       f'style="animation:grow {LOAD}s steps(24) {s:.2f}s both"/>'
                     + text(bx + bw, y, [("]", GREY)])
                     + show(s + LOAD, text(bx + bw + 2 * CW, y, [("100%", GREEN, "b")])))
            els.append(show(t, inner))
            y, t = y + LH, s + LOAD + 0.25
        elif kind == "neofetch":
            fields = c["neofetch"]
            kw = max(map(len, fields), default=0) + 2
            info = [[(host, GREEN, "b"), ("@", WHITE), ("github", GREEN, "b")], [("-" * (len(host) + 7), GREY)]]
            for k, v in fields.items():
                val = [("● ", GREEN, "p"), (v[1:].strip(), WHITE)] if v.startswith("●") else [(v, WHITE)]
                info.append([(f"{k + ':':<{kw}}", GREEN, "b")] + val)
            info += [[], "colors"]
            off, ix = (len(info) - len(art)) // 2, PAD + (max(map(len, art), default=0) + 5) * CW
            for r, row in enumerate(info):
                inner = text(PAD, y, [(art[r - off], WHITE, "b")]) if 0 <= r - off < len(art) else ""
                if row == "colors":
                    inner += "".join(f'<rect x="{ix + k * 3 * CW:g}" y="{y - 13}" width="{3 * CW:g}" height="16" fill="{c}"/>'
                                     for k, c in enumerate(BLOCKS))
                elif row:
                    inner += text(ix, y, row)
                if inner:
                    els.append(show(t, inner))
                y, t = y + LH, t + LINE
        elif kind == "heatmap":
            weeks, cell = args[0], 14
            months = [int(w[0]["date"][5:7]) for w in weeks]
            starts = [wi for wi, m in enumerate(months) if wi == 0 or m != months[wi - 1]]
            for k, wi in enumerate(starts):  # month label where a new month starts, unless the next one is too close
                if (k + 1 == len(starts) or starts[k + 1] - wi >= 3) and wi < len(weeks) - 2:
                    els.append(show(t, f'<text class="tt" x="{PAD + wi * cell}" y="{y}" fill="{GREY}">{MONTHS[months[wi] - 1]}</text>'))
            y += LH
            for wi, week in enumerate(weeks):  # columns appear left to right
                cells = "".join(f'<rect x="{PAD + wi * cell}" y="{y - 12 + int(d["weekday"]) * cell}" width="11" height="11" '
                                f'rx="2" fill="{LEVELS.get(d["contributionLevel"], BAR)}"/>' for d in week)
                els.append(show(t + wi * 0.02, cells))
            y, t = y + 5 * LH, t + len(weeks) * 0.02
    H = y - LH + 24
    css = (f"text{{font-family:{FONT};font-size:{FS}px;white-space:pre}}.tt{{font-size:13px}}"
           ".ln{animation:show .06s linear both}.cv{opacity:0}.bar{transform-box:fill-box;transform-origin:left}"
           ".blink{animation:blink 1.05s steps(1) infinite}.pulse{animation:pulse 1.8s ease-in-out infinite}"
           "@keyframes show{from{opacity:0}}"
           "@keyframes typing{from{opacity:1;transform:none}to{opacity:1;transform:translateX(var(--w))}}"
           "@keyframes done{from,to{opacity:0}}@keyframes grow{from{transform:scaleX(0)}}"
           "@keyframes blink{50%{opacity:0}}@keyframes pulse{50%{fill-opacity:.25}}"
           "@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
    chrome = (f'<rect width="{W}" height="{H}" rx="10" fill="{BG}"/>'
              f'<path d="M0 10a10 10 0 0 1 10-10h{W - 20}a10 10 0 0 1 10 10v26H0z" fill="{BAR}"/>'
              f'<path d="M0 36.5h{W}" stroke="{BORDER}"/>'
              + "".join(f'<circle cx="{20 + 20 * k}" cy="18" r="6" fill="{c}"/>' for k, c in enumerate(["#ff5f56", "#ffbd2e", "#27c93f"]))
              + f'<text class="tt" x="{W / 2:g}" y="22" text-anchor="middle" fill="{GREY}">{escape(user)}@github: {path}</text>')
    return svg(W, H, title, css, chrome
               + f'<clipPath id="win"><rect x="1" y="37" width="{W - 2}" height="{H - 38}"/></clipPath>'
               + f'<g clip-path="url(#win)">{"".join(els)}</g>'
               + f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="10" fill="none" stroke="{BORDER}"/>')


def banner(c):
    b = c["banner"]
    name, role, cmds = b["nama"], b["role"], b["perintah"]
    name_fs = min(46, 520 / (0.67 * max(len(name), 1)))
    check(name_fs >= 22, f"banner.nama terlalu panjang (maks 35 karakter): {name!r}")
    check(len(role) * 13 * 0.6 <= PANEL, f"banner.role terlalu panjang (maks {int(PANEL / 7.8)} karakter): {role!r}")
    bits = " ".join(f"{x:08b}" for x in b["biner"].encode())
    bin_fs = min(9.5, PANEL / (0.6 * max(len(bits), 1)))
    check(bin_fs >= 6, f"banner.biner terlalu panjang (maks 16 huruf): {b['biner']!r}")
    long_cmd = max(cmds, key=len, default="")
    check((len(long_cmd) + 2) * 9 <= PANEL, f"banner.perintah terlalu panjang (maks {PANEL // 9 - 2} karakter): {long_cmd!r}")

    rnd = random.Random(42)
    H, cx = 280, W / 2
    n_ch, step = 22, 15
    ys = " ".join(str(step * (k + 1)) for k in range(n_ch))
    rain = []
    for x in range(8, W, 15):
        dur = rnd.uniform(4, 9)
        rain.append(f'<text class="rain" x="{" ".join([str(x)] * n_ch)}" y="{ys}" opacity="{rnd.uniform(.3, .85):.2f}" '
                    f'style="animation-duration:{dur:.1f}s;animation-delay:-{rnd.uniform(0, dur):.1f}s">'
                    + "".join(rnd.choice("01") for _ in range(n_ch)) + "</text>")

    px, py, pw, ph, L = 150, 50, 560, 180, 16
    hud = (f"M{px} {py + L}V{py}H{px + L}M{px + pw - L} {py}H{px + pw}V{py + L}"
           f"M{px + pw} {py + ph - L}V{py + ph}H{px + pw - L}M{px + L} {py + ph}H{px}V{py + ph - L}")
    title = "".join(f'<text class="{k}" x="{cx:g}" y="120" text-anchor="middle" fill="{f}">{escape(name)}</text>'
                    for k, f in [("g1", "#00fff9"), ("g2", "#ff00c1"), ("nm", GREEN)])

    # rotating commands: each owns one slot of the cycle, types, waits, backspaces
    K, S, cw2, ry = len(cmds), 3.4, 15 * 0.6, 184
    P, fr = K * S, 100 / max(K, 1)
    x0 = cx - (len(long_cmd) + 2) * cw2 / 2
    rot = []
    for i, cmd in enumerate(cmds):
        d, xs, n = -((K - i) % K) * S, x0 + 2 * cw2, len(cmd)
        rot.append(f'<g class="rot{" alt" if i else ""}" style="animation-delay:{d:g}s">'
                   + text(x0, ry, [("$", GREEN, "b")], cw2, "cmd") + text(xs, ry, highlight(cmd), cw2, "cmd")
                   + cursor_mask(xs, ry, n, cw2, 16, BG, f"rtype {P:g}s steps({n}) {d:g}s infinite") + "</g>")

    a, bb, cc = .35 * fr, .78 * fr, .95 * fr
    glitch = "0%,88%,100%{{opacity:0;transform:none}}89%{{opacity:.8;transform:translate({0}px,1px)}}" \
             "91%{{opacity:.8;transform:translate({1}px,-1px)}}93%{{opacity:.8;transform:translate({0}px,2px)}}95%{{opacity:0}}"
    css = (f"text{{font-family:{FONT};white-space:pre}}"
           f".rain{{font-size:13px;fill:url(#trail);animation:fall linear infinite}}"
           f"@keyframes fall{{from{{transform:translateY(-{n_ch * step}px)}}to{{transform:translateY({H}px)}}}}"
           f".nm,.g1,.g2{{font-size:{name_fs:.3g}px;font-weight:800;letter-spacing:3px}}"
           ".nm{filter:url(#glow);transform-box:fill-box;transform-origin:center;animation:jit 6s steps(1) infinite}"
           ".g1,.g2{opacity:0}.g1{animation:g1 6s steps(1) infinite}.g2{animation:g2 6s steps(1) infinite}"
           "@keyframes jit{0%,88%,94%,100%{transform:none}90%{transform:translateX(3px) skewX(-8deg)}92%{transform:translateX(-2px)}}"
           "@keyframes g1{" + glitch.format(-4, 3) + "}@keyframes g2{" + glitch.format(4, -3) + "}"
           ".role{font-size:13px}.cmd{font-size:15px}.hud{font-size:11px}"
           f".rot{{animation:rot {P:g}s linear infinite}}.cv{{opacity:0}}"
           f"@keyframes rot{{0%,{fr:.2f}%{{opacity:1}}{fr + .05:.2f}%,100%{{opacity:0}}}}"
           f"@keyframes rtype{{0%,{cc:.2f}%,100%{{opacity:1;transform:none}}"
           f"{a:.2f}%,{bb:.2f}%{{opacity:1;transform:translateX(var(--w))}}}}"
           "@media (prefers-reduced-motion:reduce){*{animation:none!important}.alt{display:none}}")
    defs = (f'<linearGradient id="trail" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{GREEN}" stop-opacity="0"/>'
            f'<stop offset=".75" stop-color="{GREEN}" stop-opacity=".55"/><stop offset=".97" stop-color="{GREEN}"/>'
            '<stop offset="1" stop-color="#eaffea"/></linearGradient>'
            f'<radialGradient id="vig" r=".75"><stop offset=".45" stop-color="{BG}" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="{BG}" stop-opacity=".9"/></radialGradient>'
            '<pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#000" fill-opacity=".3"/></pattern>'
            '<filter id="glow"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
            f'<clipPath id="round"><rect width="{W}" height="{H}" rx="12"/></clipPath>'
            f'<clipPath id="panel"><rect x="{px + 2}" y="{py + 2}" width="{pw - 4}" height="{ph - 4}"/></clipPath>')
    body = (f'<g clip-path="url(#round)"><rect width="{W}" height="{H}" fill="{BG}"/>{"".join(rain)}'
            f'<rect width="{W}" height="{H}" fill="url(#vig)"/>'
            f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4" fill="{BG}" stroke="{GREEN}" stroke-opacity=".25"/>'
            f'<path d="{hud}" fill="none" stroke="{GREEN}" stroke-width="2.5"/>'
            f'<rect x="{cx - 46:g}" y="{py - 8}" width="92" height="16" fill="{BG}"/>'
            f'<text class="hud" x="{cx:g}" y="{py + 4}" text-anchor="middle" fill="{GREEN}">[ ~/whoami ]</text>'
            f'{title}<text class="role" x="{cx:g}" y="150" text-anchor="middle" fill="{GREY}">{escape(role)}</text>'
            f'<g clip-path="url(#panel)">{"".join(rot)}</g>'
            f'<text x="{cx:g}" y="212" text-anchor="middle" fill="{GREEN}" fill-opacity=".5" style="font-size:{bin_fs:.3g}px" '
            f'textLength="{len(bits) * bin_fs * 0.6:g}" lengthAdjust="spacing">{bits}</text>'
            f'<rect width="{W}" height="{H}" fill="url(#scan)"/></g>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="none" stroke="{BORDER}"/>')
    return svg(W, H, f"{name} — {role}", css, f"<defs>{defs}</defs>{body}")


def button(name):
    label = f"./{name}"
    w = round((len(label) + 2) * CW + 36)
    css = f"text{{font-family:{FONT};font-size:{FS}px;white-space:pre}}"
    body = (f'<rect x=".5" y=".5" width="{w - 1}" height="35" rx="6" fill="{BG}" stroke="{GREEN}" stroke-opacity=".55"/>'
            + text(18, 23, [("$ ", GREEN, "b"), (label, WHITE)]))
    return svg(w, 36, label, css, body)


def svg(w, h, title, css, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'xml:space="preserve" role="img"><title>{escape(title)}</title><style>{css}</style>{body}</svg>\n')


def link(value):
    if "://" in value or value.startswith("mailto:"):
        return value
    return f"mailto:{value}" if "@" in value else f"https://{value}"


def readme(c, contacts, has_stats):
    b, t, extra = c["banner"], c["terminal"], c["lainnya"]
    attr = lambda s: escape(s, quote=True)
    summary = "Terminal animasi. " + ", ".join(f"{k}: {v.lstrip('● ')}" for k, v in c["neofetch"].items()) + "."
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
    for k in contacts:
        check(re.fullmatch(r"[A-Za-z0-9_-]+", k), f"nama tombol kontak hanya boleh huruf, angka, - atau _: {k!r}")
    files = {ASSETS / "banner.svg": banner(c),
             ASSETS / "terminal.svg": terminal(c, session(c), f"Terminal {c['banner']['nama']}")}
    files.update({ASSETS / f"btn-{k}.svg": button(k) for k in contacts})
    stats = ASSETS / "stats.svg"
    if c["lainnya"]["statistik"]:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("ℹ statistik tidak diperbarui: GITHUB_TOKEN tidak ada (GitHub Action yang akan membuatnya)")
        else:
            try:
                data = fetch_stats(c["profil"]["username"], token)
                files[stats] = terminal(c, stats_steps(c, data), f"Statistik GitHub {c['profil']['username']}", "~/stats")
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
