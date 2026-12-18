# Creative Review Agent: Requirements and NVI

Agent Specification, December 2026

## 1. Overview

| Item | Detail |
|---|---|
| Agent name | Creative Review Agent |
| Role (description) | Looks at a marketing creative and tells the team what breaks the brand rules and what to fix. |
| Agent goal | Stop brand mistakes before a creative goes to the client, and give every creative the same checks. |
| Domain / scope | Brand review of marketing creatives such as social posts, ads, decks and brochures. Each client account has its own chat and its own rules. |
| Idea originator(s) | Nanditha |
| Agent owner | Monisha, Nayana |
| Primary user | Designers (Social Media Team) and marketers who make creatives, and the people who approve them. |
| Agent sponsor | Trilliant Digital |
| Agent version | 1.0 |

## 2. Use Case (NVI: Need, Value Proposition, Impact)

### Business Need

- Users: designers, marketers and reviewers who prepare creatives for different clients.
- They need each creative to follow the client's logo, colour, font, naming and size rules before it goes out.
- The rules live in long guideline files and in people's heads, so mistakes get through to the client.
- Today a senior person checks by eye and sends comments by chat or email.
- That is slow, two reviewers can disagree, the same errors come back, and every client has different rules.
- It is a must have for brand and client trust.

### Value Proposition

- A chat where you pick the account, confirm its top rules, upload a creative and get a verdict.
- Code measures what can be measured: size, background, logo, type and names. A model reads the picture for layout and imagery.
- Every problem comes with a recommendation: the rule it breaks, where it is on the page and what to change.
- It reads the account's own rule files, calls a model through OpenRouter, and can keep a copy in Supabase.

### Expected Impact

- Fewer wrong logos, names, titles and sizes reaching the client.
- Every problem comes with a recommended fix, so the designer knows what to change.
- Less senior time spent on routine corrections.
- A review takes minutes, with no wait for comments.
- Fewer rounds before approval.
- The same rules applied to every creative.
- A PDF report that can be sent to the team or the client.
- More trust from clients over time.

## 3. Agent Workflow

| # | Workflow step | Description / details |
|---|---|---|
| 1 | Choose the account | Pick the client account on the home page. Each account has its own chat, rules, examples and history, kept apart from the others. |
| 2 | Confirm the rules | A pop-up shows the account's top 10 rules and its approved and not-allowed examples. The user can edit or add rules and remove examples. Required for every new creative. |
| 3 | Upload the creative | Add a PNG, JPG, PDF or PowerPoint file. The agent asks for the type (post, ad, deck), the platform and the caption. |
| 4 | Measure | Code checks the size for the platform, the background gradient, dark edge bars, the logo (version, colour, size), the type (size, contrast, headline, margins) and the names and titles. |
| 5 | Read the picture | A model reads the picture with the rules and examples and reports layout and imagery problems. It says "No image" when there is none. |
| 6 | Verdict and fixes | A verdict, a scorecard of eight areas (Pass or Fix) and a numbered fix list. Each fix names its rule, marks the place on the page and recommends what to change. |
| 7 | Fix and upload again | The designer corrects the creative and uploads it again. The agent shows what was fixed, what is still open and what is new. A finding can be dismissed with a reason. |
| 8 | Download the report | Download the report as a PDF or an HTML file to send to the team or the client. |

## 4. Feature Set (Product Backlog)

Priority: H = High, M = Medium, L = Low.

### Version 1

| # | Feature | Priority | Description | Status |
|---|---|---|---|---|
| 1 | Accounts and separate chats | H | Account cards on the home page. Each account has its own chat and data. | Built |
| 2 | Rules pop-up before upload | H | Top rules shown before each creative. They can be edited or added and are saved. | Built |
| 3 | Examples and rules page | M | Approved and not-allowed examples, removable. A page with all rules and search. | Built |
| 4 | Upload and questions | H | PNG, JPG, PDF or PowerPoint. The agent asks for type, platform and caption. | Built |
| 5 | Size and background checks | H | Allowed sizes per platform, the background gradient and dark edge bars. | Built |
| 6 | Logo check | H | The right logo for the background, the lettering colour and the logo size. | Built |
| 7 | Type checks | H | Text size, contrast, headline, margins, amount of text and alignment. | Built |
| 8 | Names and people | H | Names and taglines against the approved list. People's titles against profiles. | Built |
| 9 | Picture review | H | A model reads layout and imagery. It says "No image" when there is none. | Built |
| 10 | Verdict and scorecard | H | Four possible verdicts and a Pass or Fix result for each of eight areas. | Built |
| 11 | Fix recommendations | H | Each fix names its rule, marks the place and says what to change. | Built |
| 12 | Versions, dismissals and chat | M | Compare versions, dismiss a finding with a reason, ask about the rules. | Built |
| 13 | Report download | M | A PDF or HTML report with verdict, scorecard, fixes and marked-up pages. | Built |
| 14 | Look and feel | L | Account colours, light and dark mode, works on desktop, tablet and mobile. | Built |
| 15 | First-time pass rate | M | How many creatives pass on first upload, and the most common mistakes. | New |

### Version 2

| # | Feature | Priority | Description | Status |
|---|---|---|---|---|
| 16 | Plain language check | M | Flags jargon, long sentences and too much text for a phone screen. | New |
| 17 | Attention view | L | An estimate of where the eye goes first. | New |
| 18 | Compare with past winners | H | Shows how a new creative differs from the best and weakest past ones. | New |
| 19 | Competitor references | M | The team adds competitor creatives for each account. | New |
| 20 | Look-alike check | M | Flags a creative that looks or sounds too close to a competitor's. | New |
| 21 | Stand-out suggestions | L | Points out what would make the creative more distinct. | New |

## 5. Feature Prioritization for Prototype / MVP

### Must have features for MVP / prototype

- Account switch with a separate chat each
- Rules shown and confirmed before every upload
- Creative upload with type, platform and caption
- Measured size, background, logo, type and name checks
- Picture review for layout and imagery
- Verdict, scorecard and fix list
- A recommended fix with every problem

### Good to have features

- Version compare and downloadable report
- Rules for the two accounts not yet loaded
- Size check by placement (story, feed, cover)
- Typeface check on images
- Photo shown beside the person's profile photo
- First-time pass rate
- Version 2: end customer checks
- Version 2: past performance and competition checks

### Out of scope

- Matching a face to a person (the agent never identifies people by face)
- Redrawing or automatically fixing the creative
- Publishing to LinkedIn, Instagram or any other channel
- Video creatives
- Calling an account fully integrated before its own rules and examples are loaded

## 6. Inputs and Outputs

### Agent inputs

| # | Data source | Type of input expected |
|---|---|---|
| 1 | Creative file | PNG, JPG, PDF or PowerPoint, with its type, platform and caption. |
| 2 | Account knowledge | Brand and team rules, approved and not-allowed examples, names, people profiles. |
| 3 | Rule edits | Rules changed or added in the pop-up, saved to that account's knowledge. |

### Agent outputs

| # | Scenario | Type of output expected |
|---|---|---|
| 1 | Review result | Verdict, a scorecard of 8 areas, and numbered fixes with the rule and the place on the page. |
| 2 | Chat reply | Plain answers about the rules, what changed since the last version, and the next step. |
| 3 | Report | A PDF or HTML file with the verdict, scorecard, fixes and marked-up pages. |

## 7. Non-Functional and Technical Specifications

| # | Category | Features / requirements |
|---|---|---|
| 1 | Knowledge base | One folder of files per account: brand guide, team rules, approved and not-allowed examples, naming list and people profiles. No model training. |
| 2 | Reasoning | Rules plus a model. Code does the measuring and the model reads the picture. Steps: measure, read the picture, merge into one verdict. |
| 3 | Memory and storage | Chats and uploads are saved per account on disk. Rule edits go into that account's knowledge folder. A Supabase copy is optional. |
| 4 | User interaction | Designers, marketers and reviewers use a chat in a web page that works on desktop, tablet and mobile, in light or dark mode. |
| 5 | Model types | A model that reads images, reached through OpenRouter and hosted in the cloud. It is set to openai/gpt-4o-mini today. A stronger model would read imagery better. |
| 6 | Integration | OpenRouter and, optionally, Supabase. There is no MCP interface yet. |
| 7 | Performance | Measured checks give the same answer each time and the model runs at temperature 0. Review time and accuracy still have to be measured in a pilot. |
| 8 | Safety and guardrails | Accounts are kept apart. A person gives the final approval. No "ready" without the picture review. Confidential examples and people's names are never sent to the model. |

---

Thank you. Questions and feedback are welcome.
