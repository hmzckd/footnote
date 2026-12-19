import hashlib

from footnote.collections.keys import KEY_PREFIX, generate_key, hash_key


def test_keys_start_with_the_prefix_and_carry_256_random_bits() -> None:
    key = generate_key()

    assert key.startswith(KEY_PREFIX)
    assert len(key) == len(KEY_PREFIX) + 43


def test_every_key_is_different() -> None:
    assert len({generate_key() for _ in range(1000)}) == 1000


def test_the_hash_is_the_sha256_of_the_whole_key() -> None:
    key = "fn_example"

    assert hash_key(key) == hashlib.sha256(b"fn_example").digest()
    assert len(hash_key(key)) == 32
