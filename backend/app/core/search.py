"""Search settings shared by every chunk table (docs/tasks/phase-3-database-codex.md §5.13).

EMBEDDING_DIM is defined here only. Changing it (after the Phase 10 embedding evaluation, Q-12)
is one migration that alters both ``material_chunks.embedding`` and ``policy_chunks.embedding``,
plus a re-index.
"""

from __future__ import annotations

# Provisional: the size of small free multilingual embedding models (Q-12).
EMBEDDING_DIM = 384

# The ``simple`` configuration tokenizes Arabic and English without language-specific stemming.
TEXT_SEARCH_CONFIG = "simple"

# Generated-column expression for ``content_tsv``.
CONTENT_TSV_EXPRESSION = f"to_tsvector('{TEXT_SEARCH_CONFIG}'::regconfig, content)"

CHUNK_LANGUAGES = ("en", "ar")
