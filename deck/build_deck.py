"""Builds deck/sales_analyst_deck.pptx (10 slides) and docs/DECK.md (speaker notes) from one source."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
INK, MUTED, ACCENT, BAD, LINE = (
    RGBColor(0x1C, 0x21, 0x1F),
    RGBColor(0x5B, 0x65, 0x5F),
    RGBColor(0x1F, 0x6F, 0x5C),
    RGBColor(0x9B, 0x2C, 0x2C),
    RGBColor(0xDC, 0xDA, 0xD2),
)

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
blank = prs.slide_layouts[6]
NOTES = []


def tb(s, x, y, w, h, text, size=18, bold=False, color=INK, align=None):
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    lines = text if isinstance(text, list) else [text]
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ln
        p.font.size, p.font.bold, p.font.color.rgb = Pt(size), bold, color
        p.space_after = Pt(6)
        if align:
            p.alignment = align
    return box


def slide(title, message, notes):
    s = prs.slides.add_slide(blank)
    tb(s, 0.6, 0.35, 12, 0.4, title.upper(), 12, True, ACCENT)
    tb(s, 0.6, 0.7, 12.1, 1.2, message, 30, True)
    NOTES.append((title, message, notes))
    s.notes_slide.notes_text_frame.text = notes
    return s


def bignums(s, items, y=2.6):
    w = 12.1 / len(items)
    for i, (n, label) in enumerate(items):
        tb(s, 0.6 + i * w, y, w - 0.2, 1, n, 44, True, ACCENT)
        tb(s, 0.6 + i * w, y + 1.0, w - 0.3, 1.2, label, 15, False, MUTED)


def table(s, rows, x, y, w, col_w, size=13, h=0.38):
    t = s.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(h * len(rows))).table
    for j, cw in enumerate(col_w):
        t.columns[j].width = Inches(cw)
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = t.cell(i, j)
            c.text = str(v)
            for p in c.text_frame.paragraphs:
                p.font.size = Pt(size)
                p.font.bold = i == 0
    return t


# 1 (title card)
s = prs.slides.add_slide(blank)
NOTES.append(
    (
        "1. Title",
        "Sales Analyst: a governed analyst for distributor risk and one trusted number",
        "Title card. Say who you are, what the case was, and the one-line answer before moving on.",
    )
)
s.notes_slide.notes_text_frame.text = NOTES[-1][2]
tb(s, 0.9, 2.1, 11.5, 0.5, "RIKLR FDE CASE STUDY", 14, True, ACCENT)
tb(s, 0.9, 2.7, 11.5, 1.4, "Sales Analyst", 60, True)
tb(s, 0.9, 4.0, 11.5, 1.4, "A governed analyst for distributor risk and one trusted number", 26, False, INK)
tb(
    s,
    0.9,
    5.9,
    11.5,
    0.8,
    "Syed Ayaan Ali  |  Data as of 30 Sep 2026  |  Working prototype, evaluation and pilot design",
    15,
    False,
    MUTED,
)
# 2
s = slide(
    "2. The problem and the ask",
    "The first sales bot failed in front of the CEO. The ask is a better one; our answer is a narrower, governed one.",
    "Open on the failure, then the ask. The 2025 bot reported global sales about thirteen times too high by adding rupees, reais and dollars; territory managers could see each other's numbers; non-English questions were mostly not answered. The CDO wants an always-on analyst for all of sales, in chat, meetings and by voice. We agree the destination and disagree with the scope and sequence: one governed analyst over certified metrics, starting with two problems.",
)
tb(
    s,
    0.6,
    2.4,
    5.8,
    3.8,
    [
        "What happened",
        "Global sales shown about 13x too high: currencies were added together.",
        "One service account could see everything; scope lived in the prompt.",
        "Non-English questions answered 16% of the time.",
        "",
        "The ask",
        "An always-on analyst for all of sales: chat, meetings, voice, every question, every role.",
    ],
    18,
)
tb(
    s,
    7.0,
    2.4,
    5.7,
    3.8,
    [
        "Our answer",
        "One governed analyst over certified metrics. Permissions in the data layer. A freshness gate. It abstains and routes when it cannot answer safely.",
        "",
        "Two problems first",
        "1. Distributor risk and credit visibility.",
        "2. One trusted number, with its definition.",
        "",
        "Deferred, and said so: forecasting, voice, meeting-join.",
    ],
    18,
)
# 2
s = slide(
    "3. How planning works today",
    "Target to plan to review to close, on spreadsheets, notebooks and messaging groups.",
    "Walk the four boxes left to right. Targets are gross and local. Plans are spreadsheets built from last year and gut feel. Monday call and monthly review run on dashboards plus photos of spreadsheets. Finance closes on a different basis. Quarter end adds a push to close the gap. The knowledge that matters (stock, disputes, dealer sell-out) lives in messaging groups.",
)
for i, (h, b) in enumerate(
    [
        (
            "Target",
            "Sales Ops sets gross sell-in per territory, quarter and category, in local currency. Incentive pays 90% to 130% of it.",
        ),
        ("Plan", "Territory manager builds a spreadsheet or notebook from last year and feel."),
        ("Review", "Monday call and monthly review: a dashboard plus photos of spreadsheets."),
        ("Close", "Finance reports net sales in USD by invoice date, after month end."),
    ]
):
    tb(s, 0.6 + i * 3.1, 2.5, 2.9, 0.5, h, 24, True, ACCENT)
    tb(s, 0.6 + i * 3.1, 3.1, 2.9, 2.5, b, 15, False, INK)
tb(
    s,
    0.6,
    5.7,
    12,
    1,
    "Quarter end: push orders to close the gap. The distributor takes stock it may return months later.",
    16,
    False,
    MUTED,
)
# 3
s = slide(
    "4. Where it breaks",
    "Two correct numbers nobody reconciles, and distributor risk that arrives after the fact.",
    "Three breaks. The April India argument: Sales Ops was on order date in rupees, Finance on invoice date in dollars after credits; both right, twenty minutes lost with the CEO present. Distributor risk: credit notes late, overdue money found by collections calls, returns invisible until trucks arrive. The old bot made all of it worse by adding rupees to dollars.",
)
bignums(
    s,
    [
        ("94.2%", "India Q2 FY26 Sales Ops attainment, in the same quarter Finance read India as short"),
        ("77 days", "India median credit-note lag against a 30-day policy; none issued within 30"),
        ("$14.45M", "BR-South FY26 returns: 13.9% of gross against about 0.7% the year before"),
    ],
)
# 4
s = slide(
    "5. Beliefs vs data",
    "What stakeholders believe is mostly not what the data shows.",
    "Read down the table. The pilot growth is the one to dwell on: it reproduces in 2026 with the bot almost unused. For returns, the scans fell and sell-in rose two months before the rain failed. Do not claim a cause: this is a screening signal and weather is a description.",
)
table(
    s,
    [
        ["Belief", "Data"],
        ["'Hundreds of users a week'", "Peak 84 in one week; about 10 users in Sep 2026"],
        [
            "Pilot territories grew +62% because of the bot",
            "India+UK +46%, others -47% (2025); +43% / -46% in 2026 with the bot almost unused: kharif season",
        ],
        ["Sales dashboard '+11%'", "Mixed-currency sum +8.9%; clean USD +1.6% by order date, +4.9% by invoice date"],
        [
            "Brazil returns were weather, nobody could see it",
            "Jul-Oct 2025 sell-in packs +53%, scans -15%, before the rain failed",
        ],
        ["Credit notes out 'within a month or so'", "India median 77 days; 0% within 30"],
        ["Brazil ERP 'basically caught up'", "73% of Brazil loads failed or were skipped from 11 Aug; data ends 21 Sep"],
    ],
    0.6,
    2.2,
    12.1,
    [4.4, 7.7],
    14,
    0.62,
)
# 6
s = slide(
    "6. The workflows we isolated",
    "Four workflows carry the pain. One analyst serves all four, and guardrails apply to every one.",
    "Walk the table by row. Each workflow has a person, a moment, a pain that shows up in the data, and a specific thing the prototype gives them. The first three are the product; the fourth, scope and refusal, applies to all of them and is what the old bot lacked. Chat is for follow-up, not the front door: a Vidarbha territory manager said 'I don't need a robot. I need the page.'",
)
table(
    s,
    [
        ["Workflow", "Who and when", "Pain today", "What the analyst gives"],
        [
            "1. Pre-visit brief",
            "Territory manager, before a distributor visit",
            "Credits, overdue and lapsed buyers found by phone calls and spreadsheets",
            "One page: credits vs the 30-day policy, overdue by age, stopped buying (self vs own last year), copy as message in 4 languages",
        ],
        [
            "2. Monday pack",
            "Regional sales manager, weekly call",
            "Risk surfaces after the fact; returns invisible until the trucks arrive",
            "Ranked attention list, one reason per row; stock-gap screen; Brazil staleness banner; CSV",
        ],
        [
            "3. One trusted number",
            "Sales Head and Finance, reviews",
            "Two correct numbers, a 20-minute argument",
            "Both definitions side by side with owners; Sales Ops to Finance bridge, step by step",
        ],
        [
            "4. Guardrails",
            "Everyone, every question",
            "One account saw everything; wrong answers sounded sure",
            "Scope enforced in the data layer; refusals name the rule; abstain and route for forecasts and causes",
        ],
    ],
    0.6,
    2.2,
    12.1,
    [2.2, 2.7, 3.2, 4.0],
    13,
    0.95,
)
# 7
s = slide(
    "7. The solution: one governed analyst",
    "One tool-calling agent over certified metrics, with permissions and freshness enforced in code.",
    "The old bot failed on data, definitions, permissions and language, not on the model: it ran text to SQL on raw tables under one service account, summed currencies, counted 255 duplicate lines, and answered 5,164 of 9,203 questions. About three quarters of questions were ten recurring types, so a certified layer covers them and an open-ended model is not needed. We scored four options (dashboards 17 of 35, raw text-to-SQL 17, multi-agent 20, governed layer with briefs 28; my judgement from interviews, not measured). The honest trade-off: the governed layer covers fewer questions than 'anything', needs the two teams to accept two labelled definitions, and every new question type needs a certified metric. Left to right: the question comes from chat, the page or a voice stub. One agent chooses among eight tools. Tools only compile certified metrics to SQL in code. The scoped session removes rows and columns before any query. The freshness gate reads the load log. The answer is a structured payload; any model phrasing is checked so every number appears in the payload.",
)
for i, (h, b) in enumerate(
    [
        ("Ask / Page", "Chat, brief, Monday pack. Mock identity."),
        ("One agent", "8 tools, max 6 calls. Offline parser or LLM chooses the tool."),
        ("Certified metrics", "20 metrics, SQL built in code, two definitions side by side."),
        ("Scoped views", "Rows filtered, columns stripped per user. No scope, no view."),
        ("Freshness gate", "Load log read first. Brazil ends 21 Sep."),
        ("Answer payload", "Number, definition, as-of, scope, caveats, SQL."),
    ]
):
    tb(s, 0.6 + (i % 3) * 4.1, 2.4 + (i // 3) * 2.2, 3.9, 0.5, h, 22, True, ACCENT)
    tb(s, 0.6 + (i % 3) * 4.1, 2.95 + (i // 3) * 2.2, 3.9, 1.5, b, 15)
tb(
    s,
    0.6,
    6.6,
    12.1,
    0.6,
    "Considered, scored 1 to 5 on seven criteria from the interviews (judgement, not measured): dashboards 17 of 35, raw text-to-SQL 17, multi-agent 20, governed layer with briefs 28. Trade-off: it answers fewer questions than 'anything'.",
    12,
    False,
    MUTED,
)
# 8
s = slide(
    "8. The product",
    "A page before the visit, a pack on Monday, and chat for follow-up.",
    "Screenshots are from the running prototype (docs/screens). Left: pre-visit brief for D1100 on a phone (360 px), dark mode. Right: the BR-South Monday pack on a phone. The Ask answer with both definitions and the bridge are in docs/screens.",
)
for f, x, h in [("deck-brief-phone.png", 0.6, 4.9), ("deck-pack-phone.png", 2.9, 4.9), ("deck-ask-desktop.png", 5.3, 3.4)]:
    p = ROOT / "docs" / "screens" / f
    if p.exists():
        s.shapes.add_picture(str(p), Inches(x), Inches(2.1), height=Inches(h))
tb(
    s,
    5.3,
    5.7,
    7.6,
    1.6,
    [
        "Brief (phone) and Monday pack (phone): self against self, overdue by bucket with snapshot date, credits against the 30-day policy, copy as message in Hindi, Marathi or Portuguese. Ask (desktop): both definitions, every number opens its SQL."
    ],
    13,
    False,
    MUTED,
)
# 9
s = slide(
    "9. Proof",
    "On 50 gold questions: 50 right vs 6, no permission leaks vs 8 of 8.",
    "Gold answers are computed independently in pandas with a raw-SQL second pass. The old-bot replica gives 25 wrong numbers with no caveat. Be candid: I wrote the questions and fixed five bugs the eval found, so the 50 is a floor on what I tested. A paraphrase probe was 16/20 on its first run. The LLM engine has never been run against the live API; its tool loop is tested with a stub. Baseline times are interview statements; measured latency is the 'after'.",
)
bignums(
    s,
    [
        ("50 / 50", "governed analyst, offline (old-bot replica: 6 / 50)"),
        ("0 vs 25", "wrong numbers with no caveat: governed vs old-bot replica"),
        ("0 / 8", "permission leaks (old-bot replica: 8 / 8)"),
        ("0.03 s", "median answer time. BI queue today: 8 days for stopped-buying (interview)"),
    ],
    2.4,
)
tb(
    s,
    0.6,
    5.2,
    12,
    1.6,
    [
        "Honest limits: same author wrote questions and analyst; paraphrase probe 16/20 on first run; offline parser is rule-based; LLM engine never run against the live API.",
        "Exposures made visible, not benefits realised: BR-South returns $14.45M; India pending credits 93 ($1.33M); Brazil 90+ days $6.27M; 3-point growth swing from the date basis.",
    ],
    14,
    False,
    MUTED,
)
# 10
s = slide(
    "10. Impact, pilot, and what we are not building",
    "Prove it with matched pairs and the right metrics, not sell-in growth.",
    "The CDO's plan (half the territories, compare sell-in growth, self-selected) is confounded by season and selection. Propose matched territory pairs inside each sub-region, randomised, difference in differences against the same quarter last year, with a 4-week baseline. Primary metrics are use, BI tickets, dispute days, credit lag and zero incidents. Not growth: incentives pay on gross, so growth invites loading. 'You could have piloted a new coffee machine and shown the same chart.'",
)
tb(
    s,
    0.6,
    2.3,
    6,
    4.5,
    [
        "Pilot",
        "Matched pairs inside each sub-region, randomised",
        "Difference in differences vs same quarter last year",
        "4-week baseline",
        "",
        "Measure",
        "Repeat weekly use; BI tickets for recurring questions; days to resolve disputes; credit-note lag",
        "Wrong numbers: target 0. Permission violations: target 0",
        "Not sell-in growth",
    ],
    16,
)
tb(
    s,
    7.0,
    2.3,
    5.7,
    4.5,
    [
        "Not building (yet)",
        "Forecasting",
        "Voice and meeting-join (mocked, documented)",
        "Recommendations tied to individual performance; no tracking of who followed what; no incentive link",
        "Free-form SQL",
        "",
        "Needs from the client",
        "Which definition governs incentives; owner of the India credit backlog; confirmation of the Brazil August receivables snapshot",
    ],
    16,
)

prs.save(ROOT / "deck" / "sales_analyst_deck.pptx")
md = [
    "# Deck: speaker notes",
    "",
    "Ten slides, `deck/sales_analyst_deck.pptx` (rebuild with `make deck`). One message per slide.",
    "",
]
for t, m, n in NOTES:
    md += [f"## Slide {t}", "", f"**Message:** {m}", "", n, ""]
(ROOT / "docs" / "DECK.md").write_text("\n".join(md))
print("deck built:", len(prs.slides._sldIdLst), "slides")
