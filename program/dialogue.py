from typing import NamedTuple

from screening_store import Problem, number


class DialogueSpan(NamedTuple):
    start: int
    end: int


def normalize_dialogue(dialogue, duration):
    if not isinstance(dialogue, (list, tuple)):
        raise Problem('invalid', 'dialogue must be an explicit array')
    spans = []
    for span in dialogue:
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            raise Problem('invalid', 'each dialogue span needs two endpoints')
        start, end = (number(value, 'dialogue endpoint') for value in span)
        if not 0 <= start < end <= duration:
            raise Problem('invalid', 'dialogue span lies outside the film or has no duration')
        spans.append(DialogueSpan(start, end))
    merged = []
    for span in sorted(spans):
        if merged and span.start <= merged[-1].end:
            prior = merged[-1]
            merged[-1] = DialogueSpan(prior.start, max(prior.end, span.end))
        else:
            merged.append(span)
    return tuple(merged)


def overlaps_dialogue(dialogue, start, end):
    for span in dialogue:
        if span.start >= end:
            break
        if start < span.end:
            return True
    return False
