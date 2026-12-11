# Before You Buy

**Live cards → https://simsue-labs.github.io/beforeyoubuy/**

Paste a Solana token mint, get one card that a person who has never used a DEX can read:
what a normal buy would do to the price, whether the issuer can still mint or freeze,
who holds the supply, which way the money moved in the last day, and whether the volume
looks organic. One grade, and every number on the card names the source it came from.

**80-second walkthrough:** [YouTube — 80s](https://youtu.be/zx8n_jghihs) · same file in the repo: [docs/beforeyoubuy-demo.mp4](docs/beforeyoubuy-demo.mp4)

> Built for the CoinGecko **Long Tail: Consumer Apps** track on Solana, 1–15 December 2026. This is new work: the first commit is 2026-12-11 and there is no earlier version of this project.

## Run it

```bash
# 1. dependencies
python3 --version          # 3.10 or newer; standard library only, nothing to pip install

# 2. configuration (all optional — there is no key, wallet or sign-up)
#    .env.example lists the three variables; export only the ones you want to change
export SOLANA_RPC=https://api.mainnet-beta.solana.com   # or your own endpoint

# 3. run
python3 check.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # Bonk
python3 check.py <MINT_ADDRESS> --usd 1000                      # price impact for another order size
python3 check.py --gallery                                      # rebuild every card in data/watchlist.json + index
```

Expected output, one line per card, then the file it wrote:

```
Bonk  score=86 grade=A  liq=5,448,381 imp=0.01% top10=40.3971% age=34476.2h organic=2.3% -> /path/to/repo/out/bonk.html
```

Open `out/bonk.html` in a browser. Any mint works, including a fresh one from Jupiter's
`tokens/v2/recent`. The card is one HTML file with no external assets: open it, print it, or
send it to someone. With `BYB_OUT=docs python3 check.py --gallery` the same command rebuilds
the published gallery.

No API key, no wallet, no sign-up: it reads two public endpoints and one public RPC. Setting
`COINGECKO_ANALYST_KEY` switches the CoinGecko host to the Analyst plan; without it the free
host is used and the card is identical.

![The gallery](docs/screenshot-gallery.png)

![One card, top to bottom](docs/screenshot-card.png)

## Why this exists

Solana's long tail is thousands of tokens launched per day. The tools that check them are
built for people who already know what "mint authority" and "top 10 holders" mean, and
they show twenty numbers without saying which ones matter. A newcomer's actual question is
narrow: *if I spend $250 here, can I get it back, and who can change the rules on me?*

Before You Buy answers that in six blocks, each with one number and one sentence:

| block | the question it answers | data |
|---|---|---|
| Your order moves the price | what does my size cost me, before the fee | deepest pool depth (GT) |
| Who holds the supply | can a few wallets dump on me | top-10 share, deployer bag, holder count (JUP) |
| Which way the money is moving | are people leaving | 24h buy vs sell volume (JUP) |
| Can you get out | is there enough liquidity to sell into | routed liquidity, market age (JUP/GT) |
| Is the trading real | is this volume people, or bots | Jupiter organic score and organic share |
| Every number | what exactly was measured, and where | all of the above, labelled |

## The score

The grade is not a model. It is a fixed list of deductions, printed on every card, so the
reader can disagree with the arithmetic instead of the vibe:

| check | deduction |
|---|---|
| mint authority still live | −15 |
| freeze authority still live | −10 |
| top 10 holders ≥ 70% / ≥ 50% / ≥ 30% | −25 / −15 / −6 |
| deployer wallet ≥ 10% / ≥ 0.5% | −15 / −8 |
| deployer has minted ≥ 10 tokens | −8 |
| earliest market < 48h / < 7 days old | −15 / −8 |
| liquidity < $20k / < $100k | −20 / −10 |
| $order impact ≥ 3% / ≥ 1% | −20 / −10 |
| Jupiter organic score low / medium | −12 / −5 |
| sells ≥ 70% of 24h volume | −10 |
| 24h volume < $10k | −10 |
| fewer than 30 traders in 24h | −5 |

A ≥ 80 *nothing unusual in these checks*, B 60–79 *read the flags*, C < 60 *several red
flags*. A stablecoin scores 75 because its issuer really can mint and freeze — the card
reports the ability, not a verdict on the issuer. A two-day-old launch scores 33 for the
same reason, on a crowd of facts that are all true and all checkable.

## What it is not

Not an audit, not financial advice, and not a claim about anyone's intent. It measures
things that are onchain and public. A card can score 100 and the token can still go to zero;
a careful team can score badly on age and liquidity alone. The card says what was measured,
when, and where — nothing more.

## Sources

Onchain pool, price and trade data are from **CoinGecko** — the GeckoTerminal onchain API, the
part of the CoinGecko API that covers DEX pools (Solana network id `solana`). The card names
CoinGecko wherever that data appears, as the Long Tail attribution guide asks, and every card's
footer repeats the split.

| tag | source | what it gives |
|---|---|---|
| CG | **CoinGecko** onchain API (`pro-api.coingecko.com/api/v3/onchain`, Analyst key; falls back to the free `api.geckoterminal.com/api/v2`) | token info — holder distribution, mint and freeze authority, honeypot flag, developer holding, GT quality score — and every pool: depth, creation time, 24h volume, trades, hourly candles |
| JUP | Jupiter token API v2 (`lite-api.jup.ag/tokens/v2`) | 24h buy/sell flow, traders and net buyers, organic score, deployer mint count |
| RPC | Solana JSON-RPC (`api.mainnet-beta.solana.com`) | the mint account itself, as a cross-check on the authorities |

Top-10 holder share is CoinGecko's `holders.distribution_percentage.top_10`: it counts every
account holding the mint, pool vaults included, so a heavily pooled token reads higher here
than a wallet-only count would.

Price impact is the constant-product estimate for a one-sided buy against the deepest
pool's routed liquidity, `2·x/(L+x)`. It is an estimate: real routers split an order across
pools, which usually makes the true impact smaller, never larger.

## How the CoinGecko API is used

The pool side of every card is CoinGecko data, asked for by mint address:

- `GET /networks/solana/tokens/{mint}/info` — the token itself: `holders.count` and
  `holders.distribution_percentage`, `mint_authority` / `freeze_authority` (yes/no),
  `is_honeypot`, `developer_holding_percentage`, `gt_score`. This is the block that decides
  whether the issuer can change the rules on a holder, in one call, from CoinGecko.
- `GET /networks/solana/tokens/{mint}/pools` — every pool that trades the token: depth in USD,
  24h volume, creation time, 24h price change. The deepest pool becomes the card's reference
  market, and its depth is the denominator of the price-impact estimate.
- `GET /pools/{pool}/trades` — the actual trades, used for the pool-level buy/sell split.
- `GET /pools/{pool}/ohlcv/hour` — 48 hourly candles, used for the 48h range.

A token that CoinGecko has no pool for gets a card that says so instead of guessing; that is
itself a useful answer to "should I buy this".

## How Solana is used

The product is Solana-specific end to end: the input is a Solana mint address; the market
context comes from Solana's onchain DEX pools; and the card reads the token's **mint account**
directly from Solana mainnet (`getAccountInfo` with `jsonParsed`) to confirm what the mint can
do — whether a mint authority or freeze authority still exists. That distinction, a Solana SPL
token property, is the first thing the card checks, because it decides whether the issuer can
change the rules on a holder.

## Files

```
check.py                 fetch → measure → score → render, one file
data/watchlist.json      the six demo cards (mint + the note shown in the gallery)
docs/                    the published cards and index.html (GitHub Pages root)
out/                     your own runs (git-ignored)
```

Deterministic and dependency-free: Python 3.10+, standard library only. Every fetch is
cached for 10 minutes in `data/cache/`, so a re-run of `--gallery` costs nothing.

MIT licensed.
