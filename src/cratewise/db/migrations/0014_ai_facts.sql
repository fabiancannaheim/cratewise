-- 0014_ai_facts (M16, D-050, docs/PLAN_ENRICH.md section 10): facts found by an AI with
-- web search. The values themselves go into `track_values` (source 'llm', always
-- 'review'); this adds what was asked and what it cost.

-- One row per track and fact that was answered, "not found" too, so the same question
-- isn't paid for twice. Failed questions leave no row and can be asked again.
CREATE TABLE ai_answers (
    track_id INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    field    TEXT NOT NULL,
    state    TEXT NOT NULL CHECK (state IN ('found', 'uncertain', 'not_found')),
    asked_at TEXT NOT NULL,
    PRIMARY KEY (track_id, field)
) WITHOUT ROWID;

-- What was spent, from the provider's own numbers. Kept when a track goes, so the
-- monthly limit stays right.
CREATE TABLE ai_spending (
    id            INTEGER PRIMARY KEY,
    at            TEXT NOT NULL,
    track_id      INTEGER,
    model         TEXT NOT NULL,
    searches      INTEGER NOT NULL,
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    usd           REAL NOT NULL,
    assumed       INTEGER NOT NULL DEFAULT 0  -- 1 = no answer came back: the most it can have cost
);
CREATE INDEX idx_ai_spending_at ON ai_spending (at);
