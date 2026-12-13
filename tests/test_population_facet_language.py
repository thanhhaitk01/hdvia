"""Regression tests for accented and unaccented population facet routing."""
import pytest
from knowledge_cognition import _facets


@pytest.mark.parametrize("query, expected", [
    ('mật độ dân số', {'topic:31/population_density'}),
    ('mat do dan so', {'topic:31/population_density'}),
    ('dan so thanh thi', {'topic:31/urban_rural'}),
    ('dan so nong thon', {'topic:31/urban_rural'}),
    ('ty le tang dan so', {'topic:31/growth'}),
    ('tăng dân số', {'topic:31/growth'}),
    ('mat do dan so va dan so', {'topic:31/population_density', 'topic:31/population_total'}),
    ('mật độ dân số và dân số', {'topic:31/population_density', 'topic:31/population_total'}),
    ('mat do dan so va bao nhieu nguoi', {'topic:31/population_density', 'topic:31/population_total'}),
    ('dan so thanh thi va dan so nong thon', {'topic:31/urban_rural'}),
    ('mật độ dân số; dân số', {'topic:31/population_density', 'topic:31/population_total'}),
    ('mat do dan so va may dan toc', {'topic:31/ethnic_count', 'topic:31/population_density'}),
    ('dan so', {'topic:31/population_total'}),
    ('dan so va ty le tang dan so', {'topic:31/growth', 'topic:31/population_total'}),
    ('tỷ lệ tăng dân số và mật độ dân số', {'topic:31/growth', 'topic:31/population_density'}),
])
def test_population_facets_preserve_requested_measure(query, expected):
    assert {x for x in _facets(query) if x.startswith("topic:31")} == expected
