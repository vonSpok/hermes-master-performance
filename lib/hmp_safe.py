"""Strict helpers for working with hermes_tools read responses."""


class ResponseError(ValueError):
    """A tool returned an error or an incomplete/malformed response."""

    def __init__(self, message, response=None):
        super().__init__(message)
        self.response = response


def _failure(value, path='$'):
    if isinstance(value, dict):
        error = value.get('error')
        if error:
            location = f' ({value["url"]})' if value.get('url') else ''
            raise ResponseError(f'{path}{location}: {error}', value)
        if value.get('not_found') is True or value.get('success') is False or value.get('status') in ('error', 'failed'):
            raise ResponseError(f'{path}: tool reported failure', value)
        for key, item in value.items():
            _failure(item, f'{path}.{key}')
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _failure(item, f'{path}[{index}]')


def _incomplete(value, path='$'):
    if isinstance(value, dict):
        if value.get('truncated_lines') is True or value.get('truncated') is True or value.get('next_offset') is not None:
            raise ResponseError(f'{path}: truncated response', value)
        content = value.get('content')
        if 'total_lines' in value and 'text' in value:
            count = value['total_lines']
            lines = content.splitlines() if isinstance(content, str) else []
            if (type(count) is not int or count != len(lines) or
                    not isinstance(value['text'], str) or
                    value['text'].splitlines() != [line.partition('|')[2] for line in lines] or
                    any(not line.lstrip().startswith(f'{i}|') for i, line in enumerate(lines, 1))):
                raise ResponseError(f'{path}: truncated response (line coverage)', value)
        for key, item in value.items():
            if 'total_lines' in value and 'text' in value and key in ('content', 'text'):
                continue
            _incomplete(item, f'{path}.{key}')
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _incomplete(item, f'{path}[{index}]')
    elif isinstance(value, str) and ('[content truncated' in value.lower() or '[truncated' in value.lower()):
        raise ResponseError(f'{path}: truncated content', value)


def field(response, key, expected_type):
    _failure(response)
    _incomplete(response)
    if not isinstance(response, dict):
        raise ResponseError('response must be a dict', response)
    if key not in response:
        raise ResponseError(f'missing field: {key}', response)
    value = response[key]
    if not isinstance(value, expected_type) or (expected_type is int and type(value) is bool):
        raise ResponseError(f'field {key!r} has unexpected type {type(value).__name__}', response)
    return value


def batch(tasks, key, expected_type):
    """Execute (unique string id, no-argument read) pairs once, in order."""
    tasks = list(tasks)
    ids = set()
    for identifier, read in tasks:
        if not isinstance(identifier, str) or not identifier.strip() or identifier in ids:
            raise ValueError('batch IDs must be unique non-empty strings')
        if not callable(read):
            raise TypeError(f'read for {identifier!r} must be callable')
        ids.add(identifier)
    records = []
    for identifier, read in tasks:
        try:
            records.append({'id': identifier, 'ok': True,
                            'value': field(read(), key, expected_type)})
        except Exception as exc:
            records.append({'id': identifier, 'ok': False,
                            'error': str(exc), 'error_type': type(exc).__name__})
    return records
