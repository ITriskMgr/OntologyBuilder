# Extension demo fixture (synthetic)

Original synthetic material written for OntologyBuilder AI tests; no real ontology is represented.

- `baseline/` — "Skill catalogue" 1.0.0, a small existing ontology owned by someone else, with its own
  namespace (`https://example.org/skillcat/`), one downstream query (BQ-001), its fixture and expected answer.
  It contains an owl:Restriction that the table model cannot round-trip, so it must never be regenerated.
- The extension project adds an *agent dependency* module that reuses the baseline's `SC_0000002`
  (skill release) instead of minting a new class, and must leave the baseline's query answer unchanged.
