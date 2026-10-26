# Glossary

Terms the team and the customer's requirements use. Latvian terms come from the
[customer requirements](docs/requirements/ZS-initial-requirements.lv.md). Use the English
term in code and the Latvian term in the UI.

| English | Latvian | Meaning |
|---|---|---|
| Customer | Pasūtītājs | The National Guard (Zemessardze) and its responsible specialists |
| Service provider | Pakalpojuma sniedzējs | Us |
| Learner | Lietotājs / audzēknis | Person who studies on the platform |
| Instructor | Instruktors | Person who teaches and authors content |
| Content owner | Satura atbildīgā persona | Person authorized to approve content for publication |
| Platform principles | Platformas pamatprincipi | The five binding principles in the spec, section 2 |
| Technology neutrality | Tehnoloģiskā neitralitāte | No unjustified preference for a vendor, model, cloud, or database |
| Human control | Cilvēka kontrole | AI never takes the protected actions of Principle 4 on its own |
| Use case (UC) | Izmantošanas gadījums | One of the seven customer use cases |
| Knowledge base | Zināšanu bāze | Approved documents and their index, owned by the `knowledge` service |
| RAG | Ar izguvi papildināta ģenerēšana | Answering from retrieved approved passages instead of model memory |
| Model gateway | Modeļu vārteja | The `ai-gateway` service; the only path to any model |
| Chunk | Fragments | A passage of a document version, the unit of retrieval |
| Citation | Atsauce | A pointer from an answer to a document, version, and page |
| Document version | Dokumenta versija | One uploaded revision of a document; only `approved` versions are searchable |
| Approved | Apstiprināts | A human with authority has accepted the item |
| Revoked | Atsaukts | An approved version withdrawn; removed from the index at once |
| Proposal | Priekšlikums | AI-generated draft (quiz, summary, source suggestion) awaiting human decision |
| Classification | Informācijas klasifikācija | Sensitivity level of a document: `public`, `internal`, `restricted` |
| Clearance | Pielaide | The highest classification a user may read |
| Gap | Zināšanu trūkums | A topic where a learner's mastery falls below the threshold |
| Mastery | Apguves līmenis | Score per learner and topic derived from quiz attempts |
| Recommendation | Rekomendācija | A suggestion to a learner or an instructor; never an automatic change |
| Eval set | Izvērtēšanas datu kopa | Questions with expected answers used to compare models and detect regressions |
| Synthetic data | Sintētiski dati | Invented or public material that stands in for real documents |
| LRS | Mācību ierakstu krātuve | Learning Record Store; receives xAPI statements |
| RTO / RPO | Atjaunošanas laika / punkta mērķis | Recovery time and recovery point objectives |
