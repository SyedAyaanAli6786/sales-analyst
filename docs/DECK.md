# Deck: speaker notes

Ten slides, `deck/sales_analyst_deck.pptx` (rebuild with `make deck`). One message per slide.

## Slide 1. The ask and our answer

**Message:** Agree with the destination. Disagree with the scope and the sequence.

The CDO wants an always-on analyst for all of sales: in chat, in meetings, by voice. We agree an analyst is worth building. We disagree with 'ask anything, everywhere' as the first step, because the 2025 bot tried that and failed on data, definitions and permissions. We build one governed analyst over certified metrics and start with two problems: distributor risk and credit visibility, and one trusted number.

## Slide 2. How planning works today

**Message:** Target to plan to review to close, on spreadsheets, notebooks and messaging groups.

Walk the four boxes left to right. Targets are gross and local. Plans are spreadsheets built from last year and gut feel. Monday call and monthly review run on dashboards plus photos of spreadsheets. Finance closes on a different basis. Quarter end adds a push to close the gap. The knowledge that matters (stock, disputes, dealer sell-out) lives in messaging groups.

## Slide 3. Where it breaks

**Message:** Two correct numbers nobody reconciles, and distributor risk that arrives after the fact.

Three breaks. The April India argument: Sales Ops was on order date in rupees, Finance on invoice date in dollars after credits; both right, twenty minutes lost with the CEO present. Distributor risk: credit notes late, overdue money found by collections calls, returns invisible until trucks arrive. The old bot made all of it worse by adding rupees to dollars.

## Slide 4. Beliefs vs data

**Message:** What stakeholders believe is mostly not what the data shows.

Read down the table. The pilot growth is the one to dwell on: it reproduces in 2026 with the bot almost unused. For returns, the scans fell and sell-in rose two months before the rain failed. Do not claim a cause: this is a screening signal and weather is a description.

## Slide 5. Why the old bot failed

**Message:** Not the model. Data, definitions, permissions and language.

Counts are from the usage log (9,203 questions). The old bot ran text to SQL on raw tables under one service account. None of the failures is fixed by a better model or by more agents.

## Slide 6. Options compared

**Message:** A governed layer with one tool-calling analyst scores highest on what interviewees asked for.

Scores are my judgement from the interviews, 1 to 5, not measured. The honest trade-off: D covers fewer questions than 'anything', needs the two teams to accept two labelled definitions, and every new question type needs a certified metric.

## Slide 7. The chosen design

**Message:** One tool-calling agent over certified metrics, with permissions and freshness enforced in code.

Left to right: the question comes from chat, the page or a voice stub. One agent chooses among eight tools. Tools only compile certified metrics to SQL in code. The scoped session removes rows and columns before any query. The freshness gate reads the load log. The answer is a structured payload; any model phrasing is checked so every number appears in the payload.

## Slide 8. The product

**Message:** A page before the visit, a pack on Monday, and chat for follow-up.

Screenshots are from the running prototype (docs/screens). Left: pre-visit brief for D1100 on a phone (360 px), dark mode. Right: the BR-South Monday pack on a phone. The Ask answer with both definitions and the bridge are in docs/screens.

## Slide 9. Proof

**Message:** On 50 gold questions: 50 right vs 6, no permission leaks vs 8 of 8.

Gold answers are computed independently in pandas with a raw-SQL second pass. The old-bot replica gives 25 wrong numbers with no caveat. Be candid: I wrote the questions and fixed five bugs the eval found, so the 50 is a floor on what I tested. A paraphrase probe was 16/20 on its first run. The LLM engine is untested without a key. Baseline times are interview statements; measured latency is the 'after'.

## Slide 10. Impact, pilot, and what we are not building

**Message:** Prove it with matched pairs and the right metrics, not sell-in growth.

The CDO's plan (half the territories, compare sell-in growth, self-selected) is confounded by season and selection. Propose matched territory pairs inside each sub-region, randomised, difference in differences against the same quarter last year, with a 4-week baseline. Primary metrics are use, BI tickets, dispute days, credit lag and zero incidents. Not growth: incentives pay on gross, so growth invites loading. 'You could have piloted a new coffee machine and shown the same chart.'
