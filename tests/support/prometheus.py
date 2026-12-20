from prometheus_client.parser import text_string_to_metric_families


def samples(text: str) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    found = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            found[(sample.name, tuple(sorted(sample.labels.items())))] = sample.value
    return found


def value(text: str, name: str, **labels: str) -> float:
    key = (name, tuple(sorted(labels.items())))
    found = samples(text)
    if key not in found:
        raise AssertionError(f"no sample {name} {labels}")
    return found[key]
