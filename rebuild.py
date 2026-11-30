#!/usr/bin/env python3
"""Rebuild index.html and version.json from data.json (Cash ISA records)."""

from __future__ import annotations

import json
import re
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGE_URL = "https://kk544nmsbt-sudo.github.io/savings/"
DATA_PATH = ROOT / "data.json"
HTML_PATH = ROOT / "index.html"
VERSION_PATH = ROOT / "version.json"


def gbp(amount: float) -> str:
    return f"£{amount:,.2f}"


def money(value) -> float:
    if value is None or value == "":
        return 0.0
    return round(float(value), 2)


def next_version() -> str:
    today = date.today().isoformat()
    existing = ""
    if VERSION_PATH.exists():
        try:
            existing = str(json.loads(VERSION_PATH.read_text(encoding="utf-8")).get("version") or "")
        except (json.JSONDecodeError, OSError):
            existing = ""
    if existing.startswith(today + "-"):
        try:
            n = int(existing.rsplit("-", 1)[-1]) + 1
        except ValueError:
            n = 1
        return f"{today}-{n}"
    return f"{today}-1"


MONTH_SHORT = {
    "jan": "Jan", "january": "Jan",
    "feb": "Feb", "february": "Feb",
    "mar": "Mar", "march": "Mar",
    "apr": "Apr", "april": "Apr",
    "may": "May",
    "jun": "Jun", "june": "Jun",
    "jul": "Jul", "july": "Jul",
    "aug": "Aug", "august": "Aug",
    "sep": "Sep", "sept": "Sep", "september": "Sep",
    "oct": "Oct", "october": "Oct",
    "nov": "Nov", "november": "Nov",
    "dec": "Dec", "december": "Dec",
}
MONTH_NUM = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}
MONTH_TOKEN = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
COLUMN_MONTH_RE = re.compile(rf"^({MONTH_TOKEN})\s+(\d{{2}}|\d{{4}})$", re.I)
NOTE_DATE_RE = re.compile(
    rf"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+)?(\d{{1,2}})\s+({MONTH_TOKEN})(?:\s+(\d{{2}}|\d{{4}}))?",
    re.I,
)


def month_short(token: str) -> str:
    return MONTH_SHORT[token.lower()]


def parse_year(raw: str) -> int:
    year = int(raw)
    if year < 100:
        year += 2000
    return year


def parse_column_month(month: str) -> tuple[int, int, str] | None:
    text = " ".join(str(month or "").split())
    m = COLUMN_MONTH_RE.match(text)
    if not m:
        return None
    short = month_short(m.group(1))
    return MONTH_NUM[short], parse_year(m.group(2)), short


def display_when(month: str, note: str) -> str:
    """Show '01 Nov 26' when the note has a day, otherwise 'Nov 26'."""
    column = parse_column_month(month)
    matches = list(NOTE_DATE_RE.finditer(str(note or "")))
    if matches:
        # If a note has more than one date (due date then transaction date), use the last.
        m = matches[-1]
        day = int(m.group(1))
        short = month_short(m.group(2))
        if 1 <= day <= 31:
            if m.group(3):
                year = parse_year(m.group(3))
            elif column:
                year = column[1]
                # A later calendar month than the column (e.g. Dec in a Jan row)
                # can belong to the previous year.
                if MONTH_NUM[short] > column[0]:
                    year -= 1
            else:
                year = None
            if year is not None:
                return f"{day:02d} {short} {year % 100:02d}"
    if column:
        return f"{column[2]} {column[1] % 100:02d}"
    return " ".join(str(note or "").split()) or "—"


def default_note(row: dict) -> str:
    note = " ".join(str(row.get("note") or "").split())
    if note:
        return note
    has_in = money(row.get("in")) > 0
    has_out = money(row.get("out")) > 0
    if has_in and has_out:
        return "Paid in and taken out"
    if has_in:
        return "Paid in"
    if has_out:
        return "Taken out"
    return "—"


def running_rows(pot: dict) -> list[dict]:
    balance = 0.0
    out = []
    for row in pot["rows"]:
        inn = money(row.get("in"))
        outn = money(row.get("out"))
        balance = round(balance + inn - outn, 2)
        month = (row.get("month") or "").strip()
        raw_note = " ".join(str(row.get("note") or "").split())
        out.append(
            {
                "month": month,
                "when": display_when(month, raw_note),
                "note": default_note(row),
                "in": inn,
                "out": outn,
                "balance": balance,
                "has_full_date": bool(re.match(r"^\d{2} [A-Z][a-z]{2} \d{2}$", display_when(month, raw_note))),
            }
        )
    expected = money(pot["balance"])
    if out and out[-1]["balance"] != expected:
        raise SystemExit(
            f"{pot['name']} running balance {gbp(out[-1]['balance'])} "
            f"does not match summary {gbp(expected)}"
        )
    return out


def tx_html(row: dict) -> str:
    facts = []
    if row["in"]:
        facts.append(
            f'          <div><dt>In</dt><dd class="in">{escape(gbp(row["in"]))}</dd></div>'
        )
    if row["out"]:
        facts.append(
            f'          <div><dt>Out</dt><dd class="out">{escape(gbp(row["out"]))}</dd></div>'
        )
    facts.append(
        f'          <div><dt>Balance</dt><dd>{escape(gbp(row["balance"]))}</dd></div>'
    )
    when = escape(row["when"])
    note_html = ""
    # Keep the note text as recorded, including any date already in it.
    if row["when"] != row["note"] and row["note"]:
        note_html = f'\n        <div class="tx-note">{escape(row["note"])}</div>'
    return (
        "      <article class=\"tx\">\n"
        f"        <div class=\"tx-when\">{when}</div>"
        f"{note_html}\n"
        f"        <dl class=\"tx-facts\">\n"
        + "\n".join(facts)
        + "\n        </dl>\n"
        "      </article>"
    )


def pot_section(slug: str, pot: dict, rows: list[dict]) -> str:
    intro = escape(pot.get("intro") or "")
    intro_html = f"      <p>{intro}</p>\n" if intro else ""
    heading = escape(pot["heading"])
    return (
        f'    <section class="panel" id="{escape(slug)}">\n'
        f'      <div class="panel-head">\n'
        f"        <h2>{heading}</h2>\n"
        f'        <p class="pot-balance">{escape(gbp(money(pot["balance"])))}</p>\n'
        f"      </div>\n"
        f"{intro_html}"
        f'      <p class="caption">This year’s money in and out, with a running balance.</p>\n'
        + "\n".join(tx_html(r) for r in rows)
        + "\n    </section>"
    )


def owed_section(items: list[dict]) -> str:
    if not items:
        body = '      <p class="caption">Nothing is marked as owed at the moment.</p>\n'
    else:
        rows = []
        for item in items:
            who = escape(str(item.get("who") or "").strip() or "—")
            amount = money(item.get("amount"))
            due = " ".join(str(item.get("due") or "").split())
            detail = " ".join(str(item.get("detail") or "").split())
            facts = [f'          <div><dt>Amount</dt><dd>{escape(gbp(amount))}</dd></div>']
            if due:
                facts.append(f'          <div><dt>Due</dt><dd>{escape(due)}</dd></div>')
            note_html = f'\n        <div class="tx-note">{escape(detail)}</div>' if detail else ""
            rows.append(
                "      <article class=\"tx\">\n"
                f"        <div class=\"tx-when\">{who}</div>"
                f"{note_html}\n"
                f"        <dl class=\"tx-facts\">\n"
                + "\n".join(facts)
                + "\n        </dl>\n"
                "      </article>"
            )
        body = "\n".join(rows) + "\n"
    return (
        '    <section class="panel" id="owed">\n'
        '      <div class="panel-head">\n'
        "        <h2>Money owed to me</h2>\n"
        "      </div>\n"
        + body
        + "    </section>"
    )


def render(data: dict, version: str) -> str:
    as_of = data["as_of"]
    weekday = data.get("as_of_weekday")
    as_of_full = f"{weekday} {as_of}" if weekday else as_of
    last_updated = data.get("last_updated") or as_of
    rate = data["rate"]
    total = money(data["total"])
    interest = money(data["interest"])
    tax = data["pots"]["tax"]
    christmas = data["pots"]["christmas"]
    family = data["pots"]["family"]

    pots_total = round(sum(money(p["balance"]) for p in data["pots"].values()) + interest, 2)
    if pots_total != total:
        raise SystemExit(f"Pots plus interest {gbp(pots_total)} do not match total {gbp(total)}")

    rendered = {
        slug: running_rows(pot)
        for slug, pot in (("tax", tax), ("christmas", christmas), ("family", family))
    }

    desc = (
        f"Cash ISA savings: the three pots, interest earned, and this year’s money in and out. "
        f"Figures as at {as_of}."
    )

    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
  <meta http-equiv="Pragma" content="no-cache">
  <meta http-equiv="Expires" content="0">
  <meta name="description" content="{escape(desc)}">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-title" content="Cash ISA">
  <meta name="theme-color" content="#143528">
  <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png">
  <link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">
  <title>Cash ISA</title>
  <style>
    :root {{
      --ink: #1a241c;
      --muted: #5c665e;
      --bg: #ffffff;
      --card: #ffffff;
      --line: #e4d6c3;
      --green: #143528;
      --green-mid: #1f4d38;
      --green-deep: #0c2419;
      --red: #9b1d1d;
      --gold: #c9a227;
      --gold-soft: #f6e7b8;
      --up: #0f6b57;
      --shadow: 0 1px 3px rgba(20, 53, 40, 0.08);
      --radius: 16px;
      --serif: Georgia, "Palatino Linotype", Palatino, "Times New Roman", serif;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      font-family: "Segoe UI", system-ui, -apple-system, Roboto, Helvetica, Arial, sans-serif;
      background: #fff;
      color: var(--ink);
      line-height: 1.55;
      font-size: 1.08rem;
      min-height: 100vh;
      overflow-x: hidden;
    }}
    .page {{
      max-width: 44rem;
      margin: 0 auto;
      padding: 1.15rem 0.95rem 2.4rem;
    }}
    h1, h2 {{ font-family: var(--serif); line-height: 1.15; }}
    p, li, dd, dt {{ overflow-wrap: break-word; }}
    p {{ margin: 0 0 0.7rem; }}
    p:last-child {{ margin-bottom: 0; }}

    header.hero {{
      position: relative;
      overflow: hidden;
      background: linear-gradient(165deg, var(--green-deep) 0%, var(--green) 55%, var(--green-mid) 100%);
      color: #fffaf3;
      padding: 1.4rem 1.15rem 1.25rem;
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      margin-bottom: 1.1rem;
      border-bottom: 6px solid var(--gold);
    }}
    header.hero h1 {{
      font-size: clamp(1.8rem, 8vw, 2.5rem);
      font-weight: 700;
      letter-spacing: 0.01em;
      margin: 0 0 0.45rem;
    }}
    header.hero .lede {{
      margin: 0;
      color: #f6e7b8;
      font-size: 1.02rem;
      max-width: 34rem;
    }}
    nav.jump {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      margin: 0.9rem 0 0;
    }}
    nav.jump a {{
      background: rgba(255, 250, 243, 0.14);
      border: 1px solid rgba(255, 250, 243, 0.28);
      border-radius: 999px;
      padding: 0.18rem 0.75rem;
      color: #fffaf3;
      font-size: 0.92rem;
      font-weight: 650;
      text-decoration: none;
    }}
    nav.jump a:hover, nav.jump a:focus-visible {{ text-decoration: underline; }}

    section.panel {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      padding: 1.05rem 1.05rem 1.1rem;
      margin-bottom: 0.9rem;
    }}
    section.panel[id] {{ scroll-margin-top: 0.8rem; }}
    .panel-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 0.35rem 1rem;
      margin: 0 0 0.85rem;
    }}
    .panel-head h2 {{
      margin: 0;
      font-size: 1.4rem;
      color: var(--green-deep);
    }}
    .pot-balance {{
      margin: 0;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      font-size: 1.15rem;
      color: var(--green-deep);
    }}
    .caption {{
      color: var(--muted);
      font-size: 0.98rem;
      margin: 0 0 0.8rem;
    }}

    .metrics {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 0.55rem;
      margin: 0.85rem 0 0.2rem;
    }}
    @media (min-width: 520px) {{
      .metrics {{ grid-template-columns: 1fr 1fr; }}
      .metric.span {{ grid-column: 1 / -1; }}
    }}
    .metric {{
      background: #fff;
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 0.75rem 0.8rem;
      min-width: 0;
    }}
    .metric .n {{
      font-family: var(--serif);
      font-size: clamp(1.25rem, 5.5vw, 1.7rem);
      font-weight: 700;
      color: var(--green-deep);
      font-variant-numeric: tabular-nums;
    }}
    .metric .l {{ color: var(--muted); font-size: 0.88rem; margin-top: 0.08rem; }}
    .metric .d {{ color: var(--muted); font-size: 0.92rem; margin-top: 0.28rem; }}

    .tx {{
      padding: 0.7rem 0;
      border-top: 1px solid var(--line);
      min-width: 0;
    }}
    .tx:first-of-type {{ border-top: 0; padding-top: 0.1rem; }}
    .tx-when {{ font-weight: 700; }}
    .tx-note {{ color: var(--muted); font-size: 0.95rem; margin: 0.15rem 0 0.35rem; }}
    .tx-facts {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 0.15rem;
      margin: 0;
    }}
    @media (min-width: 520px) {{
      .tx-facts {{ grid-template-columns: 1fr 1fr; }}
    }}
    .tx-facts div {{
      display: flex;
      justify-content: space-between;
      gap: 0.6rem;
      font-size: 0.95rem;
      min-width: 0;
    }}
    .tx-facts dt {{ color: var(--muted); margin: 0; }}
    .tx-facts dd {{
      margin: 0;
      font-weight: 650;
      font-variant-numeric: tabular-nums;
      text-align: right;
    }}
    .in {{ color: var(--up); }}
    .out {{ color: var(--red); }}

    footer {{ text-align: center; color: var(--muted); font-size: 0.95rem; padding: 0.5rem 0.5rem 0; }}
    footer p {{ margin: 0.35rem 0; }}
    .share-bar {{ margin: 0.8rem auto 0; }}
    .share-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      justify-content: center;
      margin-top: 0.6rem;
    }}
    .share-btn, .open-browser {{
      font: inherit; font-weight: 700; font-size: 0.95rem;
      border-radius: 999px; padding: 0.5rem 1.1rem;
      border: 2px solid var(--green); text-decoration: none; cursor: pointer;
      display: inline-flex; align-items: center; justify-content: center;
      max-width: 100%;
    }}
    .share-btn {{ background: var(--green); color: #fffaf3; }}
    .open-browser {{ background: #fff; color: var(--green-deep); }}
    .share-btn:hover, .open-browser:hover {{ filter: brightness(1.05); }}
    .share-url {{ margin: 0.5rem 0 0; font-size: 0.78rem; word-break: break-all; }}
    .share-status {{ min-height: 1.2em; margin: 0.2rem 0 0; font-weight: 700; color: var(--up); }}
  </style>
</head>
<body>
  <div class="page">
    <header class="hero">
      <h1>Cash ISA</h1>
      <p class="lede">As of {escape(as_of_full)}. The three savings pots in the Trading 212 Cash ISA, at {escape(rate)} a year.</p>
      <nav class="jump" aria-label="On this page">
        <a href="#summary">Summary</a>
        <a href="#owed">Money owed to me</a>
        <a href="#christmas">Christmas</a>
        <a href="#family">Family savings</a>
        <a href="#tax">Tax</a>
      </nav>
    </header>

    <section class="panel" id="summary">
      <div class="panel-head"><h2>Summary</h2></div>
      <p>As of {escape(as_of_full)}, the account stands at {escape(gbp(total))}, including interest earned of {escape(gbp(interest))}.</p>
      <div class="metrics">
        <div class="metric">
          <div class="l">Christmas</div>
          <div class="n">{escape(gbp(money(christmas["balance"])))}</div>
        </div>
        <div class="metric">
          <div class="l">Family savings</div>
          <div class="n">{escape(gbp(money(family["balance"])))}</div>
        </div>
        <div class="metric">
          <div class="l">Tax</div>
          <div class="n">{escape(gbp(money(tax["balance"])))}</div>
        </div>
        <div class="metric">
          <div class="l">Interest earned</div>
          <div class="n">{escape(gbp(interest))}</div>
        </div>
        <div class="metric span">
          <div class="l">Total</div>
          <div class="n">{escape(gbp(total))}</div>
          <div class="d">Interest rate {escape(rate)} a year</div>
        </div>
      </div>
    </section>

{owed_section(data.get("owed") or [])}

{pot_section("christmas", christmas, rendered["christmas"])}

{pot_section("family", family, rendered["family"])}

{pot_section("tax", tax, rendered["tax"])}

    <section class="panel">
      <div class="panel-head"><h2>About these figures</h2></div>
      <p>Figures as at {escape(as_of)}, from the Cash ISA records. Interest earned is the figure from the Trading 212 app. The total matches the app.</p>
    </section>

    <footer>
      <p>Last updated {escape(last_updated)}</p>
      <div class="share-bar">
        <div class="share-actions">
          <button type="button" class="share-btn" data-share>Share this page</button>
          <a class="open-browser" href="{escape(PAGE_URL)}" target="_blank" rel="noopener">Open in browser</a>
        </div>
        <p class="share-url">{escape(PAGE_URL)}</p>
        <p class="share-status" data-share-status aria-live="polite"></p>
      </div>
    </footer>
  </div>

  <script>
  var SITE_VERSION = "{escape(version)}";
  var PAGE_URL = "{escape(PAGE_URL)}";

  (function () {{
    function checkSiteVersion() {{
      if (window.__vb) return;
      window.__vb = true;
      fetch("version.json?t=" + Date.now(), {{ cache: "no-store" }})
        .then(function (r) {{ return r.ok ? r.json() : Promise.reject(); }})
        .then(function (d) {{
          var v = d && d.version ? String(d.version) : "";
          if (!v || v === SITE_VERSION) return;
          var key = "site-reload-" + v;
          try {{ if (sessionStorage.getItem(key)) return; }} catch (e) {{}}
          var p = new URLSearchParams(location.search);
          if (p.get("v") === v) return;
          try {{ sessionStorage.setItem(key, "1"); }} catch (e) {{}}
          p.set("v", v);
          location.replace(location.pathname + "?" + p.toString() + location.hash);
        }})
        .catch(function () {{}})
        .then(function () {{ window.__vb = false; }});
    }}
    checkSiteVersion();
    document.addEventListener("visibilitychange", function () {{
      if (document.visibilityState === "visible") checkSiteVersion();
    }});
    window.addEventListener("pageshow", checkSiteVersion);

    function showCopied(el) {{
      if (!el) return;
      el.textContent = "Link copied";
      setTimeout(function () {{ el.textContent = ""; }}, 2000);
    }}
    function copyPageUrl(status) {{
      var ok = function () {{ showCopied(status); }};
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(PAGE_URL).then(ok).catch(function () {{
          try {{
            var t = document.createElement("textarea");
            t.value = PAGE_URL; t.setAttribute("readonly", "");
            t.style.position = "fixed"; t.style.left = "-9999px";
            document.body.appendChild(t); t.select();
            document.execCommand("copy"); document.body.removeChild(t);
            ok();
          }} catch (e) {{}}
        }});
      }} else {{
        try {{
          var t = document.createElement("textarea");
          t.value = PAGE_URL; t.setAttribute("readonly", "");
          t.style.position = "fixed"; t.style.left = "-9999px";
          document.body.appendChild(t); t.select();
          document.execCommand("copy"); document.body.removeChild(t);
          ok();
        }} catch (e) {{}}
      }}
    }}
    document.querySelectorAll("[data-share]").forEach(function (btn) {{
      btn.addEventListener("click", function () {{
        var status = btn.closest(".share-bar") && btn.closest(".share-bar").querySelector("[data-share-status]");
        if (navigator.share) {{
          navigator.share({{ title: document.title, url: PAGE_URL }}).catch(function (err) {{
            if (err && err.name === "AbortError") return;
            copyPageUrl(status);
          }});
        }} else {{
          copyPageUrl(status);
        }}
      }});
    }});
  }})();
  </script>
</body>
</html>
"""


def print_date_report(data: dict) -> None:
    full = []
    month_only = []
    other = []
    for slug, pot in data["pots"].items():
        for i, row in enumerate(pot["rows"], 1):
            month = (row.get("month") or "").strip()
            note = " ".join(str(row.get("note") or "").split())
            when = display_when(month, note)
            item = f"{pot['name']} {i}: {when} — month {month or '—'}; note {note or '(none)'}"
            if re.match(r"^\d{2} [A-Z][a-z]{2} \d{2}$", when):
                full.append(item)
            elif parse_column_month(month):
                month_only.append(item)
            else:
                other.append(item)
    print(f"Full dates: {len(full)}")
    print(f"Month-only: {len(month_only)}")
    print(f"No month column: {len(other)}")
    if other:
        print("No month column:")
        for line in other:
            print("  " + line)
    print("Month-only rows:")
    for line in month_only:
        print("  " + line)


def main() -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    version = next_version()
    html = render(data, version)
    HTML_PATH.write_text(html, encoding="utf-8")
    VERSION_PATH.write_text(json.dumps({"version": version}, indent=2) + "\n", encoding="utf-8")
    # Guard: SITE_VERSION in the page must match version.json
    found = re.search(r'var SITE_VERSION = "([^"]+)"', html)
    if not found or found.group(1) != version:
        raise SystemExit("SITE_VERSION in index.html does not match version.json")
    print(f"Wrote {HTML_PATH.name} and {VERSION_PATH.name} as {version}")
    print_date_report(data)


if __name__ == "__main__":
    main()
