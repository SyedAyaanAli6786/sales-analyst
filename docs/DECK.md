# Deck: speaker notes

Ten slides, `deck/sales_analyst_deck.pptx` (rebuild with `make deck`). One message per slide.

## Slide 1. Title

**Message:** Sales Analyst: a governed analyst for distributor risk and one trusted number

Title card. Say who you are, what the case was, and the one-line answer before moving on.

## Slide 2. The problem and the ask

**Message:** The first sales bot failed in front of the CEO. The ask is a better one; our answer is a narrower, governed one.

Open on the failure, then the ask. The 2025 bot reported global sales about thirteen times too high by adding rupees, reais and dollars; territory managers could see each other's numbers; non-English questions were mostly not answered. The CDO wants an always-on analyst for all of sales, in chat, meetings and by voice. We agree the destination and disagree with the scope and sequence: one governed analyst over certified metrics, starting with two problems.

## Slide 3. How planning works today

**Message:** Target to plan to review to close, on spreadsheets, notebooks and messaging groups.

Walk the four boxes left to right. Targets are gross and local. Plans are spreadsheets built from last year and gut feel. Monday call and monthly review run on dashboards plus photos of spreadsheets. Finance closes on a different basis. Quarter end adds a push to close the gap. The knowledge that matters (stock, disputes, dealer sell-out) lives in messaging groups.

## Slide 4. Where it breaks

**Message:** Two correct numbers nobody reconciles, and distributor risk that arrives after the fact.

Three breaks. The April India argument: Sales Ops was on order date in rupees, Finance on invoice date in dollars after credits; both right, twenty minutes lost with the CEO present. Distributor risk: credit notes late, overdue money found by collections calls, returns invisible until trucks arrive. The old bot made all of it worse by adding rupees to dollars.

## Slide 5. Beliefs vs data

**Message:** What stakeholders believe is mostly not what the data shows.

Read down the table. The pilot growth is the one to dwell on: it reproduces in 2026 with the bot almost unused. For returns, the scans fell and sell-in rose two months before the rain failed. Do not claim a cause: this is a screening signal and weather is a description.

## Slide 6. The workflows we isolated

**Message:** Four workflows carry the pain. One analyst serves all four, and guardrails apply to every one.

Walk the table by row. Each workflow has a person, a moment, a pain that shows up in the data, and a specific thing the prototype gives them. The first three are the product; the fourth, scope and refusal, applies to all of them and is what the old bot lacked. Chat is for follow-up, not the front door: a Vidarbha territory manager said 'I don't need a robot. I need the page.'

## Slide 7. The solution: one governed analyst

**Message:** One tool-calling agent over certified metrics, with permissions and freshness enforced in code.

The old bot failed on data, definitions, permissions and language, not on the model: it ran text to SQL on raw tables under one service account, summed currencies, counted 255 duplicate lines, and answered 5,164 of 9,203 questions. About three quarters of questions were ten recurring types, so a certified layer covers them and an open-ended model is not needed. We scored four options (dashboards 17 of 35, raw text-to-SQL 17, multi-agent 20, governed layer with briefs 28; my judgement from interviews, not measured). The honest trade-off: the governed layer covers fewer questions than 'anything', needs the two teams to accept two labelled definitions, and every new question type needs a certified metric. Left to right: the question comes from chat, the page or a voice stub. One agent chooses among eight tools. Tools only compile certified metrics to SQL in code. The scoped session removes rows and columns before any query. The freshness gate reads the load log. The answer is a structured payload; any model phrasing is checked so every number appears in the payload.

## Slide 8. The product

**Message:** A page before the visit, a pack on Monday, and chat for follow-up.

Screenshots are from the running prototype (docs/screens). Left: pre-visit brief for D1100 on a phone (360 px), dark mode. Right: the BR-South Monday pack on a phone. The Ask answer with both definitions and the bridge are in docs/screens.

## Slide 9. Proof

**Message:** On 50 gold questions: 50 right vs 6, no permission leaks vs 8 of 8.

Gold answers are computed independently in pandas with a raw-SQL second pass. The old-bot replica gives 25 wrong numbers with no caveat. Be candid: I wrote the questions and fixed five bugs the eval found, so the 50 is a floor on what I tested. A paraphrase probe was 16/20 on its first run. The LLM engine has never been run against the live API; its tool loop is tested with a stub. Baseline times are interview statements; measured latency is the 'after'.

## Slide 10. Impact, pilot, and what we are not building

**Message:** Prove it with matched pairs and the right metrics, not sell-in growth.

The CDO's plan (half the territories, compare sell-in growth, self-selected) is confounded by season and selection. Propose matched territory pairs inside each sub-region, randomised, difference in differences against the same quarter last year, with a 4-week baseline. Primary metrics are use, BI tickets, dispute days, credit lag and zero incidents. Not growth: incentives pay on gross, so growth invites loading. 'You could have piloted a new coffee machine and shown the same chart.'
