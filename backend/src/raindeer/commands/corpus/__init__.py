"""Corpus commands (ADR-0020): the only writers of the legal corpus tables. Public data with no
user, so they don't go through the case-file dispatcher; each appends a `corpus_events` row."""
