from program.dialogue import DialogueSpan


def quiet_gaps(duration, dialogue):
    cursor = 0
    gaps = []
    for span in dialogue:
        if cursor < span.start:
            gaps.append(DialogueSpan(cursor, span.start))
        cursor = span.end
    if cursor < duration:
        gaps.append(DialogueSpan(cursor, duration))
    return tuple(gaps)


def eligible_start_ranges(gaps, narration):
    window_start, window_end = narration.start_window
    ranges = []
    for gap in gaps:
        start = max(gap.start, window_start)
        end = min(gap.end - narration.length + 1, window_end)
        if start < end:
            ranges.append(DialogueSpan(start, end))
    return tuple(ranges)
