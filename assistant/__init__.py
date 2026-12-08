"""Chat over the annotated news.

The text side and the numbers side stay apart:

- llm.py: the local model reads the question (structured output) and writes
  the final answer. It never computes a number.
- facts.py: the code selects the articles and computes every number, with
  the same functions as the dashboard (dashboard/metrics.py).
- check.py: every number in the answer must appear in the facts; if one
  does not, core.py replaces the answer with a plain summary of the facts.
"""
