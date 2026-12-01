from dataclasses import dataclass

from screening_store import Problem, number, token


@dataclass(frozen=True)
class Narration:
    script_id: str
    text: str
    start_window: tuple[int, int]
    length: int
    required: bool = True


def validate_narrations(narrations, duration):
    if not isinstance(narrations, (list, tuple)):
        raise Problem('invalid', 'narrations must be an array')
    result = []
    ids = set()
    required_keys = {'script_id', 'text', 'start_window', 'length'}
    for item in narrations:
        if (not isinstance(item, dict) or not required_keys <= item.keys()
                or item.keys() - required_keys - {'required'}):
            raise Problem('invalid', 'narration fields do not match the contract')
        script_id = token(item['script_id'], 'script_id')
        text = token(item['text'], 'text')
        window = item['start_window']
        if not isinstance(window, (list, tuple)) or len(window) != 2:
            raise Problem('invalid', 'a narration needs a two-endpoint start window')
        start, end = (number(value, 'start_window endpoint') for value in window)
        length = number(item['length'], 'length')
        required = item.get('required', True)
        if not 0 <= start < end <= duration or length <= 0 or type(required) is not bool:
            raise Problem('invalid', 'invalid narration window, length, or required flag')
        if script_id in ids:
            raise Problem('invalid', 'duplicate script_id')
        ids.add(script_id)
        result.append(Narration(script_id, text, (start, end), length, required))
    return tuple(result)


def resolve_narration(narrations, script_id):
    script_id = token(script_id, 'script_id')
    for narration in narrations:
        if narration.script_id == script_id:
            return narration
    raise Problem('not_found', 'script does not belong to the edition')
