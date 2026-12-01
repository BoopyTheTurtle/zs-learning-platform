# Glossary

Terms the team and the customer's requirements use. A dash in the Latvian column means the content owner has not approved a term yet; do not invent one. Latvian terms come from the
[customer requirements](docs/requirements/ZS-initial-requirements.lv.md). Use the English
term in code and the Latvian term in the UI.

| English | Latvian | Meaning |
|---|---|---|
| Customer | Pasūtītājs | The National Guard (Zemessardze) and its responsible specialists |
| Service provider | Pakalpojuma sniedzējs | Us |
| Learner | Lietotājs / audzēknis | Person who studies on the platform |
| Instructor | Instruktors | Person who teaches and authors content |
| Content owner | Satura atbildīgā persona | Person authorized to approve content for publication |
| Course owner | — | The instructor who changes a course; besides content owners, nobody else does. The creator until a transfer (#305). Not the content owner |
| Platform principles | Platformas pamatprincipi | The five binding principles in the spec, section 2 |
| Technology neutrality | Tehnoloģiskā neitralitāte | No unjustified preference for a vendor, model, cloud, or database |
| Human control | Cilvēka kontrole | AI never takes the protected actions of Principle 4 on its own |
| Use case (UC) | Izmantošanas gadījums | One of the seven customer use cases |
| Knowledge base | Zināšanu bāze | Approved documents and their index, owned by the `knowledge` service |
| RAG | Ar izguvi papildināta ģenerēšana | Answering from retrieved approved passages instead of model memory |
| Model gateway | Modeļu vārteja | The `ai-gateway` service; the only path to any model |
| Chunk | Fragments | A passage of a document version, the unit of retrieval |
| Citation | Atsauce | A pointer from an answer to a document, version, and page |
| Document version | Dokumenta versija | One uploaded revision of a document; only `published` versions are searchable |
| Approved | Apstiprināts | A human with authority has accepted the item |
| Withdrawn (revoked) | Atsaukts | A published version taken out of search; removed from the index at once |
| Proposal | Priekšlikums | AI-generated draft (quiz, summary, source suggestion) awaiting human decision |
| Classification | Informācijas klasifikācija | Sensitivity level of a document: `public`, `internal`, `restricted` |
| Clearance | Pielaide | The highest classification a user may read |
| Gap | Zināšanu trūkums | A topic where a learner's mastery falls below the threshold |
| Mastery | Apguves līmenis | Score per learner and topic derived from quiz attempts |
| Recommendation | Rekomendācija | A suggestion to a learner or an instructor; never an automatic change |
| Eval set | Izvērtēšanas datu kopa | Questions with expected answers used to compare models and detect regressions |
| Synthetic data | Sintētiski dati | Invented or public material that stands in for real documents |
| LRS | Mācību ierakstu krātuve | Learning Record Store; receives xAPI statements |
| TCCC | — | Tactical Combat Casualty Care; the first course's subject |
| CLS | — | Combat Lifesaver; the care level guardsmen are taught |
| Tier | — | `CLS` or `medic`; medic-level procedures are never taught as CLS actions |
| MARCH | — | Massive bleeding, Airway, Respiration, Circulation, Hypothermia; the order of care in cover |
| MIST | — | Hand-over report format (mechanism, injuries, signs, treatment) |
| Layer 1 | — | Learning without AI: content, rules, progress, analytics |
| Layer 2 | — | AI features: assistant, scenario builder, validator; can be switched off |
| Scenario | — | Practice situation: AI-written story plus decisions from the approved question bank; never graded |
| Validator | — | Rule-based check of every AI output; falls back to a pre-written version on failure |
| Critical question | — | A question about a life-saving action. A test result reports the flag; it decided a pass only under rule R1 of the lesson model, retired by ADR-0015 |
| Safety-critical course | — | Course where the AI narrates and approved content decides (ADR-0011) |
| Medical reviewer | — | Person who approves medical content with the content owner |
| Content as code | — | Retired by ADR-0015: course content was versioned text files and the merge was the approval |
| Closed mode | — | Deployment where no component can reach the internet; the network enforces it (ADR-0009) |
| Pseudonymous ID | — | Learner identifier that carries no name; names stay in the customer's systems |
| Group | — | Set of learners an instructor may see; the unit of visibility |
| Module | — | One unit of a course: a source document (the lesson) and its test |
| Deck | — | A slide presentation; for the TCCC course, one deck is one module |
| Page image | — | A rendered picture of one page or slide of a document |
| AI-evaluated | — | Label on a grade the AI gave to a free-text answer; a human can override it |
| Problem report | — | A learner's or instructor's note that a question or slide looks wrong; goes to the course owner |
| RTO / RPO | Atjaunošanas laika / punkta mērķis | Recovery time and recovery point objectives |
