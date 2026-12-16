import pytest

from sxbench.tokens import Tier, count_tokens, load_prices


@pytest.mark.parametrize(("text", "n"), [("", 0), ("a", 1), ("abcd", 1), ("abcde", 2), ("x" * 400, 100)])
def test_count_tokens(text, n):
    assert count_tokens(text) == n


def test_tier_cost():
    tier = Tier("t", input_per_million=2.0, output_per_million=10.0)
    assert tier.cost(1_000_000, 0) == pytest.approx(2.0)
    assert tier.cost(500, 100) == pytest.approx((500 * 2 + 100 * 10) / 1e6)


def test_default_price_table_is_the_example():
    tiers = load_prices()
    assert [t.name for t in tiers] == ["example-small", "example-large"]
    assert all(t.input_per_million > 0 for t in tiers)


def test_custom_price_table(tmp_path):
    path = tmp_path / "p.toml"
    path.write_text("[tiers.mine]\ninput_per_million = 1\noutput_per_million = 2\n", encoding="utf-8")
    assert load_prices(path) == [Tier("mine", 1.0, 2.0)]


@pytest.mark.parametrize(
    "body",
    [
        "",
        "[tiers.bad]\ninput_per_million = 1\n",
        "[tiers.bad]\ninput_per_million = 'x'\noutput_per_million = 1\n",
    ],
)
def test_bad_price_tables(tmp_path, body):
    path = tmp_path / "p.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError):
        load_prices(path)
