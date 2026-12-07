-- Apply once in an Oracle Database with AI Vector Search (23ai or later).
-- Dimension-flexible storage supports your configured embedding model.
CREATE TABLE acrcr_vectors (
    id VARCHAR2(200) PRIMARY KEY,
    kind VARCHAR2(30) NOT NULL,
    body CLOB NOT NULL,
    metadata CLOB CHECK (metadata IS JSON),
    embedding VECTOR(*, FLOAT32),
    model VARCHAR2(200) NOT NULL
);
-- Exact cosine search is used initially. Add a dimension-specific vector index
-- after choosing one embedding model and measuring corpus size/recall.
